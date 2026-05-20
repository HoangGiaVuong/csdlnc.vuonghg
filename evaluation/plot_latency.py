"""
plot_latency.py — Visualise p95 Latency from Load Test Results
===============================================================

Standalone matplotlib script that reads evaluation/results_performance.json
and produces two charts:

  1. evaluation/p95_latency.png
     Comparative line chart: X=concurrency (10/50/100), Y=p95 latency (ms),
     ONE LINE PER (engine, endpoint) — 6 lines total (baseline-user, baseline-item,
     baseline-cold, optimized-user, optimized-item, optimized-cold).
     Engines distinguished by linestyle (solid = baseline, dashed = optimized).
     Endpoints distinguished by color (blue = user, orange = item, green = cold).
     Horizontal dashed red line at 500ms SLA budget.
     Title: "Baseline vs Optimized p95 Latency — MovieLens-1M-scale"

  2. evaluation/baseline_vs_optimized_100vu.png
     Bar chart at the highest concurrency level (100 VUs by default):
     X = endpoint (user / item / cold), two bars per endpoint
     (baseline vs optimized), Y = p95 ms, SLA dashed line at 500ms.
     Designed for thesis presentation slides.

If the results file was produced by a single-engine run (only one engine key),
both charts gracefully omit missing lines/bars.

Usage:
  python evaluation/plot_latency.py [--results-file PATH] [--output-png PATH]
                                    [--bar-png PATH]

Arguments:
  --results-file   Path to results_performance.json
                   (default: evaluation/results_performance.json)
  --output-png     Path for the comparative line chart PNG
                   (default: evaluation/p95_latency.png)
  --bar-png        Path for the 100-VU bar chart PNG
                   (default: evaluation/baseline_vs_optimized_100vu.png)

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
    import numpy as _np_for_bar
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

# Color per endpoint (same for both engines; linestyle distinguishes engine)
_ENDPOINT_COLORS = {
    _ENDPOINT_USER_CF: "#1f77b4",        # blue
    _ENDPOINT_ITEM_CF: "#ff7f0e",        # orange
    _ENDPOINT_COLD_START: "#2ca02c",     # green
}

# Linestyle per engine
_ENGINE_LINESTYLES = {
    "baseline": "-",     # solid
    "optimized": "--",   # dashed
}

# Marker per endpoint
_ENDPOINT_MARKERS = {
    _ENDPOINT_USER_CF: "o",
    _ENDPOINT_ITEM_CF: "s",
    _ENDPOINT_COLD_START: "^",
}

_SLA_DEFAULT_MS = 500.0


# ---------------------------------------------------------------------------
# Data loading and extraction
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
    # Support both new engine-keyed format and legacy phases format
    if "engine" not in data and "phases" not in data:
        print(
            "ERROR: results_performance.json appears malformed "
            "(missing 'engine' or 'phases' keys).\n"
            "Re-run evaluate_performance.py to regenerate.",
            file=sys.stderr,
        )
        sys.exit(1)
    return data


def _extract_engines_and_phases(results: dict) -> tuple[list[str], list[int]]:
    """Return (engines, sorted_concurrency_levels) from the results dict."""
    if "engine" in results:
        engines = list(results["engine"].keys())
        # Phases from first engine's keys
        first_eng = engines[0]
        phases = sorted(int(p) for p in results["engine"][first_eng].keys())
    else:
        # Legacy single-engine format (no engine key)
        engines = ["legacy"]
        phases = sorted(p["concurrency"] for p in results["phases"])
    return engines, phases


def _get_p95(results: dict, engine: str, concurrency: int, endpoint: str) -> float:
    """
    Extract the p95_ms value for a given (engine, concurrency, endpoint).
    Returns 0.0 if not found.
    """
    if "engine" in results:
        eng_data = results["engine"].get(engine, {})
        phase_data = eng_data.get(str(concurrency), {})
        ep_data = phase_data.get(endpoint, {})
        return float(ep_data.get("p95_ms", 0.0))
    else:
        # Legacy format: phases list
        for phase_data in results["phases"]:
            if phase_data["concurrency"] == concurrency:
                ep_data = phase_data.get("endpoints", {}).get(endpoint, {})
                return float(ep_data.get("p95_ms", 0.0))
    return 0.0


# ---------------------------------------------------------------------------
# Chart 1: Comparative line chart — 6 lines (engine x endpoint)
# ---------------------------------------------------------------------------

def plot_comparative_p95(
    results: dict,
    output_png: str,
) -> None:
    """
    Plot p95 latency vs concurrency with one line per (engine, endpoint).

    Linestyle distinguishes engine (solid=baseline, dashed=optimized).
    Color distinguishes endpoint (blue=user, orange=item, green=cold).
    Horizontal red dashed line at SLA budget.
    """
    engines, concurrency_levels = _extract_engines_and_phases(results)
    sla_ms = results["metadata"].get("sla_p95_budget_ms", _SLA_DEFAULT_MS)
    base_url = results["metadata"].get("base_url", "localhost:8000")
    requests_per_vu = results["metadata"].get("requests_per_user", "?")

    fig, ax = plt.subplots(figsize=(11, 6))

    for engine in engines:
        linestyle = _ENGINE_LINESTYLES.get(engine, "-")
        for ep in [_ENDPOINT_USER_CF, _ENDPOINT_ITEM_CF, _ENDPOINT_COLD_START]:
            p95_values = [
                _get_p95(results, engine, c, ep)
                for c in concurrency_levels
            ]
            if not any(v > 0 for v in p95_values):
                continue  # skip empty series
            label = f"{engine} — {_ENDPOINT_DISPLAY_LABELS[ep]}"
            ax.plot(
                concurrency_levels,
                p95_values,
                marker=_ENDPOINT_MARKERS[ep],
                color=_ENDPOINT_COLORS[ep],
                linestyle=linestyle,
                linewidth=2,
                markersize=7,
                label=label,
            )
            # Annotate each data point
            for x, y in zip(concurrency_levels, p95_values):
                if y > 0:
                    offset_y = 10 if engine == "baseline" else -16
                    ax.annotate(
                        f"{y:.0f}",
                        xy=(x, y),
                        xytext=(0, offset_y),
                        textcoords="offset points",
                        ha="center",
                        fontsize=7,
                        color=_ENDPOINT_COLORS[ep],
                    )

    # SLA horizontal line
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
        "Baseline vs Optimized p95 Latency — MovieLens-1M-scale\n"
        f"({requests_per_vu} requests/VU, {base_url})\n"
        "Solid = baseline, Dashed = optimized",
        fontsize=11,
    )
    ax.set_xticks(concurrency_levels)
    ax.xaxis.set_major_formatter(mticker.ScalarFormatter())
    ax.grid(True, linestyle=":", alpha=0.6)
    ax.legend(fontsize=8, loc="upper left")

    # Footnote
    fig.text(
        0.5,
        -0.03,
        "Note: Latency = end-to-end client wall time (localhost loopback included).",
        ha="center",
        fontsize=8,
        color="gray",
        style="italic",
    )

    plt.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(output_png)), exist_ok=True)
    plt.savefig(output_png, dpi=150, bbox_inches="tight")
    print(f"Comparative line chart saved to {output_png}", file=sys.stderr)
    plt.close(fig)


# ---------------------------------------------------------------------------
# Chart 2: Bar chart at highest concurrency — baseline vs optimized
# ---------------------------------------------------------------------------

def plot_100vu_bar_chart(
    results: dict,
    output_png: str,
) -> None:
    """
    Bar chart at the highest measured concurrency level (e.g. 100 VUs).

    X = endpoint (user / item / cold)
    Two bars per endpoint: baseline vs optimized
    Y = p95 ms
    Horizontal red dashed SLA line at 500ms
    Designed for thesis presentation slides.
    """
    engines, concurrency_levels = _extract_engines_and_phases(results)
    if not concurrency_levels:
        print("  [WARN] No concurrency levels found; skipping bar chart.", file=sys.stderr)
        return

    highest = max(concurrency_levels)
    sla_ms = results["metadata"].get("sla_p95_budget_ms", _SLA_DEFAULT_MS)

    endpoints = [_ENDPOINT_USER_CF, _ENDPOINT_ITEM_CF, _ENDPOINT_COLD_START]
    endpoint_labels = [_ENDPOINT_DISPLAY_LABELS[ep] for ep in endpoints]

    n_endpoints = len(endpoints)
    n_engines = len(engines)

    bar_width = 0.35 if n_engines == 2 else 0.5
    x = _np_for_bar.arange(n_endpoints)

    fig, ax = plt.subplots(figsize=(9, 5))

    # Color palette: match engine identity for bar fills
    _engine_bar_colors = {
        "baseline": "#aec7e8",    # light blue
        "optimized": "#1f77b4",   # dark blue
        "legacy": "#9ecae1",
    }
    # Hatch for bar texture
    _engine_hatches = {
        "baseline": "//",
        "optimized": "",
        "legacy": "",
    }

    for eng_idx, engine in enumerate(engines):
        p95_values = [
            _get_p95(results, engine, highest, ep)
            for ep in endpoints
        ]
        if n_engines == 2:
            offset = (eng_idx - 0.5) * bar_width
        else:
            offset = 0.0

        bars = ax.bar(
            x + offset,
            p95_values,
            width=bar_width,
            label=engine,
            color=_engine_bar_colors.get(engine, "#999999"),
            hatch=_engine_hatches.get(engine, ""),
            edgecolor="black",
            linewidth=0.8,
        )

        # Label each bar with its p95 value
        for bar, val in zip(bars, p95_values):
            if val > 0:
                ax.text(
                    bar.get_x() + bar.get_width() / 2,
                    val + 3,
                    f"{val:.0f}",
                    ha="center",
                    va="bottom",
                    fontsize=9,
                    fontweight="bold",
                )

    # SLA line
    ax.axhline(
        y=sla_ms,
        color="red",
        linestyle="--",
        linewidth=1.5,
        label=f"SLA budget ({sla_ms:.0f} ms)",
    )

    ax.set_xlabel("Endpoint", fontsize=12)
    ax.set_ylabel("p95 Latency (ms)", fontsize=12)
    ax.set_title(
        f"Baseline vs Optimized p95 Latency at {highest} Concurrent VUs\n"
        "MovieLens-1M-scale",
        fontsize=12,
    )
    ax.set_xticks(x)
    ax.set_xticklabels(endpoint_labels, fontsize=10)
    ax.legend(fontsize=10)
    ax.grid(True, axis="y", linestyle=":", alpha=0.5)

    fig.text(
        0.5,
        -0.03,
        "Note: Latency = end-to-end client wall time (localhost loopback included). "
        "Real measured data only.",
        ha="center",
        fontsize=8,
        color="gray",
        style="italic",
    )

    plt.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(output_png)), exist_ok=True)
    plt.savefig(output_png, dpi=150, bbox_inches="tight")
    print(f"Bar chart saved to {output_png}", file=sys.stderr)
    plt.close(fig)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    script_dir = os.path.dirname(os.path.abspath(__file__))
    parser = argparse.ArgumentParser(
        description="Plot p95 latency charts from evaluate_performance.py results.",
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
        help="Path for the comparative line chart PNG (default: evaluation/p95_latency.png)",
    )
    parser.add_argument(
        "--bar-png",
        default=os.path.join(script_dir, "baseline_vs_optimized_100vu.png"),
        help=(
            "Path for the 100-VU bar chart PNG "
            "(default: evaluation/baseline_vs_optimized_100vu.png)"
        ),
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    results = load_results(args.results_file)
    plot_comparative_p95(results, args.output_png)
    plot_100vu_bar_chart(results, args.bar_png)


if __name__ == "__main__":
    main()
