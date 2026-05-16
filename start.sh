#!/usr/bin/env bash
# start.sh — Launch the Movie Recommendation System stack via Docker Compose.
#
# Usage:
#   ./start.sh
#
# What this script does:
#   1. Verifies docker and docker compose are available.
#   2. Checks that all six required MovieLens CSV files exist in ./datasets.
#   3. Copies .env.example to .env if .env does not already exist.
#   4. Runs `docker compose up --build -d` to build images and start all services.
#   5. Prints the access URLs derived from .env (or .env.example defaults).
#
# The dependency ordering (neo4j -> etl -> backend -> frontend) is enforced by
# the depends_on / healthcheck configuration in docker-compose.yml — this script
# does not re-implement it.
#
# The script is idempotent: safe to re-run against an already-running stack.

set -euo pipefail

# ---------------------------------------------------------------------------
# Resolve project root regardless of caller CWD
# ---------------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="${SCRIPT_DIR}"

# ---------------------------------------------------------------------------
# Trap: report which step failed on non-zero exit
# ---------------------------------------------------------------------------
_LAST_STEP="(unknown)"

trap 'echo "" >&2; echo "ERROR: start.sh failed at step: ${_LAST_STEP}" >&2; echo "       Check the output above for details." >&2' ERR

# ---------------------------------------------------------------------------
# Step helpers
# ---------------------------------------------------------------------------
step() {
  _LAST_STEP="$1"
  echo ""
  echo "==> ${_LAST_STEP}"
}

# ---------------------------------------------------------------------------
# Step 1 — Verify docker and docker compose are available
# ---------------------------------------------------------------------------
step "Checking prerequisites: docker + docker compose"

if ! command -v docker &>/dev/null; then
  echo "ERROR: 'docker' is not installed or not in PATH." >&2
  echo "       Install Docker Desktop or Docker Engine before running this script." >&2
  exit 1
fi

# Docker Compose v2 is invoked as `docker compose` (subcommand), not `docker-compose`.
if ! docker compose version &>/dev/null; then
  echo "ERROR: 'docker compose' (v2) is not available." >&2
  echo "       Upgrade to Docker Desktop >= 3.4 or install the Compose plugin." >&2
  exit 1
fi

echo "    docker:         $(docker --version)"
echo "    docker compose: $(docker compose version)"

# ---------------------------------------------------------------------------
# Step 2 — Verify the six required MovieLens CSV files exist in ./datasets
# ---------------------------------------------------------------------------
step "Checking required MovieLens CSV files in ${PROJECT_ROOT}/datasets"

DATASETS_DIR="${PROJECT_ROOT}/datasets"

REQUIRED_CSVS=(
  "movie.csv"
  "rating.csv"
  "tag.csv"
  "genome_tags.csv"
  "genome_scores.csv"
  "link.csv"
)

MISSING_FILES=()
for csv in "${REQUIRED_CSVS[@]}"; do
  if [[ ! -f "${DATASETS_DIR}/${csv}" ]]; then
    MISSING_FILES+=("${csv}")
  fi
done

if [[ ${#MISSING_FILES[@]} -gt 0 ]]; then
  echo "" >&2
  echo "ERROR: The following required MovieLens CSV files are missing from ${DATASETS_DIR}:" >&2
  for f in "${MISSING_FILES[@]}"; do
    echo "         - ${f}" >&2
  done
  echo "" >&2
  echo "  These files are NOT included in version control (~905 MB total)." >&2
  echo "  Download the MovieLens dataset and place all six CSV files in:" >&2
  echo "    ${DATASETS_DIR}/" >&2
  echo "  then re-run this script." >&2
  exit 1
fi

echo "    All six CSV files found in ${DATASETS_DIR}."

# ---------------------------------------------------------------------------
# Step 3 — Ensure .env exists (copy .env.example if not)
# ---------------------------------------------------------------------------
step "Checking .env configuration"

ENV_FILE="${PROJECT_ROOT}/.env"
ENV_EXAMPLE="${PROJECT_ROOT}/.env.example"

if [[ ! -f "${ENV_FILE}" ]]; then
  if [[ ! -f "${ENV_EXAMPLE}" ]]; then
    echo "ERROR: Neither .env nor .env.example found at ${PROJECT_ROOT}." >&2
    exit 1
  fi
  echo "    .env not found — copying .env.example to .env with placeholder defaults."
  echo "    IMPORTANT: Review ${ENV_FILE} and replace placeholder secrets before"
  echo "               running in any non-local environment."
  cp "${ENV_EXAMPLE}" "${ENV_FILE}"
else
  echo "    .env already exists — using existing configuration."
fi

# ---------------------------------------------------------------------------
# Step 4 — Build images and start the full stack
# ---------------------------------------------------------------------------
step "Building images and starting all services (docker compose up --build -d)"

echo "    This may take several minutes on the first run (image builds + ETL ingest)."
echo "    The ETL service ingests ~1M ratings into Neo4j before the backend starts."
echo ""

cd "${PROJECT_ROOT}"
docker compose up --build -d

# ---------------------------------------------------------------------------
# Step 5 — Print access URLs
# ---------------------------------------------------------------------------
step "Stack started — access URLs"

# Read values from .env if present; fall back to .env.example defaults.
# The defaults below match the .env.example placeholder values.
_read_env_var() {
  local var_name="$1"
  local default_val="$2"
  local value="${default_val}"

  if [[ -f "${ENV_FILE}" ]]; then
    local line
    line="$(grep -E "^${var_name}=" "${ENV_FILE}" 2>/dev/null | head -1 || true)"
    if [[ -n "${line}" ]]; then
      value="${line#*=}"
    fi
  fi

  echo "${value}"
}

FRONTEND_PORT="$(_read_env_var FRONTEND_PORT 5173)"
BACKEND_PORT="$(_read_env_var BACKEND_PORT 8000)"
NEO4J_HTTP_PORT="$(_read_env_var NEO4J_HTTP_PORT 7474)"
VITE_API_BASE_URL="$(_read_env_var VITE_API_BASE_URL "http://localhost:${BACKEND_PORT}/api/v1")"

echo ""
echo "  ┌───────────────────────────────────────────────────────────────────┐"
echo "  │  Service          URL                                             │"
echo "  ├───────────────────────────────────────────────────────────────────┤"
printf "  │  Frontend (React)  http://localhost:%-5s                          │\n" "${FRONTEND_PORT}"
printf "  │  Backend API       %-44s │\n" "${VITE_API_BASE_URL}"
printf "  │  Neo4j Browser     http://localhost:%-5s                          │\n" "${NEO4J_HTTP_PORT}"
echo "  └───────────────────────────────────────────────────────────────────┘"
echo ""
echo "  NOTE: On the first run the ETL service ingests the MovieLens dataset"
echo "        into Neo4j (Phases 0-6, ~1M ratings). The backend will NOT serve"
echo "        traffic until ETL completes. Monitor progress with:"
echo ""
echo "    docker compose logs -f etl"
echo ""
echo "  To follow all service logs:"
echo ""
echo "    docker compose logs -f"
echo ""
echo "  To stop the stack:"
echo ""
echo "    docker compose down"
echo ""

_LAST_STEP="(completed)"
