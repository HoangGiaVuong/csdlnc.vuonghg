"""
plot_latency.py — Visualise p95 Latency from Load Test Results
===============================================================

Standalone matplotlib snippet that reads evaluation/results_performance.json
and plots p95 latency (ms) vs concurrency for each measured endpoint.

A horizontal dashed line marks the PRD §2.1 SLA budget (500 ms by default,
or the value recorded in the results file).

Output:
  - evaluation/p95_latency.png   (saved)
  - Interactive matplotlib window (shown)

Usage:
  python evaluation/plot_latency.py [--results-file PATH] [--output-png PATH]

Arguments:
  --results-file   Path to results_performance.json
                   (default: evaluation/results_performance.json, relative to script dir)
  --output-png     Path for the saved PNG
                   (default: evaluation/p95_latency.png, relative to script dir)

Requires:
  matplotlib

NOTE: This script does NOT fabricate any data.  All plotted values are read
directly from results_performance.json, which must be produced first by
running evaluate_performance.py.  If the file is missing, the script exits
with a clear error message.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

try:
    import matplotlib.pyplot as plt
    import matplotlib.ticker as mticker
except ImportError as exc:
    print(
        "ERROR: matplotlib is required to run plot_latency.py.\n"
        "Install it with: pip install matplotlib",
        file=sys.stderr,
    )
    sys.exit(1)


# ---------------------------------------------------------------------------
# Constants — must match evaluate_performance.py endpoint keys
# ---------------------------------------------------------------------------

_ENDPOINT_USER_CF = "user_based_cf"
_ENDPOINT_ITEM_CF = "item_based_cf"
_ENDPOINT_COLD_START = "cold_start_global_top_rated"

_ENDPOINT_DISPLAY_LABELS = {
    _ENDPOINT_USER_CF: "User-Based CF",
    _ENDPOINT_ITEM_CF: "Item-Based CF",
    _ENDPOINT_COLD_START: "Cold-Start / Global Top Rated",
}

_ENDPOINT_COLORS = {
    _ENDPOINT_USER_CF: "#1f77b4",       # blue
    _ENDPOINT_ITEM_CF: "#ff7f0e",       # orange
    _ENDPOINT_COLD_START: "#2ca02c",    # green
}

_ENDPOINT_MARKERS = {
    _ENDPOINT_USER_CF: "o",
    _ENDPOINT_ITEM_CF: "s",
    _ENDPOINT_COLD_START: "^",
}


# ---------------------------------------------------------------------------
# Data extraction
# ---------------------------------------------------------------------------

def load_results(results_file: str) -> dict:
    """Load and validate the performance results JSON file."""
    if not os.path.exists(results_file):
        print(
            f"ERROR: Results file not found: {results_file}\n"
            "Run evaluate_performance.py first to generate this file.",
            file=sys.stderr,
        )
        sys.exit(1)
    with open(results_file, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if "phases" not in data or "metadata" not in data:
        print(
            "ERROR: results_performance.json appears malformed (missing 'phases' or 'metadata' keys).\n"
            "Re-run evaluate_performance.py to regenerate.",
            file=sys.stderr,
        )
        sys.exit(1)
    return data


def extract_p95_series(results: dict) -> tuple[list[int], dict[str, list[float]]]:
    """
    Extract sorted concurrency levels and per-endpoint p95 latency series.

    Returns:
      concurrency_levels : sorted list of ints (x-axis)
      p95_by_endpoint    : dict mapping endpoint key → list of p95 ms values
                           (aligned with concurrency_levels)
    """
    phases = results["phases"]
    # Sort phases by concurrency level.
    phases_sorted = sorted(phases, key=lambda p: p["concurrency"])
    concurrency_levels = [p["concurrency"] for p in phases_sorted]

    p95_by_endpoint: dict[str, list[float]] = {
        ep: [] for ep in [_ENDPOINT_USER_CF, _ENDPOINT_ITEM_CF, _ENDPOINT_COLD_START]
    }

    for phase_data in phases_sorted:
        endpoints = phase_data.get("endpoints", {})
        for ep in [_ENDPOINT_USER_CF, _ENDPOINT_ITEM_CF, _ENDPOINT_COLD_START]:
            ep_data = endpoints.get(ep, {})
            p95_by_endpoint[ep].append(ep_data.get("p95_ms", 0.0))

    return concurrency_levels, p95_by_endpoint


# ---------------------------------------------------------------------------
# Plot
# ---------------------------------------------------------------------------

def plot_p95_latency(
    results: dict,
    output_png: str,
) -> None:
    """
    Plot p95 latency (ms) vs concurrency for each endpoint.

    Adds a horizontal dashed SLA line at the SLA budget recorded in the
    results file (or 500 ms as the default PRD §2.1 target).
    """
    concurrency_levels, p95_by_endpoint = extract_p95_series(results)
    sla_ms = results["metadata"].get("sla_p95_budget_ms", 500.0)
    base_url = results["metadata"].get("base_url", "localhost:8000")
    requests_per_vu = results["metadata"].get("requests_per_user", "?")
    latency_type = results["metadata"].get("latency_type", "end-to-end client latency")

    fig, ax = plt.subplots(figsize=(9, 5))

    # Plot one line per endpoint.
    for ep in [_ENDPOINT_USER_CF, _ENDPOINT_ITEM_CF, _ENDPOINT_COLD_START]:
        p95_values = p95_by_endpoint[ep]
        if not any(v > 0 for v in p95_values):
            continue  # skip endpoints with no data (e.g. no samples)
        ax.plot(
            concurrency_levels,
            p95_values,
            marker=_ENDPOINT_MARKERS[ep],
            color=_ENDPOINT_COLORS[ep],
            linewidth=2,
            markersize=7,
            label=_ENDPOINT_DISPLAY_LABELS[ep],
        )

    # SLA horizontal line.
    ax.axhline(
        y=sla_ms,
        color="red",
        linestyle="--",
        linewidth=1.5,
        label=f"SLA budget (p95 < {sla_ms:.0f} ms)",
    )

    ax.set_xlabel("Concurrent Virtual Users", fontsize=12)
    ax.set_ylabel("p95 Latency (ms)", fontsize=12)
    ax.set_title(
        "p95 Recommendation Latency vs Concurrency\n"
        f"(End-to-end client latency, {requests_per_vu} requests/VU, {base_url})",
        fontsize=12,
    )
    ax.set_xticks(concurrency_levels)
    ax.xaxis.set_major_formatter(mticker.ScalarFormatter())
    ax.grid(True, linestyle=":", alpha=0.6)
    ax.legend(fontsize=10)

    # Annotate each data point with its p95 value.
    for ep in [_ENDPOINT_USER_CF, _ENDPOINT_ITEM_CF, _ENDPOINT_COLD_START]:
        for x, y in zip(concurrency_levels, p95_by_endpoint[ep]):
            if y > 0:
                ax.annotate(
                    f"{y:.0f}",
                    xy=(x, y),
                    xytext=(0, 8),
                    textcoords="offset points",
                    ha="center",
                    fontsize=8,
                    color=_ENDPOINT_COLORS[ep],
                )

    # Footnote about latency type.
    fig.text(
        0.5,
        -0.03,
        f"Note: Latency = {latency_type}.",
        ha="center",
        fontsize=8,
        color="gray",
        style="italic",
        wrap=True,
    )

    plt.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(output_png)), exist_ok=True)
    plt.savefig(output_png, dpi=150, bbox_inches="tight")
    print(f"Plot saved to {output_png}", file=sys.stderr)
    plt.show()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    script_dir = os.path.dirname(os.path.abspath(__file__))
    parser = argparse.ArgumentParser(
        description="Plot p95 latency from evaluate_performance.py results.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--results-file",
        default=os.path.join(script_dir, "results_performance.json"),
        help="Path to results_performance.json (default: evaluation/results_performance.json)",
    )
    parser.add_argument(
        "--output-png",
        default=os.path.join(script_dir, "p95_latency.png"),
        help="Path to save the output PNG (default: evaluation/p95_latency.png)",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    results = load_results(args.results_file)
    plot_p95_latency(results, args.output_png)


if __name__ == "__main__":
    main()
