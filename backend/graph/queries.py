"""
Cypher query loader.

Loads the .cypher files from graph/cypher/ once at import time and exposes
them as module-level string constants.  The recommendation methods in
repositories.py bind these strings directly via the neo4j driver.

The global_top_rated.cypher file contains TWO query blocks separated by an
empty line after the first semicolon:
  - QUERY_RATED_COUNT_PROBE : the rating-count probe (Query A)
  - QUERY_GLOBAL_TOP_RATED  : the ranking query (Query B)

These are extracted by splitting on the semicolon boundary.
"""

from __future__ import annotations

import pathlib

_CYPHER_DIR = pathlib.Path(__file__).parent / "cypher"


def _load(filename: str) -> str:
    return (_CYPHER_DIR / filename).read_text(encoding="utf-8")


def _strip_comments(text: str) -> str:
    """Remove // line comments and return non-empty lines joined."""
    lines = [
        line for line in text.splitlines()
        if line.strip() and not line.strip().startswith("//")
    ]
    return "\n".join(lines).strip()


def _split_statements(raw: str) -> list[str]:
    """
    Split a Cypher file that contains multiple statements each terminated by ';'.
    Returns a list of cleaned statement strings (comments stripped, blanks removed).
    """
    # Split on semicolons that are at the end of a stripped line.
    # We collect lines into chunks; whenever a line ends with ';', we close the chunk.
    chunks: list[str] = []
    current: list[str] = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue
        current.append(line)
        if stripped.endswith(";"):
            block = _strip_comments("\n".join(current))
            if block:
                chunks.append(block)
            current = []
    return chunks


# ─── User-based CF ────────────────────────────────────────────────────────────
# Full query (single statement — no splitting needed).
QUERY_USER_BASED_CF: str = _load("user_based_cf.cypher")

# ─── Global top-rated (two embedded statements) ───────────────────────────────
_global_raw = _load("global_top_rated.cypher")
_global_stmts = _split_statements(_global_raw)

if len(_global_stmts) < 2:
    raise RuntimeError(
        "global_top_rated.cypher must contain at least two Cypher statements "
        f"(found {len(_global_stmts)}). Check that each statement ends with ';'."
    )

# Query A: rating-count probe (MATCH … RETURN count(*) AS ratedCount)
QUERY_RATED_COUNT_PROBE: str = _global_stmts[0]
# Query B: the Bayesian-ranked top-rated list
QUERY_GLOBAL_TOP_RATED: str = _global_stmts[1]

# ─── Item-based CF ────────────────────────────────────────────────────────────
QUERY_ITEM_BASED_CF: str = _load("item_based_cf.cypher")

# ─── Rating prediction (offline evaluation / MAE-RMSE) ───────────────────────
QUERY_PREDICT_RATING: str = _load("predict_rating.cypher")

# ─── Optimized CF queries (GDS precomputed similarity, HLD §6.5.4) ───────────
QUERY_USER_BASED_CF_OPTIMIZED: str = _load("user_based_cf_optimized.cypher")
QUERY_ITEM_BASED_CF_OPTIMIZED: str = _load("item_based_cf_optimized.cypher")

# ─── Item-based rating prediction (HLD §6.5.6) ───────────────────────────────
QUERY_PREDICT_RATING_ITEMBASED: str = _load("predict_rating_itembased.cypher")

# ─── GDS precompute similarity (HLD §6.5.4, startup step) ────────────────────
# This file contains 9 semicolon-delimited statements executed sequentially.
QUERY_PRECOMPUTE_SIMILARITY: list[str] = _split_statements(
    _load("precompute_similarity.cypher")
)
