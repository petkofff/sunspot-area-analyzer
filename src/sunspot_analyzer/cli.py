"""Command-line entry point.

    sunspot-analyzer run --start 2011-01-01 --end 2026-08-11 --workers 4
    sunspot-analyzer plot
    sunspot-analyzer fft
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
from pathlib import Path

from .config import Config
from .process import DEFAULT_TIMEOUT_SECONDS, run as run_pipeline


def _date(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def _build_config(args) -> Config:
    kwargs = {}
    if getattr(args, "start", None):
        kwargs["start_date"] = args.start
    if getattr(args, "end", None):
        kwargs["end_date"] = args.end
    if getattr(args, "keep_fits", False):
        kwargs["keep_raw_fits"] = True
    return Config(**kwargs)


def cmd_run(args):
    cfg = _build_config(args)
    run_pipeline(cfg, workers=args.workers, timeout_seconds=args.timeout)


def cmd_plot(args):
    from .timeseries import load_daily_series, gap_summary
    from .viz import plot_timeseries

    cfg = _build_config(args)
    daily = load_daily_series(cfg.results_csv)
    print(gap_summary(daily))
    dest = Path(args.out)
    plot_timeseries(daily, dest)
    print(f"wrote {dest}")


def cmd_fft(args):
    from .timeseries import load_daily_series
    from .spectrum import compute_spectrum
    from .viz import plot_spectrum

    cfg = _build_config(args)
    daily = load_daily_series(cfg.results_csv)
    spectrum = compute_spectrum(daily)
    dest = Path(args.out)
    plot_spectrum(spectrum, dest)
    print(f"wrote {dest} (segment: {spectrum.segment_start:%Y-%m-%d} to {spectrum.segment_end:%Y-%m-%d})")


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    parser = argparse.ArgumentParser(prog="sunspot-analyzer")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="download + analyze days not already in results.csv")
    p_run.add_argument("--start", type=_date, default=None)
    p_run.add_argument("--end", type=_date, default=None)
    p_run.add_argument("--workers", type=int, default=1)
    p_run.add_argument(
        "--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS,
        help="kill and skip (retryable) a day's fetch/analyze if it exceeds this many seconds",
    )
    p_run.add_argument("--keep-fits", action="store_true")
    p_run.set_defaults(func=cmd_run)

    p_plot = sub.add_parser("plot", help="render the time-domain area plot")
    p_plot.add_argument("--out", default=str(Config().data_dir / "timeseries.png"))
    p_plot.set_defaults(func=cmd_plot)

    p_fft = sub.add_parser("fft", help="render the frequency-domain power spectrum")
    p_fft.add_argument("--out", default=str(Config().data_dir / "spectrum.png"))
    p_fft.set_defaults(func=cmd_fft)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
