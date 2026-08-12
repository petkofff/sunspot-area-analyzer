"""Central configuration for the pipeline.

Kept as one small dataclass rather than scattering magic numbers/paths across
modules. All paths are relative to the project root unless overridden.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Config:
    # --- date range ---
    start_date: dt.date = dt.date(2011, 1, 1)
    end_date: dt.date = dt.date.today()

    # --- data source (SDO/HMI continuum intensitygram, via sunpy Fido/VSO) ---
    instrument: str = "HMI"
    physobs: str = "intensity"

    # --- disk-space-aware storage strategy ---
    # Raw FITS files (~15MB each) are downloaded to a temp dir, analyzed, and
    # deleted immediately -- keeping ~85GB of raw FITS around for a 2011-today
    # daily backfill isn't feasible on a machine with a few GB free. Only a
    # small downsampled thumbnail (for visual QA) and the derived numeric
    # result are kept permanently.
    keep_raw_fits: bool = False
    min_free_disk_gb: float = 2.0  # abort a run rather than risk filling the disk

    # --- output locations ---
    data_dir: Path = PROJECT_ROOT / "data"
    thumbnails_dir: Path = PROJECT_ROOT / "data" / "thumbnails"
    raw_fits_dir: Path = PROJECT_ROOT / "data" / "fits"  # only used if keep_raw_fits
    results_csv: Path = PROJECT_ROOT / "data" / "results.csv"

    # --- sunspot detection ---
    # Fraction of the local quiet-sun median intensity below which a pixel is
    # counted as a spot (umbra+penumbra). 0.91 matches the classical
    # Greenwich/SILSO white-light definition.
    spot_threshold_fraction: float = 0.91
    # Ignore pixels beyond this fraction of the solar radius: avoids both
    # limb-darkening bias in the quiet-sun baseline and the blow-up of the
    # 1/mu foreshortening correction near the limb.
    inner_radius_fraction: float = 0.8

    # --- JSOC fallback (only needed if VSO coverage/cadence is insufficient) ---
    jsoc_email: str = "gpetkoffen@abv.bg"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.thumbnails_dir.mkdir(parents=True, exist_ok=True)
        if self.keep_raw_fits:
            self.raw_fits_dir.mkdir(parents=True, exist_ok=True)
