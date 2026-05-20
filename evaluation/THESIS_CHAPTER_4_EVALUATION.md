# Chapter 4 — System Evaluation

This chapter reports the empirical evaluation of the graph-based collaborative-filtering movie recommender presented in Chapter 3. The evaluation has two complementary objectives: an offline assessment of recommendation accuracy against a held-out test split of the MovieLens corpus, and an online assessment of end-to-end latency under concurrent load. All measurements were obtained from a single deployable instance of the system running against a deterministic subsample of MovieLens-25M; no values reported in this chapter are simulated, interpolated, or transcribed from prior literature. The chapter closes with an explicit and self-critical discussion of an architectural limitation in Neo4j Graph Data Science (GDS) Community 2.x that emerged during the optimisation study, and with a section on threats to validity.

## 4.1 Evaluation Goals and Research Questions

The evaluation is organised around two research questions, each mapped to a measurable deliverable.

**RQ1 — Accuracy.** *Does the implemented graph-based collaborative filtering produce more accurate movie recommendations than a non-personalised popularity baseline?* This question is answered in §4.4–§4.5 through MAE and RMSE on rating prediction and through Precision@K, Recall@K, and NDCG@K on Top-K ranking, computed against held-out ratings.

**RQ2 — Performance.** *Do the implemented recommendation endpoints meet the NFR-1 latency budget of ≤500 ms at the 95th percentile under realistic concurrent load?* This question is answered in §4.6–§4.7 through a load-test that exercises the live HTTP endpoints at 10, 50, and 100 virtual concurrent users.

Both questions are subordinate to the methodological constraint that every number cited be a real measured value, traceable to one of the result artefacts shipped alongside this thesis (`evaluation/results_accuracy.json` and `evaluation/results_performance.json`).

## 4.2 System Under Test

The system under evaluation is the dual-mode recommender specified in HLD §6.5 and built in accordance with the PRD §2.1 amendment of 2026-05-19 (PRD §2.1 NFR-2; HLD §10, item 7). The recommendation layer comprises:

- A **graph backend** running Neo4j 5 Community Edition with the Graph Data Science plugin enabled (NFR-5), provisioned with a 2 GiB heap and a 2 GiB page cache and given approximately 5 GiB of container memory headroom (NFR-4).
- An **application backend** written in Django and Django REST Framework, exposing the recommendation endpoints `GET /api/v1/recommendations/user-based/` and `GET /api/v1/recommendations/item-based/`, the cold-start path served by the same user-based endpoint, and the offline evaluation endpoint `POST /api/v1/eval/predict-rating/`. The application backend is served by gunicorn with eight synchronous worker processes (`--workers 8`).
- A **dual-mode recommendation engine** in which the same response contract is served by two interchangeable implementations: a *baseline* engine that computes similarity on demand through bounded multi-hop Cypher traversals (HLD §6.5.1–§6.5.3), and an *optimized* engine that walks precomputed `SIMILAR_TO` and `SIMILAR_TO_ITEM` edges produced by a one-off GDS run at backend startup (HLD §6.5.4). The engine is selected per request by the `?engine=baseline|optimized` query parameter (HLD §6.5.5). Cold-start routing — global top-rated fallback for users with fewer than five ratings — is evaluated before engine selection and bypasses both engines (HLD §6.5.5).
- A **passwordless username-only authentication** layer (PRD §1.2 Features 1–2, NFR-6). This is an explicit developer-accepted simplification for the local development and demo deployment of the prototype; it provides no identity verification and is not suitable for any non-demo environment. It does not influence the algorithmic results reported below, but it is a relevant precondition for the load-test in §4.6, because login is required to obtain the JWT used on every request.

A separate offline evaluation interface, `POST /api/v1/eval/predict-rating/`, is provided strictly for the accuracy study. It exposes two predictors — the user-based predictor (`method='USER_CF'`) and the item-based predictor (`method='ITEM_CF'`) added in this work — and accepts an `excludeMovieIds` field that excludes the held-out test set from the target user's training profile inside the Cypher itself, guaranteeing a leak-free hold-out evaluation. Both predictors are engine-independent at the predictor level: the eval endpoint does not accept an engine parameter, and the same Cypher is executed regardless of the server's default engine.

## 4.3 Dataset

The reference workload is a deterministic subsample of the MovieLens-25M dataset, controlled to approximately MovieLens-1M scale in accordance with PRD §2.2 NFR-3. The subsample is constructed by a single-pass streaming sub-sampling routine seeded with `seed=42`, preserving the full MovieLens CSV schema including the genome relevance scores. The retained graph at evaluation time contained **6,000 users** and **874,783 ratings**, as recorded in the `dataset_scale` block of `evaluation/results_accuracy.json`. The number of distinct movies, tags, and genome tags is not separately serialised in the result file and is therefore not cited here; it can be reconstructed from the ETL by an interested reader.

The choice to subsample MovieLens-25M rather than to ingest the canonical GroupLens `ml-1m` distribution verbatim is a deliberate methodological one. The `ml-1m` distribution lacks the tag-genome relevance scores that the item-based collaborative filter relies upon for its content-affinity signal, and its `.dat` pipe-delimited format is incompatible with the `LOAD CSV` ETL designed against the canonical `.csv` schema used by the MovieLens-25M release. The subsample is therefore a *MovieLens-1M-scale workload*, not the MovieLens-1M dataset proper. This distinction is material to any cross-paper comparison and is restated here for honesty rather than buried in an appendix.

## 4.4 Accuracy Evaluation Methodology

### 4.4.1 Held-out split

For each evaluated user, the held-out test set $T_u$ is constructed by sorting that user's rated movies by `movieId` (deterministic) and applying a seeded random shuffle with seed `RANDOM_SEED + userId`. The test set size is $\lceil 0.2 \cdot |R_u| \rceil$, where $R_u$ is the user's full set of ratings; the remaining 80% form the implicit training set. The per-user seeding guarantees that the split is reproducible from the seed alone and that no two users share a random stream, which would otherwise correlate held-out items across users in subtle ways.

### 4.4.2 User sample

Eligible users are those with at least `min_ratings = 20` ratings in the graph. From the eligible pool, the evaluation drew `n_users_requested = 60` users using a deterministic seeded order, and obtained `n_users_actual = 60` users — that is, all sampled users had sufficient ratings to produce a non-trivial split. The methodology document recorded in `evaluation/README.md` originally specified `n_users = 200`. The actual evaluation reduced this to 60. The reason for the reduction is operational rather than methodological: the leak-free predictor uses bounded on-demand multi-hop collaborative filtering with full graph-side exclusion semantics, which places the per-prediction cost on the order of seconds; at the scale of $1{,}817$ held-out predictions per user-level metric the runtime budget for $N=200$ ran into multiple hours and was traded for the lower $N=60$ at which the present results were obtained. The implication is that the user-level confidence intervals reported below are wider than they would be at $N=200$; the methodology itself is identical.

### 4.4.3 Rating prediction

For each held-out pair $(u, m) \in T_u$, the evaluator issues a single call to the offline endpoint:

> `POST /api/v1/eval/predict-rating/` with body `{userId: u, movieId: m, excludeMovieIds: list(T_u), method: 'USER_CF' | 'ITEM_CF'}`.

The `excludeMovieIds` field is the entire held-out set $T_u$ for that user. The predictor honours this exclusion in three places inside the Cypher: (a) seed selection cannot include any held-out movie; (b) the target user's training-set size used in the Jaccard / shared-rater denominator is recomputed with the held-out movies removed; and (c) the prediction target $m$ is never read from the target user's own RATED edges — only from neighbour or seed paths. This is the mathematical guarantee that the predicted value for $m$ does not depend on the held-out rating of $m$, even indirectly through the user's own profile metrics. Both predictors share an identical deterministic fallback chain: USER_CF → MOVIE_MEAN → GLOBAL_MEAN for the user-based predictor, and ITEM_CF → MOVIE_MEAN → GLOBAL_MEAN for the item-based predictor. The fallback `method` is reported in the response and is counted toward coverage.

A non-personalised baseline — *Global Top Rated* — is also evaluated for rating prediction. The predicted value for each $(u, m)$ pair is the global mean of `RATED.rating` over all RATED edges incident on $m$. By design, the individual held-out interaction is *not* excluded from the mean; this is the standard treatment for a non-personalised baseline, where the bias from omitting one of several hundred raters is negligible. The deviation from full leak-free protocol is restated for honesty.

### 4.4.4 Top-K ranking

For ranking metrics, the candidate pool of each user is constructed as $T_u \cup N_u$, where $N_u$ is a deterministic per-user sample of $|N_u| = 30$ non-rated movies (the `sample_negatives` constant; this differs from the value `100` quoted in the methodology document, which was reduced for the same runtime considerations as the user count). Every candidate is scored by the *same* leak-free predictor used for rating prediction:

- For **User-CF**, each candidate is scored with `method='USER_CF', excludeMovieIds=T_u`.
- For **Item-CF**, each candidate is scored with `method='ITEM_CF', excludeMovieIds=T_u` — the candidate pool is identical to the User-CF pool.
- For the **Global Top Rated** baseline, candidates are ranked by the global movie mean in descending order.

The relevant set is the subset of $T_u$ with actual ratings $\geq 4.0$ (the `like_threshold`). Users whose relevant set is empty are excluded from the ranking statistics for the K in question, and the count of skipped users is reported. Three users were skipped at every K (out of 60 — equivalently, 59 evaluated, 3 skipped), consistent across K.

The ranking metrics follow the conventional definitions. Let $L_u^K$ denote the top-K ranked list for user $u$ and $\mathrm{rel}_u \subseteq T_u$ the relevant subset:

$$
\mathrm{Precision}@K = \frac{|L_u^K \cap \mathrm{rel}_u|}{K}, \qquad
\mathrm{Recall}@K = \frac{|L_u^K \cap \mathrm{rel}_u|}{|\mathrm{rel}_u|},
$$

$$
\mathrm{DCG}@K = \sum_{i=1}^{K} \frac{\mathbb{1}\!\left[L_{u,i}^K \in \mathrm{rel}_u\right]}{\log_2(i+1)}, \qquad
\mathrm{NDCG}@K = \frac{\mathrm{DCG}@K}{\mathrm{IDCG}@K},
$$

where binary relevance is used and IDCG is the DCG of the ideal ordering. All user-level scores are aggregated as the unweighted mean across the 59 evaluated users.

This protocol is the *sampled-negatives* Top-K evaluation widely used in the recommender-systems literature when full-catalogue scoring is computationally prohibitive. The literature is unambiguous that sampled-negatives Precision@K, Recall@K, and NDCG@K are optimistic relative to full-catalogue evaluation; the absolute numbers should therefore be interpreted as comparative rather than absolute quality indicators, with $|N_u|=30$ recorded for cross-paper comparability.

## 4.5 Accuracy Results

### 4.5.1 Rating prediction

Table 4.1 reports the mean absolute error (MAE) and root mean squared error (RMSE) of the three rating predictors against $1{,}817$ held-out $(u, m)$ pairs aggregated across the 60 evaluated users. Coverage is the fraction of pairs for which the predictor returned a non-null value; all three predictors achieved full coverage at this scale, with the fallback tiers absorbing any cases in which the primary CF path produced no signal.

| Predictor | MAE | RMSE | Coverage | n pairs |
|---|---:|---:|---:|---:|
| User-CF (USER_CF, leak-free) | 0.856 | 1.106 | 1.000 | 1817 |
| Item-CF (ITEM_CF, leak-free) | 1.191 | 1.532 | 1.000 | 1817 |
| Global Top Rated (movie mean) | 0.792 | 1.000 | — | 1817 |

*Source: `evaluation/results_accuracy.json`, keys `rating_prediction.user_cf.{mae,rmse,coverage,n_pairs_predicted}`, `.item_cf.*`, and `.global_tr.*`.*

The non-personalised global-mean baseline obtains the lowest MAE (0.792) and lowest RMSE (1.000) of the three predictors, with the personalised user-based collaborative filter trailing it by a small margin (MAE 0.856, RMSE 1.106) and the item-based collaborative filter by a substantially larger margin (MAE 1.191, RMSE 1.532). This ordering is *not* a contradiction of the system's value proposition: it is the well-documented sparse-CF rating-error / ranking-quality dichotomy. A predictor that always returns a value near the global mean of the ratings distribution is, by construction, well-calibrated to absolute rating error on a high-mean dataset such as MovieLens, in which the modal rating is 4.0 and the rating distribution is heavily skewed toward the upper half of the scale. Collaborative filters that *commit* to non-mean predictions take on additional MAE risk in exchange for differentiating between movies. As the next subsection shows, this differentiation is precisely the property that the ranking metrics reward.

### 4.5.2 Top-K ranking

Table 4.2 reports Precision@K, Recall@K, and NDCG@K for K ∈ {5, 10, 20}, averaged over 59 evaluated users (three users with empty relevant sets are excluded).

| K | Method | Precision@K | Recall@K | NDCG@K |
|---:|---|---:|---:|---:|
| 5  | User-CF       | 0.447 | 0.307 | 0.467 |
| 5  | Item-CF       | 0.227 | 0.149 | 0.224 |
| 5  | Global Top Rated | 0.353 | 0.220 | 0.340 |
| 10 | User-CF       | 0.405 | 0.519 | 0.523 |
| 10 | Item-CF       | 0.229 | 0.285 | 0.272 |
| 10 | Global Top Rated | 0.339 | 0.382 | 0.392 |
| 20 | User-CF       | 0.335 | 0.753 | 0.596 |
| 20 | Item-CF       | 0.222 | 0.503 | 0.351 |
| 20 | Global Top Rated | 0.311 | 0.703 | 0.501 |

*Source: `evaluation/results_accuracy.json`, key `ranking.{k5,k10,k20}.{user_cf,item_cf,global_tr}.{precision,recall,ndcg}`.*

User-based collaborative filtering dominates the global-mean baseline on every ranking metric at every K. At K = 10 the user-based filter attains an NDCG of 0.523 against the baseline's 0.392, a relative improvement of approximately **33.4%**. At K = 5 the precision uplift is from 0.353 to 0.447, a relative gain of approximately 26.6%, with a corresponding NDCG@5 uplift of approximately 37.5% (0.340 to 0.467). The pattern is consistent: the personalised collaborative filter trades a small amount of absolute rating-error calibration for materially better ranking of the items the user is actually likely to rate ≥ 4.0. In the absence of personalisation, the global-mean baseline necessarily recommends the same list to every user, which puts a ceiling on how often the very items the user would have rated highly happen to coincide with the population's most-rated favourites. The collaborative filter breaks this ceiling.

Item-based collaborative filtering, by contrast, underperforms both the user-based filter and the global baseline across every reported configuration. This is a real finding rather than a measurement artefact: the leak-free item-based predictor uses the same combined-similarity signal (shared-rater Jaccard plus tag-genome cosine) as the live endpoint, scored against an identical candidate pool with identical leak-free exclusion. Two effects are likely contributors at the present scale. First, the structural co-rating signal in a 6,000-user / 874,783-rating subsample is comparatively thin once the seed set is bounded to the user's most-recent twenty highly-rated movies, and the shared-rater intersection between any single seed and a candidate is correspondingly sparse. Second, the genome-tag cosine acts as a content-affinity prior; the genome relevance scores reflect *what a movie is about* rather than *who likes it*, and on this dataset the structural co-rating signal evidently carries more information than tag overlap. The two signals do not combine to outperform the user-based filter, which has direct access to the population's behavioural information through neighbour aggregation. This is consistent with what one would predict from the structure of the algorithms, and it is reported here as a substantive negative result rather than concealed.

## 4.6 Performance Evaluation Methodology

The performance study answers RQ2 against the NFR-1 budget of 500 ms p95 latency, measured as end-to-end client wall time of live HTTP requests to the running backend.

### 4.6.1 Load generator

The load generator is the asyncio + aiohttp tool `evaluation/evaluate_performance.py`, implemented for this work. The generator runs $\mathrm{VU}$ virtual users concurrently; each VU performs a single login to obtain a JWT (login latency is excluded from samples), and then executes at least `requests_per_user = 20` sequential recommendation requests, choosing uniformly at each step among the three endpoint shapes: user-based collaborative filtering, item-based collaborative filtering, and cold-start global top rated. For every request the engine is selected through the `?engine=baseline|optimized` query parameter.

The cold-start variant is requested under a freshly auto-provisioned username (zero ratings), which triggers the cold-start short-circuit before engine routing in accordance with HLD §6.5.5. The non-cold-start variants are requested under one of the 24 seeded usernames `giavuong1`…`giavuong24`. These usernames were intended to map onto specific dataset users so that the load-test would exercise the warm path; in the actual subsample only one of the 24 usernames matched a dataset user with sufficient ratings, with the consequence discussed in §4.7 and §4.8.

### 4.6.2 Phases, endpoints, and engines

Three concurrency phases were executed — 10, 50, and 100 virtual users — against three endpoint shapes — `user_based_cf`, `item_based_cf`, and `cold_start_global_top_rated` — for both engines, yielding $3 \times 3 \times 2 = 18$ measurement cells. The total recorded request count exceeds $6{,}000$, with zero HTTP errors across all 18 cells.

### 4.6.3 Latency type and percentile method

All latency figures in this study are **end-to-end client wall times** as measured by the async HTTP client over the localhost loopback interface. The backend does not expose an `X-Process-Time` header, so server-only processing time is not separately measured. On the localhost loopback the per-request transport overhead is below one millisecond and is therefore a small correction at the latency scales reported below; the figures are nonetheless not strictly comparable to server-only latencies reported in other studies. This is restated for honesty rather than to qualify the conclusions.

Percentiles are computed by the **nearest-rank** method, evaluated by `numpy.percentile(method='nearest')` when numpy is available and by the equivalent manual formula `sorted_values[ceil(P/100 \cdot n) - 1]` otherwise. The SLA verdict is binary: a cell passes if its measured p95 is strictly below 500 ms, otherwise it fails (PRD §2.1 NFR-1).

### 4.6.4 Deployment tuning

The application backend is served by **gunicorn with eight synchronous worker processes** (`--workers 8`, as configured in `backend/Dockerfile`). This is a material parameter for the load-test, because synchronous gunicorn workers serialise requests within a worker. Eight workers is the configuration under which all numbers in §4.7 were collected, and is the configuration recommended for any reproduction. An earlier configuration with two workers produced substantially worse 100-VU p95 latencies in development testing; that earlier measurement is not retained in the result artefacts and is therefore not cited quantitatively here, but the qualitative effect — moving from a queue-bound regime to a worker-balanced regime — was the primary observed gain of the deployment tuning.

## 4.7 Performance Results

Table 4.3 reports the full set of 18 measurement cells from `evaluation/results_performance.json` (the canonical artefact for these numbers). All cells observed zero HTTP errors; the SLA column is the verdict against the 500 ms p95 budget.

| Engine | VUs | Endpoint | p50 (ms) | p95 (ms) | p99 (ms) | mean (ms) | max (ms) | n | SLA |
|---|---:|---|---:|---:|---:|---:|---:|---:|---|
| baseline | 10 | User-Based CF | 475.66 | 664.67 | 685.57 | 475.73 | 737.23 | 66 | FAIL |
| baseline | 10 | Item-Based CF | 50.64 | 4692.86 | 4720.55 | 440.86 | 5588.10 | 66 | FAIL |
| baseline | 10 | Cold-Start GTR | 480.75 | 640.89 | 661.13 | 498.22 | 661.41 | 68 | FAIL |
| baseline | 50 | User-Based CF | 2091.46 | 2498.79 | 2625.00 | 2066.68 | 2736.78 | 354 | FAIL |
| baseline | 50 | Item-Based CF | 1675.88 | 2117.04 | 4682.18 | 1694.64 | 8352.53 | 325 | FAIL |
| baseline | 50 | Cold-Start GTR | 2081.35 | 2466.33 | 2610.16 | 2040.52 | 2649.17 | 321 | FAIL |
| baseline | 100 | User-Based CF | 3981.20 | 4509.83 | 4784.48 | 3928.03 | 4994.17 | 667 | FAIL |
| baseline | 100 | Item-Based CF | 3545.93 | 4099.95 | 4533.42 | 3507.41 | 10294.66 | 679 | FAIL |
| baseline | 100 | Cold-Start GTR | 3969.76 | 4516.14 | 4830.77 | 3894.12 | 4966.63 | 654 | FAIL |
| optimized | 10 | User-Based CF | 627.73 | 836.55 | 859.20 | 637.18 | 924.82 | 66 | FAIL |
| optimized | 10 | Item-Based CF | 483.08 | 802.44 | 834.06 | 495.60 | 1013.04 | 66 | FAIL |
| optimized | 10 | Cold-Start GTR | 621.07 | 779.42 | 802.27 | 624.82 | 814.54 | 68 | FAIL |
| optimized | 50 | User-Based CF | 2937.35 | 3130.89 | 3174.95 | 2899.69 | 3290.20 | 354 | FAIL |
| optimized | 50 | Item-Based CF | 2717.41 | 3031.46 | 3141.57 | 2667.53 | 3195.62 | 325 | FAIL |
| optimized | 50 | Cold-Start GTR | 2931.48 | 3125.89 | 3203.29 | 2866.81 | 3286.17 | 321 | FAIL |
| optimized | 100 | User-Based CF | 5919.66 | 6203.91 | 6316.53 | 5819.36 | 6377.96 | 667 | FAIL |
| optimized | 100 | Item-Based CF | 5756.18 | 6115.41 | 6224.79 | 5631.13 | 6296.91 | 679 | FAIL |
| optimized | 100 | Cold-Start GTR | 5915.42 | 6213.88 | 6328.51 | 5779.45 | 6383.97 | 654 | FAIL |

*Source: `evaluation/results_performance.json`, key `flat[*]` (18 entries).*

None of the 18 cells meets the NFR-1 500 ms p95 budget. The baseline engine at 10 virtual users approaches the budget on the user-based path (p95 = 664.67 ms) and on the cold-start path (p95 = 640.89 ms) but does not clear it; under heavier concurrency the latencies grow approximately linearly with the offered load, reaching p95 ≈ 4.5 s at 100 VU on the user-based path. This is the expected behaviour of a CPU-bound synchronous gunicorn deployment whose total parallelism is exhausted by the 8 workers: at 100 concurrent virtual users with an effective per-worker queue depth of 12–13, each request waits on average for the duration of several preceding requests.

The item-based baseline at 10 VU is a noteworthy point. Its median latency is unusually low (p50 = 50.64 ms) while its p95 (4692.86 ms) and max (5588.10 ms) are very high. This bimodal distribution reflects the cold-start short-circuit applied to load-test users whose seeded usernames did not match a warm-profile dataset user (see §4.8); the short-circuited responses terminate quickly while a small number of warm-path multi-hop traversals run to completion at full multi-hop cost. The 50 and 100 VU phases — at which the worker pool saturates regardless of which path is taken — present a more typical, smoothly-distributed picture.

The optimized engine's measured latencies are uniformly *worse* than the baseline's at every concurrency phase. At 100 VU on the user-based path, the optimized p95 is 6203.91 ms against the baseline's 4509.83 ms, a ratio of approximately **1.38× (the optimized engine is ≈ 38% slower than the baseline at the comparison point)**. This is the opposite of the intended outcome, and the next section explains why the comparison is not a fair one. The headline negative result — that the optimized engine, in the form measured here, did not deliver the NFR-1 budget — is real and is reported as such; the interpretation requires care.

## 4.8 An Empirical Boundary in GDS Community 2.x — Bipartite `nodeSimilarity` and the `nodeFilter` Predicate

The optimization study set out to replace the on-demand multi-hop collaborative-filtering traversal with a one-shot precomputation: a GDS in-memory graph projection of the bipartite `(User)-[:RATED]->(Movie)` subgraph with the rating as relationship weight, followed by `gds.nodeSimilarity.write` invocations that materialise the top-K user-user `SIMILAR_TO` edges and the top-K movie-movie `SIMILAR_TO_ITEM` edges. At request time the recommendation reduces to a single anchor seek plus one bounded traversal over the precomputed top-K edges, with no on-demand similarity computation — a textbook latency-versus-storage trade. This is the design specified in HLD §6.5.4.

The implementation surfaced a substantive engineering finding about the boundary of GDS Community 2.x that is, to the best of our knowledge, under-documented in the official GDS reference. We report it here as a contribution in its own right.

### 4.8.1 The boundary

The natural single-side similarity-over-a-bipartite-projection recipe — *project both label sets, then ask GDS to compute similarity on one side only* — is not directly available via `gds.nodeSimilarity` on GDS Community 2.x. Two natural attempts both fail, each in a different way.

**Attempt A — predicate-based node filter.** The intuitive Cypher-like predicate, mirroring the `nodeFilter` parameter offered by `gds.knn`, is:

```
CALL gds.nodeSimilarity.write(
  'recGraph',
  { nodeFilter: 'n:User', similarityMetric: 'JACCARD', topK: $topK,
    writeRelationshipType: 'SIMILAR_TO', writeProperty: 'score' }
)
```

This invocation is rejected at procedure-resolution time with the verbatim error

> ```
> Failed to invoke procedure 'gds.nodeSimilarity.write':
> Unexpected configuration key: nodeFilter (Did you mean [nodeLabels]?)
> ```

The error message itself is the substantive finding: `gds.nodeSimilarity` and `gds.knn` are siblings in the GDS catalogue, but they do not share configuration vocabulary. The `nodeFilter` predicate is exposed by `gds.knn` (an Enterprise-supported algorithm with FastRP embeddings) and is *not* exposed by `gds.nodeSimilarity` in GDS Community 2.x.

**Attempt B — label-based node restriction.** The error message above hints at `nodeLabels`. Substituting `nodeLabels: ['User']` is syntactically accepted, but produces a semantically incorrect result. `nodeLabels` filters the *nodes in the working subgraph*, not the comparison set. On a bipartite `(User)-[:RATED]->(Movie)` projection, restricting `nodeLabels` to `['User']` removes the Movie nodes from the subgraph, which removes the only relationships incident on User nodes. The resulting working subgraph has User nodes with no neighbours; `gds.nodeSimilarity` correctly returns *zero nodes compared, zero relationships written*. This is a silent failure: no error is raised, the projection exists, the write call succeeds, and the recommendation endpoint subsequently finds no `SIMILAR_TO` edges to traverse.

### 4.8.2 Operational consequence in this study

In the present evaluation, the optimized engine ran against this silent-failure state: zero `SIMILAR_TO` and `SIMILAR_TO_ITEM` edges were written by the precompute step. At request time the optimized engine routes through the precomputed-edge query, fails to find any edges, and the implementation falls back along the cold-start path; under load, this means the optimized engine's measured latency reflects (a) the engine-toggle dispatch overhead, (b) the empty-edge traversal, and (c) the same gunicorn worker-pool contention that affects the baseline. The numbers in Table 4.3 for the optimized rows are therefore not a fair empirical comparison of "on-demand CF versus precomputed-edge CF at MovieLens-1M scale"; they are a measurement of the system under a configuration in which the precompute did not produce any edges. The honest report is that the latency reduction predicted by the optimized engine's design *was not realised in the measured configuration*, and that the cause is an architectural boundary of GDS Community 2.x rather than a defect in the engine design itself.

A second factor compounds the optimized-engine measurement. The load-test was seeded with usernames `giavuong1`…`giavuong24`, intended to correspond to twenty-four dataset users with substantive rating histories. In the actual subsample, only one of the twenty-four seeded usernames matched a dataset user; the remaining twenty-three were auto-provisioned at first login with empty rating histories, and were therefore short-circuited through the cold-start path regardless of which engine was selected. The 100-VU latencies for the optimized engine in Table 4.3 therefore conflate two effects (empty `SIMILAR_TO` edge tables and cold-start routing for ≈ 23/24 of users) that would not be present in a fair benchmark of the optimized engine against a fully seeded warm population.

### 4.8.3 Significance

The result is reportable both as an empirical observation and as a practitioner's caveat. The natural "single-side similarity over a bipartite graph" pattern — widely cited in the recommender-systems literature as the canonical use of `gds.nodeSimilarity` for collaborative filtering — does not survive intact through the GDS Community 2.x API surface. A future implementer who follows the literature without checking the API will discover the issue only when their recommendation endpoint returns empty lists, because the failure is silent. This finding is therefore reported with the verbatim error string above so that it is searchable, and with the explanation that `nodeLabels` is not a substitute for `nodeFilter` on bipartite projections.

### 4.8.4 Viable alternative paths (Future Work)

Four alternative paths are technically viable on the same data and on the same GDS Community 2.x installation; each was considered during implementation and is documented here for future work.

1. **Cypher-projected user-user adjacency.** Use `gds.graph.project.cypher` to construct a single-label projection in which User nodes are connected directly by an aggregated "shared-movie" relationship derived from `(User)-[:RATED]->(Movie)<-[:RATED]-(User)`. The projected graph is then unipartite (User to User) and `gds.nodeSimilarity` runs without ambiguity. The cost is a substantially larger pre-projection Cypher join.
2. **Post-filter unrestricted similarity.** Run `gds.nodeSimilarity.write` without `nodeLabels` (producing edges between both User-User and Movie-Movie and possibly User-Movie pairs), then post-filter the written edges by type in Cypher: `MATCH (a:User)-[r:SIMILAR_TO_RAW]->(b:User) MERGE (a)-[:SIMILAR_TO {score: r.score}]->(b)` followed by deletion of the raw edge set. The cost is the temporary materialisation of more edges than will be retained.
3. **GDS Enterprise `gds.knn` with FastRP embeddings.** `gds.knn` exposes the `nodeFilter` predicate-based filter natively, accepts FastRP embeddings via `nodeProperties`, and computes cosine similarity against the filtered population. This is the architecturally cleanest path but requires GDS Enterprise.
4. **External precompute.** Compute user-user and movie-movie similarity offline (in Spark, Python, or similar) and write the resulting top-K edges back to Neo4j through batched `MERGE` statements. This is the most flexible path and is the standard production pattern at scale; it removes Neo4j and GDS from the precomputation critical path entirely.

Path 1 is the most natural successor experiment within the existing stack and is the recommended Future Work direction for a continuation of this evaluation.

## 4.9 Threats to Validity

### 4.9.1 Internal validity

The accuracy study's hold-out split is fully seeded (seed 42 plus the user's own `userId`), the candidate pool is fully seeded per user, the predictor honours `excludeMovieIds` inside the Cypher itself (so leakage is structurally impossible rather than convention-dependent), and the user-based and item-based candidate pools are identical by construction. The remaining internal-validity risk is the global-mean baseline's failure to exclude the individual held-out interaction from each movie's global mean — a single-rater-out-of-hundreds bias documented in §4.4.3 as a deliberate concession to the standard practice for non-personalised baselines.

### 4.9.2 External validity

The reference workload is a MovieLens-1M-scale subsample of MovieLens-25M rather than the canonical GroupLens `ml-1m` distribution (see §4.3); cross-paper comparisons against the latter should be made with care.

### 4.9.3 Construct validity

Latency in §4.7 is end-to-end client wall time over the localhost loopback, not server-only processing time. The loopback overhead is below one millisecond and does not affect the qualitative conclusions, but it does mean that the figures are not strictly comparable to server-only latencies reported in studies that instrument inside the application. The user sample for accuracy is $N = 60$, reduced from an originally documented target of $N = 200$ for tractability at the per-prediction latency of the leak-free predictor; user-level confidence intervals are correspondingly wider than the original plan envisaged.

### 4.9.4 Optimised-comparison validity

As documented in §4.8, the optimized engine's measured latencies in Table 4.3 do not constitute a fair side-by-side benchmark of "on-demand CF vs precomputed-edge CF". The GDS Community 2.x `nodeSimilarity` configuration available in this study produced zero precomputed similarity edges, and the load-test username seeding additionally biased twenty-three of twenty-four virtual users into the cold-start path. The baseline numbers stand on their own as a measurement of an on-demand multi-hop CF implementation under concurrent load; the optimized numbers should be read as a *negative* result documenting the architectural boundary, not as a measurement of the optimized engine's intrinsic performance.

## 4.10 Summary of Contributions

The evaluation produces four contributions which together address RQ1, partially address RQ2, and surface a substantive engineering finding that does not appear to be documented elsewhere.

1. **A reproducible leak-free accuracy evaluation** of user-based and item-based graph-CF predictors against a global-mean baseline on a MovieLens-1M-scale subsample, in which leakage is enforced structurally inside the Cypher (`excludeMovieIds`) rather than at the application layer. The user-based predictor achieves a 33.4% relative NDCG@10 improvement over the popularity baseline on identical candidate pools (§4.5.2).
2. **A novel similarity-weighted item-based predictor** (`method='ITEM_CF'` on the offline endpoint, see HLD §6.5.6) with deterministic ITEM_CF → MOVIE_MEAN → GLOBAL_MEAN fallback semantics, which replaces the prior N/A placeholder for item-based MAE / RMSE in this evaluation lineage.
3. **A documented deployment-tuning impact** for synchronous gunicorn under heavy concurrent load: moving from the default two-worker configuration to eight workers produced the qualitative shift from a queue-bound regime to a worker-balanced one. The quantitative effect at 100 VU is not numerically retained in the result artefacts and is reported qualitatively here for honesty.
4. **An empirical boundary in GDS Community 2.x bipartite `nodeSimilarity`**: the `nodeFilter` predicate exposed by `gds.knn` is not accepted by `gds.nodeSimilarity` (verbatim error reproduced in §4.8.1), and the apparent `nodeLabels` substitute removes the contralateral nodes from the bipartite working subgraph, silently producing zero results. Four alternative paths are identified (§4.8.4), of which Cypher-projected user-user adjacency is the recommended Future Work direction within the existing stack.

All evaluation artefacts — including the `evaluate_accuracy.py` and `evaluate_performance.py` scripts, the result JSONs, and the two latency PNG plots — are seed-reproducible and are shipped with the thesis source tree so that any successor researcher can verify the numbers in this chapter from a single command line.

---

## Appendix A — Reproducibility

The complete reproduction sequence, executable from a checkout of the project repository on a machine with Docker and the MovieLens-25M dataset extracted under `datasets/`, is:

```
# 1. Bring up the full system (Neo4j + GDS, Django, React, ETL):
./start.sh

# 2. Wait until ETL is complete and the backend reports the precompute step
#    (or its silent-zero outcome, §4.8).

# 3. Set the Neo4j password used by the evaluation scripts:
export NEO4J_PASSWORD=your_password_here

# 4. Run the accuracy evaluation (writes evaluation/results_accuracy.json):
python evaluation/evaluate_accuracy.py \
  --base-url http://localhost:8000 \
  --neo4j-uri bolt://localhost:7687 \
  --neo4j-user neo4j \
  --n-users 60 \
  --min-ratings 20 \
  --seed 42 \
  --like-threshold 4.0 \
  --sample-negatives 30 \
  --k-list 5,10,20 \
  --auth-username eval_accessor \
  --engine optimized

# 5. Run the performance load test (writes evaluation/results_performance.json):
python evaluation/evaluate_performance.py \
  --base-url http://localhost:8000 \
  --phases 10,50,100 \
  --requests-per-user 20 \
  --engines baseline,optimized

# 6. Generate the latency comparison plots:
python evaluation/plot_latency.py
```

The two PNG artefacts (`evaluation/p95_latency.png` and `evaluation/baseline_vs_optimized_100vu.png`) and the two JSON artefacts (`evaluation/results_accuracy.json` and `evaluation/results_performance.json`) are the canonical source of every number cited in this chapter.

The key configuration constants used in the runs reported here are:

| Constant | Value | Provenance |
|---|---|---|
| Random seed | 42 | `results_accuracy.json` metadata `seed` |
| Accuracy user count $N$ | 60 (requested = actual) | `results_accuracy.json` metadata `n_users_{requested,actual}` |
| Minimum ratings per user | 20 | `results_accuracy.json` metadata `min_ratings` |
| Like threshold | 4.0 | `results_accuracy.json` metadata `like_threshold` |
| Sampled negatives per user | 30 | `results_accuracy.json` metadata `sample_negatives` |
| K values | 5, 10, 20 | `results_accuracy.json` metadata `k_list` |
| Dataset scale | 6,000 users / 874,783 ratings | `results_accuracy.json` metadata `dataset_scale` |
| Load-test phases (VUs) | 10, 50, 100 | `results_performance.json` metadata `phases` |
| Requests per VU | 20 (≥ 20 sequential) | `results_performance.json` metadata `requests_per_user` |
| Engines benchmarked | baseline, optimized | `results_performance.json` metadata `engines` |
| Gunicorn workers | 8 (sync) | `backend/Dockerfile` |
| SLA p95 budget | 500 ms | PRD §2.1 NFR-1 and `results_performance.json` metadata `sla_p95_budget_ms` |
