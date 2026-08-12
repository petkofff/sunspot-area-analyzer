"""Time-domain and frequency-domain plots.

Static matplotlib PNGs (this is a personal analysis pipeline, not a served
dashboard), styled per the project's dataviz conventions: single-hue line
(no legend needed for one series), recessive gridlines/axes, direct
annotation instead of decoration, and no dual-axis charts.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # headless: these are saved to PNG, never shown interactively
import matplotlib.pyplot as plt
import pandas as pd

from .spectrum import Spectrum

# Colors from the project's validated palette (references/palette.md), light mode.
SURFACE = "#fcfcfb"
INK_PRIMARY = "#0b0b0b"
INK_SECONDARY = "#52514e"
INK_MUTED = "#898781"
GRIDLINE = "#e1e0d9"
AXIS = "#c3c2b7"
SERIES_BLUE = "#2a78d6"
MARKER_RED = "#e34948"

REFERENCE_PERIODS_DAYS = {
    "27d rotation": 27.0,
    "11yr cycle": 11 * 365.25,
}


def _style_axes(ax):
    ax.set_facecolor(SURFACE)
    ax.figure.set_facecolor(SURFACE)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color(AXIS)
    ax.tick_params(colors=INK_MUTED, labelsize=9)
    ax.grid(True, color=GRIDLINE, linewidth=0.8, zorder=0)
    ax.set_axisbelow(True)


def plot_timeseries(daily: pd.DataFrame, dest: Path, *, title: str = "Sunspot area over time") -> None:
    fig, ax = plt.subplots(figsize=(11, 4.5), dpi=150)
    _style_axes(ax)

    ax.plot(daily.index, daily["area_msh_filled"], color=SERIES_BLUE, linewidth=1.4, zorder=3)
    interpolated = daily[daily["interpolated"]]
    if len(interpolated):
        ax.scatter(
            interpolated.index,
            interpolated["area_msh_filled"],
            s=6,
            color=INK_MUTED,
            zorder=4,
            label="interpolated (gap-filled)",
        )
        ax.legend(frameon=False, fontsize=8, labelcolor=INK_SECONDARY, loc="upper right")

    ax.set_title(title, color=INK_PRIMARY, fontsize=13, loc="left", pad=12)
    ax.set_ylabel("Sunspot area (MSH)", color=INK_SECONDARY, fontsize=10)
    fig.autofmt_xdate()
    fig.tight_layout()
    dest.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(dest)
    plt.close(fig)


def plot_spectrum(spectrum: Spectrum, dest: Path, *, title: str = "Sunspot area power spectrum") -> None:
    fig, ax = plt.subplots(figsize=(11, 4.5), dpi=150)
    _style_axes(ax)

    ax.plot(spectrum.period_days, spectrum.power, color=SERIES_BLUE, linewidth=1.2, zorder=3)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Period (days)", color=INK_SECONDARY, fontsize=10)
    ax.set_ylabel("Power", color=INK_SECONDARY, fontsize=10)

    x_min, x_max = spectrum.period_days.min(), spectrum.period_days.max()
    for label, period in REFERENCE_PERIODS_DAYS.items():
        if x_min <= period <= x_max:
            ax.axvline(period, color=MARKER_RED, linewidth=1, linestyle="--", alpha=0.6, zorder=2)
            ax.annotate(
                label,
                xy=(period, ax.get_ylim()[1]),
                xytext=(3, -3),
                textcoords="offset points",
                fontsize=8,
                color=INK_SECONDARY,
                va="top",
            )

    subtitle = (
        f"{spectrum.segment_start:%Y-%m-%d} to {spectrum.segment_end:%Y-%m-%d}"
        f" ({spectrum.segment_days} days"
        + (f", {spectrum.dropped_days} excluded for gaps" if spectrum.dropped_days else "")
        + ")"
    )
    ax.set_title(title, color=INK_PRIMARY, fontsize=13, loc="left", pad=20)
    ax.text(0, 1.02, subtitle, transform=ax.transAxes, fontsize=9, color=INK_MUTED)

    fig.tight_layout()
    dest.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(dest)
    plt.close(fig)
