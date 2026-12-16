"""Tests for attaching weather reasons to flags."""

import numpy as np
import pandas as pd

from portwatch import reasons

MANILA = {"portid": "port694", "name": "Manila", "lat": 14.585, "lon": 120.965}


def make_context(event_ports="port694; port125", storm_lat=14.0, storm_lon=121.5, gust=40.0):
    events = pd.DataFrame({
        "eventname": ["GONI-20"], "eventtype": ["TC"], "alertlevel": ["RED"],
        "start": [pd.Timestamp("2020-10-30")], "end": [pd.Timestamp("2020-11-03")],
        "ports": [{t.strip() for t in event_ports.split(";") if t.strip()}],
    })
    storms = pd.DataFrame({
        "SID": ["S1", "S1"], "NAME": ["GONI", "GONI"],
        "date": [pd.Timestamp("2020-11-01"), pd.Timestamp("2020-11-02")],
        "LAT": [storm_lat, 20.0], "LON": [storm_lon, 130.0], "wind_kt": [120, 60],
    })
    dates = pd.date_range("2020-10-25", "2020-11-10")
    weather = pd.DataFrame({"portid": "port694", "date": dates, "wind_gusts_10m_max": 30.0, "precipitation_sum": 0.0})
    weather.loc[weather["date"] == "2020-11-01", "wind_gusts_10m_max"] = gust
    return reasons.Context(events, storms, weather)


def test_haversine_manila_to_cebu_is_about_570_km():
    km = reasons.haversine_km(14.585, 120.965, 10.30, 123.905)
    assert 540 < km < 600


def test_event_storm_and_gust_all_reported():
    found = reasons.reasons_for_period(MANILA, pd.Timestamp("2020-11-01"), pd.Timestamp("2020-11-01"),
                                       make_context(gust=88.0))
    assert found["weather_linked"]
    assert "GONI-20 (red alert)" in found["event"]
    assert found["storm"].startswith("Goni (")
    assert found["storm_km"] < 100
    assert "wind gusts up to 88 km/h" in found["reason"]


def test_nothing_nearby_means_no_reason():
    ctx = make_context(event_ports="port125", storm_lat=25.0, storm_lon=135.0, gust=40.0)
    found = reasons.reasons_for_period(MANILA, pd.Timestamp("2020-11-01"), pd.Timestamp("2020-11-01"), ctx)
    assert not found["weather_linked"]
    assert found["reason"] == ""


def test_day_before_counts():
    ctx = make_context(event_ports="", storm_lat=25.0, storm_lon=135.0, gust=90.0)
    found = reasons.reasons_for_period(MANILA, pd.Timestamp("2020-11-02"), pd.Timestamp("2020-11-02"), ctx)
    assert found["weather_linked"] and "90 km/h" in found["reason"]


def test_only_flagged_weeks_get_reasons():
    idx = pd.to_datetime(["2020-10-26", "2020-11-02"])
    weeks = pd.DataFrame({"calls": [150, 90], "flagged": [False, True]}, index=idx)
    out = reasons.attach_week_reasons(MANILA, weeks, make_context(gust=88.0))
    assert not out.loc["2020-10-26", "weather_linked"]
    assert out.loc["2020-11-02", "weather_linked"]
    assert np.isnan(out.loc["2020-10-26", "max_gust_kmh"])
