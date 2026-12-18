"""API tests against a database built from the committed data files."""

import pytest
from fastapi.testclient import TestClient

from portwatch import api, db


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    path = tmp_path_factory.mktemp("db") / "test.sqlite"
    db.build(path)
    original = api.DB_PATH
    api.DB_PATH = path
    yield TestClient(api.app)
    api.DB_PATH = original


def test_health_reports_data_date_and_refresh(client):
    body = client.get("/health").json()
    assert body["status"] in {"ok", "stale"}
    assert body["status"] == ("ok" if body["days_since_data_date"] <= body["stale_after_days"] else "stale")
    assert body["data_date"] and body["last_successful_refresh"]
    assert body["days_since_data_date"] >= 0


def test_ports_list_has_five_ports_with_plain_language_status(client):
    body = client.get("/api/ports").json()
    assert [p["name"] for p in body["ports"]] == ["Manila", "Cebu", "Batangas City", "Davao", "Subic Bay"]
    assert "International Monetary Fund, PortWatch" in body["credit"]
    assert "estimates" in body["estimate_note"]
    for p in body["ports"]:
        assert p["latest"]["summary"].startswith(p["name"])
        assert p["latest"]["label"] in {"normal", "unusual activity", "likely closure",
                                        "not enough variation", "no baseline yet"}


def test_weekly_daily_and_closures(client):
    weeks = client.get("/api/ports/port694/weekly", params={"since": "2020-01-01"}).json()["weeks"]
    assert weeks[0]["week_ending"] >= "2020-01-01"
    assert {"calls", "lower", "upper", "status", "flagged", "reason"} <= set(weeks[0])
    days = client.get("/api/ports/port694/daily").json()["days"]
    assert days[0]["date"] == "2019-01-01"
    closures = client.get("/api/ports/port694/closures").json()["closure_days"]
    goni = [c for c in closures if c["date"] == "2020-11-01"]
    assert goni and goni[0]["weather_linked"] and "GONI" in goni[0]["reason"]


def test_unknown_port_is_404(client):
    assert client.get("/api/ports/port0").status_code == 404


def test_describe_week_wording():
    week = {"week_ending": "2021-12-17", "calls": 21, "status": "unusually low", "lower": 30.2, "upper": 70.4}
    assert api.describe_week("Cebu", week) == (
        "Cebu had unusually low port activity in the week to 17 Dec 2021: 21 port calls, "
        "against a usual range of 30 to 70.")


def test_web_page_is_served_at_root(client):
    page = client.get("/")
    assert page.status_code == 200 and "Port Disruption Monitor" in page.text
    assert client.get("/app.js").status_code == 200
