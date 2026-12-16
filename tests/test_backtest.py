"""Tests for the backtest helpers."""

import numpy as np
import pandas as pd

from portwatch import backtest


def ev(start="2020-11-01", end="2020-11-03"):
    return backtest.Event("TEST", "port694", pd.Timestamp(start), pd.Timestamp(end))


def test_week_flag_inside_window_counts_with_zero_weeks_late():
    weeks = pd.DatetimeIndex(["2020-11-06"])
    res = backtest.detect(ev(), weeks, pd.DatetimeIndex([]))
    assert res["weekly"] and res["either"] and not res["closure"]
    assert res["weeks_late"] == 0


def test_flag_after_follow_window_is_missed():
    weeks = pd.DatetimeIndex(["2020-12-04"])  # its first day (28 Nov) is after 3 Nov + 14 days
    res = backtest.detect(ev(), weeks, pd.DatetimeIndex([]))
    assert not res["either"] and np.isnan(res["weeks_late"])


def test_closure_day_counts_and_late_weeks_measured():
    res = backtest.detect(ev(), pd.DatetimeIndex([]), pd.DatetimeIndex(["2020-11-10"]))
    assert res["closure"] and res["either"] and res["weeks_late"] == 1


def test_flag_top_picks_highest_scores_in_date_order():
    idx = pd.date_range("2024-01-07", periods=5, freq="W")
    scores = pd.Series([0.1, 5.0, np.nan, 3.0, 0.2], index=idx)
    assert list(backtest.flag_top(scores, 2)) == [idx[1], idx[3]]


def test_same_week_last_year_score_is_relative_change():
    idx = pd.date_range("2022-01-02", periods=60, freq="W")
    weekly = pd.Series(100.0, index=idx)
    weekly.iloc[55] = 50.0
    scores = backtest.baseline_scores(weekly)
    assert scores["same_week_last_year"].iloc[55] == 0.5
    assert np.isnan(scores["same_week_last_year"].iloc[10])


def test_holidays_in_week_names_new_year():
    import holidays
    cal = holidays.Philippines(years=[2025])
    assert "New Year's Day" in backtest.holidays_in_week(pd.Timestamp("2025-01-03"), cal)
