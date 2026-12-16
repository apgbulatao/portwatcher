"""Attach a weather reason to flagged weeks and likely-closure days.

A flag is "weather-linked" when, during the flagged period (plus the day before),
at least one of these holds:

* a PortWatch disruption event lists the port among its affected ports;
* an IBTrACS tropical cyclone track point lies within STORM_RADIUS_KM of the port;
* Open-Meteo's daily maximum wind gust at the port reaches GUST_THRESHOLD_KMH.

All thresholds are starting points, tuned in the backtest.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from portwatch.fetch import DATA_DIR

CONTEXT_DIR = DATA_DIR / "context"
STORM_RADIUS_KM = 300
GUST_THRESHOLD_KMH = 65
LEAD_DAYS = 1  # also look at the day before the flagged period
MANILA_UTC_OFFSET = pd.Timedelta(hours=8)


@dataclass
class Context:
    events: pd.DataFrame  # eventname, eventtype, alertlevel, start, end, ports (set)
    storms: pd.DataFrame  # SID, NAME, date (Manila), LAT, LON, wind
    weather: pd.DataFrame  # portid, date, wind_gusts_10m_max, precipitation_sum


def load_context() -> Context | None:
    paths = {name: CONTEXT_DIR / f"{name}.csv" for name in ("disruptions", "ibtracs_wp", "weather_daily")}
    if not all(p.exists() for p in paths.values()):
        return None

    ev = pd.read_csv(paths["disruptions"])
    events = pd.DataFrame({
        "eventname": ev["eventname"],
        "eventtype": ev["eventtype"],
        "alertlevel": ev["alertlevel"],
        # PortWatch event times are UTC; convert to Manila dates.
        "start": (pd.to_datetime(ev["fromdate"], format="mixed") + MANILA_UTC_OFFSET).dt.normalize(),
        "end": (pd.to_datetime(ev["todate"], format="mixed") + MANILA_UTC_OFFSET).dt.normalize(),
        "ports": ev["affectedports"].fillna("").map(lambda s: {t.strip() for t in str(s).split(";") if t.strip()}),
    })

    tr = pd.read_csv(paths["ibtracs_wp"])
    storms = pd.DataFrame({
        "SID": tr["SID"],
        "NAME": tr["NAME"].fillna("UNNAMED"),
        "date": (pd.to_datetime(tr["ISO_TIME"]) + MANILA_UTC_OFFSET).dt.normalize(),
        "LAT": tr["LAT"],
        "LON": tr["LON"],
        "wind_kt": tr["WMO_WIND"].fillna(tr["USA_WIND"]),
    })

    weather = pd.read_csv(paths["weather_daily"], parse_dates=["date"])
    return Context(events, storms, weather)


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * np.arcsin(np.sqrt(a))


def reasons_for_period(port: dict, start: pd.Timestamp, end: pd.Timestamp, ctx: Context) -> dict:
    """Find evidence of weather between start - LEAD_DAYS and end (Manila dates, inclusive)."""
    lo = start - pd.Timedelta(days=LEAD_DAYS)
    found: dict = {"event": "", "storm": "", "storm_km": np.nan, "max_gust_kmh": np.nan}

    ev = ctx.events
    hits = ev[(ev["start"] <= end) & (ev["end"] >= lo) & ev["ports"].map(lambda s: port["portid"] in s)]
    if len(hits):
        found["event"] = "; ".join(f"{r.eventname} ({r.alertlevel.lower()} alert)" for r in hits.itertuples())

    st = ctx.storms[(ctx.storms["date"] >= lo) & (ctx.storms["date"] <= end)]
    if len(st):
        dist = haversine_km(port["lat"], port["lon"], st["LAT"].to_numpy(), st["LON"].to_numpy())
        near = st.assign(km=dist)
        near = near[near["km"] <= STORM_RADIUS_KM]
        if len(near):
            closest = near.loc[near.groupby("SID")["km"].idxmin()].sort_values("km")
            found["storm"] = "; ".join(f"{r.NAME.title()} ({r.km:.0f} km)" for r in closest.itertuples())
            found["storm_km"] = round(float(closest["km"].min()))

    w = ctx.weather[(ctx.weather["portid"] == port["portid"])
                    & (ctx.weather["date"] >= lo) & (ctx.weather["date"] <= end)]
    if len(w) and w["wind_gusts_10m_max"].notna().any():
        found["max_gust_kmh"] = float(w["wind_gusts_10m_max"].max())

    gusty = not np.isnan(found["max_gust_kmh"]) and found["max_gust_kmh"] >= GUST_THRESHOLD_KMH
    found["weather_linked"] = bool(found["event"] or found["storm"] or gusty)
    found["reason"] = describe(found, gusty)
    return found


def describe(found: dict, gusty: bool) -> str:
    """One plain-language line, e.g. 'PortWatch alert: GONI-20; storm Goni passed 85 km away'."""
    parts = []
    if found["event"]:
        parts.append(f"PortWatch alert: {found['event']}")
    if found["storm"]:
        parts.append(f"storm within {STORM_RADIUS_KM} km: {found['storm']}")
    if gusty:
        parts.append(f"wind gusts up to {found['max_gust_kmh']:.0f} km/h")
    return "; ".join(parts)


def attach_week_reasons(port: dict, weeks: pd.DataFrame, ctx: Context) -> pd.DataFrame:
    """Add reason columns to flagged weeks (index = week ending date)."""
    out = weeks.copy()
    for col in ("weather_linked", "reason", "event", "storm", "storm_km", "max_gust_kmh"):
        out[col] = pd.Series(dtype="object" if col in ("reason", "event", "storm") else "float")
    out["weather_linked"] = False
    for week_end in out.index[out["flagged"]]:
        found = reasons_for_period(port, week_end - pd.Timedelta(days=6), week_end, ctx)
        for key, value in found.items():
            out.at[week_end, key] = value
    out["weather_linked"] = out["weather_linked"].astype(bool)
    return out


def attach_day_reasons(port: dict, days: pd.DataFrame, ctx: Context) -> pd.DataFrame:
    """Add reason columns to likely-closure days (index = date)."""
    out = days.copy()
    out["weather_linked"] = False
    for col in ("reason", "event", "storm"):
        out[col] = ""
    out["storm_km"] = np.nan
    out["max_gust_kmh"] = np.nan
    for day in out.index[out["flagged"]]:
        found = reasons_for_period(port, day, day, ctx)
        for key, value in found.items():
            out.at[day, key] = value
    out["weather_linked"] = out["weather_linked"].astype(bool)
    return out
