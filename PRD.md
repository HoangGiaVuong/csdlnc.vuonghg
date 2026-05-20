# Product Requirements Document — Movie Recommendation System (Graph-Based Collaborative Filtering)

## 1. Requirements & Scope

### 1.1 Project Description

A multi-user web application that delivers personalized movie recommendations by running collaborative-filtering algorithms over a graph database of users, movies, ratings, and tags. Registered users browse and search a large movie catalogue, rate movies, and receive two classes of personalized suggestions — user-based ("people similar to you liked…") and item-based ("because you liked this movie…") — each accompanied by a human-readable explanation of why the movie was recommended. The core value proposition: graph traversal turns a static ratings dataset into transparent, explainable, personalized discovery that a user can trust.

### 1.2 Features

1. First-time username-only login implicitly establishes the account (no separate registration step; no credentials stored).
2. Passwordless username-only login issuing a JWT access/refresh token pair (no password; the supplied username identifies the session and is auto-provisioned if new).
3. Authenticated session management (token refresh, client-side logout).
4. Browse the movie catalogue with pagination.
5. Search movies by title.
6. Filter movies by genre.
7. View a single movie's detail (title, year, genres, top genome tags, aggregate rating).
8. Rate a movie on a 0.5–5.0 scale.
9. Update or remove a previously submitted rating.
10. View the authenticated user's own rating history.
11. Receive user-based collaborative-filtering recommendations (similar-user / friend-of-friend traversal).
12. Receive item-based collaborative-filtering recommendations (movie-to-movie similarity).
13. View an Explainable-AI (XAI) explanation for each recommended movie.
14. Ingest the MovieLens dataset into the graph database via ETL scripts (data ingestion is an operational deliverable, executed once at provisioning time).

### 1.3 User Stories

#### Feature 1 — Implicit Account on First Username-Only Login
> **As a** first-time visitor, **I want to** enter just a username and be logged in immediately — with my account auto-provisioned on that first login **so that** I have a personal account whose ratings drive my recommendations without a separate registration step.
> *Note: this is a dev/demo passwordless model — see the Security Caveat in §1.5 and §2.5. There is no credential storage and no separate registration form.*

#### Feature 2 — Passwordless Username-Only Login
> **As a** user, **I want to** log in by entering only a username (no password) and receive access and refresh tokens **so that** I can use authenticated features. The username identifies the session; if the username is unknown it is auto-provisioned.
> **As a** user, **I want to** be shown a clear error only when the username is missing or malformed **so that** I can correct the input. *(No identity verification is performed — any well-formed username is accepted; this is an explicit dev/demo trade-off, see §1.5 / §2.5.)*

#### Feature 3 — Session Management
> **As a** logged-in user, **I want** my access token to be refreshed using my refresh token **so that** my session continues without re-entering my username.
> **As a** logged-in user, **I want to** log out **so that** my tokens are discarded on the client and the session ends.

#### Feature 4 — Browse Catalogue
> **As a** logged-in user, **I want to** browse movies page by page **so that** I can explore the catalogue without loading everything at once.

#### Feature 5 — Search by Title
> **As a** logged-in user, **I want to** search movies by a title substring **so that** I can quickly find a specific movie.

#### Feature 6 — Filter by Genre
> **As a** logged-in user, **I want to** filter the catalogue by one genre **so that** I see only movies of a type I care about.

#### Feature 7 — Movie Detail
> **As a** logged-in user, **I want to** open a movie and see its title, release year, genres, most relevant genome tags, and average rating **so that** I can decide whether to watch or rate it.

#### Feature 8 — Rate a Movie
> **As a** logged-in user, **I want to** assign a rating between 0.5 and 5.0 (half-star steps) to a movie **so that** the system learns my taste.
> **As a** logged-in user, **I want** an out-of-range or malformed rating rejected with a clear message **so that** only valid ratings are stored.

#### Feature 9 — Update / Remove Rating
> **As a** logged-in user, **I want to** change my rating for a movie I already rated **so that** my profile reflects my current opinion.
> **As a** logged-in user, **I want to** delete my rating for a movie **so that** it no longer influences my recommendations.

#### Feature 10 — Rating History
> **As a** logged-in user, **I want to** see the list of movies I have rated with the rating values **so that** I can review and manage my taste profile.

#### Feature 11 — User-Based Recommendations
> **As a** logged-in user, **I want** a ranked list of movies I have not rated, derived from users whose rating patterns are similar to mine **so that** I discover content endorsed by people like me.
> **As a** logged-in user with fewer than 5 ratings (insufficient to compute reliable similarity), **I want** the system to fall back to a "Global Top Rated" recommendation list — the globally highest-rated movies by aggregate/average rating, subject to a reasonable minimum rating-count threshold — **so that** I still receive useful recommendations instead of an empty state, with each item's XAI explanation stating that it is a globally top-rated movie rather than a personalized match.

#### Feature 12 — Item-Based Recommendations
> **As a** logged-in user, **I want** a ranked list of movies similar to movies I have rated highly **so that** I find more of what I already enjoy.

#### Feature 13 — XAI Explanation
> **As a** logged-in user, **I want** each recommended movie to display a plain-language reason (e.g., "Recommended because 12 users with taste similar to yours rated this 4.5+" or "Because you liked *Toy Story* — these movies share strong tag overlap") **so that** I trust and understand the recommendation.

#### Feature 14 — Dataset Ingestion (ETL)
> **As an** operator provisioning the system, **I want** ETL scripts that load `movie.csv`, `rating.csv`, `tag.csv`, `genome_scores.csv`, `genome_tags.csv`, and `link.csv` into Neo4j with the correct nodes, relationships, and unique constraints **so that** the recommendation algorithms have a complete, query-optimized graph to traverse.

### 1.4 In-Scope

- All 14 features in §1.2, exposed via a REST API (Django REST Framework) and consumed by a React single-page web app.
- Passwordless username-only session: a username-only login issues JWT access/refresh tokens (no password verification) using `djangorestframework-simplejwt`; refresh + client-side logout; the supplied username is auto-provisioned as the user if not already present. JWT (`djangorestframework-simplejwt`) remains the session-token mechanism.
- User-scoped data: every user sees and mutates only their own ratings; recommendations are computed per logged-in user, keyed by the logged-in username/userId carried in the JWT.
- Backend three-tier architecture: thin DRF views (HTTP only), fat service layer (business logic), and an isolated Graph Service layer (sole owner of the Neo4j driver and all Cypher).
- Neo4j graph schema with **unique constraints** on natural keys (`User.userId`, `Movie.movieId`, `Tag.tagId`/`GenomeTag.tagId`) so that lookups exploit index-free adjacency.
- ETL scripts (`/db_scripts`) using Cypher `LOAD CSV` to ingest the six dataset files into nodes (`User`, `Movie`, `Genre`, `Tag`/`GenomeTag`) and relationships (`RATED`, `HAS_GENRE`, `TAGGED`/`HAS_GENOME_TAG`), constraints created before bulk load.
- Collaborative filtering implemented in Cypher and/or Neo4j GDS: user-based via similar-user / friend-of-friend traversal with Jaccard or Cosine similarity; item-based via shared-rater / tag-genome overlap similarity.
- User-based cold-start fallback: when an authenticated user has fewer than 5 ratings, the user-based recommendation endpoint returns a "Global Top Rated" list (globally highest-rated movies by aggregate/average rating with a minimum rating-count threshold) rather than an empty state; the XAI payload for these items indicates the recommendation is globally top-rated, not personalized.
- XAI: each recommendation response carries structured explanation data (recommendation type, contributing neighbour count or source movie, similarity signal) that the frontend renders as a plain-language sentence.
- Movie browsing, title search, and genre filtering with server-side pagination.
- Input validation on both client (React controlled-form validation) and server (DRF serializers / Pydantic).
- Consistent API error responses and a global frontend error-handling pattern (Axios interceptor).
- Dark-mode-first, modern, responsive UI built with Tailwind CSS, suited to data-heavy listing and detail screens; React functional components with React Context state.
- Monorepo layout with `/backend`, `/frontend`, `/datasets`, `/db_scripts` as siblings under the project root.
- Docker Compose orchestration running Neo4j (with GDS), the Django backend, and the React frontend as services.
- Successful end-to-end build of all containers and a functional running system.

### 1.5 Out-of-Scope

- All automated testing — no unit, integration, E2E, contract, visual-regression, or load tests; no QA or test-coverage deliverables.
- Mobile applications (iOS/Android) and any native or hybrid mobile client; no mobile-specific responsive optimization beyond standard web breakpoints.
- **Password-based authentication, credential storage, and identity verification — intentionally OUT OF SCOPE (passwordless by design for this dev/demo).** No passwords are collected, hashed, or stored; the username-only login performs no identity check. Consequently password reset, email verification, account recovery, social/OAuth login, MFA, and user profile editing are also out of scope.

> **SECURITY CAVEAT (developer-accepted trade-off).** The passwordless, username-only login model provides **NO authentication of identity** — anyone can log in as any username and obtain that user's session and data. This is an explicit, developer-accepted simplification acceptable **ONLY for local development and demo**. It **MUST NOT** be used in any production, staging, or publicly accessible deployment. Any non-demo deployment requires real credential-based authentication, which is deliberately excluded from this scope.
- Server-side token revocation/blacklisting beyond simple-JWT defaults; logout is client-side token disposal only.
- Roles, permissions, or an admin panel; all authenticated users have identical capabilities. ETL is run by an operator via scripts, not through the app UI.
- Real-time or incremental retraining of similarity models; recommendations are computed on demand against the graph as loaded — no streaming ingestion or scheduled re-ETL.
- Content-based recommendation models beyond the tag/genome similarity signal used for item-based CF; no deep learning, embeddings beyond GDS-provided, or external recommendation services.
- Movie media assets (posters, trailers, images), external metadata enrichment, and use of `link.csv` IMDb/TMDb IDs for outbound integrations (the file is ingested but not surfaced as links).
- Social features: following users, comments, reviews, watchlists, sharing.
- Internationalization/localization, accessibility certification beyond Tailwind/React UI defaults, light-mode theme, and user-configurable theming.
- Production hardening: HTTPS/TLS termination, CDN, horizontal scaling, secrets management, monitoring/observability, CI/CD pipelines, cloud deployment.
- Analytics dashboards, recommendation quality metrics reporting, and A/B testing infrastructure.

### 1.6 Tech Stack

| Layer | Technology |
|---|---|
| Graph database | Neo4j (graph database) |
| Graph analytics | Neo4j Graph Data Science (GDS) library |
| Query language | Cypher |
| Recommendation algorithms | User-based & item-based collaborative filtering — friend-of-friend traversal, Jaccard / Cosine similarity |
| ETL | Cypher `LOAD CSV` scripts in `/db_scripts` |
| Backend runtime | Python 3.x |
| Backend framework | Django + Django REST Framework (DRF) |
| Graph driver | Official `neo4j` Python driver |
| Session tokens | JWT via `djangorestframework-simplejwt` (passwordless username-only login; no password/credential validation) |
| Backend validation | DRF Serializers / Pydantic |
| Frontend framework | React (bootstrapped with Vite) |
| Frontend styling | Tailwind CSS (dark-mode-first) |
| Frontend routing | React Router |
| Frontend API client | Axios |
| Frontend state | React Context (no external state library) |
| Backend package manager | pip |
| Frontend package manager | npm |
| Orchestration | Docker Compose (Neo4j, Django, React services) |
| Repository layout | Monorepo — `/backend`, `/frontend`, `/datasets`, `/db_scripts` siblings |

### 1.7 Dataset Reference (source of ETL truth)

| File | Columns | Graph mapping |
|---|---|---|
| `movie.csv` | `movieId, title, genres` | `Movie` node; `genres` split on `\|` into `Genre` nodes + `HAS_GENRE` |
| `rating.csv` | `userId, movieId, rating, timestamp` | `User`–`RATED`→`Movie` (property: `rating`, `timestamp`) |
| `tag.csv` | `userId, movieId, tag, timestamp` | `User`–`TAGGED`→`Movie` with free-text `tag` |
| `genome_scores.csv` | `movieId, tagId, relevance` | `Movie`–`HAS_GENOME_TAG`→`GenomeTag` (property: `relevance`) |
| `genome_tags.csv` | `tagId, tag` | `GenomeTag` node (`tagId`, `tag`) |
| `link.csv` | `movieId, imdbId, tmdbId` | `Movie` properties `imdbId`, `tmdbId` (ingested, not surfaced) |

### 1.8 Constraints on Downstream Design Sections

- **Feature list is closed.** Sections 2+ may not add features beyond the 14 in §1.2.
- **User stories define acceptance.** API contracts and UI design must trace expected behaviour to §1.3.
- **Out-of-scope is prohibited.** No downstream section may design for any §1.5 item — in particular, no test/QA artefacts and no mobile design.
- **Tech stack is locked.** No technology outside §1.6 may be introduced; no version upgrades or substitutions.
- **In-scope qualities are mandatory.** Three-tier backend separation, isolated Graph Service, unique constraints / index-free adjacency, XAI explanation payloads, dark-mode UI, monorepo layout, and Docker Compose orchestration must each be addressed by at least one downstream section.
- **Auth model is passwordless username-only.** Downstream design MUST implement username-only JWT token issuance (accept a username, auto-provision the user if absent, issue access/refresh tokens) and MUST NOT introduce password fields, credential validation, password hashing, or a separate registration endpoint/form. JWT (`djangorestframework-simplejwt`) remains the session-token mechanism; refresh and client-side logout are unchanged. The §1.5 / §2.5 Security Caveat must be carried into the design as an explicit dev/demo limitation.

## 2. Non-Functional Requirements

These are measurable quality attributes and operational constraints that every downstream design section must satisfy. They are binding in the same way as the §1.8 constraints.

### 2.1 Performance

- **NFR-1 — Recommendation latency budget.** Both personalized recommendation endpoints — user-based collaborative filtering (Feature 11) and item-based collaborative filtering (Feature 12), including the XAI explanation payload (Feature 13) returned in the same response — must complete within **500 ms server-side latency at the 95th percentile (p95)** under the reference workload (§2.2), measured from request receipt to response emission and **excluding client network transit**.
- **NFR-2 — Dual-mode recommendation execution (baseline vs optimized).** *(Developer-approved amendment, 2026-05-19 — supersedes the prior "strictly on-demand, no per-request precompute, no materialised similarity" constraint; NFR-1's ≤500 ms p95 target is NOT relaxed.)* The system must provide **two recommendation execution modes**, both returning the identical response contract (including the Feature 13 XAI payload) so the two can be compared directly:
  - **(a) BASELINE — on-demand multi-hop Cypher CF.** Similar-user / friend-of-friend traversal, shared-rater / tag-genome overlap, and the cold-start "Global Top Rated" aggregate query, computed entirely on demand per request with **no precomputation or materialised similarity**. This baseline is **retained and is NOT expected to meet the NFR-1 ≤500 ms p95 budget at the §2.2 scale** — it is deliberately kept as the thesis performance-comparison baseline.
  - **(b) OPTIMIZED — precomputed-similarity path.** Uses a **Neo4j GDS in-memory graph projection and/or precomputed similarity relationships** (e.g. `SIMILAR_TO`) built **once at provisioning/backend startup** (after data load) and **reused across all subsequent requests**. Precomputation and materialised similarity are **explicitly ALLOWED for this mode**. The optimized mode is the path that **targets the NFR-1 ≤500 ms p95 budget** on the §2.2 dataset via cheap bounded traversal over the precomputed edges. The GDS dependency this requires is already in scope (NFR-5).

  Graph schema, unique constraints, and index design must support both modes on the §2.2 dataset. *Rationale: the baseline-vs-optimized comparison is the thesis's core performance-research contribution — the baseline establishes the unoptimised cost and the optimized mode demonstrates the latency improvement against the same NFR-1 budget on the same MovieLens-1M reference workload (NFR-3).*

### 2.2 Scalability Target

- **NFR-3 — Reference workload.** The system must be designed and provisioned to operate against the **MovieLens 1M** dataset scale — on the order of **~1,000,000 ratings, ~6,000 users, ~4,000 movies**, plus the associated tag and genome (tag-relevance) data. This dataset scale is the single reference workload against which all graph schema, unique-constraint, indexing, and traversal-performance decisions (including NFR-1 and NFR-2) must be validated. No downstream section may assume a smaller working set when reasoning about performance.

### 2.3 Neo4j Container Resource Configuration

- **NFR-4 — Neo4j memory provisioning.** The Docker Compose orchestration must provision the Neo4j service with explicit, sufficient memory settings to sustain the §2.2 reference workload and the §2.1 latency budget. As the baseline configuration target, the Neo4j container must be configured with at minimum:
  - **Heap memory:** initial heap size and maximum heap size both set to approximately **2G** (`server.memory.heap.initial_size` ≈ 2G, `server.memory.heap.max_size` ≈ 2G).
  - **Page cache:** page cache size set to approximately **2G** (`server.memory.pagecache.size` ≈ 2G), sized to hold the working graph (nodes, relationships, and properties) for the MovieLens 1M dataset in memory.
  - **Container memory headroom:** the Neo4j container's total memory limit must accommodate heap + page cache plus operating headroom — a baseline target of at least **5G** total container memory (≈4G for heap + page cache and ≈1G headroom).
- **NFR-5 — GDS plugin enabled.** The Neo4j service provisioned by Docker Compose must have the **Neo4j Graph Data Science (GDS) plugin installed and enabled** at container startup, since the collaborative-filtering similarity computations (NFR-1, NFR-2) depend on it.

### 2.4 Security Posture (Developer-Accepted Trade-Off)

- **NFR-6 — Passwordless dev/demo auth, no identity guarantee.** The application's login is passwordless and username-only by deliberate developer decision. The system performs **no authentication of identity**: any well-formed username is accepted and immediately granted a JWT session for that username (the user is auto-provisioned if new). This provides no protection of one user's data from another. It is an explicit, developer-accepted trade-off acceptable **ONLY for local development and demo** and **MUST NOT** be deployed to production, staging, or any publicly accessible environment. Downstream design and orchestration sections must not silently "harden" this into credential-based auth, nor present it as secure; they must carry this caveat forward verbatim in intent.

### 2.5 Constraints on Downstream Design Sections

- **Non-functional requirements are mandatory.** Every NFR in §2.1–§2.4 must be addressed by at least one downstream section: the data model / graph schema and API design must demonstrate how NFR-1 and NFR-2 are met against the NFR-3 workload; the deployment / orchestration design must specify the Docker Compose Neo4j configuration satisfying NFR-4 and NFR-5; and the authentication design must implement the NFR-6 passwordless username-only model and carry its security caveat forward.
- **No relaxation of budgets.** No downstream section may weaken the 500 ms p95 budget, reduce the reference workload below MovieLens 1M scale, or omit the GDS plugin or the baseline memory configuration.
