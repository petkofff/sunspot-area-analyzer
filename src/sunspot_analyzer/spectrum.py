"""FFT of the sunspot-area time series.

Detrends (removes the mean) and applies a Hann window before transforming,
to limit spectral leakage from the finite record length. Reports the
spectrum against *period* (days) rather than raw frequency, since periods
(the ~27 day solar rotation, the ~11 year activity cycle) are what's
physically meaningful here.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import fft as scipy_fft
from scipy.signal import windows


@dataclass(frozen=True)
class Spectrum:
    period_days: np.ndarray
    power: np.ndarray
    segment_start: pd.Timestamp
    segment_end: pd.Timestamp
    segment_days: int
    dropped_days: int  # days excluded because they fell in an unfillable gap


def _longest_finite_run(values: np.ndarray) -> tuple[int, int]:
    """Return (start, stop) indices of the longest run with no NaN."""
    finite = np.isfinite(values)
    if not finite.any():
        raise ValueError("no finite values to analyze")
    # Indices where finiteness changes, to split into runs.
    change = np.flatnonzero(np.diff(finite.astype(int)) != 0) + 1
    bounds = np.concatenate([[0], change, [len(values)]])
    best = (0, 0)
    for start, stop in zip(bounds[:-1], bounds[1:]):
        if finite[start] and (stop - start) > (best[1] - best[0]):
            best = (start, stop)
    return best


def compute_spectrum(daily: pd.DataFrame, *, value_col: str = "area_msh_filled") -> Spectrum:
    """FFT the longest gap-free run of `daily[value_col]` (1 sample/day)."""
    values = daily[value_col].to_numpy(dtype=float)
    start_idx, stop_idx = _longest_finite_run(values)
    segment = values[start_idx:stop_idx]
    n = len(segment)
    if n < 4:
        raise ValueError(f"longest gap-free run is only {n} days, too short to transform")

    detrended = segment - segment.mean()
    windowed = detrended * windows.hann(n)

    amplitude = np.abs(scipy_fft.rfft(windowed))
    power = amplitude**2
    freq_per_day = scipy_fft.rfftfreq(n, d=1.0)  # cycles/day

    # Drop the zero-frequency bin (infinite period, meaningless after detrending).
    freq_per_day = freq_per_day[1:]
    power = power[1:]
    period_days = 1.0 / freq_per_day

    return Spectrum(
        period_days=period_days,
        power=power,
        segment_start=daily.index[start_idx],
        segment_end=daily.index[stop_idx - 1],
        segment_days=n,
        dropped_days=len(values) - n,
    )
