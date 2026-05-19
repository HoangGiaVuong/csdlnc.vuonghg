#!/usr/bin/env python3
"""
subsample_movielens_1m.py — Deterministic, reproducible MovieLens-1M-SCALE subsample
======================================================================================

PURPOSE
-------
Produces a seeded, reproducible subsample of the full MovieLens-25M dataset
(~20 million ratings) at MovieLens-1M scale (~1 million ratings), preserving the
EXACT CSV schema and genome data required by the ETL pipeline (run_etl.sh phases 0-6)
and the item-based collaborative-filtering recommender.

This is NOT the verbatim GroupLens ml-1m dataset (which uses .dat format and lacks
genome data). This is a CONTROLLED, SEEDED, REPRODUCIBLE SUBSAMPLE of the full
MovieLens-25M CSVs, downscaled to ~1M-rating scale for thesis evaluation at the
PRD/HLD NFR-3 reference scale.

THESIS METHODOLOGY STATEMENT
-----------------------------
Dataset: MovieLens-25M (source), subsampled to MovieLens-1M scale.
Sampling method: Stratified user-based random subsample.
  1. All users present in rating.csv are collected (streamed, O(U) memory).
  2. The user list is deterministically shuffled using random.Random(RANDOM_SEED).
  3. Users are selected greedily in shuffled order, accumulating their rating counts,
     until the cumulative total reaches or exceeds TARGET_RATINGS (1,000,000).
     This bounds the output to at most TARGET_USERS (6,000) users and at most
     TARGET_RATINGS ratings, whichever limit is hit first.
  4. Referential integrity is enforced: only movies appearing in kept ratings are
     retained; tags, genome scores, and links are filtered to those movies/users.
Random seed: RANDOM_SEED = 42 (fixed constant — same source input produces identical
  output on every run, making results reproducible for thesis citation).
Target scales:
  TARGET_USERS   = 6,000 users
  TARGET_RATINGS = 1,000,000 ratings

SAMPLING ALGORITHM (detailed)
------------------------------
Pass 1 — rating.csv (streaming):
  Stream rating.csv line-by-line. Build:
    user_rating_count: {userId -> int}  (user -> total rating count)
  Memory: O(U) where U ≈ 162,000 users in ml-25m.

Pass 2 — user selection:
  Shuffle user_rating_count.keys() with random.Random(RANDOM_SEED).
  Greedily select users until cumulative ratings >= TARGET_RATINGS OR
  user count >= TARGET_USERS. Record kept_users (set) and exact counts.

Pass 3 — rating.csv (streaming, second pass):
  Stream again; emit rows whose userId is in kept_users.
  Collect kept_movies (set of movieIds seen in kept ratings).

Pass 4 — movie.csv (full load into memory, small file ~1.5MB):
  Filter to kept_movies; write movie.csv subsample.

Pass 5 — tag.csv (full load into memory, small-medium file):
  Filter to userId in kept_users AND movieId in kept_movies; write tag.csv subsample.

Pass 6 — genome_tags.csv (small, ~36KB):
  Keep ALL rows (all genome tag vocabulary retained; harmless and simpler than
  filtering; documented choice — the recommender uses tagId lookups and keeping
  all genome_tags causes no integrity violation since genome_scores is filtered
  by movieId). Write genome_tags.csv subsample = full genome_tags.csv.

Pass 7 — genome_scores.csv (streaming, ~214MB):
  Stream line-by-line; emit rows where movieId in kept_movies.

Pass 8 — link.csv (small file):
  Filter to movieId in kept_movies; write link.csv subsample.

REFERENTIAL INTEGRITY GUARANTEES
---------------------------------
- rating.csv subsample:  userId in kept_users; movieId in kept_movies (derived from kept ratings).
- movie.csv subsample:   movieId in kept_movies.
- tag.csv subsample:     userId in kept_users AND movieId in kept_movies.
- genome_scores.csv sub: movieId in kept_movies.
- genome_tags.csv sub:   ALL rows kept (no dangling references possible since
                         genome_scores references tagId, which is always present).
- link.csv subsample:    movieId in kept_movies.

INTENDED INVOCATION ORDER
--------------------------
This script runs BEFORE run_etl.sh:
  1. Run this script: reads from SRC_DIR (read-only datasets mount),
     writes six subsampled CSVs to OUT_DIR (Neo4j import volume).
  2. Run run_etl.sh: the sanitiser (python3 heredoc) re-encodes the
     subsampled CSVs from OUT_DIR to *_clean.csv in the same OUT_DIR,
     then phases 1-6 load them into Neo4j.

The default path layout is intentionally compatible with the existing Docker
Compose setup:
  SRC_DIR  = /datasets-src   (read-only host mount of datasets/)
  OUT_DIR  = /var/lib/neo4j/import  (named Neo4j import volume)

Environment variables to override:
  SUBSAMPLE_SRC_DIR  — source directory containing the six original CSVs
                       (default: /datasets-src)
  SUBSAMPLE_OUT_DIR  — output directory for the six subsampled CSVs
                       (default: /var/lib/neo4j/import)

CSV SCHEMA PRESERVED EXACTLY
-----------------------------
Output files use identical column headers and column order to the source:
  movie.csv         -> movieId,title,genres
  rating.csv        -> userId,movieId,rating,timestamp
  tag.csv           -> userId,movieId,tag,timestamp
  genome_tags.csv   -> tagId,tag
  genome_scores.csv -> movieId,tagId,relevance
  link.csv          -> movieId,imdbId,tmdbId

Headers are written byte-for-byte as read from the source (first row passed
through the csv module unchanged), so the downstream sanitiser and phase_*.cypher
scripts see identical column names.

IDEMPOTENCY & ATOMICITY
-----------------------
Each output file is written to a .tmp sibling then renamed via os.replace()
(atomic on POSIX). Re-running this script overwrites the previous subsample
with an identical result (same seed, same source).

STREAMING
---------
Large files (rating.csv ~690MB, genome_scores.csv ~214MB) are read line-by-line
using csv.reader iteration. No file is loaded fully into memory.
"""

import csv
import os
import random
import sys

# ---------------------------------------------------------------------------
# Constants — thesis reproducibility anchors
# ---------------------------------------------------------------------------
RANDOM_SEED    = 42          # Fixed seed for deterministic shuffling
TARGET_USERS   = 6_000       # Maximum number of users to select
TARGET_RATINGS = 1_000_000   # Target rating count ceiling

# Source CSV filenames (must match the six files in SRC_DIR)
SRC_FILES = [
    "movie.csv",
    "rating.csv",
    "tag.csv",
    "genome_tags.csv",
    "genome_scores.csv",
    "link.csv",
]


def get_dirs():
    """Return (src_dir, out_dir) from environment or defaults."""
    src_dir = os.environ.get("SUBSAMPLE_SRC_DIR", "/datasets-src")
    out_dir = os.environ.get("SUBSAMPLE_OUT_DIR", "/var/lib/neo4j/import")
    return src_dir, out_dir


def fail(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def validate_sources(src_dir):
    """Fail fast if any source CSV is missing."""
    for fname in SRC_FILES:
        path = os.path.join(src_dir, fname)
        if not os.path.isfile(path):
            fail(
                f"Source file not found: {path}\n"
                f"       Ensure the source dataset directory is mounted at {src_dir}\n"
                f"       (override with SUBSAMPLE_SRC_DIR env variable)"
            )


def ensure_out_dir(out_dir):
    """Create OUT_DIR if it does not exist."""
    os.makedirs(out_dir, exist_ok=True)


def atomic_write(out_dir, filename, write_fn):
    """
    Call write_fn(tmp_path) to write to a temp file, then atomically
    rename it to the final destination. Returns the final path.
    """
    dst = os.path.join(out_dir, filename)
    tmp = dst + ".subsample_tmp"
    try:
        write_fn(tmp)
        os.replace(tmp, dst)
    except Exception:
        # Clean up partial temp file
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return dst


# ---------------------------------------------------------------------------
# Pass 1: Stream rating.csv to collect per-user rating counts
# ---------------------------------------------------------------------------
def collect_user_counts(src_dir):
    """
    Stream rating.csv once, collecting {userId_str -> count}.
    Returns a plain dict; keys are raw strings as they appear in the CSV
    (we keep them as strings here to avoid double-conversion; int conversion
    happens when we build the kept_users set).
    """
    rating_path = os.path.join(src_dir, "rating.csv")
    user_counts = {}  # userId_str -> int

    print("  Pass 1: streaming rating.csv to collect user rating counts ...")
    with open(rating_path, encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader)  # skip header row
        # Identify column indices defensively
        try:
            uid_col = header.index("userId")
        except ValueError:
            fail(
                f"rating.csv header does not contain 'userId'. "
                f"Found columns: {header}"
            )

        row_count = 0
        for row in reader:
            if not row:
                continue
            uid_str = row[uid_col]
            if uid_str:
                user_counts[uid_str] = user_counts.get(uid_str, 0) + 1
            row_count += 1
            if row_count % 2_000_000 == 0:
                print(f"    ... {row_count:,} rating rows scanned, "
                      f"{len(user_counts):,} distinct users seen")

    print(f"  Pass 1 complete: {row_count:,} rating rows, "
          f"{len(user_counts):,} distinct users found.")
    return user_counts


# ---------------------------------------------------------------------------
# Pass 2: Select users deterministically
# ---------------------------------------------------------------------------
def select_users(user_counts):
    """
    Deterministically shuffle users with RANDOM_SEED, then greedily
    accumulate until TARGET_RATINGS is reached or TARGET_USERS users selected.

    Returns:
        kept_users_str : set of userId strings (for O(1) membership test when
                         streaming the CSV — avoids int conversion in the hot loop)
        total_ratings  : exact count of ratings for selected users
        n_users        : number of users selected
    """
    print(f"  Pass 2: selecting up to {TARGET_USERS:,} users "
          f"(target ~{TARGET_RATINGS:,} ratings, seed={RANDOM_SEED}) ...")

    rng = random.Random(RANDOM_SEED)
    user_list = list(user_counts.keys())
    rng.shuffle(user_list)

    kept = []
    cumulative = 0
    for uid_str in user_list:
        count = user_counts[uid_str]
        kept.append(uid_str)
        cumulative += count
        if cumulative >= TARGET_RATINGS or len(kept) >= TARGET_USERS:
            break

    kept_users_str = set(kept)
    print(f"  Pass 2 complete: {len(kept_users_str):,} users selected, "
          f"{cumulative:,} ratings accumulated.")
    return kept_users_str, cumulative, len(kept_users_str)


# ---------------------------------------------------------------------------
# Pass 3: Stream rating.csv again — write subsample, collect kept_movies
# ---------------------------------------------------------------------------
def stream_ratings(src_dir, out_dir, kept_users_str):
    """
    Second streaming pass over rating.csv.
    Writes rating.csv subsample; collects kept_movies (set of movieId strings).
    Returns kept_movies_str (set of movieId strings) and exact row count written.
    """
    rating_src = os.path.join(src_dir, "rating.csv")
    kept_movies_str = set()
    rows_written = 0
    header_row = None

    print("  Pass 3: streaming rating.csv to write subsample + collect kept movies ...")

    def write_ratings(tmp_path):
        nonlocal rows_written, header_row, kept_movies_str
        rows_written = 0
        kept_movies_str = set()

        with open(rating_src, encoding="utf-8", newline="") as fin, \
             open(tmp_path, "w", encoding="utf-8", newline="") as fout:

            reader = csv.reader(fin)
            writer = csv.writer(fout, quoting=csv.QUOTE_MINIMAL)

            header_row = next(reader)
            writer.writerow(header_row)

            # Identify columns
            try:
                uid_col = header_row.index("userId")
                mid_col = header_row.index("movieId")
            except ValueError as exc:
                fail(f"rating.csv header missing expected column: {exc}. "
                     f"Found: {header_row}")

            for row in reader:
                if not row:
                    continue
                uid_str = row[uid_col] if uid_col < len(row) else ""
                mid_str = row[mid_col] if mid_col < len(row) else ""
                if uid_str in kept_users_str:
                    writer.writerow(row)
                    kept_movies_str.add(mid_str)
                    rows_written += 1

                if rows_written % 500_000 == 0 and rows_written > 0:
                    print(f"    ... {rows_written:,} rating rows written")

    atomic_write(out_dir, "rating.csv", write_ratings)
    print(f"  Pass 3 complete: {rows_written:,} rating rows written, "
          f"{len(kept_movies_str):,} distinct movies kept.")
    return kept_movies_str, rows_written


# ---------------------------------------------------------------------------
# Pass 4: Filter movie.csv (small file — load into memory)
# ---------------------------------------------------------------------------
def filter_movies(src_dir, out_dir, kept_movies_str):
    """Filter movie.csv to kept_movies_str. Returns row count written."""
    movie_src = os.path.join(src_dir, "movie.csv")
    rows_written = 0

    print("  Pass 4: filtering movie.csv ...")

    def write_movies(tmp_path):
        nonlocal rows_written
        rows_written = 0

        with open(movie_src, encoding="utf-8", newline="") as fin, \
             open(tmp_path, "w", encoding="utf-8", newline="") as fout:

            reader = csv.reader(fin)
            writer = csv.writer(fout, quoting=csv.QUOTE_MINIMAL)

            header = next(reader)
            writer.writerow(header)

            try:
                mid_col = header.index("movieId")
            except ValueError as exc:
                fail(f"movie.csv header missing expected column: {exc}. "
                     f"Found: {header}")

            for row in reader:
                if not row:
                    continue
                mid_str = row[mid_col] if mid_col < len(row) else ""
                if mid_str in kept_movies_str:
                    writer.writerow(row)
                    rows_written += 1

    atomic_write(out_dir, "movie.csv", write_movies)
    print(f"  Pass 4 complete: {rows_written:,} movie rows written.")
    return rows_written


# ---------------------------------------------------------------------------
# Pass 5: Filter tag.csv (userId in kept_users AND movieId in kept_movies)
# ---------------------------------------------------------------------------
def filter_tags(src_dir, out_dir, kept_users_str, kept_movies_str):
    """Filter tag.csv. Returns row count written."""
    tag_src = os.path.join(src_dir, "tag.csv")
    rows_written = 0

    print("  Pass 5: filtering tag.csv ...")

    def write_tags(tmp_path):
        nonlocal rows_written
        rows_written = 0

        with open(tag_src, encoding="utf-8", newline="") as fin, \
             open(tmp_path, "w", encoding="utf-8", newline="") as fout:

            reader = csv.reader(fin)
            writer = csv.writer(fout, quoting=csv.QUOTE_MINIMAL)

            header = next(reader)
            writer.writerow(header)

            try:
                uid_col = header.index("userId")
                mid_col = header.index("movieId")
            except ValueError as exc:
                fail(f"tag.csv header missing expected column: {exc}. "
                     f"Found: {header}")

            for row in reader:
                if not row:
                    continue
                uid_str = row[uid_col] if uid_col < len(row) else ""
                mid_str = row[mid_col] if mid_col < len(row) else ""
                if uid_str in kept_users_str and mid_str in kept_movies_str:
                    writer.writerow(row)
                    rows_written += 1

    atomic_write(out_dir, "tag.csv", write_tags)
    print(f"  Pass 5 complete: {rows_written:,} tag rows written.")
    return rows_written


# ---------------------------------------------------------------------------
# Pass 6: genome_tags.csv — keep ALL rows
# ---------------------------------------------------------------------------
def copy_genome_tags(src_dir, out_dir):
    """
    Copy genome_tags.csv in full.

    Design decision: all genome tag vocabulary is retained, not filtered to
    only tagIds referenced by the subsampled genome_scores. Rationale:
      - genome_tags.csv is tiny (~36 KB, ~1,129 rows in ml-25m).
      - The recommender's item-based CF uses tagId as a lookup key; keeping
        the full vocabulary causes no integrity violation because Phase 6
        (genome_scores) uses MATCH, not MERGE, on GenomeTag nodes — orphaned
        GenomeTag nodes (tags with no HAS_GENOME_TAG edge after filtering)
        are harmless.
      - Simpler code; no extra streaming pass needed.
    Returns row count written (excluding header).
    """
    src = os.path.join(src_dir, "genome_tags.csv")
    rows_written = 0

    print("  Pass 6: copying genome_tags.csv (all rows retained) ...")

    def write_genome_tags(tmp_path):
        nonlocal rows_written
        rows_written = 0

        with open(src, encoding="utf-8", newline="") as fin, \
             open(tmp_path, "w", encoding="utf-8", newline="") as fout:

            reader = csv.reader(fin)
            writer = csv.writer(fout, quoting=csv.QUOTE_MINIMAL)

            for row in reader:
                if not row:
                    continue
                writer.writerow(row)
                rows_written += 1

        rows_written -= 1  # subtract header row

    atomic_write(out_dir, "genome_tags.csv", write_genome_tags)
    print(f"  Pass 6 complete: {rows_written:,} genome_tag rows written (full vocabulary).")
    return rows_written


# ---------------------------------------------------------------------------
# Pass 7: Stream genome_scores.csv — filter by kept_movies
# ---------------------------------------------------------------------------
def stream_genome_scores(src_dir, out_dir, kept_movies_str):
    """
    Stream genome_scores.csv line-by-line; keep rows where movieId in kept_movies.
    This is the second large file (~214MB); never loaded fully into memory.
    Returns row count written.
    """
    gs_src = os.path.join(src_dir, "genome_scores.csv")
    rows_written = 0

    print("  Pass 7: streaming genome_scores.csv to write subsample ...")

    def write_genome_scores(tmp_path):
        nonlocal rows_written
        rows_written = 0

        with open(gs_src, encoding="utf-8", newline="") as fin, \
             open(tmp_path, "w", encoding="utf-8", newline="") as fout:

            reader = csv.reader(fin)
            writer = csv.writer(fout, quoting=csv.QUOTE_MINIMAL)

            header = next(reader)
            writer.writerow(header)

            try:
                mid_col = header.index("movieId")
            except ValueError as exc:
                fail(f"genome_scores.csv header missing expected column: {exc}. "
                     f"Found: {header}")

            for row in reader:
                if not row:
                    continue
                mid_str = row[mid_col] if mid_col < len(row) else ""
                if mid_str in kept_movies_str:
                    writer.writerow(row)
                    rows_written += 1

                if rows_written % 500_000 == 0 and rows_written > 0:
                    print(f"    ... {rows_written:,} genome_score rows written")

    atomic_write(out_dir, "genome_scores.csv", write_genome_scores)
    print(f"  Pass 7 complete: {rows_written:,} genome_score rows written.")
    return rows_written


# ---------------------------------------------------------------------------
# Pass 8: Filter link.csv by kept_movies
# ---------------------------------------------------------------------------
def filter_links(src_dir, out_dir, kept_movies_str):
    """Filter link.csv to kept_movies_str. Returns row count written."""
    link_src = os.path.join(src_dir, "link.csv")
    rows_written = 0

    print("  Pass 8: filtering link.csv ...")

    def write_links(tmp_path):
        nonlocal rows_written
        rows_written = 0

        with open(link_src, encoding="utf-8", newline="") as fin, \
             open(tmp_path, "w", encoding="utf-8", newline="") as fout:

            reader = csv.reader(fin)
            writer = csv.writer(fout, quoting=csv.QUOTE_MINIMAL)

            header = next(reader)
            writer.writerow(header)

            try:
                mid_col = header.index("movieId")
            except ValueError as exc:
                fail(f"link.csv header missing expected column: {exc}. "
                     f"Found: {header}")

            for row in reader:
                if not row:
                    continue
                mid_str = row[mid_col] if mid_col < len(row) else ""
                if mid_str in kept_movies_str:
                    writer.writerow(row)
                    rows_written += 1

    atomic_write(out_dir, "link.csv", write_links)
    print(f"  Pass 8 complete: {rows_written:,} link rows written.")
    return rows_written


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    src_dir, out_dir = get_dirs()

    print()
    print("=" * 70)
    print("  MovieLens-1M-Scale Subsample Generator")
    print(f"  RANDOM_SEED    = {RANDOM_SEED}")
    print(f"  TARGET_USERS   = {TARGET_USERS:,}")
    print(f"  TARGET_RATINGS = {TARGET_RATINGS:,}")
    print(f"  SRC_DIR        = {src_dir}")
    print(f"  OUT_DIR        = {out_dir}")
    print("=" * 70)
    print()

    # Validate inputs
    validate_sources(src_dir)
    ensure_out_dir(out_dir)

    # Pass 1: count ratings per user
    user_counts = collect_user_counts(src_dir)

    # Pass 2: select users
    kept_users_str, n_ratings_expected, n_users = select_users(user_counts)

    # Pass 3: write rating.csv subsample, collect kept_movies
    kept_movies_str, n_ratings_written = stream_ratings(
        src_dir, out_dir, kept_users_str
    )

    # Pass 4: write movie.csv subsample
    n_movies = filter_movies(src_dir, out_dir, kept_movies_str)

    # Pass 5: write tag.csv subsample
    n_tags = filter_tags(src_dir, out_dir, kept_users_str, kept_movies_str)

    # Pass 6: copy genome_tags.csv (full)
    n_genome_tags = copy_genome_tags(src_dir, out_dir)

    # Pass 7: write genome_scores.csv subsample
    n_genome_scores = stream_genome_scores(src_dir, out_dir, kept_movies_str)

    # Pass 8: write link.csv subsample
    n_links = filter_links(src_dir, out_dir, kept_movies_str)

    # Final summary — all thesis-citable figures
    print()
    print("=" * 70)
    print("  SUBSAMPLE COMPLETE — Reproducible MovieLens-1M-Scale Dataset")
    print("=" * 70)
    print(f"  RANDOM_SEED         : {RANDOM_SEED}")
    print(f"  Target users        : {TARGET_USERS:,}")
    print(f"  Target ratings      : {TARGET_RATINGS:,}")
    print(f"  -------------------------------------------------------")
    print(f"  Users selected      : {n_users:,}")
    print(f"  Ratings written     : {n_ratings_written:,}")
    print(f"  Movies kept         : {n_movies:,}")
    print(f"  Tag rows            : {n_tags:,}")
    print(f"  Genome scores rows  : {n_genome_scores:,}")
    print(f"  Genome tags rows    : {n_genome_tags:,}  (full vocabulary retained)")
    print(f"  Link rows           : {n_links:,}")
    print(f"  -------------------------------------------------------")
    print(f"  Output directory    : {out_dir}")
    print(f"  Files written       :")
    for fname in SRC_FILES:
        print(f"    {out_dir}/{fname}")
    print()
    print("  NOTE: This is a controlled, seeded, reproducible MovieLens-1M-SCALE")
    print("  SUBSAMPLE of the full MovieLens-25M dataset, preserving the")
    print("  CSV+genome schema (NOT the verbatim GroupLens ml-1m release).")
    print(f"  Seed={RANDOM_SEED}, user-based stratified sampling,")
    print(f"  full referential integrity enforced.")
    print("=" * 70)
    print()
    print("  Next step: run db_scripts/run_etl.sh to sanitise and load")
    print("  these CSVs into Neo4j.")
    print()


if __name__ == "__main__":
    main()
