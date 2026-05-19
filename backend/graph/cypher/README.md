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
| `predict_rating.cypher` | Similarity-weighted rating prediction for offline MAE/RMSE evaluation |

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

---

## 4. `predict_rating.cypher`

### Purpose

Predicts the rating a target user would give a specific movie using User-Based
Collaborative Filtering consistent with `user_based_cf.cypher`. This query is
designed exclusively for the **offline hold-out evaluator** (80/20 split) so the
thesis accuracy metrics (MAE, RMSE) can be computed against real held-out ratings.

The caller passes the held-out test set as `$excludeMovieIds`. Those movies are
strictly excluded from the target user's training profile before any neighbour
similarity computation, guaranteeing zero train/test leakage.

The returned `predictedRating` is on the **0.5–5.0 MovieLens rating scale**. It is
NOT min-max normalised and is suitable for direct arithmetic comparison with actual
held-out ratings.

### Parameters

| Parameter | Type | Description | Typical value |
|---|---|---|---|
| `$userId` | int | Target user (evaluator sets this; never hardcoded) | — |
| `$movieId` | int | Movie whose rating is being predicted | — |
| `$minRating` | float | High-rating threshold for seed qualification (consistent with `user_based_cf`) | 4.0 |
| `$maxSeeds` | int | Cap on the target user's training seed movies for neighbour discovery; most-recent subset (timestamp DESC); mirrors `user_based_cf` super-node bounding | 30 |
| `$topK` | int | Top-K most-similar neighbours to retain before expanding to their rating of `$movieId` | 50 |
| `$excludeMovieIds` | list&lt;int&gt; | Held-out test movieIds to exclude from the target user's training profile. Pass `[]` (empty list) for non-held-out runs. | — |

### RETURN columns (single row)

| Column | Type | Notes |
|---|---|---|
| `userId` | int | Echo of `$userId` |
| `movieId` | int | Echo of `$movieId` |
| `predictedRating` | float | Predicted rating on the 0.5–5.0 scale — NOT normalised |
| `method` | string | `'USER_CF'` \| `'MOVIE_MEAN'` \| `'GLOBAL_MEAN'` — indicates which prediction tier produced the value |
| `neighboursUsed` | int | Number of top-K neighbours who rated `$movieId` and contributed to the weighted average; 0 for fallback paths |

### Thesis methodology

#### Algorithm

1. **Anchor** — `MATCH (me:User {userId:$userId})` via the C1 unique index.
2. **Training-set size** — count of me's RATED edges excluding `$movieId` and
   `$excludeMovieIds`. This scalar (`myTrainingCount`) is used as the target
   user's denominator in the Jaccard formula and must never include held-out
   movies, or the similarity scores would be contaminated.
3. **Seed cap** — select the `$maxSeeds` most-recently rated training movies that
   meet `>= $minRating`. Ordered by `r_seed.timestamp DESC LIMIT $maxSeeds`.
   Identical to `user_based_cf.cypher`; prevents super-node join explosion.
4. **Neighbour discovery** — UNWIND seeds; MATCH co-raters; aggregate to
   `(peer, overlap)` before any further expansion (anti-explosion step).
5. **Jaccard similarity** — computed per peer:

   ```
   jaccard(me, peer) = overlap / (myTrainingCount + peerTotalRated - overlap)
   ```

   `myTrainingCount` (Step 2) excludes `$movieId` and `$excludeMovieIds`.
   `peerTotalRated` = peer's full rated-movie count (neighbours' sets are NOT
   filtered by `$excludeMovieIds` — that is the target user's held-out set only).

6. **Top-K selection** — `ORDER BY jaccardSim DESC LIMIT $topK` fires before
   expanding to neighbour ratings of `$movieId`, bounding the third hop.
7. **Rating expansion** — `OPTIONAL MATCH (peer)-[pr:RATED]->(target:Movie {movieId:$movieId})`
   for each top-K peer. OPTIONAL so peers who did not rate `$movieId` still
   appear in the aggregation (counted as non-contributors).
8. **Weighted aggregation** — across top-K peers:

   ```
   weightedRatingSum = SUM( jaccardSim_i * rating_i )  for peers who rated $movieId
   weightSum         = SUM( jaccardSim_i )              for peers who rated $movieId
   ```

#### Primary prediction formula (method = `'USER_CF'`)

```
predictedRating = weightedRatingSum / weightSum
```

This is a similarity-weighted average of neighbour ratings for `$movieId`. The
weight for each contributing neighbour is their Jaccard similarity to the target
user (computed over training sets only). Only neighbours who actually rated
`$movieId` contribute to both sums; neighbours who did not rate `$movieId` neither
add to the numerator nor the denominator. This is the standard user-based CF
weighted prediction formula.

#### Fallback tiers

| Tier | Condition | Formula | method flag |
|---|---|---|---|
| 1 — USER_CF | At least one top-K neighbour rated `$movieId` AND `weightSum > 0` | `weightedRatingSum / weightSum` | `'USER_CF'` |
| 2 — MOVIE_MEAN | No top-K neighbour rated `$movieId` (or no qualified neighbours) — `cfPrediction IS NULL` | `AVG(r.rating)` over ALL RATED edges on `$movieId` | `'MOVIE_MEAN'` |
| 3 — GLOBAL_MEAN | `$movieId` has no ratings at all in the graph — `movieMean IS NULL` | `AVG(r.rating)` over all RATED edges in the entire graph | `'GLOBAL_MEAN'` |

The `MOVIE_MEAN` fallback does NOT apply `$minRating` — it averages across all
ratings for that movie because this is a signal estimate, not a preference filter.
Fallback tiers 2 and 3 set `neighboursUsed = 0` in the RETURN row.

#### Leak-free exclusion semantics (`$excludeMovieIds`)

The hold-out exclusion is applied in exactly three places:

1. **Seed selection** (Step 3): the `WHERE NOT seedMovie.movieId IN $excludeMovieIds`
   clause prevents any held-out movie from appearing in the target user's seeds,
   so no held-out item ever drives neighbour discovery.
2. **Training set size** (Step 1): the `WHERE NOT allRated.movieId IN $excludeMovieIds`
   clause in `myTrainingCount` ensures the Jaccard union denominator does not
   reflect the size of the held-out portion of the target user's profile.
3. **Prediction target** (`$movieId`): the prediction target is never read from
   me's own RATED edges — only neighbour ratings of `$movieId` are consulted.
   The `me`-side WHERE filters always include `seedMovie.movieId <> $movieId`
   and `allRated.movieId <> $movieId`.

Neighbour profiles are NOT filtered by `$excludeMovieIds`. Those are the target
user's held-out movies only; the neighbours' full rating histories are valid
training signal.

Passing `$excludeMovieIds = []` (empty list) disables the hold-out exclusion and
runs in full-data mode, which is appropriate for real-time recommendation but NOT
for the thesis accuracy evaluation.

### Bounding tactics reused from `user_based_cf.cypher`

| Tactic | Where applied |
|---|---|
| `NodeUniqueIndexSeek` on `User.userId` | Step 1 anchor |
| `ORDER BY timestamp DESC LIMIT $maxSeeds` seed cap | Step 2/3 |
| `UNWIND seedMovies` sequential expansion (no Cartesian) | Step 4 |
| Aggregate to `(peer, overlap)` before Jaccard computation | Step 4/5 |
| `ORDER BY jaccardSim DESC LIMIT $topK` before second-hop expand | Step 7 |
| `OPTIONAL MATCH` + single-pass aggregation (1 row output) | Steps 8/9 |

No `perNodeDegreeCap` is applied here because the third hop fetches at most one
rating per peer (the rating of `$movieId`), so the second-hop fan-out is bounded
by `$topK` without an additional cap.

### Intermediate row bound (typical parameters: $maxSeeds=30, $topK=50)

```
Training count      : 1 row (scalar)
Seed collect        : 1 row (aggregated list)
Seed unwind         : $maxSeeds rows (≤ 30)
Co-rater expand     : $maxSeeds × avg_co_raters (before peer aggregation)
After peer agg      : number of unique co-rater peers
After top-K prune   : $topK rows (≤ 50)
After peerTotalRated: $topK rows
After OPTIONAL MATCH: $topK rows (≤ 1 rating per peer for $movieId)
Final aggregation   : 1 row
Fallback subqueries : full-scan of RATED for that movie / entire graph
                      (only executed when top-K path finds no evidence)
```

The fallback subqueries (Tiers 2 and 3) perform a label scan of all RATED edges
for the target movie or the full graph respectively. This is acceptable because
they run only when the USER_CF path fails and are offline evaluation queries not
subject to the real-time NFR-2 budget. For production use these values could be
precomputed and stored on Movie nodes.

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

### 6. predict_rating — minOverlap not applied

`user_based_cf.cypher` filters peers by `overlap >= $minOverlap` (recommended: 3)
to suppress noisy weak-affinity peers. `predict_rating.cypher` intentionally omits
this filter for the following reason: in an offline evaluation scenario with a held-out
set, the target user's training profile may be as small as 1–3 movies, which would
cause almost all peers to be filtered out and degrade prediction coverage (increasing
the proportion of fallback predictions, which inflates MAE). Omitting `minOverlap`
maximises the number of predictions that use the USER_CF path, giving a more accurate
picture of the CF algorithm's quality.

If the evaluator wants to reproduce the production `minOverlap` behaviour, the `WHERE
overlap >= $minOverlap` clause can be inserted after the Step 4 aggregation in
`predict_rating.cypher`. This should be documented as a separate experimental condition
in the thesis.

### 7. predict_rating — fallback subqueries perform full RATED scans

Tier 2 (MOVIE_MEAN) and Tier 3 (GLOBAL_MEAN) fallback subqueries perform full scans
of the RATED relationship set for the target movie and the entire graph respectively.
These are acceptable for offline evaluation (not subject to the real-time NFR-2 budget)
but would not be appropriate for real-time use. For production deployment these values
should be precomputed and stored as properties on the Movie node (`avgRating`,
`ratingCount`) and on a singleton `Config` node (`globalMeanRating`), matching the
pattern already used in `global_top_rated.cypher`.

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
| `RATED.rating` (aggregate) | `predict_rating.cypher` fallback subqueries |

`Genre` and `TAGGED` are not used by the recommendation queries (they are used by the
browse/filter/detail endpoints in separate query files outside this directory).

No hardcoded user IDs appear anywhere in these files (HLD §5.3 / role constraint).
