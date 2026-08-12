"""Per-day orchestration: fetch -> analyze -> thumbnail -> discard FITS.

This is the idempotent, disk-space-aware replacement for the old prototype's
`Downloader` (fragile Popen/Thread callback chain) and the missing "wire it
all together" step it never got to. Each day is independent and safe to
retry: a temp directory holds the FITS only for the duration of one day's
analysis and is always removed, even on error.
"""

from __future__ import annotations

import datetime as dt
import logging
import multiprocessing as mp
import queue as queue_module
import shutil
import tempfile
import time
import warnings
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .area import compute_sunspot_area
from .config import Config
from .fetch import FetchError, fetch_day
from .geometry import disc_geometry
from .results_store import ResultRow, append_row, processed_dates
from .thumbnail import save_thumbnail

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_SECONDS = 180
KILL_GRACE_SECONDS = 5


class InsufficientDiskSpace(RuntimeError):
    pass


def _check_disk_space(path: Path, min_free_gb: float) -> None:
    free_gb = shutil.disk_usage(path).free / 1e9
    if free_gb < min_free_gb:
        raise InsufficientDiskSpace(
            f"only {free_gb:.2f}GB free at {path}, below the {min_free_gb}GB safety "
            "margin -- stopping rather than risk filling the disk"
        )


def process_date(date: dt.date, cfg: Config) -> ResultRow:
    """Fetch, analyze, and produce a thumbnail + result row for one day.

    Safe to call from a worker process: it does not touch the shared
    results CSV (the caller appends the returned row), so concurrent calls
    across a process pool don't race on a single file.
    """
    _check_disk_space(cfg.data_dir, cfg.min_free_disk_gb)

    tmp_dir = Path(tempfile.mkdtemp(prefix=f"sunspot-{date:%Y%m%d}-"))
    try:
        fits_path = fetch_day(date, tmp_dir, instrument=cfg.instrument, physobs=cfg.physobs)

        if cfg.keep_raw_fits:
            cfg.raw_fits_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(fits_path, cfg.raw_fits_dir / f"{date:%Y-%m-%d}.fits")

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import sunpy.map  # imported lazily: only needed in worker processes

            smap = sunpy.map.Map(str(fits_path))
            geo = disc_geometry(smap)

        spot_mask = np.zeros(smap.data.shape, dtype=bool)
        result = compute_sunspot_area(
            smap.data,
            geo,
            threshold_fraction=cfg.spot_threshold_fraction,
            inner_radius_fraction=cfg.inner_radius_fraction,
            spot_mask_out=spot_mask,
        )

        save_thumbnail(
            smap.data,
            spot_mask,
            geo.center_x,
            geo.center_y,
            geo.radius_px,
            cfg.inner_radius_fraction,
            cfg.thumbnails_dir / f"{date:%Y-%m-%d}.png",
        )

        return ResultRow(
            date=date,
            date_obs=geo.date_obs,
            area_km2=result.area_km2,
            area_msh=result.area_msh,
            spot_pixel_count=result.spot_pixel_count,
            disc_pixel_count=result.disc_pixel_count,
            quiet_sun_median=result.quiet_sun_median,
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def daterange(start: dt.date, end: dt.date):
    d = start
    one_day = dt.timedelta(days=1)
    while d <= end:
        yield d
        d += one_day


def _worker_entry(date: dt.date, cfg: Config, result_queue: mp.Queue) -> None:
    """Run in its own fresh OS process (see `run()`'s docstring for why).
    Reports its outcome through a queue rather than a return value, since a
    bare `multiprocessing.Process` has no return channel.
    """
    try:
        row = process_date(date, cfg)
        result_queue.put(("ok", row))
    except FetchError as e:
        result_queue.put(("fetch_error", str(e)))
    except InsufficientDiskSpace as e:
        result_queue.put(("disk_error", str(e)))
    except Exception as e:  # noqa: BLE001 -- report, don't crash the run over one day
        result_queue.put(("error", f"{type(e).__name__}: {e}"))


@dataclass
class _ActiveTask:
    date: dt.date
    process: mp.Process
    result_queue: mp.Queue
    started_at: float


class _AbortRun(Exception):
    """Raised internally to unwind `run()`'s loop on a disk-space abort."""


def _kill(task: _ActiveTask) -> None:
    task.process.terminate()
    task.process.join(KILL_GRACE_SECONDS)
    if task.process.is_alive():
        task.process.kill()
        task.process.join()


def run(cfg: Config, *, workers: int = 1, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS) -> None:
    """Process every day in `cfg.start_date..cfg.end_date` not already in
    `cfg.results_csv`, appending each result as soon as it's ready.

    Each day runs in its own freshly-spawned OS process rather than a
    persistent worker pool. This is a watchdog: `sunpy`'s VSO/JSOC network
    calls have occasionally been observed to hang indefinitely (e.g. after a
    laptop suspend/resume leaves a socket in a stuck state) rather than
    timing out on their own. A `concurrent.futures.ProcessPoolExecutor` with
    a *persistent* pool doesn't recover from that: `future.result(timeout=)`
    would give the caller back control, but the worker process itself stays
    wedged on the hung call forever, permanently losing that worker (this is
    exactly what happened in production -- workers died or wedged one by one
    until the run stopped making progress). Spawning one process per day and
    hard-killing (SIGTERM, then SIGKILL) any that overruns `timeout_seconds`
    reclaims the OS process unconditionally, regardless of what it's stuck
    on internally. A killed/timed-out day is simply left out of
    `results.csv` and retried on the next `run()` call, same as any other
    fetch failure -- no special-case bookkeeping needed.
    """
    cfg.ensure_dirs()
    done = processed_dates(cfg.results_csv)
    todo = [d for d in daterange(cfg.start_date, cfg.end_date) if d not in done]
    total = len(todo)
    logger.info("%d/%d days already processed, %d remaining", len(done), len(done) + total, total)

    ctx = mp.get_context()
    pending = list(todo)
    active: dict[dt.date, _ActiveTask] = {}
    completed = 0

    def launch(date: dt.date) -> None:
        result_queue = ctx.Queue()
        process = ctx.Process(target=_worker_entry, args=(date, cfg, result_queue), daemon=True)
        process.start()
        active[date] = _ActiveTask(date, process, result_queue, time.monotonic())

    try:
        while pending or active:
            while pending and len(active) < workers:
                launch(pending.pop(0))

            for date in list(active.keys()):
                task = active[date]
                elapsed = time.monotonic() - task.started_at

                if not task.process.is_alive():
                    try:
                        outcome = task.result_queue.get(timeout=2)
                    except queue_module.Empty:
                        outcome = ("error", "process exited without reporting a result (crash?)")
                    task.process.join()
                    task.result_queue.close()
                    del active[date]
                    completed += 1
                    _handle_outcome(date, outcome, cfg, completed, total)
                elif elapsed > timeout_seconds:
                    logger.warning(
                        "[%d/%d] %s: exceeded %.0fs, killing (will retry on next run)",
                        completed + 1, total, date, timeout_seconds,
                    )
                    _kill(task)
                    task.result_queue.close()
                    del active[date]
                    completed += 1

            if pending or active:
                time.sleep(1)
    except _AbortRun as e:
        logger.error("aborting run: %s", e)
        for task in active.values():
            _kill(task)
        raise InsufficientDiskSpace(str(e)) from None


def _handle_outcome(date: dt.date, outcome: tuple, cfg: Config, completed: int, total: int) -> None:
    kind = outcome[0]
    if kind == "ok":
        row = outcome[1]
        append_row(cfg.results_csv, row)
        logger.info("[%d/%d] %s: %.1f MSH", completed, total, date, row.area_msh)
    elif kind == "fetch_error":
        logger.warning("[%d/%d] %s: no data (%s)", completed, total, date, outcome[1])
    elif kind == "disk_error":
        raise _AbortRun(outcome[1])
    else:
        logger.error("[%d/%d] %s: %s", completed, total, date, outcome[1])
