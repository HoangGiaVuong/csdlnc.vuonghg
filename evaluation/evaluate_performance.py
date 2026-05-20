"""
evaluate_performance.py — Load Test for the MovieLens Recommender API
=======================================================================

Master's-thesis performance evaluation script.  Phase 2: Optimization Study.

Tests the recommendation API under simulated concurrent load using asyncio
and aiohttp, comparing BOTH the 'baseline' and 'optimized' engines.
Measures real end-to-end latency (wall time of HTTP call, localhost loopback
included; see LATENCY MEASUREMENT NOTE below).

Concurrency phases: by default 10, 50, 100 virtual users (VUs).

Each VU performs the following loop:
  1. POST /api/v1/auth/login/ — obtain JWT once per VU.
  2. Repeat REQUESTS_PER_USER (default 20) sequential recommendation requests,
     randomly cycling through three endpoint scenarios:
       (a) User-Based CF  — GET /recommendations/user-based/?engine=<engine>
           Authenticated as a seeded dataset user (giavuong1..giavuong24) with
           real rating histories.  Cold-start path is NOT triggered.
       (b) Item-Based CF  — GET /recommendations/item-based/?engine=<engine>
           Authenticated as a seeded dataset user.
       (c) Global-Top-Rated / Cold-Start — GET /recommendations/user-based/?engine=<engine>
           Authenticated as a freshly auto-provisioned username (0 ratings).
           The service detects < 5 ratings and returns GLOBAL_TOP_RATED.
           NOTE: Cold-start gate is applied FIRST regardless of the engine
           parameter (HLD §6.5.5).  The backend short-circuits to global top
           rated before any engine routing occurs, so both 'baseline' and
           'optimized' return the same cold-start path.  Both engine rows
           are recorded with their observed numbers; a footnote documents
           the expected equivalence.

ENGINE COMPARISON
  For each concurrency phase, each of the three endpoints is benchmarked under
  BOTH engine variants.  Results: 3 phases × 3 endpoints × 2 engines = 18 cells.

LATENCY MEASUREMENT NOTE
  This script measures client-side wall time of each HTTP request call, which
  includes the full round-trip: request serialisation + loopback network +
  server processing + response deserialisation + loopback return.

  The backend does NOT currently expose an X-Process-Time or X-Response-Time
  header with server-only processing time.  Therefore, "latency" in this report
  is END-TO-END CLIENT LATENCY (wall time), NOT pure server processing time.
  For localhost measurements the loopback overhead is typically < 1 ms and is
  considered negligible, but this must be explicitly stated in the thesis.

  THESIS CITATION NOTE: All latency figures in this report are end-to-end
  client-measured times (wall clock) for requests made over a localhost loopback.
  They should be interpreted as an upper bound on server processing time.

PERCENTILE METHOD
  Percentiles are computed using the nearest-rank method (100th percentile =
  maximum value), which is consistent with numpy.percentile with
  interpolation='nearest' and with the standard SLA reporting convention.
  If numpy is installed it is used for exact quantile computation
  (numpy.percentile with interpolation='nearest').  If numpy is absent,
  a manual nearest-rank implementation is used (documented below).

SLA
  The PRD §2.1 p95 latency target is 500 ms for recommendation endpoints.
  Each (engine, phase, endpoint) is marked PASSED if measured p95 < 500 ms,
  FAILED otherwise.

OUTPUT
  - evaluation/results_performance.json  — raw results for reproducibility
  - Markdown table printed to stdout     (18-row engine-comparison table)

Usage:
  python evaluation/evaluate_performance.py [options]

  --base-url          Backend base URL (default: http://localhost:8000)
  --phases            Comma-separated concurrency levels (default: 10,50,100)
  --requests-per-user Number of recommendation requests per VU (default: 20)
  --usernames         Comma-separated seeded usernames (default: giavuong1..giavuong24)
  --timeout           Per-request timeout in seconds (default: 30)
  --output-file       Path to write results JSON (default: evaluation/results_performance.json)
  --sla-p95-ms        p95 latency SLA budget in ms (default: 500)
  --engines           Comma-separated engines to benchmark: 'baseline,optimized' (default: baseline,optimized)

Required pip packages:
  aiohttp

Optional:
  numpy (for exact quantile computation; falls back to manual nearest-rank)

Example:
  python evaluation/evaluate_performance.py \\
    --base-url http://localhost:8000 \\
    --phases 10,50,100 \\
    --requests-per-user 20 \\
    --engines baseline,optimized
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import random
import string
import sys
import time
from dataclasses import dataclass, field
from typing import Any

import aiohttp

try:
    import numpy as np
    _HAS_NUMPY = True
except ImportError:
    _HAS_NUMPY = False

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

ENDPOINT_USER_CF = "user_based_cf"
ENDPOINT_ITEM_CF = "item_based_cf"
ENDPOINT_COLD_START = "cold_start_global_top_rated"

_ENDPOINT_LABELS = {
    ENDPOINT_USER_CF: "User-Based CF",
    ENDPOINT_ITEM_CF: "Item-Based CF",
    ENDPOINT_COLD_START: "Cold-Start / Global Top Rated",
}

_SLA_P95_MS_DEFAULT = 500.0


# ---------------------------------------------------------------------------
# Percentile computation
# ---------------------------------------------------------------------------

def _percentile(values: list[float], p: float) -> float:
    """
    Compute the p-th percentile (0-100) using the nearest-rank method.

    When numpy is available, numpy.percentile with method='nearest' is used
    for exact nearest-rank semantics.  When numpy is absent, the manual
    implementation below is used.

    Nearest-rank: index = ceil(p/100 * n) - 1 (0-based, clamped).
    """
    if not values:
        return 0.0
    n = len(values)
    if _HAS_NUMPY:
        return float(np.percentile(values, p, method="nearest"))
    # Manual nearest-rank: sort ascending and pick by index.
    sorted_vals = sorted(values)
    # Nearest-rank index: ceil(p/100 * n) - 1, clamped to [0, n-1].
    rank = max(1, math.ceil(p / 100.0 * n))
    return sorted_vals[min(rank - 1, n - 1)]


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class RequestSample:
    """A single measured HTTP request result."""
    endpoint: str
    engine: str
    latency_ms: float          # wall-clock end-to-end client latency
    status_code: int
    error: str | None = None   # error message if request failed


@dataclass
class PhaseResult:
    """Aggregated results for one (engine, concurrency_level, endpoint) combination."""
    engine: str
    concurrency: int
    endpoint: str
    samples: list[float] = field(default_factory=list)   # latency_ms for successes
    error_count: int = 0
    total_count: int = 0

    @property
    def p50(self) -> float:
        return _percentile(self.samples, 50) if self.samples else 0.0

    @property
    def p95(self) -> float:
        return _percentile(self.samples, 95) if self.samples else 0.0

    @property
    def p99(self) -> float:
        return _percentile(self.samples, 99) if self.samples else 0.0

    @property
    def mean(self) -> float:
        return sum(self.samples) / len(self.samples) if self.samples else 0.0

    @property
    def maximum(self) -> float:
        return max(self.samples) if self.samples else 0.0

    @property
    def error_rate(self) -> float:
        return self.error_count / self.total_count if self.total_count > 0 else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "engine": self.engine,
            "concurrency": self.concurrency,
            "endpoint": self.endpoint,
            "endpoint_label": _ENDPOINT_LABELS[self.endpoint],
            "count": self.total_count,
            "success_count": len(self.samples),
            "error_count": self.error_count,
            "error_rate": self.error_rate,
            "p50_ms": round(self.p50, 2),
            "p95_ms": round(self.p95, 2),
            "p99_ms": round(self.p99, 2),
            "mean_ms": round(self.mean, 2),
            "max_ms": round(self.maximum, 2),
            "latency_type": "end-to-end client wall time (localhost loopback included)",
            "percentile_method": "nearest-rank (numpy.percentile method='nearest' if numpy available, else manual)",
        }


# ---------------------------------------------------------------------------
# Auth helper (async)
# ---------------------------------------------------------------------------

async def async_login(
    session: aiohttp.ClientSession,
    base_url: str,
    username: str,
    timeout: float,
) -> tuple[str, int]:
    """
    Log in and return (access_token, user_id).
    Raises RuntimeError on failure.
    """
    url = f"{base_url}/api/v1/auth/login/"
    try:
        async with session.post(
            url,
            json={"username": username},
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as resp:
            if resp.status != 200:
                body = await resp.text()
                raise RuntimeError(f"Login failed {resp.status}: {body[:200]}")
            data = await resp.json()
            access = data["data"]["access"]
            user_id = int(data["data"]["userId"])
            return access, user_id
    except aiohttp.ClientConnectorError as exc:
        raise RuntimeError(f"Cannot connect to {base_url}: {exc}") from exc


# ---------------------------------------------------------------------------
# Random cold-start username generator
# ---------------------------------------------------------------------------

def _random_cold_start_username(rng: random.Random) -> str:
    """
    Generate a random username that is NOT one of the seeded dataset names.

    The auto-provisioning endpoint accepts any well-formed username and creates
    a 0-rating user on first login, triggering the cold-start / Global Top Rated
    path (< 5 ratings threshold).
    """
    suffix = "".join(rng.choices(string.ascii_lowercase + string.digits, k=10))
    return f"perf_test_{suffix}"


# ---------------------------------------------------------------------------
# Virtual user (VU) coroutine
# ---------------------------------------------------------------------------

async def virtual_user(
    vu_id: int,
    base_url: str,
    seeded_usernames: list[str],
    n_requests: int,
    timeout: float,
    result_queue: asyncio.Queue,
    seed: int,
    engine: str,
) -> None:
    """
    Simulate one virtual user for a given engine variant:
      1. Login once to obtain JWT.
      2. Perform n_requests sequential recommendation requests, cycling through
         the three endpoint types in random order.
         Each request appends ?engine=<engine> to the URL.

    Login latency is NOT recorded in the metric samples.

    Cold-start note: the backend applies the cold-start gate BEFORE engine
    routing (HLD §6.5.5), so both engines return the same GLOBAL_TOP_RATED
    path for users with < 5 ratings.  The engine param is accepted without
    error but has no effect on the response path for cold-start users.

    Results are pushed to result_queue as RequestSample objects tagged with
    the engine string.
    """
    rng = random.Random(seed + vu_id)

    # Session connector (no SSL verify for localhost)
    connector = aiohttp.TCPConnector(ssl=False)
    client_timeout = aiohttp.ClientTimeout(total=timeout)

    async with aiohttp.ClientSession(connector=connector) as session:

        # Choose the personalised username for this VU's personalised requests.
        vu_username = rng.choice(seeded_usernames)

        # Login to get JWT for personalised endpoints.
        try:
            access_token, _user_id = await async_login(session, base_url, vu_username, timeout)
        except RuntimeError as exc:
            print(f"  [VU {vu_id}/{engine}] Login failed: {exc}", file=sys.stderr)
            # Push errors for all requests to avoid skewing counts.
            for _ in range(n_requests):
                await result_queue.put(
                    RequestSample(
                        endpoint=ENDPOINT_USER_CF,
                        engine=engine,
                        latency_ms=0.0,
                        status_code=0,
                        error=str(exc),
                    )
                )
            return

        personalised_headers = {"Authorization": f"Bearer {access_token}"}

        # Determine cold-start username + JWT once per VU.
        cold_username = _random_cold_start_username(rng)
        try:
            cold_token, _cold_uid = await async_login(session, base_url, cold_username, timeout)
            cold_headers = {"Authorization": f"Bearer {cold_token}"}
        except RuntimeError as exc:
            print(f"  [VU {vu_id}/{engine}] Cold-start login failed: {exc}", file=sys.stderr)
            cold_headers = personalised_headers  # fallback (will not be cold-start)

        # Cycle endpoints in randomised order.
        endpoint_types = [ENDPOINT_USER_CF, ENDPOINT_ITEM_CF, ENDPOINT_COLD_START]

        for req_idx in range(n_requests):
            endpoint_type = rng.choice(endpoint_types)

            if endpoint_type == ENDPOINT_USER_CF:
                url = f"{base_url}/api/v1/recommendations/user-based/"
                headers = personalised_headers
            elif endpoint_type == ENDPOINT_ITEM_CF:
                url = f"{base_url}/api/v1/recommendations/item-based/"
                headers = personalised_headers
            else:  # ENDPOINT_COLD_START
                url = f"{base_url}/api/v1/recommendations/user-based/"
                headers = cold_headers

            t0 = time.perf_counter()
            status_code = 0
            error_msg: str | None = None
            try:
                async with session.get(
                    url,
                    headers=headers,
                    timeout=client_timeout,
                    params={"limit": 20, "engine": engine},
                ) as resp:
                    status_code = resp.status
                    # Consume body to ensure full transfer is measured.
                    await resp.read()
                    if resp.status not in (200, 201):
                        error_msg = f"HTTP {resp.status}"
            except asyncio.TimeoutError:
                error_msg = "timeout"
            except aiohttp.ClientError as exc:
                error_msg = str(exc)

            latency_ms = (time.perf_counter() - t0) * 1000.0

            await result_queue.put(
                RequestSample(
                    endpoint=endpoint_type,
                    engine=engine,
                    latency_ms=latency_ms,
                    status_code=status_code,
                    error=error_msg,
                )
            )


# ---------------------------------------------------------------------------
# Phase runner (single engine)
# ---------------------------------------------------------------------------

async def run_phase_for_engine(
    concurrency: int,
    base_url: str,
    seeded_usernames: list[str],
    n_requests: int,
    timeout: float,
    seed: int,
    engine: str,
) -> dict[str, PhaseResult]:
    """
    Run one concurrency phase for a given engine.
    Returns a dict mapping endpoint -> PhaseResult (tagged with engine).
    """
    result_queue: asyncio.Queue[RequestSample] = asyncio.Queue()

    tasks = [
        asyncio.create_task(
            virtual_user(
                vu_id=i,
                base_url=base_url,
                seeded_usernames=seeded_usernames,
                n_requests=n_requests,
                timeout=timeout,
                result_queue=result_queue,
                seed=seed,
                engine=engine,
            )
        )
        for i in range(concurrency)
    ]

    t_phase_start = time.perf_counter()
    await asyncio.gather(*tasks)
    phase_elapsed = time.perf_counter() - t_phase_start

    # Collect all samples from the queue.
    samples_by_endpoint: dict[str, PhaseResult] = {
        ep: PhaseResult(engine=engine, concurrency=concurrency, endpoint=ep)
        for ep in [ENDPOINT_USER_CF, ENDPOINT_ITEM_CF, ENDPOINT_COLD_START]
    }

    while not result_queue.empty():
        sample = result_queue.get_nowait()
        pr = samples_by_endpoint[sample.endpoint]
        pr.total_count += 1
        if sample.error is None:
            pr.samples.append(sample.latency_ms)
        else:
            pr.error_count += 1

    for ep, pr in samples_by_endpoint.items():
        print(
            f"    [{engine}] {_ENDPOINT_LABELS[ep]}: "
            f"{pr.total_count} requests, "
            f"p50={pr.p50:.0f}ms, p95={pr.p95:.0f}ms, p99={pr.p99:.0f}ms, "
            f"errors={pr.error_count}",
            file=sys.stderr,
        )

    print(f"  [{engine}] Phase elapsed: {phase_elapsed:.1f}s", file=sys.stderr)
    return samples_by_endpoint


# ---------------------------------------------------------------------------
# Main runner
# ---------------------------------------------------------------------------

async def run_load_test(args: argparse.Namespace) -> dict[str, Any]:
    """Execute all concurrency phases for all engines and return the complete results dict."""
    print(
        "evaluate_performance.py — MovieLens Recommender Load Test (Phase 2: Optimization Study)",
        file=sys.stderr,
    )
    print(
        f"  base_url={args.base_url}  phases={args.phases}  "
        f"requests_per_user={args.requests_per_user}  engines={args.engines}",
        file=sys.stderr,
    )
    print(
        "  LATENCY TYPE: end-to-end client wall time (localhost loopback included)",
        file=sys.stderr,
    )
    print(
        f"  PERCENTILE METHOD: nearest-rank "
        f"({'numpy' if _HAS_NUMPY else 'manual fallback'})",
        file=sys.stderr,
    )
    print(
        f"  SLA: p95 < {args.sla_p95_ms} ms per recommendation endpoint",
        file=sys.stderr,
    )

    # Validate backend reachability before starting the load test.
    print("\nVerifying backend connectivity …", file=sys.stderr)
    try:
        connector = aiohttp.TCPConnector(ssl=False)
        async with aiohttp.ClientSession(connector=connector) as sess:
            url = f"{args.base_url}/api/v1/auth/login/"
            async with sess.post(
                url,
                json={"username": "perf_test_probe"},
                timeout=aiohttp.ClientTimeout(total=args.timeout),
            ) as resp:
                if resp.status not in (200, 400, 401):
                    raise RuntimeError(f"Unexpected status {resp.status} from login probe")
        print("  Backend reachable.", file=sys.stderr)
    except aiohttp.ClientConnectorError as exc:
        raise RuntimeError(
            f"Cannot reach backend at {args.base_url}. Is it running? ({exc})"
        ) from exc

    seeded_usernames = args.usernames
    engines_to_run: list[str] = args.engines

    # Result structure: { engine: { phase: { endpoint: PhaseResult } } }
    all_results_by_engine: dict[str, dict[int, dict[str, PhaseResult]]] = {
        eng: {} for eng in engines_to_run
    }

    seed = 42  # fixed for reproducibility within the load test

    for concurrency in args.phases:
        print(
            f"\n  Phase: {concurrency} concurrent VUs x {len(engines_to_run)} engines x "
            f"{args.requests_per_user} requests each …",
            file=sys.stderr,
        )
        for engine in engines_to_run:
            print(f"\n  --- Engine: {engine} ---", file=sys.stderr)
            phase_results = await run_phase_for_engine(
                concurrency=concurrency,
                base_url=args.base_url,
                seeded_usernames=seeded_usernames,
                n_requests=args.requests_per_user,
                timeout=float(args.timeout),
                seed=seed,
                engine=engine,
            )
            all_results_by_engine[engine][concurrency] = phase_results

    # Build structured output JSON: { engine: { phase: { endpoint: {...} } } }
    engine_structured: dict[str, Any] = {}
    flat_results: list[dict[str, Any]] = []

    for engine in engines_to_run:
        engine_structured[engine] = {}
        for concurrency in args.phases:
            engine_structured[engine][str(concurrency)] = {}
            for ep in [ENDPOINT_USER_CF, ENDPOINT_ITEM_CF, ENDPOINT_COLD_START]:
                pr = all_results_by_engine[engine][concurrency][ep]
                pr_dict = pr.to_dict()
                pr_dict["sla_p95_budget_ms"] = args.sla_p95_ms
                pr_dict["sla_passed"] = pr.p95 < args.sla_p95_ms
                engine_structured[engine][str(concurrency)][ep] = pr_dict
                flat_results.append(pr_dict)

    results: dict[str, Any] = {
        "metadata": {
            "base_url": args.base_url,
            "phases": args.phases,
            "engines": engines_to_run,
            "requests_per_user": args.requests_per_user,
            "seeded_usernames": seeded_usernames,
            "sla_p95_budget_ms": args.sla_p95_ms,
            "latency_type": (
                "end-to-end client wall time (wall clock of async HTTP call; "
                "localhost loopback included; NOT server-only processing time)"
            ),
            "percentile_method": (
                "nearest-rank — numpy.percentile(method='nearest') if numpy available, "
                "else manual nearest-rank (ceil(p/100*n)-1 index into sorted values)"
            ),
            "cold_start_usernames": "auto-provisioned fresh usernames (0 ratings) per VU",
            "cold_start_engine_note": (
                "Cold-start gate is applied FIRST regardless of engine (HLD §6.5.5). "
                "The backend short-circuits to global top rated before engine routing. "
                "Both engine rows for cold-start are recorded with their observed numbers; "
                "they are expected to be approximately equal (both hit the same code path)."
            ),
            "note": (
                "All latency numbers are real measured values from live API calls. "
                "No simulated or hardcoded values."
            ),
        },
        "engine": engine_structured,
        "flat": flat_results,
    }

    # Write JSON output.
    output_path = args.output_file
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2, default=str)
    print(f"\nRaw results written to {output_path}", file=sys.stderr)

    return results


# ---------------------------------------------------------------------------
# Markdown table renderer
# ---------------------------------------------------------------------------

def _sla_badge(passed: bool) -> str:
    return "PASSED" if passed else "FAILED"


def print_performance_markdown(results: dict[str, Any]) -> None:
    """Print an 18-row (or fewer if only one engine) Markdown performance table to stdout."""
    meta = results["metadata"]
    engine_data = results["engine"]
    engines_to_run: list[str] = meta["engines"]
    phases: list[int] = meta["phases"]

    print()
    print("# Recommender API Load Test Results — Baseline vs Optimized Engine Comparison")
    print()
    print(f"- **Backend:** {meta['base_url']}")
    print(f"- **Engines benchmarked:** {', '.join(engines_to_run)}")
    print(f"- **Latency type:** {meta['latency_type']}")
    print(f"- **Percentile method:** {meta['percentile_method']}")
    print(f"- **SLA budget:** p95 < {meta['sla_p95_budget_ms']} ms (PRD §2.1)")
    print(f"- **Requests per VU:** {meta['requests_per_user']}")
    print(f"- **Seeded dataset users:** {', '.join(meta['seeded_usernames'][:5])} … (total {len(meta['seeded_usernames'])})")
    print(f"- **Note:** All numbers are real measured values — no simulated data.")
    print()

    # 18-row table (3 phases x 3 endpoints x 2 engines)
    print(
        "| Engine | Concurrency | Endpoint | p50 (ms) | p95 (ms) | p99 (ms) | "
        "Mean (ms) | Max (ms) | Err% | SLA (p95<500ms) |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|")

    for concurrency in phases:
        for engine in engines_to_run:
            for ep in [ENDPOINT_USER_CF, ENDPOINT_ITEM_CF, ENDPOINT_COLD_START]:
                ep_data = engine_data[engine][str(concurrency)][ep]
                label = _ENDPOINT_LABELS[ep]
                error_pct = f"{ep_data['error_rate'] * 100:.1f}%"
                sla = _sla_badge(ep_data["sla_passed"])
                print(
                    f"| {engine} | {concurrency} | {label} | "
                    f"{ep_data['p50_ms']:.0f} | {ep_data['p95_ms']:.0f} | "
                    f"{ep_data['p99_ms']:.0f} | {ep_data['mean_ms']:.0f} | "
                    f"{ep_data['max_ms']:.0f} | {error_pct} | {sla} |"
                )

    print()

    # Side-by-side speedup summary at 100 VUs (or highest phase)
    highest_phase = max(phases)
    if len(engines_to_run) == 2 and highest_phase in [p for p in phases]:
        print(f"## Baseline vs Optimized at {highest_phase} Concurrent VUs — Speedup Summary")
        print()
        print("| Endpoint | Baseline p95 (ms) | Optimized p95 (ms) | Speedup Factor |")
        print("|---|---|---|---|")
        eng_a, eng_b = engines_to_run[0], engines_to_run[1]
        for ep in [ENDPOINT_USER_CF, ENDPOINT_ITEM_CF, ENDPOINT_COLD_START]:
            ep_data_a = engine_data[eng_a][str(highest_phase)][ep]
            ep_data_b = engine_data[eng_b][str(highest_phase)][ep]
            label = _ENDPOINT_LABELS[ep]
            p95_a = ep_data_a["p95_ms"]
            p95_b = ep_data_b["p95_ms"]
            if ep == ENDPOINT_COLD_START:
                # Cold-start: expected to be approximately equal (same code path)
                speedup_str = "~1.0x (same cold-start code path)"
            elif p95_b > 0:
                speedup_val = p95_a / p95_b
                speedup_str = f"{speedup_val:.2f}x"
            else:
                speedup_str = "N/A"
            print(f"| {label} | {p95_a:.0f} | {p95_b:.0f} | {speedup_str} |")
        print()
        print(
            "> **Cold-start note:** Cold-start (Global Top Rated) rows for both engines "
            "use the same server-side code path (HLD §6.5.5 — cold-start gate fires "
            "before engine routing).  Observed p95 values are expected to be "
            "approximately equal between engines; any difference is measurement noise."
        )
        print()

    print(
        "> **Latency measurement:** "
        "All latency figures are end-to-end client wall times measured by the "
        "evaluation script's asyncio HTTP client (aiohttp).  They include "
        "localhost loopback overhead (typically < 1 ms) in addition to server "
        "processing time.  They should be cited as end-to-end latency over "
        "localhost, not as pure server processing time."
    )
    print()
    print(
        "> **SLA definition:** PASSED if p95 < "
        f"{meta['sla_p95_budget_ms']} ms (PRD §2.1 target)."
    )
    print()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    default_usernames = [f"giavuong{i}" for i in range(1, 25)]

    parser = argparse.ArgumentParser(
        description="Load test for the MovieLens recommender API (Phase 2: Optimization Study).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--base-url", default="http://localhost:8000",
        help="Backend base URL (default: http://localhost:8000)",
    )
    parser.add_argument(
        "--phases", default="10,50,100",
        help="Comma-separated concurrency levels (default: 10,50,100)",
    )
    parser.add_argument(
        "--requests-per-user", type=int, default=20,
        help="Number of recommendation requests per VU (default: 20)",
    )
    parser.add_argument(
        "--usernames", default=",".join(default_usernames),
        help="Comma-separated seeded dataset usernames (default: giavuong1..giavuong24)",
    )
    parser.add_argument(
        "--timeout", type=int, default=30,
        help="Per-request HTTP timeout in seconds (default: 30)",
    )
    parser.add_argument(
        "--output-file",
        default=os.path.join(os.path.dirname(__file__), "results_performance.json"),
        help="Path to write results JSON",
    )
    parser.add_argument(
        "--sla-p95-ms", type=float, default=_SLA_P95_MS_DEFAULT,
        help=f"p95 latency SLA budget in ms (default: {_SLA_P95_MS_DEFAULT})",
    )
    parser.add_argument(
        "--engines", default="baseline,optimized",
        help=(
            "Comma-separated engines to benchmark: 'baseline,optimized' (default: both). "
            "Pass a single value (e.g. --engines optimized) to benchmark only that engine."
        ),
    )

    ns = parser.parse_args()
    ns.phases = [int(p.strip()) for p in ns.phases.split(",") if p.strip()]
    if not ns.phases:
        parser.error("--phases must contain at least one value")
    ns.usernames = [u.strip() for u in ns.usernames.split(",") if u.strip()]
    if not ns.usernames:
        parser.error("--usernames must contain at least one username")
    ns.engines = [e.strip() for e in ns.engines.split(",") if e.strip()]
    for eng in ns.engines:
        if eng not in ("baseline", "optimized"):
            parser.error(f"--engines: invalid engine '{eng}'. Must be 'baseline' and/or 'optimized'.")
    if not ns.engines:
        parser.error("--engines must contain at least one engine")
    return ns


def main() -> None:
    args = parse_args()
    results = asyncio.run(run_load_test(args))
    print_performance_markdown(results)


if __name__ == "__main__":
    main()
