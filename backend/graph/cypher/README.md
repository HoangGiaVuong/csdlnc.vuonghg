# Cypher Query Layer — Recommendation Algorithms

This directory contains the three optimised Cypher query files that implement the
recommendation algorithm layer for the Graph Service (HLD Stage 3). They are executed
by the Python Graph Service via the official Neo4j driver. No Python, Django, or driver
code lives here.

---

## Files

| File | Purpose |
|---|---|
| `user_based_cf.cypher` | User-based collaborative filtering (friend-of-friend, Jaccard similarity) |
| `global_top_rated.cypher` | Cold-start fallback — globally top-rated movies (Bayesian average) |
| `item_based_cf.cypher` | Item-based collaborative filtering (shared-rater + tag-genome cosine) |

---

## 1. `user_based_cf.cypher`

### Purpose

Finds users with similar taste to the authenticated user (via Jaccard similarity over
rated-movie sets), then recommends highly-rated movies from those peers that the user
has not yet seen.

### Parameters

| Parameter | Type | Description | Recommended value |
|---|---|---|---|
| `$userId` | int | Authenticated user — always from JWT, never from request body (HLD §5.3) | — |
| `$minRating` | float | Minimum rating to treat a movie as "liked" by a user (surfaced in XAI as `supportingRatingThreshold`) | 4.0 |
| `$minOverlap` | int | Minimum co-rated movies for a peer to be considered (filters noise peers) | 3 |
| `$topK` | int | Max peers to retain after Jaccard ranking, before expanding to candidates (prevents join explosion) | 50 |
| `$limit` | int | Max recommendations to return; must not exceed 100 (HLD §4.2) | 20 |
| `$maxSeeds` | int | Max high-rated movies from the user selected as seeds for peer discovery, capped to the most-recently rated subset. Prevents super-node join explosion for users with large rating histories (e.g. 506 ratings). Applied **before** any co-rater expansion. | 30 |
| `$perNodeDegreeCap` | int | Global safety cap applied after the second-hop (`peer → candidate`) expansion. Total intermediate rows are limited to `$topK × $perNodeDegreeCap` before aggregation. Does not change ranking semantics because aggregation immediately follows. Protects against memory blowup when the top-K peers are themselves heavy raters. | 200 |

### RETURN columns

| Column | Type | Notes |
|---|---|---|
| `movieId` | int | Candidate movie identifier |
| `title` | string | Movie title |
| `year` | int | Release year |
| `similarityScore` | float 0.0–1.0 | Normalized Jaccard-weighted endorsement score |
| `neighbourCount` | int | Distinct peers who endorsed this candidate |
| `recType` | string | Always `'USER_BASED'` |
| `similaritySignal` | string | Always `'JACCARD'` |
| `supportingRatingThreshold` | float | Echo of `$minRating` (e.g. 4.0) |
| `sourceMovie` | null | Always null for user-based (not applicable) |

The XAI payload fields (`recType`, `neighbourCount`, `similaritySignal`,
`similarityScore`, `supportingRatingThreshold`, `sourceMovie`) map directly to
HLD §4.5. The Graph Service assembles the nested `explanation` dict from these flat
columns.

### Similarity formula

```
jaccard(me, peer) = overlap / (myTotalRated + peerTotalRated - overlap)
```

where `overlap` = count of movies both users rated >= `$minRating`.

### Score per candidate

```
rawScore(candidate) = sum of jaccardSim over all endorsing peers
```

### Normalization

Min-max over the full candidate set returned by the traversal:

```
normScore = (rawScore - min) / (max - min)
```

When all rawScores are equal (single candidate or all tied), `normScore = 0.0`.

### Performance tactics

- Opens with `NodeUniqueIndexSeek` on `User.userId` (constraint C1 — O(1)).
- **Seed cap (new):** selects only the `$maxSeeds` most-recently high-rated movies
  `ORDER BY r_seed.timestamp DESC LIMIT $maxSeeds` **before** expanding to co-raters.
  This is the primary fix for the memory blowup: a user with 506 ratings was previously
  expanding all 506 movies to co-raters before any aggregation; now at most 30 seeds are
  expanded.
- Peer discovery uses `UNWIND seedMovies AS sharedMovie` (not a multi-hop `MATCH`)
  so seed-to-co-rater expansion runs over the bounded seed list, not all rated movies.
- Aggregation to `(peer, overlap)` before any second-hop expansion — anti-explosion step.
- `ORDER BY jaccardSim DESC LIMIT $topK` applied before expanding to candidates —
  bounds second-hop fan-out to K peers maximum.
- **Degree cap (new):** `LIMIT ($topK * $perNodeDegreeCap)` applied immediately after
  the second hop, before aggregation. Bounds total intermediate rows to
  `$topK × $perNodeDegreeCap` (e.g. 50 × 200 = 10 000) regardless of peer rating volume.
- Second-hop scoped to `pr2.rating >= $minRating` only.
- Seen-item exclusion via `NOT candidate.movieId IN myRatedIds` (set collected once).
- XAI fields assembled in the same traversal — single round trip (NFR-1).

---

## 2. `global_top_rated.cypher`

### Purpose

Cold-start fallback query. Returns globally highest-quality movies by Bayesian average
rating, excluding movies the user has already rated. Contains two separate query blocks:

- **Query A** (`ratedCount` probe): cheap rating-count lookup the service uses to
  decide whether to invoke the cold-start path (business rule: `< 5` ratings triggers
  the fallback — service layer decision, not in this file).
- **Query B** (Global Top Rated): the fallback ranking query itself.

### Parameters — Query A

| Parameter | Type | Description |
|---|---|---|
| `$userId` | int | Authenticated user |

### RETURN columns — Query A

| Column | Type | Notes |
|---|---|---|
| `ratedCount` | int | Number of `RATED` relationships for this user |

### Parameters — Query B

| Parameter | Type | Description | Recommended value |
|---|---|---|---|
| `$userId` | int | Authenticated user (for seen-item exclusion) | — |
| `$minRatingCount` | int | Minimum ratings a movie must have to qualify (noise suppression) | 50 |
| `$limit` | int | Max recommendations to return; must not exceed 100 | 20 |

### RETURN columns — Query B

| Column | Type | Notes |
|---|---|---|
| `movieId` | int | Movie identifier |
| `title` | string | Movie title |
| `year` | int | Release year |
| `avgRating` | float | Raw average rating for context |
| `ratingCount` | int | Total number of ratings |
| `similarityScore` | float 0.0–1.0 | Normalized Bayesian score |
| `recType` | string | Always `'GLOBAL_TOP_RATED'` |
| `similaritySignal` | string | Always `'AGGREGATE_RATING'` |
| `neighbourCount` | null | Always null |
| `sourceMovie` | null | Always null |
| `supportingRatingThreshold` | null | Always null |

### Scoring formula

Bayesian average — blends movie average with global mean, weighted by volume:

```
bayesianScore = (avgRating * ratingCount + globalMean * 50.0)
                / (ratingCount + 50.0)
```

The constant `50.0` is the "virtual vote count" (confidence weight). A movie with
few ratings is pulled toward the global mean; a movie with many ratings converges to
its true average. The Graph Service SHOULD expose this constant as a configuration
value (`$minRatingCount` is the filter threshold — the Bayesian smoothing constant
`50.0` is currently hardcoded; see Scoring Ambiguities section below).

### Normalization

Min-max over the qualifying pool (movies with >= `$minRatingCount` ratings):

```
normScore = (bayesianScore - min) / (max - min)
```

### Performance tactics

- `NodeUniqueIndexSeek` on `User.userId` (C1) for seen-item set collection.
- Aggregation (`count`, `avg`) at the Movie level before collecting — no Cartesian
  expansion.
- `WHERE ratingCount >= $minRatingCount` filters low-volume movies before scoring.
- Global mean derived in the same pass from the qualifying pool — no second query.
- Single round trip including XAI (NFR-1).

---

## 3. `item_based_cf.cypher`

### Purpose

Finds movies similar to the user's highly-rated (seed) movies. Similarity is computed
from two signals: structural co-occurrence (shared-rater overlap) and content affinity
(tag-genome cosine similarity over shared genome tags). Excludes movies the user has
already rated.

### Parameters

| Parameter | Type | Description | Recommended value |
|---|---|---|---|
| `$userId` | int | Authenticated user (C1 anchor + seen-item exclusion) | — |
| `$minRating` | float | High-rating threshold for seed selection and co-rater qualification | 4.0 |
| `$topSeeds` | int | Max seed movies to expand from (super-node cap) | 20 |
| `$topK` | int | Max candidates to retain per seed before combining | 100 |
| `$limit` | int | Max recommendations to return; must not exceed 100 | 20 |
| `$perSeedCoRaterCap` | int | Maximum `(coRater, candidate)` rows kept **per seed** immediately after the Step 3 co-rater/candidate MATCH+WHERE and **before** the `count(DISTINCT coRater)` aggregation. Rows are ordered by `c2.rating DESC` so the highest-quality co-rater signals are retained when the cap fires. Prevents the intermediate row explosion caused by popular seed movies with thousands of co-raters (e.g. 20 seeds × uncapped co-raters → millions of pre-aggregation rows → MemoryPoolOutOfMemoryError). Maximum pre-aggregation rows = `$topSeeds × $perSeedCoRaterCap` = 20 × 500 = 10 000. | 500 |

### RETURN columns

| Column | Type | Notes |
|---|---|---|
| `movieId` | int | Candidate movie identifier |
| `title` | string | Movie title |
| `year` | int | Release year |
| `similarityScore` | float 0.0–1.0 | Normalized combined similarity score |
| `recType` | string | Always `'ITEM_BASED'` |
| `similaritySignal` | string | `'TAG_GENOME_OVERLAP'` or `'SHARED_RATER'` |
| `sourceMovie` | map `{movieId: int, title: string}` | The seed movie that best explains the recommendation |
| `neighbourCount` | null | Always null (not applicable for item-based) |
| `supportingRatingThreshold` | float | Echo of `$minRating` |

The `sourceMovie` map is the nested object required by HLD §4.5.

### Similarity formulas

**Signal A — Shared-Rater Overlap:**

```
sharedRaterScore(seed, candidate)
  = count(users who rated both seed AND candidate >= $minRating)
```

**Signal B — Tag-Genome Cosine (shared-tag approximation):**

```
tagSim(seed, candidate)
  = dot(relevance_seed, relevance_candidate)
    / (||relevance_seed|| * ||relevance_candidate||)
```

Only genome tags shared by both seed and candidate contribute (inner-join on
`GenomeTag` node). This is a sparse approximation of full cosine — see Scoring
Ambiguities below.

**Combined score:**

```
combined = 0.6 * sharedRaterNorm + 0.4 * tagSim
```

where `sharedRaterNorm` is min-max normalized Signal A; `tagSim` is inherently [0,1].

**Signal selection for XAI:** `similaritySignal = 'TAG_GENOME_OVERLAP'` when
`tagSim > sharedRaterNorm`; otherwise `'SHARED_RATER'`.

**Multi-seed deduplication:** when the same candidate is reachable from multiple seeds,
the seed producing the highest `combined` score is chosen as `sourceMovie`.

### Normalization

Final min-max over all candidates after multi-seed deduplication:

```
normScore = (combined - min) / (max - min)
```

### Performance tactics

- Opens with `NodeUniqueIndexSeek` on `User.userId` (C1).
- Seed set capped to `$topSeeds` most-recently rated movies — bounds first-hop
  expansion.
- **Per-seed co-rater cap (new):** immediately after the Step 3 co-rater/candidate
  MATCH+WHERE, `ORDER BY c2.rating DESC LIMIT $perSeedCoRaterCap` caps intermediate
  rows **before** `count(DISTINCT coRater)`. This is the fix for the MemoryPoolOutOfMemoryError:
  without this cap a popular seed with thousands of co-raters × their candidates
  produces millions of pre-aggregation rows; with the cap, rows are bounded to
  `$perSeedCoRaterCap` per seed = 500 max.
- Co-rater traversal aggregated to `(seed, candidate, sharedRaterCount)` before
  tag-genome join — prevents join explosion in the co-rater dimension.
- Per-seed candidate list pruned to `$topK` by `sharedRaterCount` before tag-genome
  expansion.
- Tag-genome join restricted to shared tags only (inner join on `GenomeTag` node) —
  avoids materialising full 1128-dimensional genome vectors.
- Seen-item exclusion via `NOT candidate.movieId IN seenIds` (set collected once).
- Single round trip including XAI (NFR-1).

---

## Scoring Ambiguities (explicitly surfaced)

The following items are ambiguous in the HLD/PRD and are resolved here with the
reasoning stated. The Graph Service step should confirm or override these choices.

### 1. Item-based CF signal combination weights (wA, wB)

HLD §6.5 states the two item-based signals are "combined" but gives no weights.
This implementation uses `wA = 0.6` (shared-rater) and `wB = 0.4` (tag-genome),
placing slightly higher weight on the structural co-occurrence signal (which is more
stable at MovieLens-1M scale) and lower weight on content affinity (sparser for
movies with few genome tag scores). These constants SHOULD be promoted to
configurable parameters (`$weightSharedRater`, `$weightTagGenome`) in the Graph
Service so the product team can tune them without editing Cypher.

### 2. Bayesian smoothing constant in global_top_rated

The Bayesian average formula contains a smoothing constant (here `50.0`) representing
a "virtual vote count". HLD/PRD do not specify a value. The value `50.0` is a
conventional choice (equal to the `$minRatingCount` filter threshold default) and
ensures movies with fewer than 50 ratings are substantially pulled toward the global
mean. This constant SHOULD be a named configuration value in the Graph Service rather
than a literal in the query.

### 3. Tag-genome cosine approximation vs full cosine

HLD §6.5 specifies "Cosine over genome-relevance vectors" but a full cosine over all
1128 genome tags would require materialising complete relevance vectors per movie pair
on-demand — incompatible with the 500 ms NFR-2 budget at 1M scale. This implementation
uses a shared-tag inner-join approximation (only genome tags present on both seed and
candidate contribute). For movies with rich genome coverage the approximation is
accurate; for movies with few genome scores, Signal A (shared-rater) dominates, which
is appropriate. GDS `gds.nodeSimilarity` with `similarityMetric: 'COSINE'` on the
`HAS_GENOME_TAG` bipartite subgraph is the alternative for offline precomputation,
but that would require persisted `SIMILAR_TO` relationships (per-request precompute
is prohibited by NFR-2).

### 4. User-based CF similarity metric choice

HLD §6.5 lists both Jaccard and Cosine as options ("Jaccard over rated-movie sets
and/or Cosine over shared rating vectors"). This implementation uses Jaccard because:
(a) Jaccard is computed in a single aggregation step without materialising rating
vectors; (b) at MovieLens-1M with ~1M ratings across ~6K users the Jaccard computation
stays within NFR-2 at $topK=50. The `similaritySignal` XAI field is hardcoded to
`'JACCARD'`. If Cosine is preferred, the Graph Service step should either use GDS
`gds.knn.stream` with `nodeProperties: ['ratingVector']` (requires precomputed vectors
— not strictly on-demand) or replace the Jaccard formula with a rating-weighted
inner product, and update `similaritySignal` to `'COSINE'`.

### 5. Cold-start routing decision (<5 ratings)

HLD §6.5 and PRD Feature 11 state that users with fewer than 5 ratings receive the
Global Top Rated fallback. This decision is a SERVICE-LAYER business rule — not
implemented in these Cypher files. `global_top_rated.cypher` Query A provides the
rating-count probe the service needs to make the decision. The service MUST call
Query A first, compare `ratedCount` to the threshold (5), and route accordingly.

---

## Graph Model Conformance

All queries conform to the HLD §2 graph model:

| Label/Type | Used in |
|---|---|
| `User {userId}` | All queries — C1 anchor |
| `Movie {movieId, title, year}` | All queries |
| `GenomeTag {tagId}` | `item_based_cf.cypher` |
| `RATED {rating, timestamp}` | All queries |
| `HAS_GENOME_TAG {relevance}` | `item_based_cf.cypher` |

`Genre` and `TAGGED` are not used by the recommendation queries (they are used by the
browse/filter/detail endpoints in separate query files outside this directory).

No hardcoded user IDs appear anywhere in these files (HLD §5.3 / role constraint).
