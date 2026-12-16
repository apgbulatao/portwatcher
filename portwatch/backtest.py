"""Backtest the flag rules on past data and print a results table.

What it reports (see the evaluation plan):

* Recall: for each known event at one of our ports, whether a flag appeared during
  the event or within FOLLOW_DAYS after it ended, and how late.
* False-alarm rate: unusual weeks per port per year.
* Threshold sensitivity: recall and flags per year at 1.5, 2, 3 and 4 x MAD.
* Baseline comparison: our median/MAD rule against "same week last year" and a
  plain 12-week average (mean +/- SD), each tuned to flag the same number of weeks
  as our rule at that port, so recall is compared at an equal false-alarm budget.
* Stability: how often a week's flag changes between saved snapshots (needs two or more).
* Hand-review sheet: every flagged week with its weather reason and any Philippine
  public holiday in that week, sorted into weather-linked / holiday / unexplained,
  with an empty column for a person to mark. Written to data/backtest/hand_review.csv.

Known events are the PortWatch disruption events that list one of our ports, plus
the Luzon COVID-19 lockdown (enhanced community quarantine from 17 March 2020).

Usage:
    python -m portwatch.backtest        # prints the tables and writes data/backtest/results.md
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

import holidays
import numpy as np
import pandas as pd

from portwatch import flags
from portwatch.fetch import DATA_DIR, load_ports
from portwatch.reasons import attach_week_reasons, load_context

OUT_DIR = DATA_DIR / "backtest"
FOLLOW_DAYS = 14
THRESHOLDS = [1.5, 2.0, 3.0, 4.0]
WEEKS_PER_YEAR = 52.18

MANUAL_EVENTS = [
    # (event name, start, end, port ids)
    ("COVID-19 Luzon lockdown", "2020-03-17", "2020-05-15", ["port694", "port125", "port1232"]),
]


@dataclass
class Event:
    name: str
    portid: str
    start: pd.Timestamp
    end: pd.Timestamp


def known_events() -> list[Event]:
    ours = {p["portid"] for p in load_ports()}
    events = []
    ctx = load_context()
    if ctx is not None:
        for row in ctx.events.itertuples():
            for pid in sorted(row.ports & ours):
                events.append(Event(row.eventname, pid, row.start, row.end))
    for name, start, end, pids in MANUAL_EVENTS:
        for pid in pids:
            events.append(Event(name, pid, pd.Timestamp(start), pd.Timestamp(end)))
    return sorted(events, key=lambda e: (e.start, e.portid))


def detect(event: Event, flagged_weeks: pd.DatetimeIndex, closure_days: pd.DatetimeIndex) -> dict:
    """Did a flag land inside the event window? Weeks late counts from the event start."""
    lo = event.start - pd.Timedelta(days=1)
    hi = event.end + pd.Timedelta(days=FOLLOW_DAYS)
    # A week is in the window if any of its 7 days is.
    weeks = flagged_weeks[(flagged_weeks >= lo) & (flagged_weeks - pd.Timedelta(days=6) <= hi)]
    days = closure_days[(closure_days >= lo) & (closure_days <= hi)]
    first_week = weeks.min() if len(weeks) else None
    first_day = days.min() if len(days) else None
    candidates = [d for d in (first_week, first_day) if d is not None]
    first = min(candidates) if candidates else None
    return {
        "weekly": first_week is not None,
        "closure": first_day is not None,
        "either": first is not None,
        "weeks_late": max(0, (first - event.start).days // 7) if first is not None else np.nan,
    }


def baseline_scores(weekly: pd.Series, window: int = flags.BASELINE_WEEKS) -> pd.DataFrame:
    """Anomaly scores for the two comparison rules (higher = more unusual)."""
    prior = weekly.shift(1).rolling(window, min_periods=window)
    mean, sd = prior.mean(), prior.std()
    plain = (weekly - mean).abs() / sd.replace(0, np.nan)
    last_year = weekly.shift(52)
    yoy = (weekly - last_year).abs() / last_year.replace(0, np.nan)
    return pd.DataFrame({"plain_average": plain, "same_week_last_year": yoy})


def flag_top(scores: pd.Series, n: int) -> pd.DatetimeIndex:
    """Flag the n highest-scoring weeks (to match our rule's number of flags)."""
    return scores.dropna().sort_values(ascending=False).index[:n].sort_values()


def run() -> dict[str, pd.DataFrame]:
    ports = {p["portid"]: p for p in load_ports()}
    events = known_events()
    per_port = {}
    for pid, port in ports.items():
        daily = flags.load_daily(pid)
        weekly = flags.weekly_totals(daily)
        closures = flags.flag_closure_days(daily)
        per_port[pid] = {
            "weekly": weekly,
            "closure_days": closures.index[closures["flagged"]],
            "by_k": {k: flags.flag_weeks(weekly, k=k) for k in THRESHOLDS},
            "scores": baseline_scores(weekly),
        }

    default_k = flags.MAD_MULTIPLIER
    # 1. Recall at the default threshold, event by event.
    rows = []
    for ev in events:
        d = per_port[ev.portid]
        weeks = d["by_k"][default_k]
        res = detect(ev, weeks.index[weeks["flagged"]], d["closure_days"])
        rows.append({"event": ev.name, "port": ports[ev.portid]["name"], "start": ev.start.date(), **res})
    recall = pd.DataFrame(rows)

    # 2 and 3. Flags per year and recall at each threshold.
    sens_rows = []
    for k in THRESHOLDS:
        caught = 0
        for ev in events:
            d = per_port[ev.portid]
            w = d["by_k"][k]
            caught += detect(ev, w.index[w["flagged"]], pd.DatetimeIndex([]))["weekly"]
        row = {"threshold": f"{k:g} x MAD", "weekly_recall": f"{caught}/{len(events)}"}
        for pid, d in per_port.items():
            w = d["by_k"][k]
            judged = (w["status"] != "no baseline yet").sum()
            row[ports[pid]["name"]] = round(w["flagged"].sum() / (judged / WEEKS_PER_YEAR), 1)
        sens_rows.append(row)
    sensitivity = pd.DataFrame(sens_rows)

    # 4. Baselines at an equal number of flags per port.
    base_rows = []
    for method in ["median_mad", "plain_average", "same_week_last_year"]:
        caught = 0
        flags_total = 0
        for ev in events:
            d = per_port[ev.portid]
            ours = d["by_k"][default_k]
            n = int(ours["flagged"].sum())
            if method == "median_mad":
                fw = ours.index[ours["flagged"]]
            else:
                fw = flag_top(d["scores"][method], n)
            caught += detect(ev, fw, pd.DatetimeIndex([]))["weekly"]
        for pid, d in per_port.items():
            flags_total += int(d["by_k"][default_k]["flagged"].sum())
        base_rows.append({"rule": method, "weekly_recall": f"{caught}/{len(events)}", "flags_all_ports": flags_total})
    baselines = pd.DataFrame(base_rows)

    # 5. Stability across snapshots.
    stability = snapshot_stability(ports)

    # 6. Hand-review sheet with automatic first-pass categories.
    review = hand_review_sheet(ports, {pid: d["by_k"][default_k] for pid, d in per_port.items()})
    return {"recall": recall, "sensitivity": sensitivity, "baselines": baselines,
            "stability": stability, "review": review}


def holidays_in_week(week_end: pd.Timestamp, calendar) -> str:
    days = pd.date_range(week_end - pd.Timedelta(days=6), week_end)
    names = sorted({calendar.get(d.date()) for d in days if d.date() in calendar})
    return "; ".join(names)


def hand_review_sheet(ports: dict, weeks_by_port: dict[str, pd.DataFrame]) -> pd.DataFrame:
    ctx = load_context()
    calendar = holidays.Philippines(years=range(2019, pd.Timestamp.now().year + 2))
    rows = []
    for pid, weeks in weeks_by_port.items():
        port = ports[pid]
        if ctx is not None:
            weeks = attach_week_reasons(port, weeks, ctx)
        for week_end, w in weeks[weeks["flagged"]].iterrows():
            holiday = holidays_in_week(week_end, calendar)
            weather = w.get("reason", "") if ctx is not None and w.get("weather_linked", False) else ""
            category = "weather-linked" if weather else ("holiday" if holiday else "unexplained")
            rows.append({"port": port["name"], "week_ending": week_end.date(), "calls": int(w["calls"]),
                         "status": w["status"], "category": category, "weather_reason": weather,
                         "holiday": holiday, "your_label": ""})
    return pd.DataFrame(rows).sort_values(["port", "week_ending"]).reset_index(drop=True)


def snapshot_stability(ports: dict) -> pd.DataFrame:
    snap_root = DATA_DIR / "snapshots"
    snaps = sorted(p for p in snap_root.iterdir() if p.is_dir()) if snap_root.exists() else []
    if len(snaps) < 2:
        return pd.DataFrame([{"note": f"{len(snaps)} snapshot(s) saved; stability needs at least 2 (one more weekly run)."}])
    old, new = snaps[-2], snaps[-1]
    rows = []
    for pid, port in ports.items():
        try:
            a = flags.flag_weeks(flags.weekly_totals(_read_snapshot(old, pid)))
            b = flags.flag_weeks(flags.weekly_totals(_read_snapshot(new, pid)))
        except FileNotFoundError:
            continue
        common = a.index.intersection(b.index)
        changed = (a.loc[common, "status"] != b.loc[common, "status"]).sum()
        rows.append({"port": port["name"], "from": old.name, "to": new.name,
                     "weeks_compared": len(common), "flags_changed": int(changed)})
    return pd.DataFrame(rows)


def _read_snapshot(folder, portid) -> pd.Series:
    df = pd.read_csv(folder / f"{portid}.csv", parse_dates=["date"])
    return df.set_index("date")["portcalls"].sort_index()


def to_markdown(results: dict[str, pd.DataFrame]) -> str:
    r = results["recall"]
    parts = [
        "# Backtest results",
        "",
        f"Rule: weekly median ± {flags.MAD_MULTIPLIER:g} × MAD over 12 weeks, plus likely-closure days. "
        f"An event counts as caught if a flag lands during it or within {FOLLOW_DAYS} days after.",
        "",
        f"**Recall: {int(r['either'].sum())} of {len(r)} event-port pairs caught by either rule "
        f"({int(r['weekly'].sum())} by the weekly rule, {int(r['closure'].sum())} by closure days).**",
        "",
        "## Events",
        "",
        r.assign(weekly=r["weekly"].map({True: "yes", False: "no"}),
                 closure=r["closure"].map({True: "yes", False: "no"}),
                 either=r["either"].map({True: "yes", False: "no"}),
                 weeks_late=r["weeks_late"].map(lambda x: "" if pd.isna(x) else int(x))).to_markdown(index=False),
        "",
        "## Threshold sensitivity (weekly rule; flags per port per year)",
        "",
        results["sensitivity"].to_markdown(index=False),
        "",
        "## Comparison with simpler rules (same number of flagged weeks per port)",
        "",
        results["baselines"].to_markdown(index=False),
        "",
        "## Stability across snapshots",
        "",
        results["stability"].to_markdown(index=False),
        "",
        "## Why were weeks flagged? (automatic first pass)",
        "",
        "Weather-linked: a PortWatch event, a storm within 300 km or gusts of 65 km/h or more. "
        "Holiday: a Philippine public holiday in the week (and no weather evidence). "
        "The full list, with an empty column for hand review, is in `data/backtest/hand_review.csv`.",
        "",
        review_summary(results["review"]).to_markdown(index=False),
        "",
        f"For comparison, {holiday_base_rate():.0%} of all weeks since 2019 contain a public holiday, "
        "so a holiday in a flagged week is a lead to check by hand, not proof.",
        "",
    ]
    return "\n".join(parts)


def holiday_base_rate() -> float:
    calendar = holidays.Philippines(years=range(2019, pd.Timestamp.now().year + 1))
    ends = pd.date_range("2019-01-06", pd.Timestamp.now().normalize(), freq="W")
    return float(np.mean([bool(holidays_in_week(e, calendar)) for e in ends]))


def review_summary(review: pd.DataFrame) -> pd.DataFrame:
    table = pd.crosstab([review["port"]], [review["category"]], margins=True, margins_name="All ports")
    for col in ("weather-linked", "holiday", "unexplained"):
        if col not in table:
            table[col] = 0
    table = table[["weather-linked", "holiday", "unexplained", "All ports"]].rename(columns={"All ports": "total"})
    for col in ("weather-linked", "holiday", "unexplained"):
        table[col] = [f"{n} ({n / t:.0%})" for n, t in zip(table[col], table["total"])]
    return table.reset_index().rename(columns={"port": "port"})


def main() -> int:
    results = run()
    md = to_markdown(results)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "results.md").write_text(md)
    results["review"].to_csv(OUT_DIR / "hand_review.csv", index=False)
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
