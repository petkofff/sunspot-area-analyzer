"""Build a uniformly-sampled daily time series from `results.csv`.

An FFT assumes evenly-spaced samples. Raw results aren't guaranteed to be:
a day can be missing (spacecraft outage, a failed VSO query, or simply not
processed yet). This reindexes onto a complete daily calendar and fills
small gaps by interpolation, while flagging gaps too large to trust.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

MAX_INTERPOLATE_GAP_DAYS = 3


def load_daily_series(results_csv: Path) -> pd.DataFrame:
    """Return a DataFrame indexed by a complete daily DatetimeIndex spanning
    the data's min..max date, with columns:

    - area_msh: raw measurement, NaN where missing
    - area_msh_filled: gaps of up to `MAX_INTERPOLATE_GAP_DAYS` linearly
      interpolated; larger gaps are left NaN
    - interpolated: bool, True where a value was filled in
    """
    df = pd.read_csv(results_csv, parse_dates=["date"]).set_index("date").sort_index()
    full_index = pd.date_range(df.index.min(), df.index.max(), freq="D")
    daily = df.reindex(full_index)
    daily.index.name = "date"

    filled = daily["area_msh"].interpolate(
        method="linear", limit=MAX_INTERPOLATE_GAP_DAYS, limit_area="inside"
    )
    daily["area_msh_filled"] = filled
    daily["interpolated"] = daily["area_msh"].isna() & daily["area_msh_filled"].notna()
    return daily


def gap_summary(daily: pd.DataFrame) -> dict:
    missing = daily["area_msh"].isna()
    unfilled = daily["area_msh_filled"].isna()
    return {
        "total_days": len(daily),
        "missing_days": int(missing.sum()),
        "interpolated_days": int(daily["interpolated"].sum()),
        "unfilled_gap_days": int(unfilled.sum()),
    }
