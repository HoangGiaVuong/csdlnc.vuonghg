# Evaluation Scripts — MovieLens Neo4j Recommender

Offline accuracy and performance evaluation scripts for the Master's-thesis
evaluation of the MovieLens collaborative-filtering recommender.

All scripts produce **real measured numbers from live API and database calls**.
No hardcoded or simulated values exist anywhere in these scripts.

---

## Contents

| File | Purpose |
|---|---|
| `evaluate_accuracy.py` | Offline accuracy: MAE, RMSE, Precision@K, Recall@K, NDCG@K |
| `evaluate_performance.py` | Load test: p50/p95/p99 latency under concurrent VUs — baseline vs optimized |
| `plot_latency.py` | Matplotlib: comparative p95 line chart + 100-VU bar chart |
| `results_accuracy.json` | *(generated)* Raw accuracy results |
| `results_performance.json` | *(generated)* Raw performance results (engine-keyed structure) |
| `p95_latency.png` | *(generated)* Comparative p95 latency line chart |
| `baseline_vs_optimized_100vu.png` | *(generated)* 100-VU bar chart for thesis slides |

---

## Required pip packages

```bash
pip install requests neo4j aiohttp matplotlib numpy
```

- `requests` — synchronous HTTP for accuracy evaluation
- `neo4j` — direct graph queries for sampling/hold-out data
- `aiohttp` — async HTTP for load testing
- `matplotlib` — p95 latency charts (only required for `plot_latency.py`)
- `numpy` — optional; improves percentile computation accuracy in the load test

---

## Environment

Set the Neo4j password before running:

```bash
export NEO4J_PASSWORD=your_password_here
```

The backend must be running at `http://localhost:8000` (or pass `--base-url`).
Neo4j must be running at `bolt://localhost:7687` (or pass `--neo4j-uri`).

---

## Running the scripts

### 1. Accuracy evaluation

```bash
python evaluation/evaluate_accuracy.py \
  --base-url http://localhost:8000 \
  --neo4j-uri bolt://localhost:7687 \
  --neo4j-user neo4j \
  --n-users 200 \
  --min-ratings 20 \
  --seed 42 \
  --like-threshold 4.0 \
  --sample-negatives 100 \
  --k-list 5,10,20 \
  --auth-username eval_accessor \
  --engine optimized
```

**New flag: `--engine baseline|optimized` (default: `optimized`)**

This flag records the engine context for thesis provenance in the output
metadata. It does NOT affect the measured predictions — the
`POST /api/v1/eval/predict-rating/` endpoint uses the same predictor
implementations for both engines (it does not accept an engine parameter).
Accuracy metrics are therefore engine-independent at the predictor level.

`--auth-username` (default: `eval_accessor`) is the username used to obtain a
JWT for the protected `/eval/predict-rating/` endpoint.  The `eval_accessor`
user is auto-provisioned on first login (0 ratings) — it is only the API
caller identity; predictions are computed for the body-supplied `userId`, not
the JWT user.  Any valid username accepted by the passwordless login endpoint
can be used.  The script automatically refreshes the token (via
`POST /auth/refresh/`) or re-logs in when a 401 is received mid-run.

Progress is written to **stderr**. The Markdown results table is written to **stdout**
(redirect with `> results.md` if desired). Raw results are saved to
`evaluation/results_accuracy.json`.

### 2. Performance load test

```bash
python evaluation/evaluate_performance.py \
  --base-url http://localhost:8000 \
  --phases 10,50,100 \
  --requests-per-user 20 \
  --engines baseline,optimized
```

**New flag: `--engines baseline,optimized` (default: `baseline,optimized`)**

Benchmarks each engine variant for every (phase, endpoint) combination.
Pass a single value (`--engines optimized`) to benchmark only that engine.

Results are saved to `evaluation/results_performance.json` with the new
engine-keyed structure (see JSON structure below).
The Markdown table (18 rows for both engines) is printed to stdout.

### 3. Plot latency charts

Run *after* the load test has produced `results_performance.json`:

```bash
python evaluation/plot_latency.py
```

Saves two charts:

- `evaluation/p95_latency.png` — comparative 6-line chart (baseline vs optimized)
- `evaluation/baseline_vs_optimized_100vu.png` — 100-VU bar chart for thesis slides

No interactive window is shown; both charts are saved directly.

---

## Phase 2 — Optimization Study Methodology

### Overview

Phase 2 extends the evaluation to compare two recommendation engine variants:

- **`baseline`** — on-demand Jaccard CF (user-based) and shared-rater +
  tag-genome CF (item-based). Computes similarity on the fly for each request.
- **`optimized`** — GDS-precomputed similarity edges (`SIMILAR_TO` for user-based,
  `SIMILAR_TO_ITEM` for item-based). Walks precomputed edges at query time,
  eliminating the expensive multi-hop Cypher traversal.

### Engine toggle

Both the `GET /api/v1/recommendations/user-based/` and
`GET /api/v1/recommendations/item-based/` endpoints accept an optional
`?engine=baseline|optimized` query parameter (default:
`settings.DEFAULT_RECOMMENDATION_ENGINE`, currently `'optimized'`).
The response envelope is identical for both engines; only
`explanation.similaritySignal` differs in the payload.

### GDS precompute background

The optimized engine relies on Neo4j Graph Data Science (GDS) precomputed
similarity edges.  The first request to either optimized endpoint triggers a
lazy build (`ensure_precomputed_or_build`) if the edges do not yet exist.
Subsequent requests walk the precomputed edges directly.  This background
computation is a one-time cost; it does not affect steady-state latency.

### Upgraded Item-Based CF predictor (removes prior N/A)

Prior to this upgrade, the item-based CF path could not be evaluated for
MAE/RMSE and suffered from identity-impersonation bias in ranking.

**What changed:**

The backend now exposes a leak-free item-based rating predictor via
`POST /api/v1/eval/predict-rating/` with `method='ITEM_CF'`.  This predictor
uses the same combined-similarity (shared-rater Jaccard + tag-genome cosine)
algorithm as the live endpoint, but with `excludeMovieIds=T_u` to exclude
held-out interactions from the user's seed profile — providing the same
leak-free guarantee as the User-CF predictor.

**evaluate_accuracy.py uses this predictor for both MAE/RMSE and ranking:**

- **Item-CF MAE/RMSE:** Calls `method='ITEM_CF'` for every (u, m) in T_u.
  Real measured values replace the prior N/A placeholder.
- **Item-CF ranking:** Scores the SAME candidate pool
  (T_u UNION sampled negatives) using `method='ITEM_CF'` with
  `excludeMovieIds=T_u`.  This replaces the prior approach of calling the
  live `/recommendations/item-based/` endpoint (which had no hold-out
  isolation and required identity impersonation for non-seed users).

**Methodology footnote (cite in thesis):**
*"Item-based ranking now uses the leak-free item-based predictor instead of
the live endpoint (eliminating prior identity-impersonation bias) — fully
comparable to User-CF ranking."*

### Engine parameter and the eval endpoint

The `POST /api/v1/eval/predict-rating/` endpoint does NOT accept an engine
parameter.  The predictor implementations (USER_CF and ITEM_CF) are
engine-independent — they run the same Cypher regardless of the server's
`DEFAULT_RECOMMENDATION_ENGINE` setting.  The `--engine` flag on
`evaluate_accuracy.py` is recorded in the run metadata for thesis provenance
only and does not affect measured accuracy values.

---

## Accuracy methodology

### Sampling

- All users with `>= MIN_RATINGS` (default 20) ratings in Neo4j are enumerated.
- Only dataset users (userId < 1,000,000,000) are considered — these are the
  original MovieLens users loaded by the ETL pipeline.
- Up to `N_USERS` (default 200) are drawn in a deterministic order using
  `RANDOM_SEED` (default 42).

### Hold-out split

Per user, rated movies are sorted by movieId (deterministic). A seeded
random shuffle picks the test indices. Test set size = `ceil(0.2 * n)`.
The remaining 80% form the implicit train set.

### Rating prediction — User-Based CF (MAE / RMSE, leak-free)

For each held-out (user, movie) pair in T_u:

```
POST /api/v1/eval/predict-rating/
  { "userId": u, "movieId": m, "excludeMovieIds": list(T_u), "method": "USER_CF" }
```

`excludeMovieIds = T_u` guarantees that none of the user's held-out
interactions contribute to their training profile inside the Cypher query.

### Rating prediction — Item-Based CF (MAE / RMSE, leak-free)

For each held-out (user, movie) pair in T_u:

```
POST /api/v1/eval/predict-rating/
  { "userId": u, "movieId": m, "excludeMovieIds": list(T_u), "method": "ITEM_CF" }
```

Same leak-free guarantee as User-CF. The item-based predictor uses a three-tier
fallback: ITEM_CF → MOVIE_MEAN → GLOBAL_MEAN.  Real MAE/RMSE and coverage are
reported (replaces prior N/A).

### Rating prediction — Global Top-Rated baseline (MAE / RMSE)

The predicted rating for each held-out (user, movie) pair is the movie's
global mean rating, computed from Neo4j over all RATED edges for that movie.

**Limitation:** The individual held-out (u, m) interaction itself is NOT
excluded from the movie mean. This is the standard practice for a
non-personalised global-mean baseline. At population scale (many raters per
movie), the bias introduced by a single interaction is negligible. This
limitation is documented here for thesis honesty.

### Ranking metrics (Precision@K, Recall@K, NDCG@K)

Relevant set = held-out movies rated >= `LIKE_THRESHOLD` (default 4.0).
Users with an empty relevant set are skipped for ranking; the count of
skipped users is reported.

**Candidate-pool protocol (all three methods):**

- Candidates = T_u (held-out) UNION `SAMPLE_NEGATIVES` (default 100)
  randomly sampled non-rated movies (per-user deterministic seed).
- For User-CF: each candidate scored by `method='USER_CF'`, `excludeMovieIds=T_u`.
- For Item-CF: each candidate scored by `method='ITEM_CF'`, `excludeMovieIds=T_u`.
  Candidate pool is IDENTICAL to User-CF — fully comparable.
- For Global baseline: candidates ranked by global movie mean DESC.

This is the **sampled-negatives ranking evaluation protocol** widely used
in RecSys literature when full-catalogue scoring is computationally
prohibitive. **Limitation:** sampled-negatives p@K/r@K/NDCG estimates may
be optimistic relative to full-catalogue evaluation. The negative sample
size (`SAMPLE_NEGATIVES`) must be cited in the thesis.

---

## Performance methodology

### Concurrency phases

Each phase runs `CONCURRENCY` virtual users (VUs) concurrently.
Default phases: 10, 50, 100 VUs.

### Virtual user loop

Each VU:
1. Logs in once (`POST /auth/login/`) to obtain a JWT. Login time is
   excluded from latency samples.
2. Performs `REQUESTS_PER_USER` (default 20) sequential recommendation
   requests, randomly choosing one of:
   - **User-Based CF**: `GET /recommendations/user-based/?engine=<engine>` as a
     seeded dataset user (giavuong1..giavuong24 with real rating histories).
   - **Item-Based CF**: `GET /recommendations/item-based/?engine=<engine>` as a
     seeded dataset user.
   - **Cold-Start / Global Top Rated**: `GET /recommendations/user-based/?engine=<engine>`
     as a freshly auto-provisioned username (0 ratings). The service detects
     fewer than 5 ratings and returns `GLOBAL_TOP_RATED`.

### Cold-start and engine routing

The backend applies the cold-start gate **BEFORE** engine routing (HLD §6.5.5).
For users with fewer than 5 ratings, the service short-circuits to
`global_top_rated` regardless of the engine parameter.  Therefore, both
`baseline` and `optimized` rows for the cold-start endpoint are expected to
have approximately equal latencies (they hit the same code path).  Both rows
are recorded and a footnote explains this in the output.

### Latency measurement

**All latency figures are end-to-end client wall times** measured by the
async HTTP client (aiohttp) over a localhost loopback.

The backend does NOT expose an `X-Process-Time` or `X-Response-Time` header
with server-only processing time. Therefore, the measured latency includes:
- HTTP request serialisation
- Localhost loopback network (typically < 1 ms)
- Server processing (Cypher query execution + response serialisation)
- Response deserialisation

**For thesis citation:** Report these figures as "end-to-end client latency
over localhost loopback" and note that pure server processing time would
be marginally lower (by the ~1 ms loopback overhead).

### Percentile method

Nearest-rank method: `p = percentile(sorted_values, P%)` is computed as
`sorted_values[ceil(P/100 * n) - 1]`.

If numpy is installed, `numpy.percentile(values, P, method='nearest')` is
used (equivalent result). If not, the manual implementation is used.

### SLA definition (PRD §2.1)

Each (engine, phase, endpoint) combination is marked:
- **PASSED** if measured p95 latency < 500 ms
- **FAILED** if measured p95 latency >= 500 ms

---

## results_performance.json structure (new engine-keyed format)

```json
{
  "metadata": { ... },
  "engine": {
    "baseline": {
      "10": {
        "user_based_cf":               { "p50_ms": ..., "p95_ms": ..., "p99_ms": ..., "mean_ms": ..., "max_ms": ..., "error_rate": ..., "sla_passed": ... },
        "item_based_cf":               { ... },
        "cold_start_global_top_rated": { ... }
      },
      "50":  { ... },
      "100": { ... }
    },
    "optimized": {
      "10":  { ... },
      "50":  { ... },
      "100": { ... }
    }
  },
  "flat": [ ... ]
}
```

The `"flat"` list contains all (engine, phase, endpoint) dicts in one array
for convenience.  Each dict includes an `"engine"` field.

---

## Limitations summary for thesis

1. **Item-Based CF MAE/RMSE:** Now measured via the leak-free item-based
   predictor (`method='ITEM_CF'`, `excludeMovieIds=T_u`).  Coverage may differ
   from User-CF if seed movies are sparse for certain users.
2. **Item-Based CF ranking:** Now uses the leak-free predictor (no
   impersonation, no hold-out leakage). Fully comparable to User-CF ranking
   (same candidate pool, same exclusion).
3. **Global-mean baseline:** Does not subtract the individual held-out
   interaction from the movie mean (negligible at population scale; standard
   practice for non-personalised baselines).
4. **Sampled negatives:** Ranking metrics use `SAMPLE_NEGATIVES` (default 100)
   random negatives per user, not the full unrated catalogue. Estimates are
   approximate; the sample size must be cited.
5. **Engine label on accuracy script:** The `--engine` flag records provenance
   only; accuracy metrics are engine-independent at the predictor level.
6. **Latency = client wall time:** The performance script measures end-to-end
   round-trip latency including localhost loopback, not server processing time
   alone.
7. **Cold-start rows (performance):** Both engine variants for the cold-start
   endpoint use the same server-side code path; the engine parameter is accepted
   but ignored.  Observed latencies should be approximately equal; any
   difference is measurement noise.

---

## Output files

| File | Description |
|---|---|
| `evaluation/results_accuracy.json` | Full accuracy results with per-user detail, for reproducibility |
| `evaluation/results_performance.json` | Full load-test results (engine-keyed structure) |
| `evaluation/p95_latency.png` | Comparative 6-line p95 latency chart (baseline vs optimized × 3 endpoints) |
| `evaluation/baseline_vs_optimized_100vu.png` | 100-VU bar chart for thesis presentation slides |
