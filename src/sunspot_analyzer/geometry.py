"""Solar disc geometry from FITS header metadata.

The old prototype (`SunImageAnalyzer.discBoundaries`/`discCenter`) found the
disc by scanning pixel rows/columns for a brightness threshold -- fragile and
slow. A science-grade FITS header already carries this information exactly
(to sub-pixel precision, calibrated per-image), so we just read it via sunpy.
"""

from __future__ import annotations

from dataclasses import dataclass

import astropy.units as u
import sunpy.map
from astropy.coordinates import SkyCoord


@dataclass(frozen=True)
class DiscGeometry:
    center_x: float  # disc center, pixel column (0-indexed)
    center_y: float  # disc center, pixel row (0-indexed)
    radius_px: float  # solar radius in pixels
    dsun_km: float  # Earth(observer)-Sun distance for this exposure, km
    date_obs: str


def disc_geometry(smap: sunpy.map.GenericMap) -> DiscGeometry:
    """Extract disc center/radius from a sunpy Map's WCS + header.

    Helioprojective (0, 0) is the sun center *by definition*, so converting
    that world coordinate to a pixel coordinate gives the disc center
    directly -- no brightness scanning required.
    """
    disc_center_world = SkyCoord(0 * u.arcsec, 0 * u.arcsec, frame=smap.coordinate_frame)
    px = smap.world_to_pixel(disc_center_world)

    # Pixel scale (arcsec/pixel) can differ slightly between axes in
    # principle; average them rather than assuming square pixels.
    scale_x = smap.scale.axis1.to(u.arcsec / u.pix)
    scale_y = smap.scale.axis2.to(u.arcsec / u.pix)
    avg_scale = (scale_x.value + scale_y.value) / 2 * (u.arcsec / u.pix)
    radius_px = (smap.rsun_obs / avg_scale).to(u.pix).value

    return DiscGeometry(
        center_x=float(px.x.value),
        center_y=float(px.y.value),
        radius_px=float(radius_px),
        dsun_km=float(smap.dsun.to(u.km).value),
        date_obs=str(smap.date),
    )
