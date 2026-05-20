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
| `backend` | Python 3.x + pip | 8000 | `neo4j` (Bolt-ready) | `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`, `DJANGO_SECRET_KEY`, JWT lifetimes — all via env. **No SQL database, no DB volume, no `migrate`** — Neo4j is the only datastore (the `User` node holds identity only — `userId` + `username`, no credential; §2.7/§5); the only data dependency is Neo4j Bolt readiness |
| `frontend` | Node + npm (Vite) | 5173 | `backend` (started) | `VITE_API_BASE_URL` pointing at backend |

ETL (`/db_scripts`) is an operational, run-once step at provisioning time (PRD Feature 14, §1.5 "no scheduled re-ETL"); it is not a long-running Compose service.

---

## 2. Neo4j Graph Data Model

### 2.1 Modelling principles (graph-adapted normalisation)

This is a Labeled Property Graph over an immutable, externally-sourced MovieLens dataset. The data-model methodology's relational audit fields (`createdAt/By`, `updatedAt/By`, soft-delete) are **deliberately not applied** to ingested catalogue/dataset nodes — they are read-only reference data with no per-record application ownership, loaded once (PRD §1.5: no re-ETL). The single user-mutable entity is the `RATED` relationship; its lifecycle is covered in §2.6. Normalisation principles are honoured by graph means: atomic properties (no delimited lists — `genres` is exploded into `Genre` nodes and `HAS_GENRE` edges), every node uniquely identified by a natural-key constraint, and no transitive duplication (aggregate rating is computed on read, never stored).

### 2.2 Node labels

| Label | Properties (name · type) | Natural key | Purpose / requirement |
|---|---|---|---|
| `User` | `userId:int`, `username:string` (nullable for dataset-loaded users — see §2.5/§2.7) | `userId` (and unique `username` where present) | A login/account node whose ratings drive recommendations. Carries identity only — `userId` (stable key) + `username` (login handle). **No credential is stored** — login is passwordless username-only (see §2.7, §5; NFR-6 dev/demo caveat) |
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
| C5 | `User.username` UNIQUE | Username is the unique identity handle; O(1) seek for the get-or-create-by-username login lookup, and the database-level guarantee that the idempotent auto-provision `MERGE` cannot create two `User` nodes for the same username |

Each unique constraint creates a backing index. Anchor seeks via C1/C2/C4 are constant-time; all subsequent hops use Neo4j index-free adjacency. This is the structural basis for meeting NFR-1/NFR-2 (§4.6). C5 makes the by-username login lookup a constant-time seek and guarantees the auto-provision `MERGE (u:User {username:$username})` is race-safe — at most one `User` per username (§5.1). C5 applies only to non-null `username` values; dataset-loaded `User` nodes carry no `username` (§2.5) and never collide with login-provisioned nodes.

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

### 2.7 User identity — passwordless, no credential storage (constraint for §3 and §5)

Neo4j is the backend's **only** datastore — there is no relational database, no SQLite, and no Django ORM. The `User` node carries **identity only**; **no credential of any kind is stored, hashed, or verified** — login is passwordless username-only (PRD Features 1–2, §1.8; NFR-6).

| Property | Role |
|---|---|
| `userId:int` | Stable identity key; the JWT `userId` claim and every user-scoped query bind to it |
| `username:string` (nullable) | Login handle; UNIQUE where present (C5). Present on every login-provisioned node; **absent** on dataset-loaded `User` nodes (§2.5) |

**Auto-provision (get-or-create by username).** There is no registration step and no credential check. On a username-only login the Graph Service performs an idempotent get-or-create:

1. `MERGE (u:User {username:$username})` — C5 makes this race-safe (at most one node per username). **C5 ownership:** ETL Phase 0 (§3.1) creates C1–C4 only; the constraint backing the username identity (C5) is created by the **backend startup step** (`CREATE CONSTRAINT IF NOT EXISTS`, idempotent) — the same step that writes the `devuser` seed — and **must run before the first auto-provision `MERGE`**. This keeps the ETL scripts (§3) unchanged while guaranteeing C5 exists on the runtime auth path the Graph Service owns.
2. If the node was newly created (`ON CREATE`), allocate a fresh `userId` from the existing atomic counter scheme used by ETL (`MERGE (c:Counter {name:'userId'}) ON CREATE SET c.value=<seed-above-dataset-max> ... SET c.value = c.value + 1`) and set it on the node. The seed must start strictly above the maximum dataset `userId` so login-provisioned IDs never collide with ETL-loaded IDs.
3. Return `userId` (and `username`) for token issuance.

The Graph Service is therefore a **username identity repository** — it owns the Cypher to get-or-create a `User` by `username` and return its `userId`. It performs **no** password hashing, no password verification, no username-availability/conflict check (the operation is idempotent — an existing username simply matches the existing node and logs that user in). Ratings and recommendations continue to key exclusively off `userId` (`(User {userId:$userId})`).

> **SECURITY CAVEAT (NFR-6 — developer-accepted, dev/demo only).** Because no credential is stored or checked, login provides **NO authentication of identity** — anyone may log in as any username and obtain that username's session and data. This is an explicit dev/demo trade-off; it **MUST NOT** be deployed to production, staging, or any publicly accessible environment.

**Relationship to dataset-loaded users.** ETL-loaded `User` nodes (from `rating.csv`/`tag.csv`) have only a `userId` and **no `username`** (§2.5); they are not loginable. A username-only login auto-provisions a **new** `User` node (its own fresh `userId`, above the dataset range) — it does **not** retro-link to, claim, or rename any dataset user. The two populations are disjoint by design; dataset users contribute to collaborative-filtering signal but are never authenticated as themselves.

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
| `VALIDATION_ERROR` | 400 | Malformed/invalid request body or query params (incl. rating out of 0.5–5.0; **missing or malformed `username` on login** — §5.1) |
| `AUTHENTICATION_ERROR` | 401 | Missing/invalid/expired token on a protected route. **Not used for login** — login is passwordless, there is no "wrong credential" case |
| `AUTHORIZATION_ERROR` | 403 | Valid token but operating on data not owned by the caller |
| `NOT_FOUND` | 404 | Requested movie/rating/resource does not exist |
| `CONFLICT` | 409 | Duplicate rating create where update is required (login is idempotent auto-provision — never a username conflict) |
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
| NFR-1 (rec p95 ≤ 500 ms incl. XAI) | The **OPTIMIZED engine** (§6.5.4) is the path responsible for meeting the budget: anchor seek + walk over precomputed top-K `SIMILAR_TO` / `SIMILAR_TO_ITEM` edges (no multi-hop expansion at request time); XAI assembled from the same traversal result (no second query). The BASELINE engine (§6.5.1–§6.5.3) is deliberately retained for thesis comparison and is **not expected** to meet the budget at NFR-3 scale | §6.5, §7 rec endpoints |
| NFR-2 (Dual-mode: baseline + optimized) | Both engines return the identical response envelope + §4.5 XAI payload and are selected by an `engine` query param (§6.5.5). BASELINE — on-demand bounded multi-hop CF, no precompute (§6.5.1–§6.5.3). OPTIMIZED — Neo4j GDS in-memory projection built once at backend startup; `SIMILAR_TO` / `SIMILAR_TO_ITEM` top-K edges written once and reused per request (§6.5.4). Constraints C1–C5 backing indexes support both | §2.4, §6.5 |
| NFR-3 (MovieLens-1M reference) | Batched ETL, page cache sized to working graph, all perf reasoning assumes 1M ratings | §3, §8 |
| NFR-4 (Neo4j memory) | Compose: heap init/max ≈2G, pagecache ≈2G, container limit ≈5G + `NEO4J_dbms_memory_transaction_total_max=2G`. **Implementation note (§6.5.4):** the GDS projection + precomputed `SIMILAR_TO` edges consume additional Neo4j memory beyond the baseline; backend/database writers must validate headroom at startup via `gds.*.estimate` and raise the container limit if the projection does not fit | §1.5, §8 |
| NFR-5 (GDS enabled) | Compose: GDS plugin installed/enabled at startup, GDS procedures allow-listed; the optimized engine consumes the GDS dependency (§6.5.4) | §1.5, §8 |

---

## 5. Authentication Design

PRD Features 1–3, §1.4, §1.8; NFR-6. Completed before data model/API because it constrains both.

Custom Neo4j-backed, **passwordless username-only** session issuance. There is **no Django ORM auth, no relational DB, and no `migrate`**. `DATABASES` is empty; the Django apps that require a database (`admin`, `auth`, `contenttypes`, `sessions`) are removed from `INSTALLED_APPS` — **except** the minimal apps SimpleJWT requires on its import path, which remain solely for the JWT token library (no DB tables are migrated; this is an import dependency, not a datastore). Identity lives on the Neo4j `User` node (§2.7) as `userId` + `username` only — **no credential is stored, hashed, or verified.** `djangorestframework-simplejwt` (PRD §1.6) is used purely as the JWT token library — tokens are constructed manually with a `userId` claim (never the ORM-bound `for_user`).

> **SECURITY CAVEAT (NFR-6 — developer-accepted, dev/demo ONLY).** Passwordless username-only login performs **NO authentication of identity**. Any well-formed username is accepted and immediately granted a JWT session for that username (auto-provisioned if new); anyone can log in as anyone and obtain that user's data. This is an explicit, developer-accepted trade-off acceptable **ONLY for local development and demo**. It **MUST NOT** be deployed to production, staging, or any publicly accessible environment, and downstream sections/writers must not silently "harden" it into credential auth nor present it as secure.

### 5.1 Token strategy (passwordless username-only)

| Aspect | Decision |
|---|---|
| Registration | **No distinct registration flow.** First username-only login implicitly establishes the account (PRD Feature 1). `POST /api/v1/auth/register` is **retained only as an alias of login** — identical behaviour, identical request/response, same handler (idempotent get-or-create + token issuance); it is a compatibility no-op alias, **not** a credential-creating endpoint. (Frontend has no separate Register form — §7.2.) |
| Login | `POST /api/v1/auth/login` — body is **`{ username }` only** (no password field anywhere). Service validates the username (§5.1 rule below); Graph Service performs the idempotent get-or-create-by-username (§2.7) returning `userId`; Service issues the token pair. There is **no password, no verification, no `AUTHENTICATION_ERROR` on login** — an unknown username is auto-provisioned, not rejected. Only malformed/missing username → `400 VALIDATION_ERROR` |
| Username validation rule | `username`: required; coerce by trimming surrounding whitespace; after trim must be a non-empty string, length **1–64** characters, allowed charset **`[A-Za-z0-9._-]`** (alphanumerics plus dot, underscore, hyphen). Validation failure → `400 VALIDATION_ERROR` with field `username`. (PRD left the rule to the HLD; this is the chosen rule — DRF serializer-enforced at the API edge, §6.2.) |
| Credential issued on login | JWT **access** + **refresh** token pair built via SimpleJWT `RefreshToken`/`AccessToken` constructed **manually** with custom `userId` (and `username`) claims — never `for_user(...)` (no Django user model exists). Signed with `DJANGO_SECRET_KEY`; lifetimes from env |
| Refresh | `POST /api/v1/auth/refresh` — a valid refresh token is exchanged for a new access token carrying the same `userId` claim, using SimpleJWT's token classes directly. **No username re-supplied, no get-or-create re-run, no credential recheck** — the refresh token alone authorises the new access token |
| Logout | Client-side token disposal only (§5.2). No server call, no credential interaction |
| Client storage | Access + refresh tokens in browser memory via React Context, mirrored to `localStorage` so a page reload restores the session (no server-side session store; SPA must survive refresh). Trade-off accepted: PRD §1.5 excludes production hardening; XSS mitigation beyond React defaults is out of scope |
| Transmission | `Authorization: Bearer <accessToken>` header on every protected request (injected by Axios interceptor, §7.5) |
| Server validation per request | A **custom DRF authentication class** validates the JWT signature + expiry + token type via SimpleJWT, then resolves identity from the token's `userId` claim (optionally confirming the `User` node still exists in Neo4j); `request.user` exposes the authenticated `userId`. No ORM user lookup, no credential lookup, occurs |

**Backend startup step (C5 + dev account).** An idempotent backend startup step, once Neo4j is reachable, (a) ensures constraint **C5** (`User.username` UNIQUE) exists via `CREATE CONSTRAINT IF NOT EXISTS` — required before any auto-provision `MERGE` is race-safe, since ETL Phase 0 creates only C1–C4 (§2.7, §3.1); and (b) ensures a Neo4j `User` node with `username='devuser'` exists (`MERGE (u:User {username:'devuser'})` with an allocated `userId`; **no password, no hash**; no-op if present). The `devuser` seed is now exactly equivalent to anyone logging in as `devuser`. Both are **dev-only** conveniences under the NFR-6 caveat; production hardening is out of scope (PRD §1.5).

### 5.2 Token lifecycle

| Event | Behaviour |
|---|---|
| Access token expiry | Short-lived (≈30 min). On a 401 `AUTHENTICATION_ERROR`, the Axios interceptor transparently calls refresh once and replays the original request |
| Refresh | `POST /api/v1/auth/refresh` exchanges a valid refresh token (≈24 h) for a new access token bearing the same `userId` claim, via SimpleJWT token classes directly (no ORM/user-model lookup, **no username re-supply, no credential recheck, no get-or-create re-run** — the refresh token is sufficient). Refresh failure ⇒ force logout + redirect to login |
| Logout | **Client-side disposal only** (PRD §1.5: no server-side blacklisting beyond SimpleJWT defaults). Frontend clears tokens from context + `localStorage`; no server call |

### 5.3 Data access constraint (hard constraint)

> Every data query is scoped to the authenticated user. No service method returns or mutates another user's data. Enforced by design at the service layer: every rating/recommendation/history service method receives the authenticated `userId` (from the validated token, never from the request body) and every `RATED`-touching Cypher query binds that `userId` as a parameter.

Propagation: every rating/history/recommendation service signature takes `userId`; every `RATED` query filters on `(User {userId:$userId})`; the `RATED` relationship is the ownership reference (its `User` endpoint is the owner).

### 5.4 Route classification (exhaustive — no unclassified route)

| Route | Class |
|---|---|
| `POST /api/v1/auth/register` | Public (compatibility alias of login — §5.1) |
| `POST /api/v1/auth/login` | Public (passwordless — username only) |
| `POST /api/v1/auth/refresh` | Public (consumes refresh token) |
| `GET /api/v1/movies` (browse/search/genre) | Protected |
| `GET /api/v1/movies/{movieId}` | Protected |
| `GET /api/v1/genres` | Protected |
| `POST/PUT/DELETE /api/v1/ratings...` | Protected |
| `GET /api/v1/ratings` (own history) | Protected |
| `GET /api/v1/recommendations/user-based` | Protected |
| `GET /api/v1/recommendations/item-based` | Protected |

All catalogue/rec routes are Protected: PRD §1.4 states recommendations are per authenticated user and §1.3 user stories prefix browse/search/detail with "As a logged-in user". Logout is purely client-side, so it has no route.

### 5.5 Auth middleware contract (custom DRF authentication class, SimpleJWT token validation)

- **Validates:** Bearer token presence, signature (via `DJANGO_SECRET_KEY`), expiry, token type = access — using SimpleJWT's token class, **not** its ORM-bound user backend.
- **Rejects:** missing/invalid/expired ⇒ `401 AUTHENTICATION_ERROR` envelope; no business processing occurs.
- **Attaches on success:** an authenticated identity carrying `userId`, decoded **solely from the token's `userId` claim** (no Django ORM user lookup; the optional Neo4j existence check is a presence verification, not a credential fetch). Exposed to downstream as `request.user.userId`.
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
| **API (DRF views/serializers)** | Auth enforcement, the custom login/refresh views (+ register alias), the custom JWT authentication class, request validation (incl. the §5.1 username rule — no password field exists in any serializer), response envelope, error→HTTP mapping (closed §4.4 taxonomy) | Contain business rules or call the driver |
| **Service** | Rating-range rule, cold-start `<5` decision, rec orchestration, XAI assembly, pagination math, **auth business rules** (validate username per §5.1, call Graph Service get-or-create-by-username, orchestrate token issuance). **No password hashing, no password verification, no credential errors** | Build/execute Cypher; touch the driver |
| **Graph Service** | The `neo4j` driver lifecycle, every Cypher/GDS statement, record→dict mapping, driver-error catching, **the username identity repository** (idempotent get-or-create `User` by `username` → returns `userId`, allocating `userId` from the atomic counter on create; startup C5 `CREATE CONSTRAINT IF NOT EXISTS` + idempotent `devuser` seed write — no credential) | Make HTTP/business decisions; issue tokens; store/verify any credential |

**No relational database.** `DATABASES` is empty and there is no `migrate` step. DB-dependent Django apps are removed from `INSTALLED_APPS`, **except** the minimal apps SimpleJWT requires on its import path (`contenttypes`, `auth`) which are kept **only to satisfy the JWT library import** — no tables are created or migrated, they are not used as a datastore. Neo4j is the only datastore; the Graph Service is the sole persistence owner for catalogue data and the `User` identity nodes (`userId` + `username`, **no credential**). The idempotent `devuser` seed (§5.1) runs as a backend startup step writing a credential-free Neo4j `User` node — not an ORM fixture or migration.

### 6.2 Input validation at the boundary

DRF Serializers validate every request body/query param at the API edge (rating ∈ {0.5,1.0,…,5.0}, pagination bounds per §4.2, search/genre params). Invalid input ⇒ `400 VALIDATION_ERROR` before any service call. (Pydantic permitted by PRD §1.6 as an alternative for non-DRF param scrubbing; DRF Serializers are the primary mechanism for consistency.)

### 6.3 Typed error taxonomy → HTTP

Service raises typed application errors (`ValidationError`, `AuthenticationError`, `NotFoundError`, `ConflictError`, `AuthorizationError`). Auth specifically: login raises **only** `ValidationError` → `400 VALIDATION_ERROR` for a missing/malformed username (§5.1) — there is **no `AuthenticationError` and no `ConflictError` on the login/register-alias path** (login is idempotent auto-provision: an unknown username is created, an existing username matches). `AuthenticationError` → `401 AUTHENTICATION_ERROR` arises **only** from the custom JWT auth class on protected routes (missing/invalid/expired token); `ConflictError` → `409 CONFLICT` remains for the duplicate-rating-create case (§4.4). Graph Service catches every `neo4j` driver/`Neo4jError` and re-raises as a generic `GraphError`. A single DRF custom exception handler maps each typed error to its §4.4 code/status and envelope. Default catch-all ⇒ `500 SERVER_ERROR`. No Cypher/driver text ever reaches the client.

### 6.4 Driver lifecycle

One shared `neo4j` driver instance per backend process (created at app start, closed at shutdown), owned solely by the Graph Service. Each request uses a short-lived session via `execute_read`/`execute_write` transaction functions; reads use read transactions, rating mutations use write transactions.

### 6.5 Recommendation algorithms

Two functionally equivalent **engines** implement Features 11 and 12 under NFR-2. Both return the **identical** response envelope (§4.1) and §4.5 XAI payload — they differ only in the source of the similarity score (on-demand multi-hop traversal vs precomputed top-K edges). The engine is selected per request by the `engine` query param (§6.5.5).

| Engine | Path | Precomputation | NFR-1 ≤500 ms p95 |
|---|---|---|---|
| `baseline` | On-demand multi-hop Cypher CF (§6.5.1–§6.5.3) | None — every score computed at request time | Not expected to meet at NFR-3 scale; retained as the thesis performance-comparison baseline |
| `optimized` | Walk precomputed `SIMILAR_TO` / `SIMILAR_TO_ITEM` edges (§6.5.4) | GDS projection + KNN run once at backend startup after ETL; top-K similarity edges written once and reused | The path responsible for meeting NFR-1 |

#### 6.5.1 BASELINE — User-based CF (Feature 11)

- Anchor: `(me:User {userId:$userId})` — O(1) via C1.
- Friend-of-friend: `me -[:RATED]-> sharedMovie <-[:RATED]- neighbour`, where `neighbour ≠ me`.
- Similarity: **Jaccard** over the rated-movie sets of `me` vs each `neighbour` (set overlap / set union), with **Cosine** over shared `rating` vectors as the alternate signal. The chosen signal is reported in the XAI `similaritySignal`. GDS (NFR-5) may be used for the similarity computation on the on-demand neighbour subgraph.
- Candidate generation: movies rated highly (`rating ≥ 4.0`) by top-K most-similar neighbours that `me` has **not** rated.
- Score: sum/weighted-avg of neighbour similarity × neighbour rating; rank descending; return top `limit`.
- Bounded: top-K peer `LIMIT` applied before the second-hop expansion; degree caps on FoF to neutralise super-nodes.
- XAI: `recType=USER_BASED`, `neighbourCount` = distinct neighbours endorsing the movie, `similaritySignal=JACCARD` or `COSINE`, `similarityScore`, `supportingRatingThreshold=4.0`.

#### 6.5.2 BASELINE — Cold-start fallback (Feature 11, PRD §1.4)

If the authenticated user has `< 5` `RATED` relationships ⇒ return **Global Top Rated**: movies ranked by aggregate/average `rating` with a minimum rating-count threshold (to exclude thinly-rated movies). XAI: `recType=GLOBAL_TOP_RATED`, `similaritySignal=AGGREGATE_RATING`, neighbour/source/score null. The decision (`<5`) is a service-layer business rule. Cold-start applies to **both engines** — when the optimized engine sees a user with `<5` ratings (or no precomputed `SIMILAR_TO` edges from that user), the same Global Top Rated fallback runs.

#### 6.5.3 BASELINE — Item-based CF (Feature 12)

- Anchor: the user's highly-rated movies (`rating ≥ 4.0`) — seeds via C1→`RATED`.
- Similarity (two signals, combined):
  - **Shared-rater overlap:** `seed <-[:RATED]- coRater -[:RATED]-> candidate` (co-rated structure).
  - **Tag-genome overlap:** `seed -[:HAS_GENOME_TAG]-> g <-[:HAS_GENOME_TAG]- candidate`, weighted by `relevance` on both edges (Cosine over genome-relevance vectors). GDS may compute this on the on-demand subgraph.
- Exclude movies already rated by the user; rank by combined score; return top `limit`.
- XAI: `recType=ITEM_BASED`, `sourceMovie` = the seed movie driving the recommendation, `similaritySignal=TAG_GENOME_OVERLAP` (or shared-rater), `similarityScore`.

#### 6.5.4 OPTIMIZED recommendation engine (GDS-precomputed similarity)

**Functional equivalence (binding).** The optimized engine returns the IDENTICAL §4.1 response envelope and §4.5 XAI payload as the baseline — same field names, same field types, same `recType` set (`USER_BASED` / `ITEM_BASED` / `GLOBAL_TOP_RATED`), same `supportingRatingThreshold`. The two engines differ ONLY in the source of `similarityScore`: baseline computes it from an on-demand multi-hop traversal; optimized reads it from the precomputed `SIMILAR_TO.score` (user-based) or `SIMILAR_TO_ITEM.score` (item-based) property written by GDS KNN at startup. Cold-start (§6.5.2) is reused unchanged.

**GDS in-memory projection lifecycle.**

| Aspect | Decision |
|---|---|
| Projection name | `recGraph` (single named projection, owned by the Graph Service) |
| Source pattern | `(User)-[:RATED]->(Movie)` projected as **UNDIRECTED** with `rating` carried as the relationship weight property — supports both user-user and movie-movie similarity from one bipartite projection |
| When built | **Once at backend startup**, after Neo4j is reachable, after ETL has populated the graph — wired into the existing Graph Service startup step (the same one that creates C5 and seeds `devuser`, §5.1). Rationale: backend-startup lifecycle (not ETL one-shot) so the projection rebuilds on every backend restart without re-running ETL; this matches the existing startup-tolerance pattern in `graph/apps.py` |
| Idempotency | **Drop-if-exists then project** — `CALL gds.graph.exists('recGraph') YIELD exists … CALL gds.graph.drop('recGraph') … CALL gds.graph.project(…)`; safe to re-run on every backend restart |
| Failure tolerance | If Neo4j is not yet reachable at startup, log a warning and continue (consistent with the existing startup-seed tolerance in `graph/apps.py`); the first request after Neo4j becomes ready will find the projection missing and a downstream writer must surface this as a transient `SERVER_ERROR` rather than crash — or the writer may schedule a lazy retry of projection build on first use. Choice left to the backend writer; either is acceptable provided the engine never crashes the process |
| Pre-flight | Before `gds.graph.project` and the KNN write, call `gds.graph.project.estimate` / `gds.knn.write.estimate` and log memory required so operators can validate NFR-4 headroom |

**Similarity precompute (KNN over the bipartite projection).**

| Aspect | Decision |
|---|---|
| Algorithm — chosen | `gds.knn.write` with `similarityMetric: 'COSINE'` over the `rating` relationship weight. **Rationale:** Cosine respects rating magnitude (the recommendation signal), matches the baseline's primary Cosine signal so `similarityScore` is directly comparable across engines, and KNN's `topK` parameter natively produces the bounded top-K-per-node edges needed at request time. `gds.nodeSimilarity` (Jaccard) is the documented fallback if KNN does not converge — selectable via a startup config flag; either populates the same `SIMILAR_TO{score}` schema |
| User-user write | `gds.knn.write` configured with `nodeLabels:['User']`, `relationshipTypes:['RATED']`, `topK=50`, `similarityCutoff=0.1`, `writeRelationshipType:'SIMILAR_TO'`, `writeProperty:'score'` ⇒ writes `(:User)-[:SIMILAR_TO {score:float}]->(:User)`, at most 50 outgoing per node, bounded |
| Movie-movie write | Second `gds.knn.write` invocation with `nodeLabels:['Movie']`, `topK=50`, `writeRelationshipType:'SIMILAR_TO_ITEM'`, `writeProperty:'score'` ⇒ writes `(:Movie)-[:SIMILAR_TO_ITEM {score:float}]->(:Movie)` |
| K (top-K per node) | `50` — sufficient breadth for downstream candidate generation while keeping write volume bounded (≈300k user-user edges and ≈200k movie-movie edges at MovieLens-1M scale) |
| When written | Once per backend startup, immediately after the projection is built. Pre-existing `SIMILAR_TO` / `SIMILAR_TO_ITEM` edges are **deleted first** (`MATCH ()-[r:SIMILAR_TO]->() DELETE r` and `MATCH ()-[r:SIMILAR_TO_ITEM]->() DELETE r`, batched) so re-runs converge — same idempotency principle as ETL `MERGE` |
| Schema relationship types | `SIMILAR_TO` (User→User, property `score:float` 0..1) and `SIMILAR_TO_ITEM` (Movie→Movie, property `score:float` 0..1) — added to the §2.3 schema for the optimized engine only |

**OPTIMIZED request path.**

| Endpoint | Cypher shape | Cost class |
|---|---|---|
| User-based | `MATCH (me:User {userId:$userId})-[s:SIMILAR_TO]->(n:User) WITH n, s.score AS sim ORDER BY sim DESC LIMIT $k MATCH (n)-[r:RATED]->(rec:Movie) WHERE r.rating >= $minRating AND NOT EXISTS { (me)-[:RATED]->(rec) } WITH rec, sum(sim * r.rating) AS score, sum(sim) AS norm, count(DISTINCT n) AS neighbourCount RETURN rec, score/norm AS rawScore, neighbourCount ORDER BY rawScore DESC LIMIT $limit` — single anchor seek + 1 hop over precomputed top-K edges + 1 hop to candidates; no multi-hop expansion | bounded, cheap |
| Item-based | `MATCH (me:User {userId:$userId})-[r:RATED]->(seed:Movie) WHERE r.rating >= $minRating WITH me, seed ORDER BY r.rating DESC LIMIT $seedLimit MATCH (seed)-[s:SIMILAR_TO_ITEM]->(rec:Movie) WHERE NOT EXISTS { (me)-[:RATED]->(rec) } WITH rec, seed, s.score AS sim ORDER BY sim DESC WITH rec, collect({seedMovieId:seed.movieId, seedTitle:seed.title, sim:sim})[0] AS top, sum(sim) AS score RETURN rec, top.seedMovieId AS sourceMovieId, top.seedTitle AS sourceTitle, score ORDER BY score DESC LIMIT $limit` — anchor user's high-rated seeds → walk precomputed `SIMILAR_TO_ITEM` to candidates; no multi-hop expansion | bounded, cheap |

**XAI payload (identical §4.5 contract).** `recType` ∈ {`USER_BASED`, `ITEM_BASED`, `GLOBAL_TOP_RATED`}, `similaritySignal` reports the precompute algorithm (e.g. `'GDS_KNN_COSINE'` or `'GDS_NODE_SIMILARITY_JACCARD'` when the fallback algorithm is used), `similarityScore` is the precomputed `SIMILAR_TO.score`/`SIMILAR_TO_ITEM.score` (already 0..1 from KNN), `neighbourCount` is the count of distinct precomputed neighbours endorsing the movie (USER_BASED) or null (ITEM_BASED), `sourceMovie` is the top contributing seed (ITEM_BASED) or null. Assembled from the same traversal result — no second round trip.

**Memory implication (downstream flag — see §10).** The `recGraph` projection plus the precomputed `SIMILAR_TO` + `SIMILAR_TO_ITEM` edges consume additional Neo4j memory beyond the NFR-4 baseline (heap 2G, pagecache 2G, container ≥5G) and the recently added `NEO4J_dbms_memory_transaction_total_max=2G` transaction bump. The backend/database writers must call `gds.*.estimate` at startup, log the estimate, and surface a clear warning if it exceeds available heap; this design does NOT pin a fixed higher number — the empirical headroom is a Compose tuning detail confirmed at provisioning.

#### 6.5.5 Engine toggle (benchmarkable selector)

Both `GET /api/v1/recommendations/user-based` and `GET /api/v1/recommendations/item-based` accept a query param:

| Param | Type | Allowed values | Default | Effect |
|---|---|---|---|---|
| `engine` | string | `baseline` \| `optimized` | `optimized` | Selects the engine; identical response envelope + XAI payload either way |

**Default rationale.** Default `optimized` so production-shaped traffic gets the NFR-1-compliant fast path; `baseline` remains explicitly callable for the thesis performance comparison. Invalid values ⇒ `400 VALIDATION_ERROR` (field `engine`). The default may be flipped to `baseline` via env without code change at the writer's discretion if the precompute layer is not yet operational on a given environment.

**Service-layer routing.** The recommendation service receives the validated `engine` value, routes to the corresponding query function in the Graph Service (`user_based_cf_baseline` / `user_based_cf_optimized`, `item_based_cf_baseline` / `item_based_cf_optimized`), and emits the identical response. Cold-start (§6.5.2) is evaluated **before** engine routing and short-circuits to Global Top Rated regardless of `engine`.

#### 6.5.6 Evaluation predictors (eval-only — `POST /api/v1/eval/predict-rating/`)

The existing eval endpoint already exposes a user-based predictor (`method='USER_CF'`, returns `userId, movieId, predictedRating, method, neighboursUsed`). A second predictor is added for item-based prediction; both are exposed through the **same** endpoint via an optional `method` body field — single endpoint, two predictors, identical response contract (cleanest for the evaluator).

| Predictor | `method` value | Signal | Optimized-engine reuse |
|---|---|---|---|
| User-based (existing) | `USER_CF` | User-user neighbour similarity over the training-set profile | When `optimized` flag is set, reads precomputed `SIMILAR_TO` edges |
| Item-based (new) | `ITEM_CF` | Item-item similarity from the user's TRAINING-set high-rated items to the target movie — shared-rater overlap and/or genome-tag overlap (consistent with §6.5.3 item-based CF signals) | When `optimized` flag is set, reads precomputed `SIMILAR_TO_ITEM` edges |

**Endpoint shape (extension of the existing endpoint).** `POST /api/v1/eval/predict-rating/` body:

| Field | Type | Required | Default | Notes |
|---|---|---|---|---|
| `userId` | int | yes | — | Target user |
| `movieId` | int | yes | — | Target movie |
| `excludeMovieIds` | int[] | no | `[]` | Held-out movies excluded from the user's profile — guarantees leak-free prediction |
| `method` | string | no | `'USER_CF'` | `'USER_CF'` \| `'ITEM_CF'`; routes to user-based or item-based predictor |
| `engine` | string | no | `'optimized'` | `'baseline'` \| `'optimized'`; under `optimized`, item-based predictor reuses the precomputed `SIMILAR_TO_ITEM` edges for fast prediction |

**Item-based predictor algorithm (leak-free).**

- Anchor: `(me:User {userId:$userId})` — O(1) via C1.
- Profile (training set): movies the user rated highly (`rating ≥ $minRating`, default 4.0) **excluding** any movie in `$excludeMovieIds` — this is the leak-free guarantee; the held-out set never participates in the prediction.
- Target: `(target:Movie {movieId:$movieId})` — O(1) via C2.
- Score: weighted average of the user's profile ratings, weighted by item-item similarity from each profile movie to the target — `predictedRating = Σ(rating(seed) × sim(seed, target)) / Σ(sim(seed, target))`.
  - `baseline` engine: similarity computed on-demand from shared-rater overlap + tag-genome overlap (same signals as §6.5.3), `similaritySignal` reported as `SHARED_RATER` or `TAG_GENOME_OVERLAP`.
  - `optimized` engine: similarity = `SIMILAR_TO_ITEM.score` between each profile movie and the target movie.
- Output is on the **rating scale 0.5–5.0**, NOT normalised to 0..1. Clamp to `[0.5, 5.0]`.

**Fallback tiers (deterministic, no leak).**

| Tier | When | predictedRating | `method` returned |
|---|---|---|---|
| Primary | At least one profile movie has nonzero similarity to the target | weighted average above | `ITEM_CF` |
| Movie mean | Profile empty after `$excludeMovieIds` exclusion, OR no nonzero similarity, BUT target movie has ≥ `$minRatingCount` ratings in graph | mean `rating` over `(:User)-[:RATED]->(target)` | `MOVIE_MEAN` |
| Global mean | Target movie below `$minRatingCount` ratings | global mean over all `RATED.rating` | `GLOBAL_MEAN` |

The same fallback tier set extends the existing user-based predictor's tier set (the existing `USER_CF` predictor already documents an analogous user-mean / global-mean fallback chain; item-based substitutes movie-mean for the middle tier).

**Response schema (identical for both methods).**

```
{ "data": { "userId": int, "movieId": int, "predictedRating": float, "method": "USER_CF" | "ITEM_CF" | "MOVIE_MEAN" | "GLOBAL_MEAN", "neighboursUsed": int } }
```

`neighboursUsed` = count of distinct profile-movie / target-movie similarity contributions used (0 when a fallback tier fired). The `method` returned is the actual predictor that produced the value (which may be a fallback tier different from the requested `method`); the requested `method` is a routing input, the returned `method` is a behavioural outcome — identical convention to the existing endpoint.

#### 6.5.7 NFR-1 budget — how the optimized engine meets ≤ 500 ms p95

- Single anchored seek (C1/C2) — no full scans (applies to both engines).
- **Optimized engine — primary NFR-1 path:** request-time work is a single anchor seek + one walk over precomputed top-K `SIMILAR_TO` / `SIMILAR_TO_ITEM` edges + one walk to candidates with `NOT EXISTS` seen-edge filter; no multi-hop expansion, no per-request similarity computation, no GDS call at request time. All similarity is paid once at backend startup.
- **Baseline engine — explicitly NOT held to NFR-1 at NFR-3 scale:** kept as the thesis comparison; bounded (top-K peer LIMIT before second-hop expansion, degree caps on FoF, early `LIMIT`/aggregation) so it terminates in finite time, but its multi-hop cost at 1M ratings is the unoptimised baseline by design.
- XAI built from the **same** traversal result set — one round trip, no second query — for both engines.

### 6.6 Backend implementation layers (build order — see §9)

1. Graph Service (driver + Cypher/GDS, typed `GraphError`, username identity repository: idempotent get-or-create `User` by `username` → `userId` via atomic counter, startup C5 `CREATE CONSTRAINT IF NOT EXISTS` + idempotent credential-free `devuser` seed).
2. Service layer (business rules, cold-start, rec orchestration, XAI assembly, auth rules: username validation per §5.1, get-or-create call, token issuance orchestration — no hashing/verification/credential errors).
3. API layer (DRF serializers — username-only login serializer, no password field; login/refresh views + register alias; custom JWT authentication class; exception handler; URL routing; response envelope; no `DATABASES`, no `migrate`).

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
| `/login` | `LoginPage` | Public | Passwordless username-only login (no password field; first login implicitly creates the account) |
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
    - `LoginPage` (C) — single username field, own form state, calls `POST /auth/login`
  - `Toast` (P) — transient action feedback

### 7.5 Axios client (single instance, two interceptors)

- **Request interceptor:** inject `Authorization: Bearer <accessToken>` from `AuthContext` on every call.
- **Response interceptor:** on `401 AUTHENTICATION_ERROR`, attempt one transparent refresh then replay; on refresh failure clear auth + redirect `/login`. Normalise every error to the §4.1 envelope's `error` object so components handle one shape.
- `VITE_API_BASE_URL` from env (Compose-wired) — no hardcoded host.

### 7.6 State ownership (React Context only — PRD §1.6, no external state lib)

- **`AuthContext`** (global): access/refresh tokens, current `userId`, login/logout/refresh actions, `localStorage` sync. Only globally-shared state.
- **All other state is page-local**: catalogue page owns pagination/search/genre params + results; detail page owns the movie + the user's current rating; rec page owns active tab + rec lists. No global store for domain data (co-location principle; recs/catalogue are not shared across pages).

### 7.7 Per-page specification

**LoginPage** (passwordless — username only)
Layout: single centered card, single-column form with **one `username` field and no password field**. Copy states it is a dev/demo passwordless login (NFR-6) and that a new username is created automatically on first use. Data: `POST /auth/login` with `{ username }`. State owned: username field, submit-pending. States: loading (button spinner) · error (inline field error only for missing/malformed username → `400 VALIDATION_ERROR`; no "wrong credentials" case exists) · empty (n/a). Validation: client mirrors the §5.1 rule (trimmed, non-empty, ≤64 chars, `[A-Za-z0-9._-]`) shown inline below the field; on success store the access+refresh tokens, redirect to the intended path or `/movies`. There is no register form, no `409 CONFLICT`, and no `401` on this page.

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
2. Auth page (Login — single username field, passwordless) — unblocks all protected flows.
3. Catalogue + Movie Detail (browse/search/filter/detail + rating CRUD).
4. Rating History.
5. Recommendations + XAI rendering.

---

## 8. Cross-Cutting Concerns

| Concern | Resolution | Owner |
|---|---|---|
| Auth/session | **Passwordless username-only** (NFR-6, dev/demo only — NO identity authentication): login takes `{ username }`, Graph Service idempotently get-or-creates the `User` (no credential), Service issues JWT access+refresh built manually with `userId`/`username` claims (SimpleJWT classes, no ORM); custom DRF auth class resolves identity from the token claim on protected routes; memory+`localStorage`; Axios injects + transparently refreshes; logout client-side only (§5). No password fields/hashing/verification. No relational DB / `DATABASES` empty / no `migrate` (SimpleJWT-import apps kept, no tables) | Frontend `AuthContext`/interceptor + backend Service/Graph Service + custom JWT auth class |
| Datastore | Neo4j is the **only** backend datastore — catalogue data and credential-free `User` identity nodes both live in the graph; no SQL/SQLite, no Django ORM, no DB volume, no migrations | Graph Service (§2.7, §6.1) |
| Dev account | Idempotent backend startup step seeds a credential-free Neo4j `User` `username='devuser'` (no password/hash) — equivalent to anyone logging in as `devuser`; **dev-only** under the NFR-6 caveat (PRD §1.5/§2.4 out of scope) | Backend startup (§5.1, §10) |
| Security posture (NFR-6) | Passwordless username-only = no authentication of identity; carried forward verbatim as an explicit dev/demo trade-off; MUST NOT be deployed publicly/production; not silently hardened into credential auth | §2.7, §5, §10 |
| Error contract consistency | One envelope (§4.1) + closed taxonomy (§4.4); single DRF exception handler; Axios normaliser; no driver text leaks | Backend exception handler + Axios interceptor |
| Configuration/secrets | All config via env: `NEO4J_URI/USER/PASSWORD`, `DJANGO_SECRET_KEY`, JWT lifetimes, `VITE_API_BASE_URL`; no secrets in source. Production secrets hardening out of scope (PRD §1.5) | Docker Compose env |
| Service wiring & dependency order | Compose: `backend depends_on neo4j` (healthcheck on Bolt — backend must wait for Neo4j Bolt-ready; no SQL DB to wait on), `frontend depends_on backend`; ETL runner executed once after `neo4j` healthy, before backend serves traffic; `devuser` seed runs at backend startup once Neo4j is reachable | docker-compose.yml |
| NFR-1 (rec p95 ≤500 ms incl. XAI) | OPTIMIZED engine (§6.5.4) — anchor seek + walk over precomputed top-K `SIMILAR_TO` / `SIMILAR_TO_ITEM` edges, single-round-trip XAI. BASELINE retained for thesis comparison, not held to budget | Service + Graph Service (§6.5) |
| NFR-2 (Dual-mode: baseline + optimized) | BASELINE — on-demand bounded multi-hop CF, no precompute (§6.5.1–§6.5.3). OPTIMIZED — GDS in-memory projection + KNN-precomputed `SIMILAR_TO`/`SIMILAR_TO_ITEM` edges built once at backend startup, reused per request (§6.5.4). Engine selected per request via `?engine=baseline\|optimized` (§6.5.5, default `optimized`). C1–C5 indexes back both | Graph schema + Graph Service (§2.4, §6.5) |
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
| 7 | Auth page | §7.7 (Login); Stage 6 | `LoginPage` (single username field, passwordless), auth API integration | Incl: username-only login form + token storage. Excl: any password/register UI (none exists); catalogue/recs |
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

1. **Passwordless username-only auth, no credential storage (§2.7, §5, §6) — PRD-mandated (§1.2 Features 1–2, §1.4, §1.8, §2.4 NFR-6):** Login is passwordless and username-only. There is **no password collected, hashed, stored, or verified**, and **no separate registration endpoint/form** — first username-only login implicitly establishes the account. Neo4j remains the backend's only datastore (`DATABASES` empty, no `migrate`); the SimpleJWT-import Django apps (`contenttypes`, `auth`) are kept solely for the JWT library import, with no tables migrated and no datastore role. The `User` node carries `userId` + unique-where-present `username` only. Auth flow: Service validates the username; Graph Service idempotently get-or-creates the `User` by `username` (`MERGE`, C5 race-safe), allocating `userId` from the existing atomic counter (seeded above the dataset max) on create; Service issues SimpleJWT access+refresh tokens constructed manually with `userId`/`username` claims (never `for_user`); a custom DRF auth class resolves identity from the token claim on protected routes. `POST /auth/register` is retained only as a behavioural alias of login. **SECURITY CAVEAT (NFR-6, developer-accepted):** passwordless = NO authentication of identity — anyone can log in as any username and obtain that user's data. Acceptable **ONLY for local development/demo**; **MUST NOT** be deployed to production, staging, or any publicly accessible environment; downstream sections/writers must not silently harden it into credential auth. The seeded `devuser` account is now a credential-free `User` node (just the username) — equivalent to anyone logging in as `devuser`; dev-only under this caveat.

   **Username validation rule (PRD left to HLD):** `username` required; trim surrounding whitespace; after trim must be non-empty, length 1–64, charset `[A-Za-z0-9._-]`. Failure → `400 VALIDATION_ERROR` (field `username`). Enforced server-side by a DRF serializer (§6.2) and mirrored client-side (§7.7). Login has **no** `AUTHENTICATION_ERROR` (no credential) and **no** `CONFLICT` (idempotent auto-provision); `AUTHENTICATION_ERROR` is reserved for missing/invalid/expired tokens on protected routes (§4.4, §6.3).

   **Dataset users vs login users:** ETL-loaded `User` nodes (from `rating.csv`/`tag.csv`) have only a `userId` and **no `username`** (§2.5) and are not loginable. A username-only login auto-provisions a **new** `User` node with its own fresh `userId` (above the dataset range) — it does **not** retro-link to, claim, or rename any dataset user. The two populations are disjoint; dataset users feed collaborative-filtering signal but are never authenticated. (Consistent with §2.5 ETL mapping, which is unchanged.)
2. **Cold-start "minimum rating-count threshold" (§6.5):** PRD requires a "reasonable" threshold but gives no value. Assumption: a fixed service-layer constant (excludes thinly-rated movies from Global Top Rated); exact value is an implementation tuning detail within the design constraint.
3. **High-rating threshold for candidate generation (§6.5):** PRD does not specify what "rated highly" means. Assumption: `rating ≥ 4.0` for both user-based candidate filtering and item-based seed selection; surfaced in the XAI `supportingRatingThreshold`.
4. **Token storage (§5.1):** PRD mandates client-side logout but not storage medium. Assumption: memory + `localStorage` mirror so SPA survives reload; PRD §1.5 excludes production security hardening, so XSS mitigation beyond React defaults is out of scope.
5. **Title-search index (§2.4):** Added a `Movie.title` index beyond the four mandated unique constraints. This is not a new feature/tech — it is index design supporting Feature 5 within NFR-2; flagged as the only schema element not explicitly enumerated in PRD §1.4 (PRD §1.4 says lookups must exploit index-free adjacency; this satisfies that intent for title search).
6. **Data-model audit fields:** The data-model methodology's relational `createdAt/By`/soft-delete fields are deliberately omitted for ingested dataset nodes (immutable reference data, no re-ETL per PRD §1.5) and `RATED` uses hard delete (Feature 9 requires deleted ratings to stop influencing recs). Documented as an intentional, justified deviation.
7. **Dual-mode recommendation execution — NFR-2 amendment (developer-approved 2026-05-19) (§4.6, §6.5, §8):** PRD NFR-2 was amended on 2026-05-19 from "strictly on-demand, no per-request precompute, no materialised similarity" to "dual-mode recommendation execution (baseline vs optimized)" — explicitly permitting a precomputed-similarity path. NFR-1's ≤500 ms p95 budget is preserved. The HLD now defines two engines (§6.5.1–§6.5.3 BASELINE retained for thesis comparison; §6.5.4 OPTIMIZED) returning the identical §4.1 envelope + §4.5 XAI payload, selected per request by `?engine=baseline|optimized` (§6.5.5, default `optimized`). The OPTIMIZED engine is the path responsible for meeting NFR-1.
8. **GDS named-projection lifecycle (§6.5.4):** Projection name `recGraph`, source `(User)-[:RATED]->(Movie)` as UNDIRECTED with `rating` weight, built **once at backend startup** (not at ETL one-shot) after Neo4j is reachable so the projection rebuilds on backend restart without re-ETL. Idempotency = `drop-if-exists` then project. Neo4j-not-reachable at startup is tolerated via a logged warning consistent with the existing `graph/apps.py` startup-seed tolerance — the process does NOT crash. Similarity algorithm: `gds.knn.write` with `similarityMetric: 'COSINE'`, `topK=50`, producing `SIMILAR_TO` (User→User) and `SIMILAR_TO_ITEM` (Movie→Movie) edges each carrying a `score:float` property; `gds.nodeSimilarity` (Jaccard) is the documented fallback selectable via startup config. Pre-existing `SIMILAR_TO` / `SIMILAR_TO_ITEM` edges are deleted before re-writing so re-runs converge.
9. **Engine toggle default (§6.5.5):** Default `engine=optimized` chosen so production-shaped traffic gets the NFR-1-compliant fast path while the baseline remains explicitly callable (`?engine=baseline`) for thesis comparison. Invalid values ⇒ `400 VALIDATION_ERROR` (field `engine`). The default may be flipped to `baseline` via env without code change on environments where the precompute layer is not yet operational; this is an environment policy, not a contract change.
10. **Evaluation predictors — single endpoint, two predictors (§6.5.6):** `POST /api/v1/eval/predict-rating/` is extended (not duplicated) with an optional `method` body field (`'USER_CF'` default for backward compatibility, `'ITEM_CF'` new) routing to user-based vs item-based predictor; the response schema is identical (`userId, movieId, predictedRating, method, neighboursUsed`); the rating output is on the 0.5–5.0 scale (NOT normalised) with deterministic fallback tiers `ITEM_CF → MOVIE_MEAN → GLOBAL_MEAN` (mirroring the existing user-based predictor's tier chain). `excludeMovieIds` excludes the held-out set from the user's profile, guaranteeing leak-free prediction. Under `engine=optimized`, the item-based predictor reuses the precomputed `SIMILAR_TO_ITEM` edges for fast prediction. **Rationale for single-endpoint choice:** cleanest for the evaluator — one URL, one auth scope, one rate-limit budget, identical response contract.
11. **Memory headroom for the OPTIMIZED engine (§4.6, §6.5.4):** the `recGraph` projection plus precomputed `SIMILAR_TO` + `SIMILAR_TO_ITEM` edges consume Neo4j memory beyond the NFR-4 baseline (heap 2G, pagecache 2G, container ≥5G) and the recently added `NEO4J_dbms_memory_transaction_total_max=2G`. The backend/database writers MUST call `gds.graph.project.estimate` and `gds.knn.write.estimate` at startup, log the estimate, and surface a clear warning if it exceeds available heap. No fixed higher number is pinned here — empirical headroom is a Compose tuning detail confirmed at provisioning. This is an explicit implementation flag for downstream writers.

No PRD feature is unaddressed; no out-of-scope (§1.5) item is designed; tech stack is confined to §1.6.
