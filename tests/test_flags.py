"""Tests for the unusual-week and likely-closure rules."""

import numpy as np
import pandas as pd

from portwatch import flags


def daily_series(values, start="2024-01-01"):
    return pd.Series(values, index=pd.date_range(start, periods=len(values)), name="portcalls")


def test_weeks_end_on_latest_weekday_and_drop_partial_weeks():
    daily = daily_series([1] * 30)  # 30 days: 4 full weeks counted back from the last day + 2 spare days
    weekly = flags.weekly_totals(daily)
    assert weekly.index.max() == daily.index.max()
    assert (weekly == 7).all()
    assert len(weekly) == 4


def test_flags_a_week_far_below_the_baseline():
    rng = np.random.default_rng(0)
    values = list(100 + rng.integers(-5, 6, size=14))
    values[13] = 40
    weekly = pd.Series(values, index=pd.date_range("2024-01-07", periods=14, freq="W"), dtype=float)
    out = flags.flag_weeks(weekly)
    assert out["status"].iloc[:12].eq("no baseline yet").all()
    assert out["status"].iloc[12] == "normal"
    assert out["status"].iloc[13] == "unusually low"
    assert out["flagged"].sum() == 1


def test_flat_baseline_is_not_enough_variation():
    weekly = pd.Series([50.0] * 13 + [10.0], index=pd.date_range("2024-01-07", periods=14, freq="W"))
    out = flags.flag_weeks(weekly)
    assert out["status"].iloc[-1] == "not enough variation"
    assert not out["flagged"].iloc[-1]


def test_closure_day_needs_calls_at_or_below_20_percent_of_median():
    values = [20] * 84 + [4, 5]
    out = flags.flag_closure_days(daily_series(values))
    assert out["status"].iloc[84] == "likely closure"  # 4 <= 0.2 * 20
    assert out["status"].iloc[85] == "normal"


def test_quiet_port_is_not_judged_for_closures():
    values = [2] * 84 + [0]
    out = flags.flag_closure_days(daily_series(values))
    assert out["status"].iloc[-1] == "too quiet to judge"
    assert not out["flagged"].any()
