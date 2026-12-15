"""Download daily port calls from IMF PortWatch and save them as a dated snapshot.

Source: International Monetary Fund, PortWatch (https://portwatch.imf.org).
The data are estimates derived from satellite ship signals (AIS).

Usage:
    python -m portwatch.fetch                 # all ports in ports.json
    python -m portwatch.fetch --port port694  # one port
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

import pandas as pd
import requests

ENDPOINT = (
    "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/ArcGIS/rest/services/"
    "Daily_Ports_Data/FeatureServer/0/query"
)
FIELDS = ["date", "portid", "portname", "country", "portcalls"]
PAGE_SIZE = 1000
START_DATE = "2019-01-01"
RATE_LIMIT_WAIT = 65  # seconds; the server asks for 60
PAUSE_BETWEEN_REQUESTS = 2  # seconds, to stay well inside the shared quota

ROOT = Path(__file__).resolve().parent.parent
PORTS_FILE = ROOT / "ports.json"
DATA_DIR = ROOT / "data"


class RateLimited(Exception):
    """The server's per-minute request quota is used up."""


class ValidationError(Exception):
    """Raised when a download does not look like PortWatch daily port data."""


def load_ports() -> list[dict]:
    return json.loads(PORTS_FILE.read_text())


def _get_json(params: dict, session: requests.Session, retries: int = 6) -> dict:
    """GET the endpoint, retrying errors with backoff.

    The PortWatch server has a shared per-minute quota and answers 429 ("Too many
    requests. Retry after 60 sec.") when it is used up, so a 429 waits a full minute.
    """
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            resp = session.get(ENDPOINT, params=params, timeout=60)
            if resp.status_code == 429:
                raise RateLimited(f"HTTP 429: {resp.text[:200]}")
            resp.raise_for_status()
            payload = resp.json()
            error = payload.get("error")
            if error:
                if error.get("code") == 429:
                    raise RateLimited(str(error.get("details") or error.get("message")))
                raise RuntimeError(f"ArcGIS error: {error}")
            return payload
        except RateLimited as exc:
            last_error = exc
            print(f"  rate limited, waiting {RATE_LIMIT_WAIT}s ({exc})", file=sys.stderr)
            time.sleep(RATE_LIMIT_WAIT)
        except (requests.RequestException, ValueError, RuntimeError) as exc:
            last_error = exc
            time.sleep(2 ** attempt)
    raise RuntimeError(f"Request failed after {retries} attempts: {last_error}")


def fetch_port(portid: str, session: requests.Session | None = None) -> pd.DataFrame:
    """Fetch every daily record for one port since START_DATE, 1,000 rows per page."""
    session = session or requests.Session()
    rows: list[dict] = []
    offset = 0
    while True:
        params = {
            "where": f"portid='{portid}'",
            "outFields": ",".join(FIELDS),
            "orderByFields": "date ASC",
            "resultOffset": offset,
            "resultRecordCount": PAGE_SIZE,
            "returnGeometry": "false",
            "f": "json",
        }
        payload = _get_json(params, session)
        features = payload.get("features", [])
        rows.extend(f["attributes"] for f in features)
        if not payload.get("exceededTransferLimit") or not features:
            break
        offset += len(features)
        time.sleep(PAUSE_BETWEEN_REQUESTS)
    return to_frame(rows, portid)


def to_frame(rows: list[dict], portid: str) -> pd.DataFrame:
    """Turn raw ArcGIS attribute rows into a clean, validated table."""
    df = pd.DataFrame(rows)
    validate(df, portid)
    # ArcGIS date fields come back as epoch milliseconds; some layers use text.
    if pd.api.types.is_numeric_dtype(df["date"]):
        df["date"] = pd.to_datetime(df["date"], unit="ms", utc=True).dt.tz_localize(None)
    else:
        df["date"] = pd.to_datetime(df["date"])
    df["date"] = df["date"].dt.normalize()
    df["portcalls"] = df["portcalls"].astype(int)
    df = df[FIELDS]
    df = df[df["date"] >= pd.Timestamp(START_DATE)].sort_values("date").reset_index(drop=True)
    if df["date"].duplicated().any():
        dupes = df.loc[df["date"].duplicated(), "date"].dt.date.tolist()[:5]
        raise ValidationError(f"{portid}: duplicate dates, e.g. {dupes}")
    return df


def validate(df: pd.DataFrame, portid: str) -> None:
    if df.empty:
        raise ValidationError(f"{portid}: no rows returned")
    missing = [c for c in FIELDS if c not in df.columns]
    if missing:
        raise ValidationError(f"{portid}: missing fields {missing}")
    if df[FIELDS].isna().any().any():
        bad = df[FIELDS].isna().sum()
        raise ValidationError(f"{portid}: empty values {bad[bad > 0].to_dict()}")
    if set(df["portid"]) != {portid}:
        raise ValidationError(f"{portid}: unexpected port ids {sorted(set(df['portid']))}")
    if (pd.to_numeric(df["portcalls"], errors="coerce") < 0).any():
        raise ValidationError(f"{portid}: negative port calls")


def save_snapshot(df: pd.DataFrame, portid: str, pulled_on: dt.date) -> Path:
    """Write the table to data/snapshots/<pull date>/ and refresh data/latest/."""
    snap_dir = DATA_DIR / "snapshots" / pulled_on.isoformat()
    latest_dir = DATA_DIR / "latest"
    snap_dir.mkdir(parents=True, exist_ok=True)
    latest_dir.mkdir(parents=True, exist_ok=True)
    out = df.assign(date=df["date"].dt.strftime("%Y-%m-%d"))
    path = snap_dir / f"{portid}.csv"
    out.to_csv(path, index=False)
    out.to_csv(latest_dir / f"{portid}.csv", index=False)
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", help="PortWatch port id, e.g. port694 (default: all in ports.json)")
    args = parser.parse_args(argv)

    ports = load_ports()
    if args.port:
        ports = [p for p in ports if p["portid"] == args.port] or [{"portid": args.port, "name": args.port}]

    pulled_on = dt.datetime.now(dt.timezone.utc).date()
    failures = 0
    for port in ports:
        try:
            df = fetch_port(port["portid"])
            path = save_snapshot(df, port["portid"], pulled_on)
            print(
                f"{port['name']}: {len(df)} days, {df['date'].min().date()} to "
                f"{df['date'].max().date()} -> {path.relative_to(ROOT)}"
            )
        except Exception as exc:  # keep going so one bad port doesn't block the rest
            failures += 1
            print(f"{port['name']}: FAILED ({exc})", file=sys.stderr)
        time.sleep(PAUSE_BETWEEN_REQUESTS)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
