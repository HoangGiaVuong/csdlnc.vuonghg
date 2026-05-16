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
