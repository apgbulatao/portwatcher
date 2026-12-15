"""Download the context data used to attach weather reasons to flags.

* PortWatch disruptions database: hazard events (orange and red alerts) and the
  ports they affected. Rows that mention the Philippines or one of our ports are kept.
* IBTrACS (NOAA NCEI): tropical cyclone track points in the Western Pacific since 2019,
  within a box around the Philippines.
* Open-Meteo historical weather API: daily maximum wind gusts and rain at each port.

Everything is saved under data/context/. Credits: International Monetary Fund,
PortWatch; NOAA National Centers for Environmental Information (IBTrACS v04r01);
Open-Meteo.com (CC BY 4.0).

Usage:
    python -m portwatch.context
"""

from __future__ import annotations

import datetime as dt
import io
import sys
import time

import pandas as pd
import requests

from portwatch.fetch import DATA_DIR, START_DATE, load_ports, open_bulk

CONTEXT_DIR = DATA_DIR / "context"

DISRUPTIONS_SERVICE = "portwatch_disruptions_database"

IBTRACS_URL = (
    "https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/"
    "v04r01/access/csv/ibtracs.WP.list.v04r01.csv"
)
IBTRACS_COLUMNS = ["SID", "SEASON", "NAME", "ISO_TIME", "LAT", "LON", "WMO_WIND", "USA_WIND", "STORM_SPEED"]
# A box around the Philippines with room for the 300 km storm radius.
BOX = {"lat_min": 0.0, "lat_max": 25.0, "lon_min": 112.0, "lon_max": 134.0}

OPEN_METEO_URL = "https://archive-api.open-meteo.com/v1/archive"
WEATHER_VARS = ["wind_gusts_10m_max", "wind_speed_10m_max", "precipitation_sum"]


def download_disruptions(session: requests.Session) -> pd.DataFrame:
    """Keep events in the Philippines or that list one of our ports as affected."""
    our_ports = {p["portid"] for p in load_ports()}
    resp = open_bulk(session, service_name=DISRUPTIONS_SERVICE)
    df = pd.read_csv(io.StringIO(resp.content.decode("utf-8-sig")), dtype=str)
    listed = df["affectedports"].fillna("").map(
        lambda s: bool(our_ports & {t.strip() for t in s.split(";")}))
    in_country = df["country"].fillna("").str.contains("Philippines", case=False)
    df = df[listed | in_country].reset_index(drop=True)
    print(f"disruptions: {len(df)} events in the Philippines or listing our ports")
    return df


def download_ibtracs(session: requests.Session) -> pd.DataFrame:
    resp = session.get(IBTRACS_URL, timeout=300)
    resp.raise_for_status()
    # Row 1 is the header, row 2 holds units.
    df = pd.read_csv(io.StringIO(resp.text), skiprows=[1], usecols=IBTRACS_COLUMNS,
                     keep_default_na=False, na_values=[" ", ""], low_memory=False)
    df["SEASON"] = pd.to_numeric(df["SEASON"], errors="coerce")
    for col in ("LAT", "LON", "WMO_WIND", "USA_WIND", "STORM_SPEED"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df[(df["SEASON"] >= int(START_DATE[:4]))
            & df["LAT"].between(BOX["lat_min"], BOX["lat_max"])
            & df["LON"].between(BOX["lon_min"], BOX["lon_max"])]
    print(f"ibtracs: {len(df):,} track points from {df['SID'].nunique()} storms")
    return df.reset_index(drop=True)


def download_weather(session: requests.Session, end: dt.date) -> pd.DataFrame:
    frames = []
    for port in load_ports():
        params = {
            "latitude": port["lat"], "longitude": port["lon"],
            "start_date": START_DATE, "end_date": end.isoformat(),
            "daily": ",".join(WEATHER_VARS), "timezone": "Asia/Manila",
            "wind_speed_unit": "kmh",
        }
        for attempt in range(4):
            resp = session.get(OPEN_METEO_URL, params=params, timeout=120)
            if resp.status_code == 429 or resp.status_code >= 500:
                time.sleep(30 * (attempt + 1))
                continue
            resp.raise_for_status()
            break
        daily = resp.json()["daily"]
        df = pd.DataFrame(daily).rename(columns={"time": "date"})
        df.insert(0, "portid", port["portid"])
        frames.append(df)
        print(f"weather: {port['name']}: {len(df)} days to {df['date'].iloc[-1]}")
        time.sleep(2)
    return pd.concat(frames, ignore_index=True)


def main() -> int:
    CONTEXT_DIR.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    failures = 0
    # Open-Meteo's archive runs a few days behind; ask up to a week ago.
    end = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=7)
    jobs = {
        "disruptions.csv": lambda: download_disruptions(session),
        "ibtracs_wp.csv": lambda: download_ibtracs(session),
        "weather_daily.csv": lambda: download_weather(session, end),
    }
    for filename, job in jobs.items():
        try:
            df = job()
            if df.empty:
                raise ValueError("no rows")
            df.to_csv(CONTEXT_DIR / filename, index=False)
        except Exception as exc:  # keep the last good file and carry on
            failures += 1
            print(f"{filename}: FAILED ({exc}); keeping the previous file if there is one", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
