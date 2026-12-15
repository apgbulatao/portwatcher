"""Offline tests for the PortWatch downloader: paging, cleaning and validation."""

import datetime as dt

import pandas as pd
import pytest

from portwatch import fetch

DAY_MS = 86_400_000
START_MS = 1_546_300_800_000  # 2019-01-01 00:00 UTC


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """Skip the real pauses between requests."""
    sleeps = []
    monkeypatch.setattr(fetch.time, "sleep", sleeps.append)
    return sleeps


def make_rows(n, portid="port694"):
    return [
        {"date": START_MS + i * DAY_MS, "portid": portid, "portname": "Manila",
         "country": "Philippines", "portcalls": 20 + i % 7}
        for i in range(n)
    ]


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    status_code = 200

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


class FakeSession:
    """Serves rows in pages the way the ArcGIS endpoint does."""

    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def get(self, url, params, timeout):
        self.calls.append(params)
        start, size = params["resultOffset"], params["resultRecordCount"]
        page = self.rows[start:start + size]
        more = start + size < len(self.rows)
        return FakeResponse({"features": [{"attributes": r} for r in page],
                             "exceededTransferLimit": more})


def test_pages_through_all_records_in_1000s():
    session = FakeSession(make_rows(2_500))
    df = fetch.fetch_port("port694", session=session)
    assert len(df) == 2_500
    assert [c["resultOffset"] for c in session.calls] == [0, 1000, 2000]
    assert all(c["resultRecordCount"] == 1000 for c in session.calls)
    assert df["date"].iloc[0] == pd.Timestamp("2019-01-01")
    assert df["date"].is_monotonic_increasing


def test_rejects_missing_field():
    rows = make_rows(3)
    for r in rows:
        del r["portcalls"]
    with pytest.raises(fetch.ValidationError, match="missing fields"):
        fetch.to_frame(rows, "port694")


def test_rejects_wrong_port_and_duplicates():
    with pytest.raises(fetch.ValidationError, match="unexpected port"):
        fetch.to_frame(make_rows(3, portid="port1"), "port694")
    rows = make_rows(3)
    rows[2]["date"] = rows[1]["date"]
    with pytest.raises(fetch.ValidationError, match="duplicate dates"):
        fetch.to_frame(rows, "port694")


def test_rejects_empty_download():
    with pytest.raises(fetch.ValidationError, match="no rows"):
        fetch.to_frame([], "port694")


def test_save_snapshot_writes_dated_and_latest(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "DATA_DIR", tmp_path)
    df = fetch.to_frame(make_rows(5), "port694")
    path = fetch.save_snapshot(df, "port694", dt.date(2026, 12, 16))
    assert path == tmp_path / "snapshots" / "2026-12-16" / "port694.csv"
    saved = pd.read_csv(tmp_path / "latest" / "port694.csv")
    assert saved["date"].iloc[0] == "2019-01-01"
    assert list(saved.columns) == fetch.FIELDS


def test_waits_and_retries_when_rate_limited(no_waiting):

    class LimitedOnce(FakeSession):
        def get(self, url, params, timeout):
            if not self.calls:
                self.calls.append(params)
                return FakeResponse({"error": {"code": 429, "message": "Too many requests."}})
            return super().get(url, params, timeout)

    df = fetch.fetch_port("port694", session=LimitedOnce(make_rows(10)))
    assert len(df) == 10
    assert fetch.RATE_LIMIT_WAIT in no_waiting
