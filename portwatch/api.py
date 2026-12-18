"""FastAPI service: port call data, flags and reasons for the five ports.

Run locally:
    uvicorn portwatch.api:app --reload

Endpoints:
    GET /health                         last refresh, data date and how many days old it is
    GET /api/ports                      the ports, each with its latest weekly status
    GET /api/ports/{portid}             one port: latest status in plain language, with counts
    GET /api/ports/{portid}/weekly      weekly calls, normal range, status and reason
    GET /api/ports/{portid}/daily       daily calls
    GET /api/ports/{portid}/closures    likely-closure days with reasons
"""

from __future__ import annotations

import datetime as dt
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from portwatch import db

app = FastAPI(
    title="Port Disruption Monitor",
    description="Unusual port call activity at five Philippine ports, from IMF PortWatch data. "
    "Flags show unusual activity, not confirmed disruption.",
    version="1.0",
)

# Read-only public data, so any site may call the API from the browser.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_headers=["*"])

DB_PATH: Path = db.DB_PATH
STALE_AFTER_DAYS = 14


def ensure_db() -> None:
    if not DB_PATH.exists():
        db.build(DB_PATH)


@contextmanager
def connect():
    ensure_db()
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        yield con
    finally:
        con.close()


def meta(con) -> dict:
    return {r["key"]: r["value"] for r in con.execute("SELECT key, value FROM meta")}


def fmt_date(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d:%b %Y}"


def describe_week(name: str, week: dict) -> str:
    """Plain-language sentence for one week's status."""
    end = fmt_date(week["week_ending"])
    calls = week["calls"]
    status = week["status"]
    if status in ("unusually low", "unusually high"):
        lo, hi = max(0, round(week["lower"])), round(week["upper"])
        return (f"{name} had {status} port activity in the week to {end}: {calls} port calls, "
                f"against a usual range of {lo} to {hi}.")
    if status == "not enough variation":
        return f"{name} had {calls} port calls in the week to {end}. Recent weeks vary too little to judge."
    if status == "no baseline yet":
        return f"{name} had {calls} port calls in the week to {end}. There is not enough history yet to judge."
    lo, hi = max(0, round(week["lower"])), round(week["upper"])
    return f"{name} looked normal in the week to {end}: {calls} port calls, within the usual {lo} to {hi}."


def port_or_404(con, portid: str) -> sqlite3.Row:
    row = con.execute("SELECT * FROM ports WHERE portid = ?", (portid,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=f"Unknown port {portid}")
    return row


def latest_status(con, port: sqlite3.Row) -> dict:
    week = dict(con.execute(
        "SELECT * FROM weeks WHERE portid = ? ORDER BY week_ending DESC LIMIT 1", (port["portid"],)
    ).fetchone())
    start = (dt.date.fromisoformat(week["week_ending"]) - dt.timedelta(days=6)).isoformat()
    closures = [dict(r) for r in con.execute(
        "SELECT date, calls, threshold, weather_linked, reason FROM closure_days "
        "WHERE portid = ? AND date BETWEEN ? AND ? ORDER BY date", (port["portid"], start, week["week_ending"]))]
    label = "unusual activity" if week["flagged"] else week["status"]
    if closures:
        label = "likely closure"
    reason = week["reason"] if week["weather_linked"] else None
    if not reason:
        reason = next((c["reason"] for c in closures if c["weather_linked"]), None)
    sentence = describe_week(port["name"], week)
    if closures:
        days = ", ".join(fmt_date(c["date"]) for c in closures)
        sentence += f" Calls nearly stopped on {days}, so the port was likely closed."
    if week["flagged"] or closures:
        sentence += f" Likely reason: {reason}." if reason else " No weather reason was found in the data."
    return {
        "week_ending": week["week_ending"],
        "label": label,
        "weather_linked": bool(reason),
        "summary": sentence,
        "reason": reason,
        "calls": week["calls"],
        "usual_range": None if week["lower"] is None else [max(0, round(week["lower"])), round(week["upper"])],
        "baseline_median": week["baseline_median"],
        "status": week["status"],
        "closure_days": closures,
    }


@app.get("/health")
def health() -> dict:
    with connect() as con:
        m = meta(con)
    data_date = dt.date.fromisoformat(m["data_date"])
    age = (dt.date.today() - data_date).days
    return {
        # PortWatch data run 4 to 11 days behind; past STALE_AFTER_DAYS a weekly refresh was missed.
        "status": "ok" if age <= STALE_AFTER_DAYS else "stale",
        "data_date": m["data_date"],
        "days_since_data_date": age,
        "stale_after_days": STALE_AFTER_DAYS,
        "last_successful_refresh": m.get("snapshot_date"),
        "database_built_at": m.get("built_at"),
    }


@app.get("/api/ports")
def list_ports() -> dict:
    with connect() as con:
        m = meta(con)
        ports = [{**dict(p), "latest": latest_status(con, p)}
                 for p in con.execute("SELECT * FROM ports ORDER BY rowid")]
    return {"data_date": m["data_date"], "credit": m["credit"], "estimate_note": ESTIMATE_NOTE, "ports": ports}


ESTIMATE_NOTE = ("Port calls are estimates derived from satellite ship signals (AIS) and may be revised. "
                 "A flag means activity was unusual, not that the port was confirmed disrupted.")


@app.get("/api/ports/{portid}")
def get_port(portid: str) -> dict:
    with connect() as con:
        port = port_or_404(con, portid)
        m = meta(con)
        return {**dict(port), "data_date": m["data_date"], "credit": m["credit"],
                "estimate_note": ESTIMATE_NOTE, "latest": latest_status(con, port)}


@app.get("/api/ports/{portid}/weekly")
def get_weekly(portid: str, since: str | None = Query(None, description="YYYY-MM-DD")) -> dict:
    with connect() as con:
        port_or_404(con, portid)
        rows = con.execute(
            "SELECT week_ending, calls, baseline_median, lower, upper, status, flagged, weather_linked, reason "
            "FROM weeks WHERE portid = ? AND week_ending >= ? ORDER BY week_ending",
            (portid, since or "0000")).fetchall()
    weeks = [{**dict(r), "flagged": bool(r["flagged"]), "weather_linked": bool(r["weather_linked"])} for r in rows]
    return {"portid": portid, "weeks": weeks}


@app.get("/api/ports/{portid}/daily")
def get_daily(portid: str, since: str | None = Query(None, description="YYYY-MM-DD")) -> dict:
    with connect() as con:
        port_or_404(con, portid)
        rows = con.execute("SELECT date, portcalls FROM daily WHERE portid = ? AND date >= ? ORDER BY date",
                           (portid, since or "0000")).fetchall()
    return {"portid": portid, "days": [dict(r) for r in rows]}


@app.get("/api/ports/{portid}/closures")
def get_closures(portid: str) -> dict:
    with connect() as con:
        port_or_404(con, portid)
        rows = con.execute("SELECT date, calls, baseline_median, threshold, weather_linked, reason "
                           "FROM closure_days WHERE portid = ? ORDER BY date", (portid,)).fetchall()
    return {"portid": portid,
            "closure_days": [{**dict(r), "weather_linked": bool(r["weather_linked"])} for r in rows]}


# The web page (site/) is served at "/" after the API routes, so /api and /health win.
SITE_DIR = Path(__file__).resolve().parent.parent / "site"
if SITE_DIR.exists():
    app.mount("/", StaticFiles(directory=SITE_DIR, html=True), name="site")
