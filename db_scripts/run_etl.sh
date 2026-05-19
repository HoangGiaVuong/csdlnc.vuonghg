#!/usr/bin/env bash
# =============================================================================
# run_etl.sh — MovieLens → Neo4j ETL runner
# =============================================================================
# Executes Phases 0–6 in strict order against a running Neo4j instance.
# Aborts immediately on phase failure, printing a clear phase identifier.
#
# Usage:
#   ./db_scripts/run_etl.sh
#
# Environment variables (all required — no defaults to avoid silent errors):
#   NEO4J_URI       Bolt URI, e.g. bolt://localhost:7687
#   NEO4J_USER      Neo4j username, e.g. neo4j
#   NEO4J_PASSWORD  Neo4j password
#
# The Cypher scripts reference CSV files by import-relative names only
# (e.g. file:///movie.csv). The Neo4j import directory must be bind-mounted
# to the directory containing the CSV files before running this script.
# In the Docker Compose setup the datasets/ directory is mounted read-only
# into the Neo4j import directory automatically.
#
# Implementation sequencing per HLD §3.1:
#   Phase 0 — Constraints + indexes (schema, must run before data load)
#   Phase 1 — Movie nodes + Genre nodes + HAS_GENRE edges
#   Phase 2 — GenomeTag nodes
#   Phase 3 — link.csv -> Movie.imdbId / Movie.tmdbId properties
#   Phase 4 — User nodes + RATED edges  (batched, rating.csv)
#   Phase 5 — User nodes + TAGGED edges (batched, tag.csv)
#   Phase 6 — HAS_GENOME_TAG edges      (batched, genome_scores.csv)
# =============================================================================

set -euo pipefail

# ---------------------------------------------------------------------------
# Validate required environment variables
# ---------------------------------------------------------------------------
: "${NEO4J_URI:?Environment variable NEO4J_URI is required (e.g. bolt://localhost:7687)}"
: "${NEO4J_USER:?Environment variable NEO4J_USER is required}"
: "${NEO4J_PASSWORD:?Environment variable NEO4J_PASSWORD is required}"

# ---------------------------------------------------------------------------
# Resolve the directory containing this script so phase scripts can be
# referenced by absolute path regardless of where the runner is invoked from.
# ---------------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ---------------------------------------------------------------------------
# cypher_shell detection: prefer the binary in PATH; fall back to the
# containerised path used by the official Neo4j Docker image.
# ---------------------------------------------------------------------------
if command -v cypher-shell &>/dev/null; then
  CYPHER_SHELL="cypher-shell"
elif [ -x "/var/lib/neo4j/bin/cypher-shell" ]; then
  CYPHER_SHELL="/var/lib/neo4j/bin/cypher-shell"
else
  echo "ERROR: cypher-shell not found in PATH or at /var/lib/neo4j/bin/cypher-shell." >&2
  echo "       Ensure Neo4j tools are installed or run this script inside the neo4j container." >&2
  exit 1
fi

# ---------------------------------------------------------------------------
# run_phase <phase_label> <cypher_file>
#   Executes one Cypher script. Exits with a non-zero status and prints the
#   phase label on failure.
# ---------------------------------------------------------------------------
run_phase() {
  local label="$1"
  local script="$2"

  echo ""
  echo "=========================================="
  echo "  Running ${label}"
  echo "  Script: ${script}"
  echo "=========================================="

  if ! "$CYPHER_SHELL" \
      --uri "$NEO4J_URI" \
      --username "$NEO4J_USER" \
      --password "$NEO4J_PASSWORD" \
      --file "$script"; then
    echo "" >&2
    echo "FATAL: ${label} FAILED. Aborting ETL pipeline." >&2
    echo "       Fix the error above, then re-run run_etl.sh." >&2
    echo "       All phases are idempotent — safe to re-run from Phase 0." >&2
    exit 1
  fi

  echo "  ${label} completed successfully."
}

# ---------------------------------------------------------------------------
# ETL pipeline — phases executed in strict order
# ---------------------------------------------------------------------------

echo ""
echo "============================================================"
echo "  MovieLens → Neo4j ETL Pipeline"
echo "  Target: ${NEO4J_URI}"
echo "  User:   ${NEO4J_USER}"
echo "============================================================"

run_phase "Phase 0 — Schema (constraints + indexes)" \
  "${SCRIPT_DIR}/phase_0_schema.cypher"

# ---------------------------------------------------------------------------
# CSV sanitisation — RFC-4180 re-encoding of ALL source CSVs
# ---------------------------------------------------------------------------
# Neo4j 5 operates in strict RFC-4180 mode (legacy_quote_escaping=false).
# Any source CSV with non-RFC-4180 quoting (backslash-escaped quotes,
# embedded quotes/commas in free-text columns like movie titles and tags)
# is rejected by the server parser with a fatal error.
#
# Tool choice: Python 3 csv module — a correct RFC-4180 state machine.
#   csv.reader  (lenient dialect) reads each source CSV without aborting
#     on malformed quoting (backslash-escapes, odd embedded quotes).
#   csv.writer(quoting=QUOTE_MINIMAL) re-encodes every row to strict
#     RFC-4180: fields are quoted only when they contain a delimiter,
#     quote character, or newline; double-quote is used for escaping.
#
# Design decisions:
#   - Source *.csv files are NEVER modified (read-only logically).
#   - *_clean.csv siblings are written atomically via a *.tmp rename
#     (os.replace) so a partial write never leaves a corrupt clean file.
#   - Streaming: csv.reader/writer iterate row-by-row — no file is
#     read into memory. Safe for rating.csv (~690 MB) and
#     genome_scores.csv (~214 MB).
#   - Idempotent: re-running regenerates identical *_clean.csv files
#     from the unmodified originals. Safe to re-run from Phase 0.
#   - A row is skipped only if it is completely empty (len==0); this
#     preserves all valid data including rows with fewer columns than
#     expected (defensive, not strict).
#   - Per-file progress lines and a final summary are echoed.
#   - Any exception prints "ERROR:" to stderr and exits non-zero so
#     this script aborts with a clear identifiable step.
#
# Files processed (all six source CSVs, before any data phase):
#   movie.csv          → movie_clean.csv
#   genome_tags.csv    → genome_tags_clean.csv
#   link.csv           → link_clean.csv
#   rating.csv         → rating_clean.csv
#   tag.csv            → tag_clean.csv
#   genome_scores.csv  → genome_scores_clean.csv
# ---------------------------------------------------------------------------
IMPORT_DIR="/var/lib/neo4j/import"
SRC_DIR="/datasets-src"

# ---------------------------------------------------------------------------
# ETL_SUBSAMPLE_1M — deterministic MovieLens-1M-scale sub-sampling gate
# ---------------------------------------------------------------------------
# Default: "true"  — run the sub-sampler before sanitisation so that
#   downstream phases load the ~1M-scale subset (seed=42, deterministic).
#   This is the thesis configuration; the full ~25M source in /datasets-src
#   is NEVER written.
# Set to "false"   — skip sub-sampling; sanitiser reads the full source
#   directly (original behaviour, ~25M rows).
# ---------------------------------------------------------------------------
ETL_SUBSAMPLE_1M="${ETL_SUBSAMPLE_1M:-true}"

if [ "${ETL_SUBSAMPLE_1M}" = "true" ]; then
  echo ""
  echo "  [Subsampling] ETL_SUBSAMPLE_1M=true — generating 1M-scale subset (seed=42)."
  RAW1M_DIR="${IMPORT_DIR}/_src1m"
  mkdir -p "${RAW1M_DIR}"

  echo ""
  echo "=========================================="
  echo "  Sub-sampling — MovieLens 1M-scale subset"
  echo "  Source (read-only): ${SRC_DIR}"
  echo "  Output staging dir: ${RAW1M_DIR}"
  echo "=========================================="

  if ! SUBSAMPLE_SRC_DIR="${SRC_DIR}" SUBSAMPLE_OUT_DIR="${RAW1M_DIR}" \
       python3 /db_scripts/subsample_movielens_1m.py; then
    echo "" >&2
    echo "FATAL: Sub-sampler (subsample_movielens_1m.py) FAILED. Aborting ETL pipeline." >&2
    echo "       Fix the error above, then re-run run_etl.sh." >&2
    echo "       All phases are idempotent — safe to re-run from Phase 0." >&2
    exit 1
  fi

  echo "  Sub-sampling complete. 1M-scale CSVs written to ${RAW1M_DIR}."
  SANITISER_SRC_DIR="${RAW1M_DIR}"
else
  echo ""
  echo "  [Subsampling] ETL_SUBSAMPLE_1M=false — loading full source (~25M rows) from ${SRC_DIR}."
  SANITISER_SRC_DIR="${SRC_DIR}"
fi

echo ""
echo "=========================================="
echo "  CSV sanitisation — RFC-4180 re-encoding (all source CSVs)"
echo "  Import dir: ${IMPORT_DIR}"
echo "  Source dir: ${SANITISER_SRC_DIR}"
echo "=========================================="

# Verify every source CSV is present before starting Python.
for _src in movie.csv genome_tags.csv link.csv rating.csv tag.csv genome_scores.csv; do
  if [ ! -f "${SANITISER_SRC_DIR}/${_src}" ]; then
    echo "ERROR: ${SANITISER_SRC_DIR}/${_src} not found. Ensure datasets/ is mounted read-only at ${SRC_DIR}." >&2
    exit 1
  fi
done

# Ensure python3 is available (one-time install; guarded for idempotency).
if ! command -v python3 >/dev/null 2>&1; then
  echo "  python3 not found — installing via apt (this runs once per container)."
  if ! apt-get update -qq && apt-get install -y -qq python3; then
    echo "ERROR: Failed to install python3 via apt. Cannot sanitise CSVs." >&2
    exit 1
  fi
fi

export SANITISER_SRC_DIR
python3 - <<'PY'
import csv
import os
import sys

IMPORT_DIR = "/var/lib/neo4j/import"
SRC_DIR = os.environ.get("SANITISER_SRC_DIR", "/datasets-src")

# List of (source_filename, dest_filename) pairs.
# All six source CSVs are re-encoded; tag_clean.csv was previously the only
# one — this generalises the sanitiser uniformly across all files.
FILES = [
    ("movie.csv",         "movie_clean.csv"),
    ("genome_tags.csv",   "genome_tags_clean.csv"),
    ("link.csv",          "link_clean.csv"),
    ("rating.csv",        "rating_clean.csv"),
    ("tag.csv",           "tag_clean.csv"),
    ("genome_scores.csv", "genome_scores_clean.csv"),
]

total_rows = 0
total_skipped = 0

for src_name, dst_name in FILES:
    src = os.path.join(SRC_DIR, src_name)
    dst = os.path.join(IMPORT_DIR, dst_name)
    tmp = dst + ".tmp"

    rows_written = 0
    skipped = 0

    try:
        with open(src, encoding="utf-8", newline="") as fin, \
             open(tmp, "w", encoding="utf-8", newline="") as fout:

            reader = csv.reader(fin)          # lenient — does not abort on odd quoting
            writer = csv.writer(fout, quoting=csv.QUOTE_MINIMAL)

            for row in reader:
                # Skip only completely empty rows (e.g. trailing newlines).
                if len(row) == 0:
                    skipped += 1
                    continue
                writer.writerow(row)
                rows_written += 1

        os.replace(tmp, dst)   # atomic swap — dst is fully written or absent
        print(f"  {src_name} -> {dst_name}: {rows_written} rows written, {skipped} empty rows skipped.")
        total_rows += rows_written
        total_skipped += skipped

    except Exception as exc:
        # Clean up partial temp file before aborting.
        try:
            os.remove(tmp)
        except OSError:
            pass
        print(f"ERROR: sanitiser failed on {src_name}: {exc}", file=sys.stderr)
        sys.exit(1)

print(f"  Sanitisation complete: {total_rows} total rows written, {total_skipped} empty rows skipped across {len(FILES)} files.")
PY

if [ $? -ne 0 ]; then
  echo "ERROR: CSV sanitisation failed. Aborting ETL pipeline." >&2
  exit 1
fi

echo "  All clean CSVs ready."

run_phase "Phase 1 — Movie nodes + Genre nodes + HAS_GENRE edges" \
  "${SCRIPT_DIR}/phase_1_movies.cypher"

run_phase "Phase 2 — GenomeTag nodes" \
  "${SCRIPT_DIR}/phase_2_genome_tags.cypher"

run_phase "Phase 3 — Movie link properties (imdbId, tmdbId)" \
  "${SCRIPT_DIR}/phase_3_links.cypher"

run_phase "Phase 4 — User nodes + RATED edges (batched)" \
  "${SCRIPT_DIR}/phase_4_ratings.cypher"

run_phase "Phase 5 — User nodes + TAGGED edges (batched)" \
  "${SCRIPT_DIR}/phase_5_tags.cypher"

run_phase "Phase 6 — HAS_GENOME_TAG edges (batched)" \
  "${SCRIPT_DIR}/phase_6_genome_scores.cypher"

echo ""
echo "============================================================"
echo "  ETL pipeline completed successfully (Phases 0–6)."
echo "  The graph is ready for use."
echo "============================================================"
