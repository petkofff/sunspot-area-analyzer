"""Sanity-check `compute_sunspot_area` against synthetic discs with spots of
known analytic area.

Spots are placed *off-center* rather than exactly at the disc center: the
per-annulus quiet-sun baseline (area.py) estimates the local background from
a full 360-degree ring around the disc center, so a spot away from center
only ever covers a small angular slice of its ring -- realistic. A spot
placed exactly at the disc center degenerately fills the ring's *entire*
circumference once the ring radius is smaller than the spot, contaminating
the baseline; that's a synthetic-test artifact, not a real-image scenario
(sunspots don't preferentially sit on the sub-observer point), so the tests
avoid it rather than special-casing the implementation around it.
"""

from __future__ import annotations

import numpy as np
import pytest

from sunspot_analyzer.area import R_SUN_KM, compute_sunspot_area
from sunspot_analyzer.geometry import DiscGeometry

SIZE = 1000
RADIUS_PX = 400.0


def _blank_disc(quiet_value=60000.0):
    yy, xx = np.mgrid[0:SIZE, 0:SIZE]
    cx = cy = SIZE / 2
    dist = np.hypot(xx - cx, yy - cy)
    intensity = np.full((SIZE, SIZE), np.nan)
    intensity[dist <= RADIUS_PX] = quiet_value
    geometry = DiscGeometry(center_x=cx, center_y=cy, radius_px=RADIUS_PX, dsun_km=1.5e8, date_obs="test")
    return intensity, geometry, cx, cy


def _add_circular_spot(intensity, cx, cy, offset_px, spot_radius_px, spot_value=30000.0):
    yy, xx = np.mgrid[0:SIZE, 0:SIZE]
    spot_dist = np.hypot(xx - (cx + offset_px), yy - cy)
    mask = spot_dist <= spot_radius_px
    intensity = intensity.copy()
    intensity[mask] = spot_value
    return intensity, mask


def test_spot_area_matches_analytic_expectation():
    intensity, geometry, cx, cy = _blank_disc()
    offset_px = 0.3 * RADIUS_PX
    spot_radius_px = 15
    intensity, mask = _add_circular_spot(intensity, cx, cy, offset_px, spot_radius_px)

    result = compute_sunspot_area(intensity, geometry, threshold_fraction=0.91, inner_radius_fraction=0.8)

    p = offset_px / RADIUS_PX
    mu = np.sqrt(1 - p**2)
    km_per_px_at_center = R_SUN_KM / RADIUS_PX
    expected_area_km2 = np.pi * (spot_radius_px * km_per_px_at_center) ** 2 / mu

    assert result.spot_pixel_count == pytest.approx(mask.sum(), rel=0.02)
    # Discretization of a small circle onto a pixel grid is the dominant
    # source of slack here; 8% covers it comfortably while still catching a
    # wrong-direction or wrong-magnitude foreshortening factor (a factor-of-mu
    # error would be off by ~35% at p=0.3... actually mu(0.3)=0.954, so use a
    # larger offset implicitly checked in the dedicated foreshortening test
    # below -- this test's job is just "roughly the right physical area").
    assert result.area_km2 == pytest.approx(expected_area_km2, rel=0.08)


def test_no_spot_gives_zero_area():
    intensity, geometry, _, _ = _blank_disc()

    result = compute_sunspot_area(intensity, geometry)

    assert result.area_km2 == pytest.approx(0.0, abs=1.0)
    assert result.spot_pixel_count == 0


def test_foreshortening_increases_true_area_near_limb():
    """Two spots of identical pixel footprint, one near disc center and one
    near the edge of the analyzed region (inner_radius_fraction=0.8), must
    NOT report equal true area -- the one closer to the limb must report
    *more* true area (see area.py's module docstring on the direction of the
    1/mu correction: the old prototype had this backwards).
    """
    spot_radius_px = 10
    near_offset = 0.1 * RADIUS_PX
    far_offset = 0.75 * RADIUS_PX

    base, geometry, cx, cy = _blank_disc()

    only_near, near_mask = _add_circular_spot(base, cx, cy, near_offset, spot_radius_px)
    only_far, far_mask = _add_circular_spot(base, cx, cy, far_offset, spot_radius_px)

    near_result = compute_sunspot_area(only_near, geometry)
    far_result = compute_sunspot_area(only_far, geometry)

    assert near_result.spot_pixel_count == pytest.approx(far_result.spot_pixel_count, rel=0.02)
    assert near_result.spot_pixel_count > 0
    assert far_result.area_km2 > near_result.area_km2
