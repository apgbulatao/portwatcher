"""Load the latest data, flags and reasons into a SQLite database.

The database is rebuilt from the committed CSV files (data/latest, data/flags),
so it never needs to be stored in git.

Usage:
    python -m portwatch.db            # writes data/portwatch.sqlite
"""

from __future__ import annotations

import datetime as dt
import sqlite3
import sys
from pathlib import Path

import pandas as pd

from portwatch.fetch import DATA_DIR, load_ports

DB_PATH = DATA_DIR / "portwatch.sqlite"
FLAG_DIR = DATA_DIR / "flags"

SCHEMA = """
CREATE TABLE ports (
    portid TEXT PRIMARY KEY, name TEXT NOT NULL, lat REAL, lon REAL
);
CREATE TABLE daily (
    portid TEXT NOT NULL REFERENCES ports(portid), date TEXT NOT NULL, portcalls INTEGER NOT NULL,
    PRIMARY KEY (portid, date)
);
CREATE TABLE weeks (
    portid TEXT NOT NULL REFERENCES ports(portid), week_ending TEXT NOT NULL, calls INTEGER NOT NULL,
    baseline_median REAL, baseline_mad REAL, lower REAL, upper REAL,
    status TEXT NOT NULL, flagged INTEGER NOT NULL, weather_linked INTEGER NOT NULL, reason TEXT,
    PRIMARY KEY (portid, week_ending)
);
CREATE TABLE closure_days (
    portid TEXT NOT NULL REFERENCES ports(portid), date TEXT NOT NULL, calls INTEGER NOT NULL,
    baseline_median REAL, threshold REAL, weather_linked INTEGER NOT NULL, reason TEXT,
    PRIMARY KEY (portid, date)
);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
"""


def latest_snapshot_date() -> str | None:
    snaps = DATA_DIR / "snapshots"
    dates = sorted(p.name for p in snaps.iterdir() if p.is_dir()) if snaps.exists() else []
    return dates[-1] if dates else None


def _bool(col: pd.Series) -> pd.Series:
    return col.astype(str).str.lower().isin(["true", "1"]).astype(int)


def build(path: Path = DB_PATH) -> Path:
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    try:
        con.executescript(SCHEMA)
        ports = load_ports()
        con.executemany("INSERT INTO ports VALUES (?, ?, ?, ?)",
                        [(p["portid"], p["name"], p.get("lat"), p.get("lon")) for p in ports])
        data_dates = []
        for p in ports:
            pid = p["portid"]
            daily = pd.read_csv(DATA_DIR / "latest" / f"{pid}.csv")
            con.executemany("INSERT INTO daily VALUES (?, ?, ?)",
                            daily[["portid", "date", "portcalls"]].itertuples(index=False, name=None))
            data_dates.append(daily["date"].max())

            weeks = pd.read_csv(FLAG_DIR / f"{pid}_weekly.csv")
            if "weather_linked" not in weeks:
                weeks["weather_linked"], weeks["reason"] = False, None
            weeks = weeks.assign(portid=pid, flagged=_bool(weeks["flagged"]),
                                 weather_linked=_bool(weeks["weather_linked"]))
            cols = ["portid", "week_ending", "calls", "baseline_median", "baseline_mad", "lower", "upper",
                    "status", "flagged", "weather_linked", "reason"]
            con.executemany(f"INSERT INTO weeks VALUES ({','.join('?' * len(cols))})",
                            weeks[cols].astype(object).where(weeks[cols].notna(), None).itertuples(index=False, name=None))

            days = pd.read_csv(FLAG_DIR / f"{pid}_closure_days.csv")
            if "weather_linked" not in days:
                days["weather_linked"], days["reason"] = False, None
            days = days.assign(portid=pid, weather_linked=_bool(days["weather_linked"]))
            dcols = ["portid", "date", "calls", "baseline_median", "threshold", "weather_linked", "reason"]
            con.executemany(f"INSERT INTO closure_days VALUES ({','.join('?' * len(dcols))})",
                            days[dcols].astype(object).where(days[dcols].notna(), None).itertuples(index=False, name=None))

        meta = {
            "data_date": min(data_dates),  # the oldest "latest day" across ports, to be safe
            "snapshot_date": latest_snapshot_date() or "",
            "built_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "credit": "Source: International Monetary Fund, PortWatch (https://portwatch.imf.org). "
                      "Port calls are estimates from satellite ship signals; data transformed by portwatcher.",
        }
        con.executemany("INSERT INTO meta VALUES (?, ?)", meta.items())
        con.commit()
    finally:
        con.close()
    tmp.replace(path)
    return path


def main() -> int:
    path = build()
    print(f"Built {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
