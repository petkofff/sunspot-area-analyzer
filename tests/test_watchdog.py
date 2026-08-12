"""Verify `process.run`'s watchdog actually recovers from a hung day,
instead of the run getting permanently stuck like it did in production
(sunpy's VSO/JSOC calls occasionally hang forever after a laptop
suspend/resume, and the old `ProcessPoolExecutor`-based implementation
never got that worker back).

Runs against real subprocesses (not mocked at the process level) so the
test exercises the actual kill path, just with `process_date` swapped out
for something that doesn't need the network: a fast dummy for most dates,
and a `time.sleep` far longer than the test's timeout for one "poison" date
to force the watchdog to fire.
"""

from __future__ import annotations

import datetime as dt
import time
from unittest.mock import patch

from sunspot_analyzer.config import Config
from sunspot_analyzer.process import run
from sunspot_analyzer.results_store import ResultRow, processed_dates

POISON_DATE = dt.date(2020, 1, 3)


def _fake_process_date(date: dt.date, cfg: Config) -> ResultRow:
    if date == POISON_DATE:
        time.sleep(30)  # far longer than the test's timeout_seconds
    return ResultRow(
        date=date,
        date_obs=date.isoformat(),
        area_km2=1000.0,
        area_msh=0.33,
        spot_pixel_count=1,
        disc_pixel_count=100,
        quiet_sun_median=1.0,
    )


def test_hung_day_is_killed_and_others_complete(tmp_path):
    cfg = Config(
        start_date=dt.date(2020, 1, 1),
        end_date=dt.date(2020, 1, 5),
        data_dir=tmp_path,
        thumbnails_dir=tmp_path / "thumbnails",
        raw_fits_dir=tmp_path / "fits",
        results_csv=tmp_path / "results.csv",
    )

    with patch("sunspot_analyzer.process.process_date", _fake_process_date):
        started = time.monotonic()
        run(cfg, workers=5, timeout_seconds=3)
        elapsed = time.monotonic() - started

    # Bounded by ~timeout_seconds, nowhere near the poison day's 30s sleep --
    # this is the actual regression check: the run must not hang.
    assert elapsed < 15

    done = processed_dates(cfg.results_csv)
    assert done == {
        dt.date(2020, 1, 1),
        dt.date(2020, 1, 2),
        dt.date(2020, 1, 4),
        dt.date(2020, 1, 5),
    }
    assert POISON_DATE not in done


def test_killed_day_is_retried_on_next_run(tmp_path):
    cfg = Config(
        start_date=dt.date(2020, 1, 3),
        end_date=dt.date(2020, 1, 3),
        data_dir=tmp_path,
        thumbnails_dir=tmp_path / "thumbnails",
        raw_fits_dir=tmp_path / "fits",
        results_csv=tmp_path / "results.csv",
    )

    with patch("sunspot_analyzer.process.process_date", _fake_process_date):
        run(cfg, workers=1, timeout_seconds=1)
        assert POISON_DATE not in processed_dates(cfg.results_csv)

        # Second run, no hang this time (patch a plain success for it).
        with patch(
            "sunspot_analyzer.process.process_date",
            lambda date, cfg: ResultRow(date, "x", 1.0, 1.0, 1, 1, 1.0),
        ):
            run(cfg, workers=1, timeout_seconds=1)

    assert POISON_DATE in processed_dates(cfg.results_csv)
