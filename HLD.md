# High-Level Design — Movie Recommendation System (Graph-Based Collaborative Filtering)

Authoritative requirements source: `PRD.md`. Every decision below traces to PRD §1.2 features, §1.3 user stories, §1.4 in-scope, §1.6 tech stack, §1.7 dataset, and §2 NFRs. No technology, feature, or scope outside the PRD is introduced. No PRD §1.5 out-of-scope item is designed (no tests/QA, no mobile).

---

## 1. System Architecture

### 1.1 Layered structure

Four layers. Dependency direction is **strictly downward** — upper layers depend on lower layers; a lower layer never imports, calls, or knows about an upper layer. This rule is a hard constraint.

| Layer | Single responsibility (one reason to change) | Changes when… |
|---|---|---|
| **Graph Data Access** (Graph Service) | Sole owner of the `neo4j` Python driver and **all** Cypher / GDS calls; executes parameterised queries, maps records to plain Python dicts/dataclasses | The graph schema or a Cypher query changes |
| **Service / business logic** | Business rules: rating range enforcement, cold-start decision, recommendation orchestration, XAI payload assembly, pagination math; orchestrates Graph Service calls | A business rule changes |
| **API / transport** (DRF views) | Translates HTTP ⇄ service calls; auth enforcement, request deserialisation, response envelope shaping, error→HTTP mapping; **no business logic** | The HTTP interface changes |
| **Frontend** (React SPA) | Renders state, captures input, calls REST API exclusively; **no business logic, no data access** | The UI/UX changes |

### 1.2 Boundaries

| Boundary | What crosses (down → up) | What does NOT cross | Enforcement |
|---|---|---|---|
| Graph DA → Service | Plain Python primitives/dicts/dataclasses (e.g. `{movieId, title, score, neighbourCount}`) | `neo4j.Record`, `Node`, `Relationship`, driver `Session`, raw `Neo4jError` | Graph Service returns only native types; catches every driver exception and re-raises a typed application error |
| Service → API | Application result objects + typed application errors | Cypher strings, driver sessions, persistence-shaped types | Service methods accept `userId` + validated params, return result objects/raise typed errors only |
| API → Frontend | JSON response envelope (§4) over HTTPS-less HTTP within Compose network | Stack traces, Cypher text, driver/internal error messages | DRF exception handler maps typed errors → envelope; default catch-all → `SERVER_ERROR` |
| Frontend → API | JSON requests with `Authorization: Bearer <access>` | Direct DB/driver access of any kind | Frontend communicates only through Axios → REST; no other channel exists |

### 1.3 Prohibited leakage patterns (forbidden, not advisory)

- Business logic in DRF views (views translate; the service decides).
- Cypher, the `neo4j` driver, or driver exceptions anywhere outside the Graph Service.
- Data access from the API layer that bypasses the service layer.
- Frontend calling anything other than the REST API.
- Raw Neo4j/driver error text reaching an HTTP response body.

### 1.4 Monorepo layout (PRD §1.4, §1.6)

```
/                      project root
├─ backend/            Django project: api / services / graph layers, settings, pip requirements
├─ frontend/           React + Vite SPA: routes, pages, components, context, Axios client
├─ datasets/           The six MovieLens CSV files (PRD §1.7) — mounted read-only into Neo4j
├─ db_scripts/         Cypher LOAD CSV ETL scripts + an ordered runner (PRD §1.4 ETL)
└─ docker-compose.yml  Three services: neo4j, backend, frontend
```

Rationale: PRD §1.4 mandates these four siblings; Compose orchestrates the three services (§1.6).

### 1.5 Docker Compose topology and end-to-end request flow

```
┌───────────┐   HTTP /api/v1/*    ┌─────────────────────────────┐   Bolt :7687    ┌──────────────────────────┐
│  frontend │  Authorization:     │          backend            │  parameterised  │          neo4j           │
│ React SPA │  Bearer <access>    │  DRF view → Service →        │  Cypher / GDS   │  GDS plugin enabled      │
│  (Vite)   │ ───────────────────▶│  Graph Service (neo4j drv)  │ ───────────────▶│  heap 2G / pagecache 2G  │
│  :5173    │ ◀─────────────────  │  :8000                      │ ◀───────────────│  ≥5G container limit     │
└───────────┘   JSON envelope     └─────────────────────────────┘   records       └──────────────────────────┘
                                                                                    datasets/ mounted RO
                                                                                    db_scripts/ run once at provisioning
```

| Service | Image basis | Ports (internal) | Depends on | Key config |
|---|---|---|---|---|
| `neo4j` | Official Neo4j + GDS plugin | 7687 (Bolt), 7474 (HTTP) | — | Heap init/max ≈2G, pagecache ≈2G, container mem ≈5G, `NEO4J_PLUGINS=["graph-data-science"]`, GDS procedures allow-listed, `datasets/` mounted to import dir RO (NFR-3/4/5) |
| `backend` | Python 3.x + pip | 8000 | `neo4j` (healthy) | `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`, `DJANGO_SECRET_KEY`, JWT lifetimes — all via env |
| `frontend` | Node + npm (Vite) | 5173 | `backend` (started) | `VITE_API_BASE_URL` pointing at backend |

ETL (`/db_scripts`) is an operational, run-once step at provisioning time (PRD Feature 14, §1.5 "no scheduled re-ETL"); it is not a long-running Compose service.

---

## 2. Neo4j Graph Data Model

### 2.1 Modelling principles (graph-adapted normalisation)

This is a Labeled Property Graph over an immutable, externally-sourced MovieLens dataset. The data-model methodology's relational audit fields (`createdAt/By`, `updatedAt/By`, soft-delete) are **deliberately not applied** to ingested catalogue/dataset nodes — they are read-only reference data with no per-record application ownership, loaded once (PRD §1.5: no re-ETL). The single user-mutable entity is the `RATED` relationship; its lifecycle is covered in §2.6. Normalisation principles are honoured by graph means: atomic properties (no delimited lists — `genres` is exploded into `Genre` nodes and `HAS_GENRE` edges), every node uniquely identified by a natural-key constraint, and no transitive duplication (aggregate rating is computed on read, never stored).

### 2.2 Node labels

| Label | Properties (name · type) | Natural key | Purpose / requirement |
|---|---|---|---|
| `User` | `userId:int` | `userId` | A registered account whose ratings drive recommendations. Holds **only** the dataset identity here; auth credentials live in Django (see §2.7) |
| `Movie` | `movieId:int`, `title:string`, `year:int`, `imdbId:string` (nullable), `tmdbId:string` (nullable) | `movieId` | Catalogue item (Features 4–7). `imdbId/tmdbId` ingested, never surfaced (PRD §1.5) |
| `Genre` | `name:string` | `name` | Genre facet for filtering (Feature 6) |
| `GenomeTag` | `tagId:int`, `tag:string` | `tagId` | Genome tag vocabulary; relevance carried on the edge (Feature 7, item-based CF) |

Free-text tags from `tag.csv` are modelled as a property on the `TAGGED` relationship, not as nodes (they are sparse, unconstrained free text used only as a weak signal; promoting them to nodes adds super-node risk with no feature benefit).

### 2.3 Relationship types

| Type | Direction | Properties | From `→` To | Cardinality |
|---|---|---|---|---|
| `RATED` | `(User)-[:RATED]->(Movie)` | `rating:float` (0.5–5.0), `timestamp:int` | User → Movie | many-to-many; **at most one per (User, Movie)** |
| `HAS_GENRE` | `(Movie)-[:HAS_GENRE]->(Genre)` | — | Movie → Genre | many-to-many |
| `TAGGED` | `(User)-[:TAGGED]->(Movie)` | `tag:string`, `timestamp:int` | User → Movie | many-to-many |
| `HAS_GENOME_TAG` | `(Movie)-[:HAS_GENOME_TAG]->(GenomeTag)` | `relevance:float` (0.0–1.0) | Movie → GenomeTag | many-to-many |

Direction rationale: traversals always anchor on `User` (recs) or `Movie` (detail/item-based) and walk outward; chosen directions keep the hot recommendation paths a forward walk from the anchor.

### 2.4 Unique constraints (enable index-free adjacency — PRD §1.4, NFR-2)

| Constraint | Label.property | Effect |
|---|---|---|
| C1 | `User.userId` UNIQUE | O(1) anchor seek for the requesting user |
| C2 | `Movie.movieId` UNIQUE | O(1) movie seek for detail / item-based anchor |
| C3 | `GenomeTag.tagId` UNIQUE | Deduplicated genome vocabulary; fast genome join |
| C4 | `Genre.name` UNIQUE | Deduplicated genre nodes; fast genre-filter anchor |

Each unique constraint creates a backing index. Anchor seeks via C1/C2/C4 are constant-time; all subsequent hops use Neo4j index-free adjacency. This is the structural basis for meeting NFR-1/NFR-2 (§4.6).

Supporting index: a range/text index on `Movie.title` for title search (Feature 5) so substring search is index-assisted at MovieLens-1M scale.

### 2.5 CSV → graph mapping (PRD §1.7 — source of ETL truth)

| File | Columns | Produces |
|---|---|---|
| `movie.csv` | `movieId, title, genres` | `Movie` node (`movieId`, `title`, parsed `year`); `genres` split on `\|` → `Genre` nodes + `HAS_GENRE` edges |
| `rating.csv` | `userId, movieId, rating, timestamp` | `User` node (if absent) + `(User)-[:RATED {rating,timestamp}]->(Movie)` |
| `tag.csv` | `userId, movieId, tag, timestamp` | `User` node (if absent) + `(User)-[:TAGGED {tag,timestamp}]->(Movie)` |
| `genome_tags.csv` | `tagId, tag` | `GenomeTag` node (`tagId`, `tag`) |
| `genome_scores.csv` | `movieId, tagId, relevance` | `(Movie)-[:HAS_GENOME_TAG {relevance}]->(GenomeTag)` |
| `link.csv` | `movieId, imdbId, tmdbId` | Sets `Movie.imdbId`, `Movie.tmdbId` (ingested, not surfaced — PRD §1.5) |

### 2.6 `RATED` relationship lifecycle (the only user-mutable element)

- **Create** (Feature 8): `MERGE (u)-[r:RATED]->(m)` then set `rating`, `timestamp` — idempotent; the at-most-one rule is the application invariant enforced by `MERGE` on the (User,Movie) pair.
- **Update** (Feature 9): same `MERGE`, overwrite `rating`/`timestamp`.
- **Delete** (Feature 9): `DELETE` the `RATED` relationship. **Hard delete** — soft delete is deliberately not used: PRD Feature 9 requires the rating to "no longer influence recommendations", which a hard delete achieves directly; no requirement preserves rating history after deletion.

### 2.7 User identity split (constraint for §3 and §5)

Authentication credentials (username, password hash) are owned by **Django's auth store**, not Neo4j. The Neo4j `User` node carries only `userId` (the dataset/identity key). On registration the backend allocates a `userId`, persists credentials in Django, and `MERGE`s the `User` node by `userId`. Rationale: `djangorestframework-simplejwt` (PRD §1.6) issues tokens from Django's user model; the graph stores no secrets, keeping the Graph Service free of auth concerns and preserving the layer boundary.

---

## 3. ETL / Data Ingestion Design (`/db_scripts`)

PRD Feature 14, §1.4, §1.7; NFR-2/NFR-3. ETL is operator-run once at provisioning (PRD §1.5: no streaming/scheduled re-ETL).

### 3.1 Ordered phases (constraints → nodes → relationships)

| Phase | Action | Idempotency |
|---|---|---|
| 0 | Create unique constraints C1–C4 + `Movie.title` index **before any load** | `CREATE CONSTRAINT IF NOT EXISTS` |
| 1 | Load `Movie` from `movie.csv`; explode genres → `Genre` + `HAS_GENRE` | `MERGE` on `movieId` / `Genre.name` |
| 2 | Load `GenomeTag` from `genome_tags.csv` | `MERGE` on `tagId` |
| 3 | Apply `link.csv` → set `Movie.imdbId/tmdbId` | `MATCH` movie + `SET` |
| 4 | Load `User` + `RATED` from `rating.csv` (batched) | `MERGE` user; `MERGE` rel then `SET` props |
| 5 | Load `User` + `TAGGED` from `tag.csv` (batched) | `MERGE` user; `MERGE` rel then `SET` props |
| 6 | Load `HAS_GENOME_TAG` from `genome_scores.csv` (batched) | `MATCH` both ends; `MERGE` rel then `SET relevance` |

Order rationale: constraints first so every subsequent `MERGE` exploits the backing index (correctness + load speed); endpoint nodes (Movie, GenomeTag, User) must exist before their relationships.

### 3.2 Idempotency, type coercion, batching, paths

- **Idempotency:** every phase uses `MERGE` on natural keys; re-running the full ETL converges to the same graph (NFR — re-provisioning safe). Constraints prevent duplicate nodes even on concurrent re-run.
- **Type coercion (LOAD CSV reads all fields as strings):** `toInteger(userId/movieId/tagId/timestamp)`, `toFloat(rating/relevance)`, parse trailing `(YYYY)` from `title` → `Movie.year` integer, leave `title` as trimmed string. Rows failing coercion are skipped, not aborted.
- **Batched transactions:** the ~1M-row `rating.csv` (and `genome_scores.csv`, larger) loaded with `CALL { ... } IN TRANSACTIONS OF <N> ROWS` (`USING PERIODIC COMMIT` semantics) to bound transaction memory within the 2G heap (NFR-4) and keep load tractable at MovieLens-1M scale (NFR-3). Small files (movie, genome_tags, link) load in a single transaction.
- **Environment-safe dataset paths:** scripts reference files by the Neo4j import-directory-relative name only (e.g. `file:///rating.csv`); `datasets/` is bind-mounted read-only into the Neo4j import directory by Compose. No absolute host paths in scripts (portable across environments).
- **Runner:** an ordered script in `/db_scripts` executes phases 0→6 in sequence against the running `neo4j` service; abort-on-phase-failure with a clear phase identifier.

---

## 4. Cross-Cutting Contracts

Made once here; every endpoint (§7), service return, and frontend handler conforms. Binding, not default.

### 4.1 Response envelope (uniform — success and error)

Success:
```
{ "data": <object | array>, "meta": <object, present only on list endpoints> }
```
Error:
```
{ "error": { "code": <taxonomy string>, "message": <human-readable>, "details": <field map, optional> } }
```
Rule: no bare responses; every response is enveloped. Rationale: a single shape lets the Axios interceptor (§7.5) handle success/error uniformly and the frontend never branches on response shape.

### 4.2 Pagination (offset/limit — applied to every list endpoint)

| Param | Type | Default | Max |
|---|---|---|---|
| `page` | int ≥ 1 | 1 | — |
| `limit` | int ≥ 1 | 20 | 100 |

`meta`: `{ "page", "limit", "total", "totalPages" }`. Rationale: offset/limit is sufficient for a static catalogue and rating history (no real-time insertion churn); a hard `limit` cap of 100 prevents runaway traversals against the 1M dataset.

### 4.3 Filtering and sorting (uniform conventions)

- Sort: `sort=<field>`, `order=asc|desc` (default `order=asc`). Allowed sort fields are per-endpoint (stated in §7).
- Filter: one query param per filterable field (e.g. `genre=Action`, `q=<title substring>`). Filterable fields are per-endpoint.
- Recommendation result ordering is server-determined by score (not client-sortable) — stated as the deliberate per-endpoint exception in §7.

### 4.4 Error code taxonomy (closed set)

| Code | HTTP | When |
|---|---|---|
| `VALIDATION_ERROR` | 400 | Malformed/invalid request body or query params (incl. rating out of 0.5–5.0) |
| `AUTHENTICATION_ERROR` | 401 | Missing/invalid/expired token; bad login credentials |
| `AUTHORIZATION_ERROR` | 403 | Valid token but operating on data not owned by the caller |
| `NOT_FOUND` | 404 | Requested movie/rating/resource does not exist |
| `CONFLICT` | 409 | Duplicate username on register; duplicate rating create where update is required |
| `SERVER_ERROR` | 500 | Any unexpected internal failure incl. wrapped graph/driver errors |

Closed taxonomy: a condition not fitting a code requires extending this table — endpoints never invent codes. Raw Neo4j errors are caught in the Graph Service and surface only as `SERVER_ERROR` (PRD §1.4: no driver errors leak).

### 4.5 XAI explanation payload (Feature 13 — uniform across both rec endpoints)

Every recommended movie in a recommendation response carries:
```
"explanation": {
  "recType": "USER_BASED" | "ITEM_BASED" | "GLOBAL_TOP_RATED",
  "neighbourCount": <int, null for ITEM_BASED/GLOBAL_TOP_RATED>,
  "sourceMovie": { "movieId": <int>, "title": <string> } | null,   // ITEM_BASED only
  "similaritySignal": "JACCARD" | "COSINE" | "TAG_GENOME_OVERLAP" | "AGGREGATE_RATING",
  "similarityScore": <float 0–1, null for GLOBAL_TOP_RATED>,
  "supportingRatingThreshold": <float, e.g. 4.0; null when not applicable>
}
```
The frontend renders this as a plain-language sentence (§7.6). Rationale: a single structured shape across user-based, item-based, and cold-start lets one UI component render all explanation variants (PRD §1.4 XAI requirement).

### 4.6 NFR satisfaction matrix

| NFR | Satisfied by | Where |
|---|---|---|
| NFR-1 (rec p95 ≤ 500 ms incl. XAI) | Anchored seek + top-K pruned traversal, XAI assembled from the same traversal result (no second query) | §6 algorithms, §7 rec endpoints |
| NFR-2 (traversal ≤ 500 ms p95, no per-request precompute) | Constraints C1–C4 backing indexes, early `LIMIT`, degree-capped FoF, on-demand Cypher/GDS only | §2.4, §6 |
| NFR-3 (MovieLens-1M reference) | Batched ETL, page cache sized to working graph, all perf reasoning assumes 1M ratings | §3, §8 |
| NFR-4 (Neo4j memory) | Compose: heap init/max ≈2G, pagecache ≈2G, container limit ≈5G | §1.5, §8 |
| NFR-5 (GDS enabled) | Compose: GDS plugin installed/enabled at startup, GDS procedures allow-listed | §1.5, §8 |

---

## 5. Authentication Design

PRD Features 1–3, §1.4. Completed before data model/API because it constrains both.

### 5.1 Token strategy

| Aspect | Decision |
|---|---|
| Credential issued on login | JWT **access** + **refresh** token pair (`djangorestframework-simplejwt`, PRD §1.6) |
| Client storage | Access + refresh tokens in browser memory via React Context, mirrored to `localStorage` so a page reload restores the session (no server-side session store; SPA must survive refresh). Trade-off accepted: PRD §1.5 excludes production hardening; XSS mitigation beyond React defaults is out of scope |
| Transmission | `Authorization: Bearer <accessToken>` header on every protected request (injected by Axios interceptor, §7.5) |
| Server validation per request | SimpleJWT validates signature + expiry + token type; `request.user` resolved from the `userId` claim |

### 5.2 Token lifecycle

| Event | Behaviour |
|---|---|
| Access token expiry | Short-lived (≈30 min). On a 401 `AUTHENTICATION_ERROR`, the Axios interceptor transparently calls refresh once and replays the original request |
| Refresh | `POST /api/v1/auth/refresh` exchanges a valid refresh token (≈24 h) for a new access token. Refresh failure ⇒ force logout + redirect to login |
| Logout | **Client-side disposal only** (PRD §1.5: no server-side blacklisting beyond SimpleJWT defaults). Frontend clears tokens from context + `localStorage`; no server call |

### 5.3 Data access constraint (hard constraint)

> Every data query is scoped to the authenticated user. No service method returns or mutates another user's data. Enforced by design at the service layer: every rating/recommendation/history service method receives the authenticated `userId` (from the validated token, never from the request body) and every `RATED`-touching Cypher query binds that `userId` as a parameter.

Propagation: every rating/history/recommendation service signature takes `userId`; every `RATED` query filters on `(User {userId:$userId})`; the `RATED` relationship is the ownership reference (its `User` endpoint is the owner).

### 5.4 Route classification (exhaustive — no unclassified route)

| Route | Class |
|---|---|
| `POST /api/v1/auth/register` | Public |
| `POST /api/v1/auth/login` | Public |
| `POST /api/v1/auth/refresh` | Public (consumes refresh token) |
| `GET /api/v1/movies` (browse/search/genre) | Protected |
| `GET /api/v1/movies/{movieId}` | Protected |
| `GET /api/v1/genres` | Protected |
| `POST/PUT/DELETE /api/v1/ratings...` | Protected |
| `GET /api/v1/ratings` (own history) | Protected |
| `GET /api/v1/recommendations/user-based` | Protected |
| `GET /api/v1/recommendations/item-based` | Protected |

All catalogue/rec routes are Protected: PRD §1.4 states recommendations are per authenticated user and §1.3 user stories prefix browse/search/detail with "As a logged-in user". Logout is purely client-side, so it has no route.

### 5.5 Auth middleware contract (SimpleJWT-backed DRF permission)

- **Validates:** Bearer token presence, signature, expiry, token type = access.
- **Rejects:** missing/invalid/expired ⇒ `401 AUTHENTICATION_ERROR` envelope; no business processing occurs.
- **Attaches on success:** `request.user` resolved from the token's `userId` claim.
- **Downstream may trust:** `request.user.userId` is an authenticated identity. Downstream must **not** trust any user identifier supplied in the request body/query — `userId` always comes from the token.

### 5.6 Constraints placed on downstream sections

| Constraint | Applies to |
|---|---|
| `RATED` relationship's `User` endpoint is the ownership reference | Data model (§2) |
| Every protected endpoint validates the access token before processing | API contracts (§7) |
| Every rating/recommendation/history service method accepts & enforces `userId` from the token | Backend writer (§6) |
| Frontend handles token storage, header injection, transparent refresh, expiry-driven logout | UI design / frontend writer (§7) |
| Protected vs public classification reflected in router (`ProtectedRoute` wrapper) | UI design (§7) |

---

## 6. Backend Design (Django + DRF, three-tier)

### 6.1 Tiers (PRD §1.4 — thin views, fat service, isolated graph)

| Tier | Owns | Must not |
|---|---|---|
| **API (DRF views/serializers)** | Auth enforcement, request validation, response envelope, error→HTTP mapping | Contain business rules or call the driver |
| **Service** | Rating-range rule, cold-start `<5` decision, rec orchestration, XAI assembly, pagination math | Build/execute Cypher; touch the driver |
| **Graph Service** | The `neo4j` driver lifecycle, every Cypher/GDS statement, record→dict mapping, driver-error catching | Make HTTP/business decisions |

### 6.2 Input validation at the boundary

DRF Serializers validate every request body/query param at the API edge (rating ∈ {0.5,1.0,…,5.0}, pagination bounds per §4.2, search/genre params). Invalid input ⇒ `400 VALIDATION_ERROR` before any service call. (Pydantic permitted by PRD §1.6 as an alternative for non-DRF param scrubbing; DRF Serializers are the primary mechanism for consistency.)

### 6.3 Typed error taxonomy → HTTP

Service raises typed application errors (`ValidationError`, `NotFoundError`, `ConflictError`, `AuthorizationError`). Graph Service catches every `neo4j` driver/`Neo4jError` and re-raises as a generic `GraphError`. A single DRF custom exception handler maps each typed error to its §4.4 code/status and envelope. Default catch-all ⇒ `500 SERVER_ERROR`. No Cypher/driver text ever reaches the client.

### 6.4 Driver lifecycle

One shared `neo4j` driver instance per backend process (created at app start, closed at shutdown), owned solely by the Graph Service. Each request uses a short-lived session via `execute_read`/`execute_write` transaction functions; reads use read transactions, rating mutations use write transactions.

### 6.5 Recommendation algorithms

#### User-based CF (Feature 11)

- Anchor: `(me:User {userId:$userId})` — O(1) via C1.
- Friend-of-friend: `me -[:RATED]-> sharedMovie <-[:RATED]- neighbour`, where `neighbour ≠ me`.
- Similarity: **Jaccard** over the rated-movie sets of `me` vs each `neighbour` (set overlap / set union), with **Cosine** over shared `rating` vectors as the alternate signal. The chosen signal is reported in the XAI `similaritySignal`. GDS (NFR-5) may be used for the similarity computation on the on-demand neighbour subgraph.
- Candidate generation: movies rated highly (`rating ≥ 4.0`) by top-K most-similar neighbours that `me` has **not** rated.
- Score: sum/weighted-avg of neighbour similarity × neighbour rating; rank descending; return top `limit`.
- XAI: `recType=USER_BASED`, `neighbourCount` = distinct neighbours endorsing the movie, `similaritySignal`, `similarityScore`, `supportingRatingThreshold=4.0`.

#### Cold-start fallback (Feature 11, PRD §1.4)

If the authenticated user has `< 5` `RATED` relationships ⇒ return **Global Top Rated**: movies ranked by aggregate/average `rating` with a minimum rating-count threshold (to exclude thinly-rated movies). XAI: `recType=GLOBAL_TOP_RATED`, `similaritySignal=AGGREGATE_RATING`, neighbour/source/score null. The decision (`<5`) is a service-layer business rule.

#### Item-based CF (Feature 12)

- Anchor: the user's highly-rated movies (`rating ≥ 4.0`) — seeds via C1→`RATED`.
- Similarity (two signals, combined):
  - **Shared-rater overlap:** `seed <-[:RATED]- coRater -[:RATED]-> candidate` (co-rated structure).
  - **Tag-genome overlap:** `seed -[:HAS_GENOME_TAG]-> g <-[:HAS_GENOME_TAG]- candidate`, weighted by `relevance` on both edges (Cosine over genome-relevance vectors). GDS may compute this on the on-demand subgraph.
- Exclude movies already rated by the user; rank by combined score; return top `limit`.
- XAI: `recType=ITEM_BASED`, `sourceMovie` = the seed movie driving the recommendation, `similaritySignal=TAG_GENOME_OVERLAP` (or shared-rater), `similarityScore`.

#### NFR-1/NFR-2 budget (≤ 500 ms p95, no per-request precompute)

- Single anchored seek (C1/C2) — no full scans.
- Early `LIMIT`/aggregation: prune to top-K neighbours/candidates inside the traversal before scoring.
- Degree caps on FoF to neutralise super-node users/movies at 1M scale.
- XAI built from the **same** traversal result set — one round trip, no second query.
- Strictly on-demand: no materialised similarity tables, no scheduled recompute (PRD §1.5).

### 6.6 Backend implementation layers (build order — see §9)

1. Graph Service (driver + Cypher/GDS, typed `GraphError`).
2. Service layer (business rules, cold-start, rec orchestration, XAI assembly).
3. API layer (DRF serializers, views, JWT auth, exception handler, URL routing, response envelope).

---

## 7. Frontend Design (React + Vite SPA)

### 7.1 Design theme (dark-mode-first, data-heavy — PRD §1.4)

| Aspect | Specification |
|---|---|
| Visual mood | Modern, minimal, focused; cinematic dark surface that foregrounds dense movie data |
| Color palette | Background `bg-slate-950`; surface/cards `bg-slate-900` / `bg-slate-800`; borders `border-slate-700`; primary accent `indigo-500` (CTAs, active nav); text `text-slate-100` (primary) / `text-slate-400` (secondary); success `emerald-500`; error `rose-500`; rating stars `amber-400` |
| Typography | System sans (Tailwind default stack); H1 `text-2xl font-semibold`, H2 `text-xl font-semibold`, body `text-sm`, meta `text-xs text-slate-400` |
| Spacing/density | Comfortable-compact; max content width `max-w-7xl` centered; card padding `p-4`; grid gap `gap-4` |
| Component style | Rounded `rounded-lg`; subtle shadow `shadow-md`; buttons: filled (primary CTA), ghost (secondary); inputs `bg-slate-800 border-slate-700 focus:ring-indigo-500` |
| Feedback | Inline field errors below input (`text-rose-500 text-xs`); transient action results (rating saved/deleted) as a top toast; full-page loading skeletons for lists/detail; inline error banner with retry on fetch failure |

Light mode is explicitly out of scope (PRD §1.5). Responsive within standard web breakpoints only; no mobile-specific optimisation (PRD §1.5).

### 7.2 Route table (React Router — exhaustive)

| Path | Component | Auth | Purpose |
|---|---|---|---|
| `/login` | `LoginPage` | Public | Credential login |
| `/register` | `RegisterPage` | Public | Account registration |
| `/` (redirect → `/movies`) | — | Protected | Default landing |
| `/movies` | `CataloguePage` | Protected | Paginated browse + title search + genre filter |
| `/movies/:movieId` | `MovieDetailPage` | Protected | Detail: title, year, genres, top genome tags, avg rating, rate control |
| `/ratings` | `RatingHistoryPage` | Protected | User's rating history; edit/remove |
| `/recommendations` | `RecommendationsPage` | Protected | User-based + item-based tabs, each card with XAI |
| `*` | `NotFoundPage` | Public | Fallback |

### 7.3 Protected route strategy

- `ProtectedRoute` wrapper reads auth state from `AuthContext`.
- Unauthenticated access to a protected route ⇒ redirect to `/login`, preserving the intended path so post-login returns the user there.
- Auth state checked via presence/validity of access token in `AuthContext` (restored from `localStorage` on app mount).

### 7.4 Component hierarchy (container = C, presentational = P)

- `App` (C) — router + providers; single responsibility: route/provider composition
  - `AuthProvider` (C) — owns auth/session state and token lifecycle
  - `AppLayout` (P) — top nav (Catalogue / Recommendations / Ratings / Logout), active-route indicator
    - `CataloguePage` (C) — fetch catalogue with pagination/search/genre
      - `SearchBar` (P) · `GenreFilter` (P) · `MovieGrid` (P) → `MovieCard` (P) · `Pagination` (P)
    - `MovieDetailPage` (C) — fetch one movie + own rating
      - `MovieDetailView` (P) · `GenomeTagList` (P) · `RatingControl` (P, half-star 0.5–5.0)
    - `RatingHistoryPage` (C) — fetch own ratings, edit/delete
      - `RatingHistoryList` (P) → `RatingRow` (P) with edit/remove
    - `RecommendationsPage` (C) — fetch user-based + item-based recs
      - `RecTabs` (P) · `RecList` (P) → `RecMovieCard` (P) → `XaiExplanation` (P)
    - `LoginPage` (C) · `RegisterPage` (C) — auth forms (own form state, call auth API)
  - `Toast` (P) — transient action feedback

### 7.5 Axios client (single instance, two interceptors)

- **Request interceptor:** inject `Authorization: Bearer <accessToken>` from `AuthContext` on every call.
- **Response interceptor:** on `401 AUTHENTICATION_ERROR`, attempt one transparent refresh then replay; on refresh failure clear auth + redirect `/login`. Normalise every error to the §4.1 envelope's `error` object so components handle one shape.
- `VITE_API_BASE_URL` from env (Compose-wired) — no hardcoded host.

### 7.6 State ownership (React Context only — PRD §1.6, no external state lib)

- **`AuthContext`** (global): access/refresh tokens, current `userId`, login/logout/refresh actions, `localStorage` sync. Only globally-shared state.
- **All other state is page-local**: catalogue page owns pagination/search/genre params + results; detail page owns the movie + the user's current rating; rec page owns active tab + rec lists. No global store for domain data (co-location principle; recs/catalogue are not shared across pages).

### 7.7 Per-page specification

**LoginPage / RegisterPage**
Layout: single centered card, single-column form. Data: `POST /auth/login` | `/auth/register`. State owned: form fields, submit-pending. States: loading (button spinner) · error (inline field + form-level banner) · empty (n/a). Validation: on submit; inline below field; on success store tokens, redirect to intended path or `/movies`. Register duplicate ⇒ `409 CONFLICT` shown form-level.

**CataloguePage**
Layout: header → filter bar (search + genre select) → responsive `MovieGrid` → pagination footer. Data: `GET /movies?page&limit&q&genre`; `GET /genres` for filter options. State owned: `page`, `q`, `genre`, results, meta. Props passed: to `MovieGrid` the `movies` array; to `Pagination` `page/totalPages`; to `GenreFilter` `genres` + selected. States: loading (grid skeleton) · error (banner + retry) · empty ("No movies match" with clear-filters CTA). No CRUD.

**MovieDetailPage**
Layout: title/year header → genres chips → top genome tags → aggregate rating → `RatingControl`. Data: `GET /movies/:movieId` (includes user's current rating). State owned: movie, user's rating value, save-pending. States: loading (detail skeleton) · error (banner + retry) · empty/404 ("Movie not found", back to catalogue). CRUD: rate = `POST /ratings`; change = `PUT /ratings/:movieId`; remove = `DELETE /ratings/:movieId` with confirm dialog; each ⇒ toast + control reflects new state.

**RatingHistoryPage**
Layout: header → list of `RatingRow` (movie title, rating, edit/remove). Data: `GET /ratings?page&limit`. State owned: rows, meta, row-edit state. States: loading (list skeleton) · error (banner + retry) · empty ("You haven't rated anything yet" + CTA to `/movies`). CRUD: inline edit rating (`PUT`); remove (`DELETE`) with confirm; ⇒ toast + list refresh.

**RecommendationsPage**
Layout: tab bar (User-based | Item-based) → `RecList` of `RecMovieCard`, each with `XaiExplanation`. Data: `GET /recommendations/user-based`; `GET /recommendations/item-based`. State owned: active tab, per-tab rec list. States: loading (card skeleton) · error (banner + retry) · empty (only theoretically; cold-start returns Global Top Rated so list is non-empty — empty message still defined as safety). No CRUD. `XaiExplanation` renders the §4.5 payload as plain language:
- USER_BASED → "Recommended because {neighbourCount} users with taste similar to yours rated this {threshold}+."
- ITEM_BASED → "Because you liked *{sourceMovie.title}* — strong tag overlap."
- GLOBAL_TOP_RATED → "One of the globally top-rated movies (not yet personalised — rate more to tune your picks)."

### 7.8 Frontend implementation layers (build order — see §9)

1. App shell: Vite/Tailwind setup, router, `AuthContext`, Axios client + interceptors, `ProtectedRoute`, `AppLayout`.
2. Auth pages (Login/Register) — unblock all protected flows.
3. Catalogue + Movie Detail (browse/search/filter/detail + rating CRUD).
4. Rating History.
5. Recommendations + XAI rendering.

---

## 8. Cross-Cutting Concerns

| Concern | Resolution | Owner |
|---|---|---|
| Auth/session | JWT access+refresh; memory+`localStorage`; Axios injects + transparently refreshes; logout client-side only (§5) | Frontend `AuthContext`/interceptor + backend SimpleJWT |
| Error contract consistency | One envelope (§4.1) + closed taxonomy (§4.4); single DRF exception handler; Axios normaliser; no driver text leaks | Backend exception handler + Axios interceptor |
| Configuration/secrets | All config via env: `NEO4J_URI/USER/PASSWORD`, `DJANGO_SECRET_KEY`, JWT lifetimes, `VITE_API_BASE_URL`; no secrets in source. Production secrets hardening out of scope (PRD §1.5) | Docker Compose env |
| Service wiring & dependency order | Compose: `backend depends_on neo4j` (healthcheck on Bolt), `frontend depends_on backend`; ETL runner executed once after `neo4j` healthy, before backend serves traffic | docker-compose.yml |
| NFR-1 (rec p95 ≤500 ms incl. XAI) | Anchored seek, top-K pruning, single-round-trip XAI | Service + Graph Service (§6.5) |
| NFR-2 (traversal ≤500 ms, no precompute) | C1–C4 indexes, early LIMIT, degree caps, on-demand only | Graph schema + Graph Service (§2.4, §6.5) |
| NFR-3 (MovieLens-1M) | Batched ETL, perf reasoning fixed at 1M ratings | ETL + algorithms (§3, §6.5) |
| NFR-4 (Neo4j memory) | heap init/max ≈2G, pagecache ≈2G, container limit ≈5G | docker-compose.yml `neo4j` |
| NFR-5 (GDS enabled) | `NEO4J_PLUGINS=["graph-data-science"]`, GDS procs allow-listed at startup | docker-compose.yml `neo4j` |

---

## 9. Implementation Sequencing

Build order follows the dependency graph: graph schema/ETL → algorithms → backend tiers → frontend layers. Each stage = one writer invocation. Testing is out of scope (PRD §1.5) — no test stage.

| # | Stage | Inputs | Outputs | Scope (includes / excludes) |
|---|---|---|---|---|
| 1 | DB & ETL | §2, §3; `datasets/` CSVs; running `neo4j` (GDS, NFR-4/5) | `/db_scripts/` constraint + ordered LOAD CSV scripts + runner; populated graph | Incl: constraints C1–C4, `Movie.title` index, all 6 CSV loads, batching, idempotent MERGE. Excl: backend, any Python |
| 2 | Compose/orchestration | §1.5, §8 | `docker-compose.yml`; env wiring | Incl: 3 services, neo4j memory/GDS, depends_on/healthcheck, datasets mount, env. Excl: app code |
| 3 | Graph Service | §2, §5.3, §6.1/6.4/6.5; populated graph (Stage 1) | `/backend` graph layer: driver lifecycle, all Cypher/GDS (rec traversals, cold-start, CRUD reads/writes), `GraphError` | Incl: every Cypher statement, record→dict mapping, driver-error catch. Excl: HTTP, DRF, business rules |
| 4 | Service layer | §5.3, §6.1/6.2/6.5; Stage 3 building | `/backend` service layer: rating rule, cold-start `<5`, rec orchestration, XAI assembly, pagination math, typed errors | Incl: all business rules + XAI payload build. Excl: Cypher, DRF views/serializers |
| 5 | API layer | §4, §5, §7 (contracts); Stage 4 building | `/backend` DRF: serializers, views, JWT auth, exception handler, URL routing, envelope; running backend | Incl: all §7 endpoints, auth enforcement, envelope, error mapping. Excl: business logic, Cypher |
| 6 | Frontend shell | §4, §5, §7.1–7.6 | `/frontend` Vite/Tailwind, router, `AuthContext`, Axios client+interceptors, `ProtectedRoute`, `AppLayout` | Incl: app skeleton, theme, auth/session plumbing. Excl: feature pages |
| 7 | Auth pages | §7.7 (Login/Register); Stage 6 | `LoginPage`, `RegisterPage`, auth API integration | Incl: register/login forms + token storage. Excl: catalogue/recs |
| 8 | Catalogue + Detail | §7.7; Stages 5,6 | `CataloguePage`, `MovieDetailPage` + children, rating CRUD | Incl: browse/search/filter/detail/rate-update-delete. Excl: history, recs |
| 9 | Rating History | §7.7; Stages 5,6,8 | `RatingHistoryPage` + children | Incl: history list, inline edit/remove. Excl: recs |
| 10 | Recommendations + XAI | §4.5, §6.5, §7.7; Stages 5,6 | `RecommendationsPage`, `RecMovieCard`, `XaiExplanation` | Incl: both rec tabs + plain-language XAI. Excl: catalogue/history changes |

### Independence notes

- Stage 1 (DB/ETL) and Stage 2 (Compose) share no code dependency — either order valid (Stage 2 only needs the §1.5/§8 spec, not Stage 1 output).
- Stages 6 (frontend shell) onward depend on the §7 contract, not on backend code existence — frontend may proceed once API contracts (§7) are final, in parallel with backend Stages 3–5 conceptually (Orchestrator runs sequentially).
- Stages 8, 9, 10 share no inter-dependency among themselves (all depend only on Stages 5+6); their relative order is flexible.

### Non-obvious ordering constraints

- Stage 3 (Graph Service) requires a **populated** graph from Stage 1 — Cypher is written against the loaded schema/data.
- Stages 7–10 (frontend feature integration) require the **running backend** from Stage 5 serving real envelope responses against the §7 contract — the contract alone defines the interface, but integration is validated against the live API (no mock substitute is part of this build).
- The ETL runner (Stage 1) must execute against the `neo4j` service **after it is healthy and before** the backend serves traffic — enforced by Compose dependency order (Stage 2).

---

## 10. Design Ambiguities & Assumptions

1. **User identity split (§2.7):** PRD does not state where auth credentials live relative to the graph. Assumption: credentials in Django's auth store, Neo4j `User` carries only `userId`. Rationale: SimpleJWT binds to Django's user model; keeps secrets out of the graph and the Graph Service auth-free.
2. **Cold-start "minimum rating-count threshold" (§6.5):** PRD requires a "reasonable" threshold but gives no value. Assumption: a fixed service-layer constant (excludes thinly-rated movies from Global Top Rated); exact value is an implementation tuning detail within the design constraint.
3. **High-rating threshold for candidate generation (§6.5):** PRD does not specify what "rated highly" means. Assumption: `rating ≥ 4.0` for both user-based candidate filtering and item-based seed selection; surfaced in the XAI `supportingRatingThreshold`.
4. **Token storage (§5.1):** PRD mandates client-side logout but not storage medium. Assumption: memory + `localStorage` mirror so SPA survives reload; PRD §1.5 excludes production security hardening, so XSS mitigation beyond React defaults is out of scope.
5. **Title-search index (§2.4):** Added a `Movie.title` index beyond the four mandated unique constraints. This is not a new feature/tech — it is index design supporting Feature 5 within NFR-2; flagged as the only schema element not explicitly enumerated in PRD §1.4 (PRD §1.4 says lookups must exploit index-free adjacency; this satisfies that intent for title search).
6. **Data-model audit fields:** The data-model methodology's relational `createdAt/By`/soft-delete fields are deliberately omitted for ingested dataset nodes (immutable reference data, no re-ETL per PRD §1.5) and `RATED` uses hard delete (Feature 9 requires deleted ratings to stop influencing recs). Documented as an intentional, justified deviation.

No PRD feature is unaddressed; no out-of-scope (§1.5) item is designed; tech stack is confined to §1.6.
