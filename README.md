# Sunspot Area Analyzer

Downloads SDO/HMI continuum images, measures total sunspot area per day
(foreshortening-corrected, in MSH -- millionths of solar hemisphere, the
standard unit used in the historical sunspot-area record), and analyzes the
resulting time series in the frequency domain via FFT.

See `~/.claude/plans/quiet-watching-glacier.md` for the full architecture
writeup and rationale.

## Setup

```bash
conda activate sunspot-analyzer   # created with: numpy, matplotlib, pandas, opencv, pillow
pip install -e .                  # installs sunpy, scipy, drms, and this package (editable)
```

## Usage

```bash
# Download + analyze days not already in data/results.csv (idempotent, resumable).
sunspot-analyzer run --start 2011-01-01 --end [today] --workers 6

# Time-domain plot: data/timeseries.png
sunspot-analyzer plot

# Frequency-domain plot (FFT, detrended + Hann-windowed): data/spectrum.png
sunspot-analyzer fft
```

Interrupting and re-running `run` is safe and cheap -- it only processes
dates missing from `data/results.csv`.

## Disk-space design

Raw FITS files are ~15MB each; a full daily 2011-today archive would be
~85GB. So `run` downloads each day's FITS
to a temp directory, extracts the measurement, saves a small QA thumbnail
(`data/thumbnails/YYYY-MM-DD.png`, disc boundary + detected spots overlaid),
and deletes the FITS -- `data/results.csv` is the only thing idempotency is
tracked against. Pass `--keep-fits` to also keep the raw files in
`data/fits/` if you have the space and want them.

## Notes on the measurement

- Sunspot pixels are those below 91% of the *local* (per-radial-annulus)
  quiet-sun median intensity -- not a single disc-wide threshold, which
  would misfire on limb darkening (see `area.py`'s docstring).
- Only the inner 80% of the solar radius is analyzed, to avoid both
  limb-darkening bias in the baseline and the blow-up of the foreshortening
  correction near the limb.
- With ~15 years of data (2011-2026), the FFT's ~27-day solar-rotation peak
  should resolve cleanly; the ~11-year activity-cycle peak will be broad/
  under-resolved (only ~1.4 cycles of data) -- don't over-interpret it.
