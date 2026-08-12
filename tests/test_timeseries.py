"""Verify the daily-resample + gap-interpolation policy in timeseries.py."""

from __future__ import annotations

import datetime as dt

import pandas as pd

from sunspot_analyzer.results_store import ResultRow, append_row
from sunspot_analyzer.timeseries import MAX_INTERPOLATE_GAP_DAYS, load_daily_series


def _write_rows(path, dates_and_areas):
    for date, area in dates_and_areas:
        append_row(
            path,
            ResultRow(
                date=date,
                date_obs=date.isoformat(),
                area_km2=area * 3e9,
                area_msh=area,
                spot_pixel_count=100,
                disc_pixel_count=1000,
                quiet_sun_median=60000.0,
            ),
        )


def test_short_gap_is_interpolated(tmp_path):
    csv = tmp_path / "results.csv"
    d0 = dt.date(2020, 1, 1)
    # 2-day gap (Jan 2-3 missing), within MAX_INTERPOLATE_GAP_DAYS.
    _write_rows(csv, [(d0, 10.0), (d0 + dt.timedelta(days=3), 40.0)])

    daily = load_daily_series(csv)

    assert len(daily) == 4
    gap_day = d0 + dt.timedelta(days=1)
    assert daily.loc[pd.Timestamp(gap_day), "interpolated"]
    # linear interpolation between 10 and 40 over 3 steps -> 20 on day 1
    assert daily.loc[pd.Timestamp(gap_day), "area_msh_filled"] == 20.0


def test_long_gap_is_left_unfilled(tmp_path):
    csv = tmp_path / "results.csv"
    d0 = dt.date(2020, 1, 1)
    gap = MAX_INTERPOLATE_GAP_DAYS + 5
    _write_rows(csv, [(d0, 10.0), (d0 + dt.timedelta(days=gap), 40.0)])

    daily = load_daily_series(csv)

    mid_day = d0 + dt.timedelta(days=gap // 2)
    assert pd.isna(daily.loc[pd.Timestamp(mid_day), "area_msh_filled"])
    assert not daily.loc[pd.Timestamp(mid_day), "interpolated"]


def test_no_gaps_all_present(tmp_path):
    csv = tmp_path / "results.csv"
    d0 = dt.date(2020, 1, 1)
    _write_rows(csv, [(d0 + dt.timedelta(days=i), float(i)) for i in range(5)])

    daily = load_daily_series(csv)

    assert daily["area_msh"].isna().sum() == 0
    assert daily["interpolated"].sum() == 0
