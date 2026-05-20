"""
evaluate_accuracy.py — Offline Accuracy Evaluation for the MovieLens Recommender
=================================================================================

Master's-thesis evaluation script.  Measures MAE, RMSE, Precision@K, Recall@K,
and NDCG@K for three recommendation strategies:

  (a) User-Based CF  — leak-free predictions via POST /api/v1/eval/predict-rating/ (method='USER_CF')
  (b) Item-Based CF  — leak-free predictions via POST /api/v1/eval/predict-rating/ (method='ITEM_CF')
  (c) Global Top Rated — non-personalised baseline (movie-mean rating + popularity rank)

Methodology summary (document these facts in your thesis):

  SAMPLING
    - Users are sampled from Neo4j with at least MIN_RATINGS total ratings.
    - Up to N_USERS are drawn in a RANDOM_SEED-deterministic order.
    - The actual sample size is reported (may be smaller when few users qualify).

  HOLD-OUT SPLIT (per user)
    - Each qualifying user's rated movies are sorted by movieId (deterministic).
    - 20% (ceil) are reserved as the TEST set T_u.
    - The remaining 80% form the implicit TRAIN set.

  RATING PREDICTION (MAE / RMSE) — User-Based CF
    - For every (u, m) in T_u: call POST /api/v1/eval/predict-rating/
      with body {"userId": u, "movieId": m, "excludeMovieIds": list(T_u), "method": "USER_CF"}.
    - excludeMovieIds == T_u ensures that none of the held-out interactions
      are used when computing the target user's training profile inside the
      Cypher query (see predict_rating.cypher LEAK-FREE GUARANTEE).
    - The predicted rating is compared to the actual held-out rating.
    - Aggregate over all (u, m) pairs that returned a non-null predictedRating.
    - Pairs that return null (NO_RESULT) are counted but excluded from
      MAE/RMSE arithmetic.  Coverage rate (% non-null) is reported.

  RATING PREDICTION (MAE / RMSE) — Item-Based CF
    - For every (u, m) in T_u: call POST /api/v1/eval/predict-rating/
      with body {"userId": u, "movieId": m, "excludeMovieIds": list(T_u), "method": "ITEM_CF"}.
    - Same leak-free guarantee as User-CF: excludeMovieIds=T_u prevents hold-out
      leakage into the item-based combined-similarity CF predictor.
    - The item-based predictor uses a three-tier fallback:
      ITEM_CF → MOVIE_MEAN → GLOBAL_MEAN (mirroring the USER_CF fallback chain).
    - MAE/RMSE and coverage are aggregated over all (u, m) pairs.

  RATING PREDICTION (MAE / RMSE) — Global Top-Rated Baseline
    - For each (u, m) in T_u: predicted rating = the movie's global mean rating
      computed from Neo4j OVER ALL RATED edges for that movie.
    - NOTE: This does NOT exclude the held-out (u, m) interaction itself from
      the movie mean.  At population scale this is the standard practice for
      the global-mean baseline and introduces negligible bias (each individual
      interaction moves a pooled mean by < 1/N_raters).  This limitation is
      explicitly documented here for thesis honesty.

  RANKING METRICS (Precision@K, Recall@K, NDCG@K for K in {5, 10, 20})
    - Relevant set = held-out movies T_u rated >= LIKE_THRESHOLD (default 4.0).
    - Users whose relevant set is empty are skipped for ranking metrics.

    User-Based CF (LEAK-FREE):
      - Candidate pool = T_u (held-out) UNION SAMPLE_NEGATIVES randomly sampled
        non-rated movies (default 100 per user, deterministic with RANDOM_SEED).
      - Each candidate is scored by POST /api/v1/eval/predict-rating/
        with method='USER_CF' and excludeMovieIds=T_u (same leak-free guarantee
        as MAE/RMSE).
      - Candidates are sorted by predictedRating DESC (null/NO_RESULT scores
        placed last).  Top-K are taken for metric computation.
      - This is the standard "sampled negatives" ranking protocol, widely used
        in the RecSys literature when full-catalogue scoring is computationally
        prohibitive.  LIMITATION: sampled-negatives estimates may be optimistic
        relative to full-catalogue evaluation; the negative sample size
        (SAMPLE_NEGATIVES) must be cited in the thesis.

    Item-Based CF (FULLY LEAK-FREE — no impersonation):
      - Candidate pool = SAME pool as User-CF (T_u UNION sampled negatives).
      - Each candidate is scored by POST /api/v1/eval/predict-rating/
        with method='ITEM_CF' and excludeMovieIds=T_u (same leak-free guarantee).
      - Candidates ranked by predictedRating DESC (null scores placed last).
      - This completely replaces the prior identity-impersonation approach
        (which used the live /recommendations/item-based/ endpoint without
        hold-out isolation).  Results are now fully comparable to User-CF ranking.
      - METHODOLOGY CHANGE: "Item-based ranking now uses the leak-free item-based
        predictor instead of the live endpoint (eliminating prior identity-
        impersonation bias) — fully comparable to User-CF ranking."

    Global Top-Rated Baseline (NON-PERSONALISED):
      - The movie-mean rating from Neo4j is used as the score for ranking.
      - Candidates = same pool as User-Based CF (T_u UNION negatives) to
        enable apples-to-apples ranking comparison.
      - This is a standard non-personalised baseline.

  ENGINE LABEL
    - The --engine flag (default: 'optimized') records which recommendation
      engine context this accuracy run is associated with.
    - NOTE: The eval predict-rating endpoint (POST /api/v1/eval/predict-rating/)
      uses the SAME predictor implementations for both engines — it does NOT
      accept an engine parameter.  The engine flag here is purely for thesis
      provenance and run-metadata labelling.  Accuracy metrics are
      engine-independent at the predictor level.

  OUTPUT
    - evaluation/results_accuracy.json   — full raw results for reproducibility
    - Markdown table printed to stdout    — thesis-ready summary

LIMITATIONS SUMMARY (cite all in the thesis):
  1. Item-Based CF MAE/RMSE: Now fully implemented via the leak-free
     item-based predictor endpoint.  Coverage may differ from User-CF
     if seed movies are sparse for some users.
  2. Global-mean baseline: Does not subtract the individual held-out interaction
     from the movie mean (negligible at population scale; standard practice).
  3. Sampled negatives: Ranking metrics use 100 random negatives per user, not
     the full unrated catalogue.  Estimates are approximate.
  4. Engine flag: accuracy metrics are engine-independent (the eval predictor
     does not branch by engine); the engine label is provenance-only.

Usage:
  python evaluation/evaluate_accuracy.py [options]

  --base-url        Backend base URL (default: http://localhost:8000)
  --neo4j-uri       Neo4j URI (default: bolt://localhost:7687)
  --neo4j-user      Neo4j username (default: neo4j)
  --neo4j-password  Neo4j password (default: from NEO4J_PASSWORD env var)
  --n-users         Max validation users to sample (default: 200)
  --min-ratings     Min ratings per user to qualify (default: 20)
  --k-list          Comma-separated K values for ranking metrics (default: 5,10,20)
  --seed            Random seed (default: 42)
  --like-threshold  Minimum rating to count as "relevant" (default: 4.0)
  --sample-negatives Number of random negative items per user (default: 100)
  --output-file     Path to write results JSON (default: evaluation/results_accuracy.json)
  --auth-username   Username to obtain JWT for eval endpoint (default: eval_accessor)
  --timeout         HTTP request timeout in seconds (default: 60)
  --retries         Max retries on transient HTTP errors (default: 3)
  --engine          Engine label for provenance: 'baseline' | 'optimized' (default: optimized)

Required pip packages:
  requests, neo4j

Example:
  NEO4J_PASSWORD=password python evaluation/evaluate_accuracy.py \\
    --base-url http://localhost:8000 \\
    --n-users 200 --seed 42 --engine optimized
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import time
from typing import Any

import requests
from neo4j import GraphDatabase
from neo4j.exceptions import Neo4jError, ServiceUnavailable


# ---------------------------------------------------------------------------
# Auth helper
# ---------------------------------------------------------------------------

def obtain_jwt(base_url: str, username: str, timeout: int) -> tuple[str, str]:
    """
    Log in with the passwordless endpoint and return (access_token, refresh_token).

    POST /api/v1/auth/login/ with {"username": username}
    Response: {"data": {"access": str, "refresh": str, "userId": int, "username": str}}
    """
    url = f"{base_url}/api/v1/auth/login/"
    try:
        resp = requests.post(url, json={"username": username}, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        return data["data"]["access"], data["data"]["refresh"]
    except requests.exceptions.ConnectionError as exc:
        raise RuntimeError(
            f"Cannot reach backend at {base_url}. Is it running? ({exc})"
        ) from exc
    except (KeyError, requests.exceptions.RequestException) as exc:
        raise RuntimeError(f"Failed to obtain JWT for '{username}': {exc}") from exc


def _refresh_access_token(base_url: str, refresh_token: str, timeout: int) -> str:
    """
    Exchange a refresh token for a new access token.

    POST /api/v1/auth/refresh/ with {"refresh": refresh_token}
    Response: {"data": {"access": str}}

    Returns the new access token string.
    """
    url = f"{base_url}/api/v1/auth/refresh/"
    try:
        resp = requests.post(url, json={"refresh": refresh_token}, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        return data["data"]["access"]
    except (KeyError, requests.exceptions.RequestException) as exc:
        raise RuntimeError(f"Failed to refresh JWT: {exc}") from exc


class _AuthState:
    """
    Mutable holder for the current access + refresh token pair.

    Passed into the HTTP helpers so they can perform a single transparent
    re-auth on 401 (try refresh first; fall back to full re-login) without
    the caller needing to manage token state explicitly.
    """

    def __init__(self, base_url: str, username: str, timeout: int) -> None:
        self.base_url = base_url
        self.username = username
        self.timeout = timeout
        self.access_token: str = ""
        self.refresh_token: str = ""

    def login(self) -> None:
        """Perform a full login and update both tokens."""
        self.access_token, self.refresh_token = obtain_jwt(
            self.base_url, self.username, self.timeout
        )

    def reauth(self) -> None:
        """
        Attempt token refresh first; fall back to full re-login if refresh fails.

        Updates self.access_token (and self.refresh_token on full re-login).
        """
        try:
            self.access_token = _refresh_access_token(
                self.base_url, self.refresh_token, self.timeout
            )
            print("  [AUTH] Token refreshed via /auth/refresh/.", file=sys.stderr)
        except RuntimeError:
            print(
                "  [AUTH] Refresh failed; re-logging in via /auth/login/ …",
                file=sys.stderr,
            )
            self.login()
            print("  [AUTH] Re-login successful.", file=sys.stderr)

    def apply(self, session: requests.Session) -> None:
        """Set the Authorization header on an existing session."""
        session.headers.update({"Authorization": f"Bearer {self.access_token}"})


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------

def _http_post_with_retry(
    session: requests.Session,
    url: str,
    payload: dict,
    timeout: int,
    retries: int,
    auth_state: _AuthState | None = None,
) -> dict:
    """
    POST JSON payload with retry on transient errors.  Returns parsed JSON.

    On a 401 response, re-authenticates once via auth_state (refresh → re-login)
    and retries the request immediately.  This re-auth path is distinct from the
    transient-error backoff path (5xx / 429).
    """
    reauthed = False
    last_exc: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            resp = session.post(url, json=payload, timeout=timeout)
            if resp.status_code == 401 and auth_state is not None and not reauthed:
                # Token expired or invalid — re-auth once and retry immediately.
                print(
                    f"  [AUTH] 401 on {url}; re-authenticating …",
                    file=sys.stderr,
                )
                auth_state.reauth()
                auth_state.apply(session)
                reauthed = True
                # Do not count this against the transient-error retry budget;
                # restart the inner attempt from the top.
                resp = session.post(url, json=payload, timeout=timeout)
                if resp.status_code == 401:
                    raise RuntimeError(
                        f"POST {url} returned 401 even after re-authentication. "
                        "Check that the auth username is valid and the backend is reachable."
                    )
            if resp.status_code == 429 or resp.status_code >= 500:
                # Transient server error — backoff and retry.
                wait = 0.5 * attempt
                print(
                    f"  [WARN] HTTP {resp.status_code} on attempt {attempt}/{retries}; "
                    f"retrying in {wait:.1f}s …",
                    file=sys.stderr,
                )
                time.sleep(wait)
                continue
            resp.raise_for_status()
            return resp.json()
        except requests.exceptions.Timeout as exc:
            last_exc = exc
            print(
                f"  [WARN] Timeout on attempt {attempt}/{retries}; retrying …",
                file=sys.stderr,
            )
            time.sleep(0.5 * attempt)
        except requests.exceptions.RequestException as exc:
            raise RuntimeError(f"HTTP error calling {url}: {exc}") from exc
    raise RuntimeError(
        f"POST {url} failed after {retries} attempts. Last error: {last_exc}"
    )


# ---------------------------------------------------------------------------
# Neo4j data access
# ---------------------------------------------------------------------------

def get_neo4j_driver(uri: str, user: str, password: str):
    """Create and verify a Neo4j driver connection."""
    try:
        driver = GraphDatabase.driver(uri, auth=(user, password))
        driver.verify_connectivity()
        return driver
    except ServiceUnavailable as exc:
        raise RuntimeError(
            f"Cannot connect to Neo4j at {uri}. Is it running? ({exc})"
        ) from exc
    except Exception as exc:
        raise RuntimeError(f"Neo4j connection error: {exc}") from exc


def fetch_dataset_scale(driver) -> dict[str, int]:
    """Return total user and rating counts from Neo4j (for thesis provenance)."""
    with driver.session() as session:
        result = session.execute_read(
            lambda tx: tx.run(
                "MATCH (u:User)-[:RATED]->(:Movie) "
                "RETURN count(DISTINCT u) AS userCount, count(*) AS ratingCount"
            ).single()
        )
        if result is None:
            return {"userCount": 0, "ratingCount": 0}
        return {"userCount": result["userCount"], "ratingCount": result["ratingCount"]}


def fetch_qualifying_users(driver, min_ratings: int) -> list[dict[str, Any]]:
    """
    Return list of {userId, ratingCount} for users with at least min_ratings.

    Only dataset users (userId < 1_000_000_000) are considered, ensuring
    we evaluate on users with real MovieLens rating histories.
    """
    with driver.session() as session:
        records = session.execute_read(
            lambda tx: list(tx.run(
                """
                MATCH (u:User)-[:RATED]->(:Movie)
                WHERE u.userId < 1000000000
                WITH u, count(*) AS ratingCount
                WHERE ratingCount >= $minRatings
                RETURN u.userId AS userId, ratingCount
                ORDER BY u.userId ASC
                """,
                minRatings=min_ratings,
            ))
        )
        return [{"userId": int(r["userId"]), "ratingCount": int(r["ratingCount"])} for r in records]


def fetch_user_ratings(driver, user_id: int) -> list[dict[str, Any]]:
    """Return all (movieId, rating) pairs rated by user_id, sorted by movieId."""
    with driver.session() as session:
        records = session.execute_read(
            lambda tx: list(tx.run(
                "MATCH (u:User {userId: $userId})-[r:RATED]->(m:Movie) "
                "RETURN m.movieId AS movieId, r.rating AS rating "
                "ORDER BY m.movieId ASC",
                userId=user_id,
            ))
        )
        return [{"movieId": int(r["movieId"]), "rating": float(r["rating"])} for r in records]


def fetch_movie_global_means(driver, movie_ids: list[int]) -> dict[int, float | None]:
    """
    Return global mean rating for each movieId in movie_ids.

    NOTE: No hold-out exclusion is applied (standard global-mean baseline).
    Each individual held-out interaction contributes a negligible amount
    to a pooled mean across N raters.  This is documented as a limitation.
    """
    if not movie_ids:
        return {}
    with driver.session() as session:
        records = session.execute_read(
            lambda tx: list(tx.run(
                """
                MATCH (m:Movie)<-[r:RATED]-(:User)
                WHERE m.movieId IN $movieIds
                RETURN m.movieId AS movieId, avg(r.rating) AS meanRating
                """,
                movieIds=movie_ids,
            ))
        )
        return {int(r["movieId"]): float(r["meanRating"]) if r["meanRating"] is not None else None
                for r in records}


def fetch_all_movie_ids(driver) -> list[int]:
    """Return all movieId values in the graph (for negative sampling)."""
    with driver.session() as session:
        records = session.execute_read(
            lambda tx: list(tx.run("MATCH (m:Movie) RETURN m.movieId AS movieId ORDER BY m.movieId ASC"))
        )
        return [int(r["movieId"]) for r in records]


# ---------------------------------------------------------------------------
# Hold-out split
# ---------------------------------------------------------------------------

def make_holdout_split(ratings: list[dict], seed: int) -> tuple[list[dict], list[dict]]:
    """
    Deterministically split ratings into train (80%) and test (20%).

    Ratings are sorted by movieId (stable order), then a seeded random
    shuffle picks the test indices.  The test set size is ceil(0.2 * n).

    Returns (train_ratings, test_ratings).
    """
    n = len(ratings)
    test_size = math.ceil(0.2 * n)
    rng = random.Random(seed)
    indices = list(range(n))
    rng.shuffle(indices)
    test_indices = set(indices[:test_size])
    train = [ratings[i] for i in range(n) if i not in test_indices]
    test = [ratings[i] for i in range(n) if i in test_indices]
    return train, test


# ---------------------------------------------------------------------------
# Metric helpers
# ---------------------------------------------------------------------------

def _dcg(ranked_relevant: list[bool], k: int) -> float:
    """Compute DCG@K with binary relevance."""
    dcg = 0.0
    for i, rel in enumerate(ranked_relevant[:k]):
        if rel:
            dcg += 1.0 / math.log2(i + 2)  # log2(rank+1), rank is 1-based -> i+2
    return dcg


def _ndcg(ranked_relevant: list[bool], n_relevant: int, k: int) -> float:
    """Compute NDCG@K.  Returns 0 when n_relevant == 0."""
    if n_relevant == 0:
        return 0.0
    ideal_relevant = [True] * min(n_relevant, k) + [False] * max(0, k - n_relevant)
    idcg = _dcg(ideal_relevant, k)
    if idcg == 0.0:
        return 0.0
    return _dcg(ranked_relevant, k) / idcg


def compute_ranking_metrics(
    top_k_movie_ids: list[int],
    relevant_movie_ids: set[int],
    k: int,
) -> dict[str, float]:
    """
    Compute Precision@K, Recall@K, NDCG@K for a single user.

    top_k_movie_ids : the top-K recommended movie IDs (ordered, len <= K)
    relevant_movie_ids : set of held-out movies rated >= LIKE_THRESHOLD
    k : cutoff

    Returns dict with keys precision, recall, ndcg (all floats 0-1).
    """
    n_rel = len(relevant_movie_ids)
    if n_rel == 0:
        return {"precision": 0.0, "recall": 0.0, "ndcg": 0.0, "skipped": True}
    hits = [mid in relevant_movie_ids for mid in top_k_movie_ids[:k]]
    n_hits = sum(hits)
    precision = n_hits / k if k > 0 else 0.0
    recall = n_hits / n_rel if n_rel > 0 else 0.0
    ndcg = _ndcg(hits, n_rel, k)
    return {"precision": precision, "recall": recall, "ndcg": ndcg, "skipped": False}


# ---------------------------------------------------------------------------
# Prediction helpers — shared for both USER_CF and ITEM_CF
# ---------------------------------------------------------------------------

def predict_rating_via_eval_endpoint(
    session: requests.Session,
    eval_url: str,
    user_id: int,
    movie_id: int,
    exclude_movie_ids: list[int],
    method: str,
    timeout: int,
    retries: int,
    auth_state: _AuthState | None = None,
) -> dict[str, Any]:
    """
    Call POST /api/v1/eval/predict-rating/ with a specified method and return
    the response data dict.

    method: 'USER_CF' | 'ITEM_CF'
    excludeMovieIds is the full held-out test set T_u (leak-free guarantee).

    NOTE: The eval endpoint does NOT accept an engine parameter.  It uses the
    same predictor implementations regardless of which engine is configured on
    the server.  The engine param on this script is provenance-only.
    """
    payload = {
        "userId": user_id,
        "movieId": movie_id,
        "excludeMovieIds": exclude_movie_ids,
        "method": method,
    }
    response_json = _http_post_with_retry(
        session, eval_url, payload, timeout, retries, auth_state=auth_state
    )
    return response_json["data"]


def score_candidates_via_eval_endpoint(
    session: requests.Session,
    eval_url: str,
    user_id: int,
    candidate_movie_ids: list[int],
    exclude_movie_ids: list[int],
    method: str,
    timeout: int,
    retries: int,
    auth_state: _AuthState | None = None,
) -> list[tuple[int, float | None]]:
    """
    Score each candidate movie for user_id using the predict-rating endpoint
    with the specified method ('USER_CF' or 'ITEM_CF').

    Returns list of (movieId, score) sorted by score DESC (None placed last).
    """
    scored: list[tuple[int, float | None]] = []
    for mid in candidate_movie_ids:
        result = predict_rating_via_eval_endpoint(
            session, eval_url, user_id, mid, exclude_movie_ids, method,
            timeout, retries, auth_state=auth_state,
        )
        scored.append((mid, result.get("predictedRating")))

    # Sort: non-null scores descending, then None last.
    def sort_key(item: tuple[int, float | None]) -> tuple[int, float]:
        _, score = item
        return (0 if score is not None else 1, -(score if score is not None else 0.0))

    scored.sort(key=sort_key)
    return scored


# ---------------------------------------------------------------------------
# Main evaluation logic
# ---------------------------------------------------------------------------

def run_evaluation(args: argparse.Namespace) -> dict[str, Any]:
    """
    Execute the full accuracy evaluation and return a results dict.

    The returned dict is also written to args.output_file and
    a Markdown table is printed to stdout.
    """
    rng = random.Random(args.seed)

    # ------------------------------------------------------------------
    # 1. Connect to Neo4j and gather dataset metadata
    # ------------------------------------------------------------------
    print("[1/7] Connecting to Neo4j …", file=sys.stderr)
    neo4j_password = args.neo4j_password or os.environ.get("NEO4J_PASSWORD", "")
    if not neo4j_password:
        raise RuntimeError(
            "Neo4j password not provided.  Set NEO4J_PASSWORD env var or --neo4j-password."
        )
    driver = get_neo4j_driver(args.neo4j_uri, args.neo4j_user, neo4j_password)

    scale = fetch_dataset_scale(driver)
    print(
        f"  Dataset scale: {scale['userCount']} users, {scale['ratingCount']} ratings",
        file=sys.stderr,
    )

    # ------------------------------------------------------------------
    # 2. Sample validation users
    # ------------------------------------------------------------------
    print(f"[2/7] Sampling validation users (min_ratings={args.min_ratings}) …", file=sys.stderr)
    qualifying = fetch_qualifying_users(driver, args.min_ratings)
    print(f"  Qualifying users (>= {args.min_ratings} ratings): {len(qualifying)}", file=sys.stderr)

    if not qualifying:
        raise RuntimeError(
            f"No users found with >= {args.min_ratings} ratings. "
            "Lower --min-ratings or check Neo4j data."
        )

    # Deterministic sample
    sample_users = list(qualifying)
    rng.shuffle(sample_users)
    sample_users = sample_users[: args.n_users]
    actual_n_users = len(sample_users)
    print(f"  Sampled {actual_n_users} validation users (seed={args.seed})", file=sys.stderr)

    # ------------------------------------------------------------------
    # 3. Fetch all movie IDs for negative sampling
    # ------------------------------------------------------------------
    print("[3/7] Fetching full movie catalogue for negative sampling …", file=sys.stderr)
    all_movie_ids = fetch_all_movie_ids(driver)
    print(f"  Total movies in graph: {len(all_movie_ids)}", file=sys.stderr)

    # ------------------------------------------------------------------
    # 4. Obtain JWT for eval endpoint
    # ------------------------------------------------------------------
    print(f"[4/7] Obtaining JWT (username={args.auth_username!r}) …", file=sys.stderr)
    eval_auth = _AuthState(args.base_url, args.auth_username, args.timeout)
    try:
        eval_auth.login()
    except RuntimeError as exc:
        raise RuntimeError(
            f"Login failed for eval user '{args.auth_username}' at {args.base_url}. "
            f"Is the backend running? Details: {exc}"
        ) from exc
    print("  JWT obtained.", file=sys.stderr)
    print(
        f"  Engine label for this run: {args.engine!r} "
        "(provenance only — eval predictor is engine-independent)",
        file=sys.stderr,
    )

    eval_url = f"{args.base_url}/api/v1/eval/predict-rating/"
    k_list: list[int] = args.k_list

    http_session = requests.Session()
    eval_auth.apply(http_session)

    # ------------------------------------------------------------------
    # 5. Per-user hold-out split + metric accumulation
    # ------------------------------------------------------------------
    print(
        f"[5/7] Running per-user hold-out evaluation ({actual_n_users} users) …",
        file=sys.stderr,
    )

    # Accumulators for User-CF rating prediction (MAE/RMSE)
    ub_rating_errors: list[float] = []
    ub_rating_sq_errors: list[float] = []
    ub_null_count = 0
    ub_total_pairs = 0

    # Accumulators for Item-CF rating prediction (MAE/RMSE)
    ib_rating_errors: list[float] = []
    ib_rating_sq_errors: list[float] = []
    ib_null_count = 0
    ib_total_pairs = 0

    # Accumulators for Global-mean baseline (MAE/RMSE)
    gtr_rating_errors: list[float] = []
    gtr_rating_sq_errors: list[float] = []
    gtr_null_count = 0

    # Accumulators for ranking metrics: {k: {method: [per-user metric dicts]}}
    ranking_accumulator: dict[int, dict[str, list[dict]]] = {
        k: {"user_cf": [], "item_cf": [], "global_tr": []}
        for k in k_list
    }
    ranking_skipped_counts: dict[str, int] = {"user_cf": 0, "item_cf": 0, "global_tr": 0}

    # Per-user detail for JSON output
    per_user_results: list[dict[str, Any]] = []

    for idx, user_info in enumerate(sample_users):
        user_id = user_info["userId"]
        print(
            f"  [{idx + 1}/{actual_n_users}] userId={user_id} …",
            end=" ",
            file=sys.stderr,
        )
        t_start = time.perf_counter()

        # 5a. Fetch user's full ratings and split
        all_ratings = fetch_user_ratings(driver, user_id)
        if not all_ratings:
            print("SKIP (no ratings)", file=sys.stderr)
            continue

        train_ratings, test_ratings = make_holdout_split(all_ratings, seed=args.seed + user_id)
        test_movie_ids: list[int] = [r["movieId"] for r in test_ratings]
        test_rating_map: dict[int, float] = {r["movieId"]: r["rating"] for r in test_ratings}
        train_movie_id_set: set[int] = {r["movieId"] for r in train_ratings}

        # Relevant set for ranking (held-out movies rated >= like_threshold)
        relevant_set: set[int] = {
            r["movieId"] for r in test_ratings if r["rating"] >= args.like_threshold
        }

        # 5b. User-Based CF — rating prediction (MAE/RMSE)
        ub_total_pairs += len(test_movie_ids)
        for movie_id in test_movie_ids:
            result = predict_rating_via_eval_endpoint(
                http_session, eval_url, user_id, movie_id, test_movie_ids,
                "USER_CF", args.timeout, args.retries, auth_state=eval_auth,
            )
            predicted = result.get("predictedRating")
            actual = test_rating_map[movie_id]
            if predicted is None:
                ub_null_count += 1
            else:
                err = abs(predicted - actual)
                ub_rating_errors.append(err)
                ub_rating_sq_errors.append(err ** 2)

        # 5c. Item-Based CF — rating prediction (MAE/RMSE) — LEAK-FREE via eval endpoint
        ib_total_pairs += len(test_movie_ids)
        for movie_id in test_movie_ids:
            result = predict_rating_via_eval_endpoint(
                http_session, eval_url, user_id, movie_id, test_movie_ids,
                "ITEM_CF", args.timeout, args.retries, auth_state=eval_auth,
            )
            predicted = result.get("predictedRating")
            actual = test_rating_map[movie_id]
            if predicted is None:
                ib_null_count += 1
            else:
                err = abs(predicted - actual)
                ib_rating_errors.append(err)
                ib_rating_sq_errors.append(err ** 2)

        # 5d. Global-mean baseline — rating prediction (MAE/RMSE)
        movie_means = fetch_movie_global_means(driver, test_movie_ids)
        for movie_id in test_movie_ids:
            actual = test_rating_map[movie_id]
            mean_pred = movie_means.get(movie_id)
            if mean_pred is None:
                gtr_null_count += 1
            else:
                err = abs(mean_pred - actual)
                gtr_rating_errors.append(err)
                gtr_rating_sq_errors.append(err ** 2)

        # 5e. Build candidate pool for ranking
        # Candidate pool = T_u (held-out) UNION N random non-rated movies
        rated_ids = train_movie_id_set | set(test_movie_ids)
        unrated_ids = [mid for mid in all_movie_ids if mid not in rated_ids]
        n_neg = min(args.sample_negatives, len(unrated_ids))
        neg_rng = random.Random(args.seed + user_id + 1)  # deterministic per user
        sampled_negatives = neg_rng.sample(unrated_ids, n_neg)
        candidate_pool = list(test_movie_ids) + sampled_negatives

        # 5f. User-Based CF ranking (leak-free via eval endpoint)
        scored_ub = score_candidates_via_eval_endpoint(
            http_session, eval_url, user_id, candidate_pool, test_movie_ids,
            "USER_CF", args.timeout, args.retries, auth_state=eval_auth,
        )
        ub_ranked_movie_ids = [mid for mid, _ in scored_ub]

        # 5g. Item-Based CF ranking (LEAK-FREE via eval endpoint — replaces prior
        #     identity-impersonation approach that used the live /recommendations/item-based/).
        #     Candidate pool is IDENTICAL to User-CF for full comparability.
        scored_ib = score_candidates_via_eval_endpoint(
            http_session, eval_url, user_id, candidate_pool, test_movie_ids,
            "ITEM_CF", args.timeout, args.retries, auth_state=eval_auth,
        )
        ib_ranked_movie_ids = [mid for mid, _ in scored_ib]

        # 5h. Global Top-Rated baseline ranking (rank by movie mean DESC)
        all_means = fetch_movie_global_means(driver, candidate_pool)
        gtr_scored = sorted(
            candidate_pool,
            key=lambda mid: all_means.get(mid) or 0.0,
            reverse=True,
        )
        gtr_ranked_movie_ids = list(gtr_scored)

        # 5i. Compute ranking metrics for each K
        user_ranking_result: dict[str, Any] = {}
        for k in k_list:
            # User-CF
            ub_metrics = compute_ranking_metrics(ub_ranked_movie_ids, relevant_set, k)
            ranking_accumulator[k]["user_cf"].append(ub_metrics)
            if ub_metrics.get("skipped"):
                ranking_skipped_counts["user_cf"] += 1

            # Item-CF (leak-free)
            ib_metrics = compute_ranking_metrics(ib_ranked_movie_ids, relevant_set, k)
            ranking_accumulator[k]["item_cf"].append(ib_metrics)
            if ib_metrics.get("skipped"):
                ranking_skipped_counts["item_cf"] += 1

            # Global Top-Rated
            gtr_metrics = compute_ranking_metrics(gtr_ranked_movie_ids, relevant_set, k)
            ranking_accumulator[k]["global_tr"].append(gtr_metrics)
            if gtr_metrics.get("skipped"):
                ranking_skipped_counts["global_tr"] += 1

            user_ranking_result[f"k{k}"] = {
                "user_cf": ub_metrics,
                "item_cf": ib_metrics,
                "global_tr": gtr_metrics,
            }

        elapsed = time.perf_counter() - t_start
        print(
            f"done ({elapsed:.1f}s, test={len(test_movie_ids)}, relevant={len(relevant_set)})",
            file=sys.stderr,
        )

        per_user_results.append({
            "userId": user_id,
            "trainSize": len(train_ratings),
            "testSize": len(test_ratings),
            "relevantSize": len(relevant_set),
            "ranking": user_ranking_result,
        })

    # ------------------------------------------------------------------
    # 6. Aggregate metrics
    # ------------------------------------------------------------------
    print("[6/7] Aggregating metrics …", file=sys.stderr)

    def _mean(xs: list[float]) -> float | None:
        return sum(xs) / len(xs) if xs else None

    def _rmse(sq_errors: list[float]) -> float | None:
        if not sq_errors:
            return None
        return math.sqrt(sum(sq_errors) / len(sq_errors))

    ub_mae = _mean(ub_rating_errors)
    ub_rmse = _rmse(ub_rating_sq_errors)
    ub_coverage = (
        len(ub_rating_errors) / ub_total_pairs if ub_total_pairs > 0 else 0.0
    )

    ib_mae = _mean(ib_rating_errors)
    ib_rmse = _rmse(ib_rating_sq_errors)
    ib_coverage = (
        len(ib_rating_errors) / ib_total_pairs if ib_total_pairs > 0 else 0.0
    )

    gtr_mae = _mean(gtr_rating_errors)
    gtr_rmse = _rmse(gtr_rating_sq_errors)

    def _avg_ranking(k: int, method: str, metric: str) -> float | None:
        vals = [
            m[metric]
            for m in ranking_accumulator[k][method]
            if not m.get("skipped")
        ]
        return _mean(vals)

    ranking_summary: dict[str, Any] = {}
    for k in k_list:
        ranking_summary[f"k{k}"] = {
            "user_cf": {
                "precision": _avg_ranking(k, "user_cf", "precision"),
                "recall": _avg_ranking(k, "user_cf", "recall"),
                "ndcg": _avg_ranking(k, "user_cf", "ndcg"),
                "users_evaluated": sum(1 for m in ranking_accumulator[k]["user_cf"] if not m.get("skipped")),
                "users_skipped": ranking_skipped_counts["user_cf"],
            },
            "item_cf": {
                "precision": _avg_ranking(k, "item_cf", "precision"),
                "recall": _avg_ranking(k, "item_cf", "recall"),
                "ndcg": _avg_ranking(k, "item_cf", "ndcg"),
                "users_evaluated": sum(1 for m in ranking_accumulator[k]["item_cf"] if not m.get("skipped")),
                "users_skipped": ranking_skipped_counts["item_cf"],
            },
            "global_tr": {
                "precision": _avg_ranking(k, "global_tr", "precision"),
                "recall": _avg_ranking(k, "global_tr", "recall"),
                "ndcg": _avg_ranking(k, "global_tr", "ndcg"),
                "users_evaluated": sum(1 for m in ranking_accumulator[k]["global_tr"] if not m.get("skipped")),
                "users_skipped": ranking_skipped_counts["global_tr"],
            },
        }

    results: dict[str, Any] = {
        "metadata": {
            "seed": args.seed,
            "min_ratings": args.min_ratings,
            "n_users_requested": args.n_users,
            "n_users_actual": actual_n_users,
            "like_threshold": args.like_threshold,
            "sample_negatives": args.sample_negatives,
            "k_list": k_list,
            "base_url": args.base_url,
            "neo4j_uri": args.neo4j_uri,
            "dataset_scale": scale,
            "engine_label": args.engine,
            "engine_note": (
                "Engine label is provenance-only. The eval predict-rating endpoint "
                "does not accept an engine parameter — both USER_CF and ITEM_CF "
                "predictor implementations are engine-independent."
            ),
        },
        "rating_prediction": {
            "user_cf": {
                "mae": ub_mae,
                "rmse": ub_rmse,
                "coverage": ub_coverage,
                "n_pairs_total": ub_total_pairs,
                "n_pairs_predicted": len(ub_rating_errors),
                "n_pairs_null": ub_null_count,
                "methodology": "Leak-free via POST /api/v1/eval/predict-rating/ with method='USER_CF' and excludeMovieIds=T_u",
            },
            "item_cf": {
                "mae": ib_mae,
                "rmse": ib_rmse,
                "coverage": ib_coverage,
                "n_pairs_total": ib_total_pairs,
                "n_pairs_predicted": len(ib_rating_errors),
                "n_pairs_null": ib_null_count,
                "methodology": (
                    "Leak-free via POST /api/v1/eval/predict-rating/ with method='ITEM_CF' "
                    "and excludeMovieIds=T_u. "
                    "Three-tier fallback: ITEM_CF -> MOVIE_MEAN -> GLOBAL_MEAN. "
                    "Replaces prior N/A placeholder — real measured values."
                ),
            },
            "global_tr": {
                "mae": gtr_mae,
                "rmse": gtr_rmse,
                "n_pairs_predicted": len(gtr_rating_errors),
                "n_pairs_null": gtr_null_count,
                "methodology": (
                    "Movie global mean from Neo4j; does not exclude the individual "
                    "held-out (u,m) pair (negligible bias at population scale; "
                    "standard non-personalised baseline practice)."
                ),
            },
        },
        "ranking": ranking_summary,
        "per_user": per_user_results,
    }

    # ------------------------------------------------------------------
    # 7. Write JSON output
    # ------------------------------------------------------------------
    output_path = args.output_file
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2, default=str)
    print(f"[7/7] Raw results written to {output_path}", file=sys.stderr)

    driver.close()
    return results


# ---------------------------------------------------------------------------
# Markdown table renderer
# ---------------------------------------------------------------------------

def _fmt(val: float | None, fmt: str = ".4f") -> str:
    if val is None:
        return "N/A"
    return format(val, fmt)


def print_markdown_table(results: dict[str, Any]) -> None:
    """Print a clean Markdown table of accuracy results to stdout."""
    meta = results["metadata"]
    rp = results["rating_prediction"]
    rk = results["ranking"]
    k_list = meta["k_list"]
    scale = meta["dataset_scale"]
    engine_label = meta.get("engine_label", "optimized")

    print()
    print("# Recommender Accuracy Evaluation Results")
    print()
    print(f"- **Date produced by:** evaluate_accuracy.py (real measured data — no simulated values)")
    print(f"- **Random seed:** {meta['seed']}")
    print(f"- **Validation users:** {meta['n_users_actual']} sampled (requested {meta['n_users_requested']}, min_ratings={meta['min_ratings']})")
    print(f"- **Like threshold (relevant):** >= {meta['like_threshold']}")
    print(f"- **Sampled negatives per user:** {meta['sample_negatives']}")
    print(f"- **Dataset scale (Neo4j):** {scale['userCount']} users, {scale['ratingCount']} ratings")
    print(f"- **K values:** {', '.join(str(k) for k in k_list)}")
    print(f"- **Engine label (provenance):** {engine_label} — accuracy metrics are engine-independent at the predictor level")
    print()
    print("## Rating Prediction (MAE / RMSE)")
    print()
    print("| Method | MAE | RMSE | Coverage | Notes |")
    print("|---|---|---|---|---|")

    ub = rp["user_cf"]
    cov = f"{ub['coverage']:.1%} ({ub['n_pairs_predicted']}/{ub['n_pairs_total']})"
    print(f"| **User-Based CF** | {_fmt(ub['mae'])} | {_fmt(ub['rmse'])} | {cov} | Leak-free via /eval/predict-rating/ method=USER_CF excludeMovieIds=T_u |")

    ib = rp["item_cf"]
    ib_cov = f"{ib['coverage']:.1%} ({ib['n_pairs_predicted']}/{ib['n_pairs_total']})"
    print(f"| **Item-Based CF** | {_fmt(ib['mae'])} | {_fmt(ib['rmse'])} | {ib_cov} | Leak-free via /eval/predict-rating/ method=ITEM_CF excludeMovieIds=T_u [^1] |")

    gtr = rp["global_tr"]
    gtr_cov = f"{gtr['n_pairs_predicted']}/{ub['n_pairs_total']}" if ub["n_pairs_total"] > 0 else "—"
    print(f"| **Global Top Rated** | {_fmt(gtr['mae'])} | {_fmt(gtr['rmse'])} | {gtr_cov} | Movie global mean; [^2] does not exclude individual held-out pair |")

    print()
    print(
        "[^1] **Item-Based CF MAE/RMSE:** Measured via the leak-free item-based predictor "
        "(POST /eval/predict-rating/ method='ITEM_CF', excludeMovieIds=T_u). "
        "Three-tier fallback: ITEM_CF -> MOVIE_MEAN -> GLOBAL_MEAN. "
        "Coverage < 100% occurs when no qualifying seed movies exist for a user."
    )
    print("[^2] **Global baseline limitation:** The global movie mean is computed over all ratings including the individual held-out (u,m) pair. This is standard practice for non-personalised baselines; the bias is negligible at population scale.")
    print()

    print("## Ranking Metrics")
    print()

    for k in k_list:
        kdata = rk[f"k{k}"]
        print(f"### K = {k}")
        print()
        print("| Method | Precision@K | Recall@K | NDCG@K | Users Evaluated |")
        print("|---|---|---|---|---|")
        ub_r = kdata["user_cf"]
        print(
            f"| **User-Based CF** | {_fmt(ub_r['precision'])} | {_fmt(ub_r['recall'])} | "
            f"{_fmt(ub_r['ndcg'])} | {ub_r['users_evaluated']} ({ub_r['users_skipped']} skipped — empty relevant set) |"
        )
        ib_r = kdata["item_cf"]
        print(
            f"| **Item-Based CF** | {_fmt(ib_r['precision'])} | {_fmt(ib_r['recall'])} | "
            f"{_fmt(ib_r['ndcg'])} | {ib_r['users_evaluated']} ({ib_r['users_skipped']} skipped) |"
        )
        gtr_r = kdata["global_tr"]
        print(
            f"| **Global Top Rated** | {_fmt(gtr_r['precision'])} | {_fmt(gtr_r['recall'])} | "
            f"{_fmt(gtr_r['ndcg'])} | {gtr_r['users_evaluated']} ({gtr_r['users_skipped']} skipped) |"
        )
        print()

    print(
        "[^3] **Methodology change (Item-Based CF ranking):** "
        "Item-based ranking now uses the leak-free item-based predictor "
        "(POST /eval/predict-rating/ method=ITEM_CF, excludeMovieIds=T_u) "
        "instead of the live /recommendations/item-based/ endpoint. "
        "This eliminates prior identity-impersonation bias and makes Item-CF ranking "
        "fully comparable to User-CF ranking. "
        "Candidate pool is identical for both CF methods (T_u UNION sampled negatives)."
    )
    print()
    print(
        "**Candidate-pool protocol (all methods):** "
        f"Candidates = held-out T_u UNION {results['metadata']['sample_negatives']} "
        "randomly sampled non-rated movies (per-user deterministic seed). "
        "User-CF ranked by predictedRating DESC (method=USER_CF, leak-free). "
        "Item-CF ranked by predictedRating DESC (method=ITEM_CF, leak-free). "
        "Global Top Rated ranked by global movie mean DESC. "
        "This is the sampled-negatives ranking evaluation protocol."
    )
    print()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Offline accuracy evaluation for the MovieLens recommender.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--base-url", default="http://localhost:8000",
        help="Backend base URL (default: http://localhost:8000)",
    )
    parser.add_argument(
        "--neo4j-uri", default="bolt://localhost:7687",
        help="Neo4j URI (default: bolt://localhost:7687)",
    )
    parser.add_argument(
        "--neo4j-user", default="neo4j",
        help="Neo4j username (default: neo4j)",
    )
    parser.add_argument(
        "--neo4j-password", default=None,
        help="Neo4j password (default: NEO4J_PASSWORD env var)",
    )
    parser.add_argument(
        "--n-users", type=int, default=200,
        help="Max validation users to sample (default: 200)",
    )
    parser.add_argument(
        "--min-ratings", type=int, default=20,
        help="Min ratings per user to qualify (default: 20)",
    )
    parser.add_argument(
        "--k-list", default="5,10,20",
        help="Comma-separated K values for ranking (default: 5,10,20)",
    )
    parser.add_argument(
        "--seed", type=int, default=42,
        help="Random seed for reproducibility (default: 42)",
    )
    parser.add_argument(
        "--like-threshold", type=float, default=4.0,
        help="Minimum rating to count as relevant (default: 4.0)",
    )
    parser.add_argument(
        "--sample-negatives", type=int, default=100,
        help="Number of random negatives per user for ranking (default: 100)",
    )
    parser.add_argument(
        "--output-file",
        default=os.path.join(os.path.dirname(__file__), "results_accuracy.json"),
        help="Path to write results JSON",
    )
    parser.add_argument(
        "--auth-username", default="eval_accessor",
        help="Username to obtain JWT for the eval endpoint (default: eval_accessor)",
    )
    parser.add_argument(
        "--timeout", type=int, default=60,
        help="HTTP request timeout in seconds (default: 60)",
    )
    parser.add_argument(
        "--retries", type=int, default=3,
        help="Max retries on transient HTTP errors (default: 3)",
    )
    parser.add_argument(
        "--engine", default="optimized", choices=["baseline", "optimized"],
        help=(
            "Engine label for thesis provenance: 'baseline' | 'optimized' (default: optimized). "
            "NOTE: The eval predict-rating endpoint does NOT accept an engine parameter. "
            "Accuracy metrics are engine-independent. This flag is recorded in run metadata only."
        ),
    )

    ns = parser.parse_args()
    ns.k_list = [int(k.strip()) for k in ns.k_list.split(",") if k.strip()]
    if not ns.k_list:
        parser.error("--k-list must contain at least one value")
    return ns


def main() -> None:
    args = parse_args()
    print(
        "evaluate_accuracy.py — MovieLens Recommender Offline Accuracy Evaluation",
        file=sys.stderr,
    )
    print(
        f"  base_url={args.base_url}  neo4j_uri={args.neo4j_uri}  "
        f"seed={args.seed}  n_users={args.n_users}  min_ratings={args.min_ratings}  "
        f"engine_label={args.engine}",
        file=sys.stderr,
    )
    results = run_evaluation(args)
    print_markdown_table(results)


if __name__ == "__main__":
    main()
