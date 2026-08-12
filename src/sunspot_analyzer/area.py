"""Vectorized, foreshortening-corrected sunspot area.

This replaces `SunImageAnalyzer.area()` from the old prototype, which summed
area with nested Python `for` loops calling `im.getpixel()` per pixel --
on the order of a minute for a single 1024x1024 image. Here the whole
computation is a handful of numpy array ops (milliseconds), and it reuses
disc geometry read from the FITS header (`geometry.py`) instead of a
hand-rolled pixel scan.

Foreshortening correction
--------------------------
A pixel at fractional disc radius ``p = distance_from_center_px / radius_px``
sits at heliocentric angle ``rho`` from the sub-observer point, where
(orthographic approximation -- exact to ~1e-5 at solar distances, since the
Sun's angular radius as seen from Earth is tiny):

    mu = cos(rho) = sqrt(1 - p**2)

This is the standard "mu angle" used throughout solar imaging for limb
darkening and area foreshortening corrections. A pixel's *apparent*
(plane-of-sky) area is ~constant across the disc for a fixed angular pixel
scale; its *true* area on the curved solar surface is larger by 1/mu. The
old prototype computed something structurally similar (law-of-sines
Earth-Sun-point triangle) but then *multiplied* by a cosine factor, which
shrinks rather than grows the corrected area toward the limb -- backwards
from the physical effect (and inconsistent with its own choice to exclude
pixels beyond 0.8 solar radii, which only makes sense as a guard against a
correction that *blows up* near the limb). This version applies the
division, which matches the standard treatment in the literature (e.g.
Balmaceda et al. 2009's homogeneous sunspot-area methodology).

Limb-darkening-aware thresholding
----------------------------------
Continuum intensity falls off substantially from disc center to limb even
well inside the 0.8R cutoff (a limb-darkening law like I(mu)/I(1) ~ 1 -
u(1-mu) with u~0.6 is already ~15-25% dimmer by mu=0.6-0.8). Thresholding
against a single disc-wide median -- as an early version of this module did
-- misfires: it flags a broad limb-darkened annulus as "spots" (double-digit
percent of the disc, physically impossible; real sunspot coverage is well
under 1% even at solar maximum). Instead the quiet-sun baseline is estimated
per radial annulus (median per bin of `p`), so the threshold tracks the
limb-darkening gradient and only flags pixels that are dark *relative to
their local surroundings*. The per-bin median is computed by sorting all
on-disc pixels by `p` once and taking the middle element of each contiguous
slice, rather than `scipy.stats.binned_statistic` (which re-sorts within
each bin and was the dominant cost of this function, ~2.5s/image).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .geometry import DiscGeometry

R_SUN_KM = 695_508.0
HEMISPHERE_AREA_KM2 = 2 * np.pi * R_SUN_KM**2
MSH_KM2 = HEMISPHERE_AREA_KM2 / 1_000_000  # km^2 per "millionth of solar hemisphere"
RADIAL_BINS = 100  # annuli used to estimate the limb-darkening baseline


@dataclass(frozen=True)
class AreaResult:
    area_km2: float
    area_msh: float
    spot_pixel_count: int
    disc_pixel_count: int
    quiet_sun_median: float


def compute_sunspot_area(
    intensity: np.ndarray,
    geometry: DiscGeometry,
    *,
    threshold_fraction: float = 0.91,
    inner_radius_fraction: float = 0.8,
    spot_mask_out: np.ndarray | None = None,
    on_disc_mask_out: np.ndarray | None = None,
) -> AreaResult:
    """Foreshortening-corrected sunspot area for one continuum image.

    Parameters
    ----------
    intensity : 2D array, calibrated continuum intensity (e.g. smap.data).
    geometry : disc center/radius from `geometry.disc_geometry`.
    threshold_fraction : pixels below this fraction of the local quiet-sun
        median intensity count as a spot (0.91 ~ Greenwich umbra+penumbra).
    inner_radius_fraction : ignore pixels beyond this fraction of the solar
        radius (limb-darkening bias + 1/mu blow-up near the limb).
    spot_mask_out / on_disc_mask_out : optional arrays (same shape as
        `intensity`, dtype bool) written in-place with the spot/disc masks,
        for callers that want them for a QA thumbnail without recomputing.
    """
    height, width = intensity.shape
    yy, xx = np.mgrid[0:height, 0:width]
    dist_px = np.hypot(xx - geometry.center_x, yy - geometry.center_y)
    p = dist_px / geometry.radius_px

    finite = np.isfinite(intensity)
    on_disc = finite & (p <= inner_radius_fraction)

    if not np.any(on_disc):
        return AreaResult(0.0, 0.0, 0, 0, float("nan"))

    # Local (per-annulus) quiet-sun baseline, to track limb darkening rather
    # than a single disc-wide value -- see module docstring. Sort on-disc
    # pixels by radius once so each bin's members are a contiguous slice,
    # then take that slice's median via `np.partition` (O(bin size), no
    # per-bin sort) -- note the slice is ordered by *radius*, not intensity,
    # so the median still has to be selected within it, just cheaply.
    bin_edges = np.linspace(0.0, inner_radius_fraction, RADIAL_BINS + 1)
    p_disc = p[on_disc]
    order = np.argsort(p_disc)
    sorted_p = p_disc[order]
    intensity_by_p = intensity[on_disc][order]
    bin_starts = np.searchsorted(sorted_p, bin_edges)

    bin_median = np.full(RADIAL_BINS, np.nan)
    for b in range(RADIAL_BINS):
        lo, hi = bin_starts[b], bin_starts[b + 1]
        if hi > lo:
            k = (hi - lo) // 2
            bin_median[b] = np.partition(intensity_by_p[lo:hi], k)[k]
    # Empty bins (possible near disc center, where annulus area -> 0) get the
    # nearest non-empty neighbor's value via linear interpolation.
    nan_bins = np.isnan(bin_median)
    if nan_bins.any():
        valid_idx = np.flatnonzero(~nan_bins)
        bin_median = np.interp(np.arange(RADIAL_BINS), valid_idx, bin_median[valid_idx])
    bin_idx = np.clip(np.digitize(p, bin_edges) - 1, 0, RADIAL_BINS - 1)
    baseline = bin_median[bin_idx]

    quiet_sun_median = float(bin_median[0])  # representative disc-center baseline
    spot_mask = on_disc & (intensity < threshold_fraction * baseline)

    mu = np.sqrt(np.clip(1.0 - p**2, 1e-6, 1.0))  # cos(heliocentric angle)
    pixel_area_at_center_km2 = (R_SUN_KM / geometry.radius_px) ** 2
    true_pixel_area_km2 = pixel_area_at_center_km2 / mu

    area_km2 = float(true_pixel_area_km2[spot_mask].sum())

    if spot_mask_out is not None:
        spot_mask_out[...] = spot_mask
    if on_disc_mask_out is not None:
        on_disc_mask_out[...] = on_disc

    return AreaResult(
        area_km2=area_km2,
        area_msh=area_km2 / MSH_KM2,
        spot_pixel_count=int(spot_mask.sum()),
        disc_pixel_count=int(on_disc.sum()),
        quiet_sun_median=quiet_sun_median,
    )
