"""Download daily port calls from IMF PortWatch and save them as a dated snapshot.

Source: International Monetary Fund, PortWatch (https://portwatch.imf.org).
The data are estimates derived from satellite ship signals (AIS).

Usage:
    python -m portwatch.fetch                 # all ports in ports.json
    python -m portwatch.fetch --port port694  # one port
"""

from __future__ import annotations

import argparse
import csv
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
RATE_LIMIT_RETRIES = 2

# Fallback: the whole dataset as one CSV file from the PortWatch hub. It does not
# count against the query quota, but it is large (all ports since 2019), so it is
# streamed and only the rows for our ports are kept. The hub item id is looked up
# from ArcGIS Online each run, because PortWatch has re-published items before.
PORTWATCH_ORG_ID = "weJ1QsnbMYJlCHdG"
SERVICE_NAME = "Daily_Ports_Data"
SEARCH_URL = "https://www.arcgis.com/sharing/rest/search"
BULK_URL_TEMPLATES = [
    "https://portwatch.imf.org/api/download/v1/items/{item}/csv?layers=0",
    "https://hub.arcgis.com/api/download/v1/items/{item}/csv?layers=0",
    "https://hub.arcgis.com/api/v3/datasets/{item}_0/downloads/data?format=csv&spatialRefId=4326&where=1%3D1",
]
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


def _get_json(params: dict, session: requests.Session, retries: int = 4) -> dict:
    """GET the query endpoint, retrying network errors with backoff.

    The query service shares a per-minute quota across all its users and answers 429
    ("Too many requests. Retry after 60 sec.") when it is used up. A 429 waits a
    minute and tries again, but only RATE_LIMIT_RETRIES times, then raises
    RateLimited so the caller can switch to the bulk CSV download.
    """
    last_error: Exception | None = None
    rate_limited = 0
    attempt = 0
    while attempt < retries:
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
            rate_limited += 1
            if rate_limited > RATE_LIMIT_RETRIES:
                raise
            print(f"  rate limited, waiting {RATE_LIMIT_WAIT}s ({exc})", file=sys.stderr)
            time.sleep(RATE_LIMIT_WAIT)
        except (requests.RequestException, ValueError, RuntimeError) as exc:
            last_error = exc
            attempt += 1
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
        df["date"] = pd.to_datetime(df["date"], utc=True, format="mixed").dt.tz_localize(None)
    df["date"] = df["date"].dt.normalize()
    df["portcalls"] = pd.to_numeric(df["portcalls"]).astype(int)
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


def find_bulk_item(session: requests.Session, service_name: str = SERVICE_NAME) -> str:
    """Find the ArcGIS Online item id of a PortWatch feature service, e.g. Daily_Ports_Data."""
    params = {
        "f": "json",
        "q": f'orgid:{PORTWATCH_ORG_ID} AND type:"Feature Service" AND "{service_name}"',
        "num": 50,
    }
    resp = session.get(SEARCH_URL, params=params, timeout=60)
    resp.raise_for_status()
    for item in resp.json().get("results", []):
        url = (item.get("url") or "").rstrip("/")
        if url.lower().endswith(f"/services/{service_name}/featureserver".lower()):
            return item["id"]
    raise RuntimeError(f"no public item found for {service_name} in ArcGIS Online search")


def open_bulk(session: requests.Session, max_wait: int = 900,
              service_name: str = SERVICE_NAME) -> requests.Response:
    """Return a streaming response for the first bulk CSV address that works."""
    problems = []
    item = find_bulk_item(session, service_name)
    print(f"  PortWatch hub item for {service_name}: {item}", file=sys.stderr)
    for url in (t.format(item=item) for t in BULK_URL_TEMPLATES):
        waited = 0
        while True:
            try:
                resp = session.get(url, stream=True, timeout=300, allow_redirects=True)
            except requests.RequestException as exc:
                problems.append(f"{url}: {exc}")
                break
            if resp.status_code >= 400:
                problems.append(f"{url}: HTTP {resp.status_code} {resp.text[:300]!r}")
                break
            if "json" not in resp.headers.get("Content-Type", ""):
                print(f"  bulk CSV from {url}", file=sys.stderr)
                return resp
            # The hub may answer with a status while it prepares the file.
            status = resp.json()
            if waited >= max_wait:
                problems.append(f"{url}: not ready after {max_wait}s: {str(status)[:300]}")
                break
            print(f"  bulk file not ready yet ({str(status)[:200]}), waiting 30s", file=sys.stderr)
            time.sleep(30)
            waited += 30
    raise RuntimeError("no bulk CSV address worked: " + " | ".join(problems))


def fetch_bulk(portids: list[str], session: requests.Session | None = None,
               max_wait: int = 900) -> dict[str, pd.DataFrame]:
    """Download the full PortWatch CSV once and keep only the rows for `portids`."""
    session = session or requests.Session()
    wanted = set(portids)
    rows: dict[str, list[dict]] = {p: [] for p in portids}
    resp = open_bulk(session, max_wait)

    lines = (line.decode("utf-8-sig") for line in resp.iter_lines() if line)
    reader = csv.DictReader(lines)
    total = 0
    for record in reader:
        total += 1
        pid = record.get("portid")
        if pid in wanted:
            rows[pid].append({f: record.get(f) for f in FIELDS})
    print(f"  bulk CSV: read {total:,} rows", file=sys.stderr)
    return {pid: to_frame(r, pid) for pid, r in rows.items()}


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
    results: dict[str, pd.DataFrame] = {}
    errors: dict[str, str] = {}
    use_bulk = False
    for port in ports:
        try:
            results[port["portid"]] = fetch_port(port["portid"])
        except RateLimited:
            print("Query service is over its shared quota; switching to the bulk CSV download.", file=sys.stderr)
            use_bulk = True
            break
        except Exception as exc:  # keep going so one bad port doesn't block the rest
            errors[port["portid"]] = str(exc)
        time.sleep(PAUSE_BETWEEN_REQUESTS)

    if use_bulk:
        remaining = [p["portid"] for p in ports if p["portid"] not in results]
        try:
            results.update(fetch_bulk(remaining))
        except Exception as exc:
            for pid in remaining:
                errors[pid] = f"bulk download failed: {exc}"

    for port in ports:
        pid = port["portid"]
        if pid in results:
            df = results[pid]
            path = save_snapshot(df, pid, pulled_on)
            print(
                f"{port['name']}: {len(df)} days, {df['date'].min().date()} to "
                f"{df['date'].max().date()} -> {path.relative_to(ROOT)}"
            )
        else:
            print(f"{port['name']}: FAILED ({errors.get(pid, 'unknown error')})", file=sys.stderr)
    return 0 if len(results) == len(ports) else 1

if __name__ == "__main__":
    sys.exit(main())
