"""Chart daily port calls from the latest snapshot.

Usage:
    python -m portwatch.plot                 # all ports in ports.json
    python -m portwatch.plot --port port694  # one port
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from portwatch.fetch import DATA_DIR, ROOT, load_ports  # noqa: E402

CHART_DIR = ROOT / "charts"
CREDIT = "Source: International Monetary Fund, PortWatch. Estimates from satellite ship signals; transformed by portwatcher."


def plot_port(portid: str, name: str) -> Path:
    df = pd.read_csv(DATA_DIR / "latest" / f"{portid}.csv", parse_dates=["date"])
    series = df.set_index("date")["portcalls"]
    rolling = series.rolling(28, min_periods=7).mean()

    fig, ax = plt.subplots(figsize=(12, 4.5), dpi=120)
    ax.plot(series.index, series.values, color="#9db4cf", linewidth=0.6, label="Daily port calls")
    ax.plot(rolling.index, rolling.values, color="#1f4e79", linewidth=1.6, label="28-day average")
    ax.set_title(f"{name}: daily port calls ({series.index.min():%b %Y} to {series.index.max():%d %b %Y})", loc="left")
    ax.set_ylabel("Port calls per day")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.3)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(frameon=False, loc="upper left")
    fig.text(0.01, 0.01, CREDIT, fontsize=7, color="#666666")
    fig.tight_layout(rect=(0, 0.03, 1, 1))

    CHART_DIR.mkdir(exist_ok=True)
    out = CHART_DIR / f"{portid}_daily_calls.png"
    fig.savefig(out)
    plt.close(fig)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", help="PortWatch port id (default: all in ports.json)")
    args = parser.parse_args(argv)
    ports = load_ports()
    if args.port:
        ports = [p for p in ports if p["portid"] == args.port]
    for port in ports:
        if not (DATA_DIR / "latest" / f"{port['portid']}.csv").exists():
            print(f"{port['name']}: no data yet, skipped", file=sys.stderr)
            continue
        print(f"{port['name']}: {plot_port(port['portid'], port['name']).relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
