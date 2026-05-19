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
| `evaluate_performance.py` | Load test: p50/p95/p99 latency under concurrent VUs |
| `plot_latency.py` | Matplotlib: p95 latency vs concurrency plot |
| `results_accuracy.json` | *(generated)* Raw accuracy results |
| `results_performance.json` | *(generated)* Raw performance results |
| `p95_latency.png` | *(generated)* Latency chart |

---

## Required pip packages

```bash
pip install requests neo4j aiohttp matplotlib
```

- `requests` — synchronous HTTP for accuracy evaluation
- `neo4j` — direct graph queries for sampling/hold-out data
- `aiohttp` — async HTTP for load testing
- `matplotlib` — p95 latency chart (only required for `plot_latency.py`)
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
  --auth-username eval_accessor
```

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
  --requests-per-user 20
```

Results are saved to `evaluation/results_performance.json`.
The Markdown table is printed to stdout.

### 3. Plot latency chart

Run *after* the load test has produced `results_performance.json`:

```bash
python evaluation/plot_latency.py
```

Saves `evaluation/p95_latency.png` and opens an interactive window.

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
  { "userId": u, "movieId": m, "excludeMovieIds": list(T_u) }
```

`excludeMovieIds = T_u` guarantees that none of the user's held-out interactions
contribute to their training profile inside the Cypher query
(see `backend/graph/cypher/predict_rating.cypher` — LEAK-FREE GUARANTEE section).

The predicted rating is compared to the actual held-out rating. MAE and RMSE
are aggregated over all pairs where `predictedRating != null`. The coverage
rate (% non-null predictions) is also reported.

### Rating prediction — Item-Based CF: NOT AVAILABLE

**Limitation:** No item-based rating predictor is implemented in this backend.
The `/recommendations/item-based/` endpoint is a ranking endpoint only.
MAE and RMSE are reported as N/A for Item-Based CF.
This limitation is reported explicitly in the output and must be cited in the
thesis.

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

**Candidate-pool protocol (User-CF and Global baseline):**

- Candidates = T_u (held-out) UNION `SAMPLE_NEGATIVES` (default 100)
  randomly sampled non-rated movies (per-user deterministic seed).
- For User-CF: each candidate is scored by
  `POST /eval/predict-rating/` with `excludeMovieIds=T_u` (leak-free).
  Candidates ranked by `predictedRating` DESC.
- For Global baseline: candidates ranked by global movie mean DESC.

This is the **sampled-negatives ranking evaluation protocol** widely used
in RecSys literature when full-catalogue scoring is computationally
prohibitive. **Limitation:** sampled-negatives p@K/r@K/NDCG estimates may
be optimistic relative to full-catalogue evaluation. The negative sample
size (`SAMPLE_NEGATIVES`) must be cited in the thesis.

**Item-Based CF ranking — methodological limitation:**

The live `GET /recommendations/item-based/` endpoint computes item similarity
scores over the **full graph**, including the token user's held-out
interactions. The item-based CF co-rater expansion does NOT exclude the
held-out set T_u from the target user's rating profile.

**Consequence:** Item-based ranking metrics (Precision@K, Recall@K, NDCG@K)
may be **mildly optimistically biased** compared to a proper hold-out
evaluation. This bias is inherent to the endpoint design and cannot be
corrected without a separate leak-free item-based predictor. This limitation
**must** be explicitly noted in the thesis when reporting item-based results.

---

## Performance methodology

### Concurrency phases

Each phase runs `CONCURRENCY` virtual users (VUs) concurrently.
Default phases: 10, 50, 100 VUs.

### Virtual user loop

Each VU:
1. Logs in once (POST `/auth/login/`) to obtain a JWT. Login time is
   excluded from latency samples.
2. Performs `REQUESTS_PER_USER` (default 20) sequential recommendation
   requests, randomly choosing one of:
   - **User-Based CF**: `GET /recommendations/user-based/` as a seeded
     dataset user (giavuong1..giavuong24 with real rating histories).
   - **Item-Based CF**: `GET /recommendations/item-based/` as a seeded
     dataset user.
   - **Cold-Start / Global Top Rated**: `GET /recommendations/user-based/`
     as a freshly auto-provisioned username (0 ratings). The service detects
     fewer than 5 ratings and returns `GLOBAL_TOP_RATED`.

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

Each (phase, endpoint) combination is marked:
- **PASSED** if measured p95 latency < 500 ms
- **FAILED** if measured p95 latency >= 500 ms

---

## Limitations summary for thesis

1. **Item-Based CF MAE/RMSE: N/A.** No item-based rating predictor is
   implemented. MAE and RMSE cannot be computed.
2. **Item-Based CF ranking: potential optimistic bias.** The live endpoint
   does not exclude the user's held-out interactions from its CF computation.
3. **Global-mean baseline:** Does not subtract the individual held-out
   interaction from the movie mean (negligible at population scale; standard
   practice for non-personalised baselines).
4. **Sampled negatives:** Ranking metrics use `SAMPLE_NEGATIVES` (default 100)
   random negatives per user, not the full unrated catalogue. Estimates are
   approximate; the sample size must be cited.
5. **Dataset user population:** Only users with `>= MIN_RATINGS` are evaluated.
   With the default 24 seeded users (giavuong1..24), the validation population
   is small. The actual sample size is always reported in the output.
6. **Latency = client wall time:** The performance script measures end-to-end
   round-trip latency including localhost loopback, not server processing time
   alone.

---

## Output files

| File | Description |
|---|---|
| `evaluation/results_accuracy.json` | Full accuracy results with per-user detail, for reproducibility |
| `evaluation/results_performance.json` | Full load-test results with per-phase, per-endpoint stats |
| `evaluation/p95_latency.png` | p95 latency chart (requires matplotlib) |
