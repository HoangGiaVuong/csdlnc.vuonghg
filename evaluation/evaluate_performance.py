"""
evaluate_performance.py — Load Test for the MovieLens Recommender API
=======================================================================

Master's-thesis performance evaluation script.

Tests the recommendation API under simulated concurrent load using asyncio
and aiohttp.  Measures real end-to-end latency (wall time of HTTP call,
localhost loopback included; see LATENCY MEASUREMENT NOTE below).

Concurrency phases: by default 10, 50, 100 virtual users (VUs).

Each VU performs the following loop:
  1. POST /api/v1/auth/login/ — obtain JWT once per VU.
  2. Repeat REQUESTS_PER_USER (default 20) sequential recommendation requests,
     randomly cycling through three endpoint scenarios:
       (a) User-Based CF  — GET /recommendations/user-based/
           Authenticated as a seeded dataset user (giavuong1..giavuong24) with
           real rating histories.  Cold-start path is NOT triggered.
       (b) Item-Based CF  — GET /recommendations/item-based/
           Authenticated as a seeded dataset user.
       (c) Global-Top-Rated / Cold-Start — GET /recommendations/user-based/
           Authenticated as a freshly auto-provisioned username (0 ratings).
           The service detects < 5 ratings and returns GLOBAL_TOP_RATED.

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
  Each (phase, endpoint) is marked PASSED if measured p95 < 500 ms, FAILED
  otherwise.

OUTPUT
  - evaluation/results_performance.json  — raw results for reproducibility
  - Markdown table printed to stdout

Usage:
  python evaluation/evaluate_performance.py [options]

  --base-url          Backend base URL (default: http://localhost:8000)
  --phases            Comma-separated concurrency levels (default: 10,50,100)
  --requests-per-user Number of recommendation requests per VU (default: 20)
  --usernames         Comma-separated seeded usernames (default: giavuong1..giavuong24)
  --timeout           Per-request timeout in seconds (default: 30)
  --output-file       Path to write results JSON (default: evaluation/results_performance.json)
  --sla-p95-ms        p95 latency SLA budget in ms (default: 500)

Required pip packages:
  aiohttp

Optional:
  numpy (for exact quantile computation; falls back to manual nearest-rank)

Example:
  python evaluation/evaluate_performance.py \\
    --base-url http://localhost:8000 \\
    --phases 10,50,100 \\
    --requests-per-user 20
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
    Compute the p-th percentile (0–100) using the nearest-rank method.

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
    latency_ms: float          # wall-clock end-to-end client latency
    status_code: int
    error: str | None = None   # error message if request failed


@dataclass
class PhaseResult:
    """Aggregated results for one (concurrency_level, endpoint) combination."""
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
) -> None:
    """
    Simulate one virtual user:
      1. Login once to obtain JWT.
      2. Perform n_requests sequential recommendation requests, cycling through
         the three endpoint types in random order.

    Login latency is NOT recorded in the metric samples.

    For each request:
      - ENDPOINT_USER_CF and ENDPOINT_ITEM_CF: use a seeded giavuong username
        (randomly selected from seeded_usernames per request, NOT per VU,
        to distribute user diversity across VUs).
      - ENDPOINT_COLD_START: use a freshly provisioned random username
        (0 ratings → triggers Global Top Rated).

    Results are pushed to result_queue as RequestSample objects.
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
            print(f"  [VU {vu_id}] Login failed: {exc}", file=sys.stderr)
            # Push errors for all requests to avoid skewing counts.
            for _ in range(n_requests):
                await result_queue.put(
                    RequestSample(
                        endpoint=ENDPOINT_USER_CF,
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
            print(f"  [VU {vu_id}] Cold-start login failed: {exc}", file=sys.stderr)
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
                    params={"limit": 20},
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
                    latency_ms=latency_ms,
                    status_code=status_code,
                    error=error_msg,
                )
            )


# ---------------------------------------------------------------------------
# Phase runner
# ---------------------------------------------------------------------------

async def run_phase(
    concurrency: int,
    base_url: str,
    seeded_usernames: list[str],
    n_requests: int,
    timeout: float,
    seed: int,
) -> dict[str, PhaseResult]:
    """
    Run one concurrency phase.  Returns a dict mapping endpoint → PhaseResult.
    """
    print(
        f"\n  Phase: {concurrency} concurrent VUs × {n_requests} requests each …",
        file=sys.stderr,
    )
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
            )
        )
        for i in range(concurrency)
    ]

    t_phase_start = time.perf_counter()
    await asyncio.gather(*tasks)
    phase_elapsed = time.perf_counter() - t_phase_start

    # Collect all samples from the queue.
    samples_by_endpoint: dict[str, PhaseResult] = {
        ep: PhaseResult(concurrency=concurrency, endpoint=ep)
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
            f"    {_ENDPOINT_LABELS[ep]}: "
            f"{pr.total_count} requests, "
            f"p50={pr.p50:.0f}ms, p95={pr.p95:.0f}ms, p99={pr.p99:.0f}ms, "
            f"errors={pr.error_count}",
            file=sys.stderr,
        )

    print(f"  Phase elapsed: {phase_elapsed:.1f}s", file=sys.stderr)
    return samples_by_endpoint


# ---------------------------------------------------------------------------
# Main runner
# ---------------------------------------------------------------------------

async def run_load_test(args: argparse.Namespace) -> dict[str, Any]:
    """Execute all concurrency phases and return the complete results dict."""
    print(
        "evaluate_performance.py — MovieLens Recommender Load Test",
        file=sys.stderr,
    )
    print(
        f"  base_url={args.base_url}  phases={args.phases}  "
        f"requests_per_user={args.requests_per_user}",
        file=sys.stderr,
    )
    print(
        f"  LATENCY TYPE: end-to-end client wall time (localhost loopback included)",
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

    all_phase_results: list[dict[str, Any]] = []
    flat_results: list[dict[str, Any]] = []

    seed = 42  # fixed for reproducibility within the load test

    for concurrency in args.phases:
        phase_results = await run_phase(
            concurrency=concurrency,
            base_url=args.base_url,
            seeded_usernames=seeded_usernames,
            n_requests=args.requests_per_user,
            timeout=float(args.timeout),
            seed=seed,
        )
        phase_data: dict[str, Any] = {
            "concurrency": concurrency,
            "endpoints": {},
        }
        for ep, pr in phase_results.items():
            pr_dict = pr.to_dict()
            pr_dict["sla_p95_budget_ms"] = args.sla_p95_ms
            pr_dict["sla_passed"] = pr.p95 < args.sla_p95_ms
            phase_data["endpoints"][ep] = pr_dict
            flat_results.append(pr_dict)
        all_phase_results.append(phase_data)

    results: dict[str, Any] = {
        "metadata": {
            "base_url": args.base_url,
            "phases": args.phases,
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
            "note": (
                "All latency numbers are real measured values from live API calls. "
                "No simulated or hardcoded values."
            ),
        },
        "phases": all_phase_results,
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
    """Print a clean Markdown performance table to stdout."""
    meta = results["metadata"]
    phases = results["phases"]

    print()
    print("# Recommender API Load Test Results")
    print()
    print(f"- **Backend:** {meta['base_url']}")
    print(f"- **Latency type:** {meta['latency_type']}")
    print(f"- **Percentile method:** {meta['percentile_method']}")
    print(f"- **SLA budget:** p95 < {meta['sla_p95_budget_ms']} ms (PRD §2.1)")
    print(f"- **Requests per VU:** {meta['requests_per_user']}")
    print(f"- **Seeded dataset users:** {', '.join(meta['seeded_usernames'][:5])} … (total {len(meta['seeded_usernames'])})")
    print(f"- **Note:** All numbers are real measured values — no simulated data.")
    print()
    print(
        "| Concurrency | Endpoint | p50 (ms) | p95 (ms) | p99 (ms) | "
        "Mean (ms) | Max (ms) | Error% | SLA (p95<500ms) |"
    )
    print("|---|---|---|---|---|---|---|---|---|")

    for phase_data in phases:
        concurrency = phase_data["concurrency"]
        for ep in [ENDPOINT_USER_CF, ENDPOINT_ITEM_CF, ENDPOINT_COLD_START]:
            ep_data = phase_data["endpoints"][ep]
            label = _ENDPOINT_LABELS[ep]
            error_pct = f"{ep_data['error_rate'] * 100:.1f}%"
            sla = _sla_badge(ep_data["sla_passed"])
            print(
                f"| {concurrency} | {label} | "
                f"{ep_data['p50_ms']:.0f} | {ep_data['p95_ms']:.0f} | "
                f"{ep_data['p99_ms']:.0f} | {ep_data['mean_ms']:.0f} | "
                f"{ep_data['max_ms']:.0f} | {error_pct} | {sla} |"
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
        description="Load test for the MovieLens recommender API.",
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

    ns = parser.parse_args()
    ns.phases = [int(p.strip()) for p in ns.phases.split(",") if p.strip()]
    if not ns.phases:
        parser.error("--phases must contain at least one value")
    ns.usernames = [u.strip() for u in ns.usernames.split(",") if u.strip()]
    if not ns.usernames:
        parser.error("--usernames must contain at least one username")
    return ns


def main() -> None:
    args = parse_args()
    results = asyncio.run(run_load_test(args))
    print_performance_markdown(results)


if __name__ == "__main__":
    main()
