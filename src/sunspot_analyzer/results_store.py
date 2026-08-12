"""Append-only CSV of daily results, keyed by date.

This is both the output artifact and the idempotency source of truth: since
raw FITS files aren't kept around (see `config.Config.keep_raw_fits`), a
day is considered "already processed" if it already has a row here, not by
checking for a downloaded file on disk.
"""

from __future__ import annotations

import csv
import datetime as dt
from dataclasses import asdict, dataclass
from pathlib import Path

FIELDNAMES = [
    "date",
    "date_obs",
    "area_km2",
    "area_msh",
    "spot_pixel_count",
    "disc_pixel_count",
    "quiet_sun_median",
]


@dataclass(frozen=True)
class ResultRow:
    date: dt.date
    date_obs: str
    area_km2: float
    area_msh: float
    spot_pixel_count: int
    disc_pixel_count: int
    quiet_sun_median: float

    def to_csv_dict(self) -> dict:
        d = asdict(self)
        d["date"] = self.date.isoformat()
        return d


def processed_dates(results_csv: Path) -> set[dt.date]:
    if not results_csv.exists():
        return set()
    with results_csv.open(newline="") as f:
        reader = csv.DictReader(f)
        return {dt.date.fromisoformat(row["date"]) for row in reader}


def append_row(results_csv: Path, row: ResultRow) -> None:
    is_new = not results_csv.exists()
    results_csv.parent.mkdir(parents=True, exist_ok=True)
    with results_csv.open("a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        if is_new:
            writer.writeheader()
        writer.writerow(row.to_csv_dict())
