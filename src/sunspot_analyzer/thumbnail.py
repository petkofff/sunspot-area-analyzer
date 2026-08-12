"""Small QA thumbnail saved instead of the raw FITS file.

Since raw FITS files are deleted after analysis (see `process.py`'s
docstring / the disk-budget decision in the plan), a downsampled, contrast-
stretched PNG with the detected disc boundary and spot mask overlaid is kept
instead -- enough to eyeball whether the detection looks right, at a few
hundred KB instead of ~15MB.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

THUMBNAIL_SIZE = 512


def save_thumbnail(
    intensity: np.ndarray,
    spot_mask: np.ndarray,
    center_x: float,
    center_y: float,
    radius_px: float,
    inner_radius_fraction: float,
    dest: Path,
) -> None:
    """Render `intensity` as an 8-bit grayscale PNG, downsampled to
    `THUMBNAIL_SIZE`, with spot pixels tinted red and the analyzed-region
    boundary (radius_px * inner_radius_fraction) drawn as a circle.
    """
    finite = np.isfinite(intensity)
    lo, hi = np.percentile(intensity[finite], [1, 99.5])
    stretched = np.clip((intensity - lo) / max(hi - lo, 1e-6), 0, 1)
    stretched = np.nan_to_num(stretched, nan=0.0)
    gray = (stretched * 255).astype(np.uint8)

    rgb = np.stack([gray, gray, gray], axis=-1)
    rgb[spot_mask] = [255, 60, 60]

    img = Image.fromarray(rgb, mode="RGB")
    scale = THUMBNAIL_SIZE / max(img.size)
    img = img.resize(
        (max(1, round(img.width * scale)), max(1, round(img.height * scale))),
        Image.BILINEAR,
    )

    draw = ImageDraw.Draw(img)
    r = radius_px * inner_radius_fraction * scale
    cx, cy = center_x * scale, center_y * scale
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(80, 160, 255), width=1)

    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest)
