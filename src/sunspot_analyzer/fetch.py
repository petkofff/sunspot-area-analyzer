"""Download one day's HMI continuum FITS file via sunpy Fido/VSO.

Replaces the old `Downloader` class, which shelled out to a `wget`-based
bash script and orchestrated concurrency with a hand-rolled `Popen` +
`Thread` + refcount callback state machine. `Fido.fetch` already downloads
concurrently with retries via `parfive` -- there's nothing to reinvent here.

Nothing is written to a permanent location: the caller decides the
destination directory and is responsible for cleaning it up (see
`process.py`), since raw FITS files are ~15MB each and are not meant to be
kept around at this project's disk budget.
"""

from __future__ import annotations

import datetime as dt
import logging
from pathlib import Path

import astropy.units as u
from sunpy.net import Fido, attrs as a

logger = logging.getLogger(__name__)


class FetchError(RuntimeError):
    """Raised when no HMI continuum record is available for a given day."""


def fetch_day(date: dt.date, dest_dir: Path, *, instrument: str = "HMI", physobs: str = "intensity") -> Path:
    """Search for and download one HMI continuum FITS file for `date`.

    Uses `a.Sample(1 * u.day)` so VSO returns a single representative record
    for the day rather than every ~45s exposure. Returns the path of the
    downloaded file. Raises `FetchError` if nothing is available (e.g. a
    spacecraft outage that day).
    """
    start = dt.datetime.combine(date, dt.time.min)
    end = dt.datetime.combine(date, dt.time.max)

    query = Fido.search(
        a.Time(start, end),
        a.Instrument(instrument),
        a.Physobs(physobs),
        a.Sample(1 * u.day),
    )
    if len(query) == 0 or len(query[0]) == 0:
        raise FetchError(f"no {instrument}/{physobs} record found for {date}")

    dest_dir.mkdir(parents=True, exist_ok=True)
    downloaded = Fido.fetch(query[0, 0], path=str(dest_dir / "{file}"), progress=False)
    if not downloaded:
        raise FetchError(f"Fido.fetch returned nothing for {date}")
    if getattr(downloaded, "errors", None):
        raise FetchError(f"Fido.fetch reported errors for {date}: {downloaded.errors}")

    return Path(downloaded[0])
