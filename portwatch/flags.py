"""Flag unusual weeks and likely-closure days in PortWatch daily port calls.

Two rules from the plan (all numbers are starting points, tuned in the backtest):

* Unusual activity (weekly): a week's total calls fall outside the median +/- 3 x MAD
  of the previous 12 weeks. If the MAD is zero, the week is marked
  "not enough variation" instead of being judged.
* Likely closure (daily): a day's calls are at or below 20% of the median daily calls
  over the previous 12 weeks. Days are only judged when that median is at least
  MIN_DAILY_MEDIAN calls, because at a very quiet port a zero day is normal.

Weeks are 7-day blocks that end on the weekday of the latest data date, so the newest
week is always complete.

Usage:
    python -m portwatch.flags                 # all ports in ports.json
    python -m portwatch.flags --port port694  # one port
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from portwatch.fetch import DATA_DIR, ROOT, load_ports  # noqa: E402
from portwatch.plot import CHART_DIR, CREDIT  # noqa: E402
from portwatch import reasons  # noqa: E402

BASELINE_WEEKS = 12
MAD_MULTIPLIER = 3.0  # plan started at 2; 2 gave ~15 unusual weeks a year per port on 2019-2026 data
CLOSURE_SHARE = 0.20
MIN_DAILY_MEDIAN = 5
FLAG_DIR = DATA_DIR / "flags"

WEEKDAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


def load_daily(portid: str) -> pd.Series:
    df = pd.read_csv(DATA_DIR / "latest" / f"{portid}.csv", parse_dates=["date"])
    return df.set_index("date")["portcalls"].sort_index()


def weekly_totals(daily: pd.Series) -> pd.Series:
    """Sum daily calls into 7-day weeks ending on the latest date's weekday.

    A week is kept only if it has all 7 days of data.
    """
    anchor = WEEKDAYS[daily.index.max().dayofweek]
    rule = f"W-{anchor}"
    totals = daily.resample(rule).sum()
    days = daily.resample(rule).count()
    totals = totals[days == 7]
    totals.index.name = "week_ending"
    return totals.rename("calls")


def flag_weeks(weekly: pd.Series, k: float = MAD_MULTIPLIER, window: int = BASELINE_WEEKS) -> pd.DataFrame:
    """Apply the unusual-activity rule to every week that has a full baseline."""
    prior = weekly.shift(1).rolling(window, min_periods=window)
    median = prior.median()
    mad = weekly.shift(1).rolling(window, min_periods=window).apply(
        lambda w: np.median(np.abs(w - np.median(w))), raw=True
    )
    out = pd.DataFrame({"calls": weekly, "baseline_median": median, "baseline_mad": mad})
    out["lower"] = out["baseline_median"] - k * out["baseline_mad"]
    out["upper"] = out["baseline_median"] + k * out["baseline_mad"]
    out["status"] = "normal"
    out.loc[out["calls"] < out["lower"], "status"] = "unusually low"
    out.loc[out["calls"] > out["upper"], "status"] = "unusually high"
    out.loc[out["baseline_mad"] == 0, "status"] = "not enough variation"
    out.loc[out["baseline_median"].isna(), "status"] = "no baseline yet"
    out["flagged"] = out["status"].isin(["unusually low", "unusually high"])
    return out


def flag_closure_days(daily: pd.Series, share: float = CLOSURE_SHARE,
                      min_median: float = MIN_DAILY_MEDIAN,
                      window_days: int = BASELINE_WEEKS * 7) -> pd.DataFrame:
    """Apply the likely-closure rule to every day that has a full baseline."""
    median = daily.shift(1).rolling(window_days, min_periods=window_days).median()
    out = pd.DataFrame({"calls": daily, "baseline_median": median})
    out["threshold"] = share * out["baseline_median"]
    out["status"] = "normal"
    out.loc[out["calls"] <= out["threshold"], "status"] = "likely closure"
    out.loc[out["baseline_median"] < min_median, "status"] = "too quiet to judge"
    out.loc[out["baseline_median"].isna(), "status"] = "no baseline yet"
    out["flagged"] = out["status"] == "likely closure"
    out.index.name = "date"
    return out


def summarise(portid: str, name: str, weeks: pd.DataFrame, days: pd.DataFrame) -> dict:
    judged_weeks = weeks[~weeks["status"].isin(["no baseline yet"])]
    years = max(len(judged_weeks) / 52.18, 1e-9)
    flagged = weeks[weeks["flagged"]]
    return {
        "port": name,
        "portid": portid,
        "weeks_judged": len(judged_weeks),
        "unusual_weeks": len(flagged),
        "low": int((flagged["status"] == "unusually low").sum()),
        "high": int((flagged["status"] == "unusually high").sum()),
        "unusual_weeks_per_year": round(len(flagged) / years, 1),
        "no_variation_weeks": int((weeks["status"] == "not enough variation").sum()),
        "closure_days": int(days["flagged"].sum()),
        "days_too_quiet": int((days["status"] == "too quiet to judge").sum()),
        "weather_linked_weeks": int(weeks.get("weather_linked", pd.Series(False, index=weeks.index))[weeks["flagged"]].sum()),
        "weather_linked_closure_days": int(days.get("weather_linked", pd.Series(False, index=days.index))[days["flagged"]].sum()),
        "latest_week_ending": weeks.index.max().date().isoformat(),
        "latest_week_status": weeks["status"].iloc[-1],
    }


def plot_flags(portid: str, name: str, weeks: pd.DataFrame, days: pd.DataFrame) -> Path:
    fig, ax = plt.subplots(figsize=(12, 4.8), dpi=120)
    ax.fill_between(weeks.index, weeks["lower"].clip(lower=0), weeks["upper"],
                    color="#cfdcec", alpha=0.7, linewidth=0, label=f"Normal range (12-week median ± {MAD_MULTIPLIER:g} × MAD)")
    ax.plot(weeks.index, weeks["calls"], color="#1f4e79", linewidth=1.1, label="Weekly port calls")
    low = weeks[weeks["status"] == "unusually low"]
    high = weeks[weeks["status"] == "unusually high"]
    ax.scatter(low.index, low["calls"], color="#c0392b", s=22, zorder=3, label=f"Unusually low week ({len(low)})")
    ax.scatter(high.index, high["calls"], color="#e67e22", s=22, zorder=3, label=f"Unusually high week ({len(high)})")
    if "weather_linked" in weeks:
        wl = weeks[weeks["flagged"] & weeks["weather_linked"]]
        ax.scatter(wl.index, wl["calls"], facecolors="none", edgecolors="#111111", s=70, linewidths=1.2,
                   zorder=4, label=f"Weather-linked ({len(wl)})")
    closures = days[days["flagged"]]
    if len(closures):
        ymax = ax.get_ylim()[1]
        ax.vlines(closures.index, 0, ymax * 0.06, color="#6c3483", linewidth=1.2,
                  label=f"Likely-closure day ({len(closures)})")
    ax.set_title(f"{name}: unusual weeks and likely-closure days", loc="left")
    ax.set_ylabel("Port calls per week")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.3)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(frameon=False, loc="upper left", fontsize=8, ncol=2)
    fig.text(0.01, 0.01, CREDIT, fontsize=7, color="#666666")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    CHART_DIR.mkdir(exist_ok=True)
    out = CHART_DIR / f"{portid}_flags.png"
    fig.savefig(out)
    plt.close(fig)
    return out


def run_port(port: dict, ctx: reasons.Context | None = None) -> dict:
    portid, name = port["portid"], port["name"]
    daily = load_daily(portid)
    weeks = flag_weeks(weekly_totals(daily))
    days = flag_closure_days(daily)
    if ctx is not None:
        weeks = reasons.attach_week_reasons(port, weeks, ctx)
        days = reasons.attach_day_reasons(port, days, ctx)
    FLAG_DIR.mkdir(parents=True, exist_ok=True)
    weeks.round(2).to_csv(FLAG_DIR / f"{portid}_weekly.csv", date_format="%Y-%m-%d")
    days[days["flagged"]].round(2).to_csv(FLAG_DIR / f"{portid}_closure_days.csv", date_format="%Y-%m-%d")
    plot_flags(portid, name, weeks, days)
    return summarise(portid, name, weeks, days)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", help="PortWatch port id (default: all in ports.json)")
    args = parser.parse_args(argv)
    ports = load_ports()
    if args.port:
        ports = [p for p in ports if p["portid"] == args.port]
    ctx = reasons.load_context()
    if ctx is None:
        print("No context data yet (run python -m portwatch.context); flags will have no reasons.", file=sys.stderr)
    rows = []
    for port in ports:
        if not (DATA_DIR / "latest" / f"{port['portid']}.csv").exists():
            print(f"{port['name']}: no data yet, skipped", file=sys.stderr)
            continue
        rows.append(run_port(port, ctx))
    if rows:
        summary = pd.DataFrame(rows)
        FLAG_DIR.mkdir(parents=True, exist_ok=True)
        summary.to_csv(FLAG_DIR / "summary.csv", index=False)
        print(summary.drop(columns=["portid"]).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
