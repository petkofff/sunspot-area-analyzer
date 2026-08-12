# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Downloads SDO/HMI continuum FITS images, measures total sunspot area per day
(foreshortening-corrected, in MSH — millionths of solar hemisphere, the unit
used in the historical sunspot-area record), and analyzes the resulting time
series in the frequency domain via FFT.

## Environment

Runs in the `sunspot-analyzer` conda env (Python 3.12), not a venv:

```bash
conda activate sunspot-analyzer
pip install -e .          # sunpy, scipy, drms, numpy, pandas, matplotlib + this package, editable
```

## Commands

```bash
# Download + analyze days not already in data/results.csv (idempotent, resumable).
sunspot-analyzer run --start 2011-01-01 --end 2026-08-11 --workers 6 --timeout 180

# Time-domain plot -> data/timeseries.png
sunspot-analyzer plot

# FFT (detrended + Hann-windowed) -> data/spectrum.png
sunspot-analyzer fft

# Tests (must set PYTHONPATH=src; the package is also pip-installed editable, either works)
PYTHONPATH=src python -m pytest tests/ -v

# Single test
PYTHONPATH=src python -m pytest tests/test_area.py::test_spot_area_matches_analytic_expectation -v
```

`run` is safe to interrupt (Ctrl-C or kill) and rerun — it only processes
dates missing from `data/results.csv`. For long backfills, run it under
`nohup ... &` and tail the log file; a stalled/silent run (no new log lines,
`results.csv` not growing) generally means a `--timeout` bump is needed, not
that anything is broken — see "Known operational issue" below.

## Architecture

Pipeline: `fetch.py` → `geometry.py` + `area.py` → `thumbnail.py` /
`results_store.py`, orchestrated per-day by `process.py`, then
`timeseries.py` → `spectrum.py` → `viz.py` for the analysis stage. `cli.py`
wires it together as `run` / `plot` / `fft` subcommands.

**Disk-space-driven design.** Raw FITS files are ~15MB each; keeping all of
them for a full 2011-today daily archive would be ~85GB, more than this
project's target machine has free. So `process.process_date()` downloads
each day's FITS to a temp dir, extracts the measurement, saves a small QA
thumbnail (`data/thumbnails/YYYY-MM-DD.png`, disc boundary + detected spots
overlaid, via `thumbnail.py`), and deletes the FITS. `data/results.csv`
(`results_store.py`) is therefore the *only* source of truth for what's
already been processed — idempotency is "is this date's row in the CSV?",
not "does a file exist on disk?". Pass `--keep-fits` to also persist raw
files to `data/fits/`.

**Geometry from FITS headers, not pixel scanning.** `geometry.py` reads
disc center/radius directly from the FITS WCS (`sunpy.map.Map` +
`world_to_pixel` on the Helioprojective origin, which is the disc center by
definition) rather than scanning pixel rows for a brightness threshold.
This is deliberate and load-bearing for `area.py`'s correctness — don't
reintroduce a brightness-based disc-boundary heuristic.

**`area.py` is fully vectorized numpy** (no per-pixel Python loops) and has
two non-obvious pieces documented in its module docstring — read it before
changing the thresholding or foreshortening math:
- The foreshortening correction divides by `mu = cos(heliocentric angle)`
  (orthographic approximation, `mu = sqrt(1 - p**2)` where `p` is fractional
  disc radius), not multiplies — the physically correct direction (true
  surface area grows toward the limb; verified by `test_foreshortening_increases_true_area_near_limb`).
- Sunspot detection thresholds against a **per-radial-annulus** quiet-sun
  median (`RADIAL_BINS = 100`), not a single disc-wide median — limb
  darkening is significant even within the analyzed `inner_radius_fraction`
  (0.8R by default), and a global threshold misfires by flagging a broad
  limb-darkened ring as false-positive spots.

**`process.run()`'s watchdog.** Each day runs in its own freshly-spawned OS
process (`multiprocessing.Process`, not a persistent `ProcessPoolExecutor`
pool), polled and hard-killed (`SIGTERM` then `SIGKILL`) if it exceeds
`--timeout` seconds. This is load-bearing, not incidental: sunpy's VSO/JSOC
network calls have been observed in production to hang indefinitely (e.g.
after a laptop suspend/resume leaves a socket stuck) rather than raising a
timeout. A persistent pool doesn't recover from that — `future.result(timeout=)`
returns control to the caller, but the wedged worker process itself never
comes back, so pool workers die off one at a time until the run silently
stops making progress. Spawning fresh per day and hard-killing on overrun
reclaims the OS process unconditionally regardless of what it's stuck on
internally. A killed day is simply absent from `results.csv` and retried on
the next `run()` call, same as any other fetch failure. See
`tests/test_watchdog.py` for the regression test (simulates a hung day and
asserts the run finishes in bounded time). Don't revert this to a plain
`ProcessPoolExecutor` without re-solving the wedged-worker problem some
other way.

**Time series / FFT.** `timeseries.py` reindexes `results.csv` onto a
complete daily `DatetimeIndex` and linearly interpolates gaps up to
`MAX_INTERPOLATE_GAP_DAYS` (3); larger gaps are left `NaN` rather than
faked. `spectrum.py` finds the *longest gap-free run* in that series,
detrends (subtracts the mean), applies a Hann window, and runs
`scipy.fft.rfft` — an FFT needs evenly-spaced samples, so gap handling
happens before this stage, not inside it.

## Known operational issue

The sunpy VSO client's connection retries (`SunpyConnectionWarning`,
`Forcing soap:address location to HTTPS`) are normal and self-recovering —
expect a lot of them in the logs, they're not bugs. Occasional
`no data (Fido.fetch returned nothing...)` for a specific day is also
normal (a specific JSOC export node refusing a connection) and is handled
by the idempotent retry-on-next-run design. What's *not* normal is a run
going fully silent (no new log lines, `results.csv` not growing) for longer
than `--timeout` — if that happens even with the watchdog, it likely means
`--timeout` needs to be raised (a slow-but-legitimate VSO retry got killed
mid-flight) or there's a new hang mode to diagnose; check
`ps aux | grep sunspot-analyzer` for process health first.
