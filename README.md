# Movie Recommendation System — Graph-Based Collaborative Filtering

A multi-user web application that delivers personalized movie recommendations by running collaborative-filtering algorithms over a graph database of users, movies, ratings, and tags. Registered users browse and search a large movie catalogue sourced from the MovieLens dataset, rate movies, and receive two classes of personalized suggestions — user-based ("people similar to you liked...") and item-based ("because you liked this movie...") — each accompanied by a human-readable Explainable-AI (XAI) explanation of why the movie was recommended. The system is backed by Neo4j (with the Graph Data Science plugin for similarity computation), a Django REST Framework API, and a React + Vite single-page application styled with Tailwind CSS.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Graph database | Neo4j 5 |
| Graph analytics | Neo4j Graph Data Science (GDS) library |
| Query language | Cypher |
| Recommendation algorithms | User-based and item-based collaborative filtering — friend-of-friend traversal, Jaccard / Cosine similarity |
| ETL | Cypher `LOAD CSV` scripts in `/db_scripts` |
| Backend runtime | Python 3.x |
| Backend framework | Django + Django REST Framework (DRF) |
| Graph driver | Official `neo4j` Python driver |
| Authentication | JWT via `djangorestframework-simplejwt` |
| Backend validation | DRF Serializers / Pydantic |
| Frontend framework | React (bootstrapped with Vite) |
| Frontend styling | Tailwind CSS (dark-mode-first) |
| Frontend routing | React Router |
| Frontend API client | Axios |
| Frontend state | React Context |
| Backend package manager | pip |
| Frontend package manager | npm |
| Orchestration | Docker Compose |
| Repository layout | Monorepo — `/backend`, `/frontend`, `/datasets`, `/db_scripts` siblings |

---

## Architecture Overview

### Monorepo layout

```
/                       project root
├── backend/            Django project: DRF views, service layer, graph repositories
├── frontend/           React + Vite SPA: routes, pages, components, Axios client
├── datasets/           Six MovieLens CSV files (NOT in version control — must be supplied)
├── db_scripts/         Cypher LOAD CSV ETL scripts + run_etl.sh runner
├── docker-compose.yml  Four services: neo4j, etl (one-shot), backend, frontend
├── .env.example        Environment variable template
├── start.sh            Launch script (see Quick Start)
└── README.md           This file
```

### Four Docker services and their dependency order

```
neo4j (healthy)
    |
    v
etl  (one-shot — runs Phases 0-6, then exits)
    |
    v
backend  (Django + DRF API — starts only after ETL completes)
    |
    v
frontend (React + Vite SPA — starts after backend is up)
```

| Service | Image | Host port | Role |
|---|---|---|---|
| `neo4j` | `neo4j:5` (official) | `NEO4J_BOLT_PORT` (7687) + `NEO4J_HTTP_PORT` (7474) | Graph database with GDS plugin; heap and page-cache provisioned at ~2 GB each; datasets/ bind-mounted read-only into its import directory |
| `etl` | `neo4j:5` (uses cypher-shell) | — | One-shot ETL runner; executes `db_scripts/run_etl.sh` (Phases 0-6) against Neo4j; backend is gated on this service completing successfully |
| `backend` | Built from `./backend/Dockerfile` | `BACKEND_PORT` (8000) | Django + DRF API; three-tier architecture (thin views, fat service layer, isolated graph repository); JWT authentication |
| `frontend` | Built from `./frontend/Dockerfile` | `FRONTEND_PORT` (5173) | React + Vite SPA; communicates with backend via Axios; dark-mode-first Tailwind CSS |

### Three-tier backend

The Django backend enforces strict layer separation:

- **DRF views (API layer):** HTTP-only — deserialise input, call one service method, serialise response. No business logic, no Cypher.
- **Service layer:** business rules — rating range enforcement, cold-start decision, recommendation orchestration, XAI payload assembly.
- **Graph repository:** sole owner of the `neo4j` Python driver and all Cypher/GDS calls; maps Neo4j records to plain Python dicts.

### XAI (Explainable AI)

Every recommendation response carries structured explanation data — recommendation type, contributing neighbour count or source movie, similarity signal — which the frontend renders as a plain-language sentence (e.g., "Recommended because 12 users with similar taste rated this 4.5+").

---

## Prerequisites

1. **Docker Engine >= 20.10** and **Docker Compose v2** (shipped with Docker Desktop >= 3.4 or the Compose plugin). Verify:
   ```bash
   docker --version
   docker compose version
   ```

2. **No host Node.js / npm required.** The frontend is built and run entirely inside Docker. The launch script uses Docker Compose only.

3. **Six MovieLens CSV files** placed in `./datasets/` before launch (see Data Ingestion below). These files total approximately 905 MB and are not included in version control.

   | File | Contents |
   |---|---|
   | `movie.csv` | `movieId, title, genres` |
   | `rating.csv` | `userId, movieId, rating, timestamp` |
   | `tag.csv` | `userId, movieId, tag, timestamp` |
   | `genome_tags.csv` | `tagId, tag` |
   | `genome_scores.csv` | `movieId, tagId, relevance` |
   | `link.csv` | `movieId, imdbId, tmdbId` |

   Download the MovieLens dataset (the 1M+ rating variant) and copy all six files into `./datasets/`.

---

## Configuration

Copy the template to `.env` and review the values before starting:

```bash
cp .env.example .env
```

The launch script (`start.sh`) performs this copy automatically if `.env` does not yet exist. It will never overwrite an existing `.env`.

### Environment variables

| Variable | Default | Description |
|---|---|---|
| `NEO4J_URI` | `bolt://neo4j:7687` | Bolt URI used by the backend and ETL runner to reach Neo4j. Inside the Compose network the service is reachable by its service name `neo4j`. |
| `NEO4J_USER` | `neo4j` | Neo4j database username. Must match the `NEO4J_AUTH` value on the `neo4j` service. |
| `NEO4J_PASSWORD` | `changeme` | Neo4j database password. Replace with a strong password in any non-local environment. |
| `NEO4J_BOLT_PORT` | `7687` | Host port mapped to Neo4j's Bolt port. Override if the default clashes with a local service. |
| `NEO4J_HTTP_PORT` | `7474` | Host port mapped to Neo4j's HTTP port (Neo4j Browser). |
| `DJANGO_SECRET_KEY` | `replace-with-a-strong-secret-key` | Django `SECRET_KEY` — used for signing JWT tokens. Generate a random value: `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `DJANGO_DEBUG` | `True` | Set to `False` to disable Django debug output in non-development environments. |
| `BACKEND_PORT` | `8000` | Host port on which the Django API server is accessible. |
| `JWT_ACCESS_TOKEN_LIFETIME_MINUTES` | `30` | Short-lived JWT access token lifetime in minutes. |
| `JWT_REFRESH_TOKEN_LIFETIME_HOURS` | `24` | JWT refresh token lifetime in hours. |
| `VITE_API_BASE_URL` | `http://localhost:8000/api/v1` | Base URL of the backend API as seen by the browser. Use the host-accessible address (not the Docker service name) since the browser resolves this. |
| `FRONTEND_PORT` | `5173` | Host port on which the Vite dev/preview server is accessible. |

No real secrets are stored in source. The `.env` file is gitignored.

---

## Quick Start

### 1. Place the MovieLens CSV files

```bash
# Copy all six CSV files into ./datasets/
ls datasets/
# movie.csv  rating.csv  tag.csv  genome_tags.csv  genome_scores.csv  link.csv
```

### 2. Run the launch script

```bash
chmod +x start.sh
./start.sh
```

The script:
- Verifies `docker` and `docker compose` are available.
- Checks that all six required CSV files exist in `./datasets/`; aborts with a clear message listing any missing file.
- Copies `.env.example` to `.env` if `.env` does not yet exist.
- Runs `docker compose up --build -d` — builds the backend and frontend images, then starts all four services detached.
- Prints the access URLs once the services are up.

### 3. Access the application

| Interface | URL |
|---|---|
| Frontend (React SPA) | http://localhost:5173 |
| Backend API | http://localhost:8000/api/v1 |
| Neo4j Browser | http://localhost:7474 |

Ports derive from `.env` (defaults shown above). If you changed `FRONTEND_PORT`, `BACKEND_PORT`, or `NEO4J_HTTP_PORT`, use those values instead.

### First-run note

The first run is significantly slower than subsequent runs because:

1. Docker builds the backend and frontend images from source.
2. The `etl` service runs the full 7-phase Cypher `LOAD CSV` pipeline against Neo4j, ingesting approximately 1 million ratings plus movies, genres, tags, and genome data. This can take 10–30 minutes depending on hardware.

The backend will not serve API traffic until the `etl` service exits successfully. Monitor ETL progress:

```bash
docker compose logs -f etl
```

---

## Data Ingestion

### How ETL works

Data ingestion is handled automatically by the `etl` Docker Compose service. It:

1. Waits for the `neo4j` service to pass its healthcheck (Bolt port accepting connections).
2. Executes `db_scripts/run_etl.sh` inside a `neo4j:5` container (using `cypher-shell`).
3. Runs seven ordered Cypher phases against the live Neo4j instance:

   | Phase | Action |
   |---|---|
   | 0 | Schema — unique constraints + indexes (must run before data load) |
   | 1 | `Movie` nodes + `Genre` nodes + `HAS_GENRE` edges from `movie.csv` |
   | 2 | `GenomeTag` nodes from `genome_tags.csv` |
   | 3 | `Movie.imdbId` / `Movie.tmdbId` properties from `link.csv` |
   | 4 | `User` nodes + `RATED` edges from `rating.csv` (batched transactions) |
   | 5 | `User` nodes + `TAGGED` edges from `tag.csv` (batched transactions) |
   | 6 | `HAS_GENOME_TAG` edges from `genome_scores.csv` (batched transactions) |

4. Exits with code 0 on success, which gates the `backend` service startup.

The `datasets/` directory is bind-mounted read-only into the Neo4j import directory so that Cypher `LOAD CSV` can reference files by import-relative path (e.g., `file:///rating.csv`).

All ETL phases are idempotent — re-running converges to the same graph.

### Re-running ETL

If you need to re-run the ETL (e.g., after dropping the graph or changing the CSV files):

```bash
# Remove the one-shot etl container so Compose will run it again
docker compose rm -f etl

# Restart the etl service (and dependents)
docker compose up -d etl
```

To wipe the database entirely and re-ingest from scratch:

```bash
docker compose down -v        # removes named volumes (neo4j_data, neo4j_logs)
./start.sh                    # rebuild and re-run the full ETL
```

---

## Useful Operations

### View logs

```bash
# All services, follow
docker compose logs -f

# Specific service
docker compose logs -f backend
docker compose logs -f etl
docker compose logs -f neo4j
docker compose logs -f frontend
```

### Stop services (preserves data volumes)

```bash
docker compose stop
```

### Remove containers (preserves data volumes)

```bash
docker compose down
```

### Remove containers and data volumes

```bash
docker compose down -v
```

### Rebuild images after code changes

```bash
docker compose up --build -d
```

Or rebuild a specific service:

```bash
docker compose up --build -d backend
docker compose up --build -d frontend
```

### Frontend build note

The frontend is built and served entirely via Docker — no host Node.js or npm installation is needed. The `frontend` image builds the React + Vite application at `docker compose up --build` time.

---

## Project Status and Scope

This project implements all 14 features specified in `PRD.md` §1.2:

1. User registration
2. User login with JWT token issuance
3. Session management (token refresh, client-side logout)
4. Browse movie catalogue with pagination
5. Search movies by title
6. Filter movies by genre
7. Movie detail view (title, year, genres, genome tags, aggregate rating)
8. Rate a movie (0.5–5.0 half-star scale)
9. Update or remove a rating
10. View personal rating history
11. User-based collaborative-filtering recommendations (with cold-start fallback to Global Top Rated for users with fewer than 5 ratings)
12. Item-based collaborative-filtering recommendations
13. XAI explanation for each recommendation
14. MovieLens dataset ingestion via ETL scripts

**Automated testing is intentionally out of scope** per `PRD.md` §1.5 — no unit, integration, E2E, contract, or visual-regression tests are included.

Refer to `PRD.md` for the full requirements and `HLD.md` for the high-level design and architectural decisions.
