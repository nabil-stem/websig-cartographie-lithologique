"""Figure: what the hybrid method does to the spectra of 10 m pixels (report figure, real data).

Inside a window of the Khouribga fused cubes (data/jobs/<job>/ from run_fusion_methods.py) it picks
the brightest and darkest 10 m pixels of Sentinel-2 that share one EMIT 60 m neighbourhood, and
plots their spectra for each method: bilinear (the EMIT measurement, smoothed), hybrid, CNMF.
Right column: the same spectra divided by their mean, i.e. their *shape*, which carries the
absorption dips.

Usage (lab venv, from lab/):
    .venv/Scripts/python.exe fusion/plot_hybrid_explained.py
        pipeline/khouribga_fusion_methods.json out.png
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from rasterio.windows import Window  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plot_app_methods import LABELS, read  # noqa: E402

COLOURS = {"bilinear": "#7f7f7f", "hybrid": "#d62728", "cnmf": "#1f77b4"}


def main() -> None:
    runs = json.loads(Path(sys.argv[1]).read_text("utf-8"))["runs"]
    out = Path(sys.argv[2])
    window = Window(1000, 1000, 60, 60)
    methods = [m for m in ("bilinear", "hybrid", "cnmf") if m in runs]
    cubes = {m: read(runs[m]["job_id"], window) for m in methods}
    _, wl, s2 = cubes[methods[0]]
    nir = s2["B08"]
    # One 60 m neighbourhood (6 x 6 pixels) with the strongest 10 m contrast in Sentinel-2.
    best, where = -1.0, (0, 0)
    for r in range(0, 54, 6):
        for c in range(0, 54, 6):
            cell = nir[r:r + 6, c:c + 6]
            if np.isfinite(cell).all() and np.ptp(cell) > best:
                best, where = float(np.ptp(cell)), (r, c)
    r0, c0 = where
    cell = nir[r0:r0 + 6, c0:c0 + 6]
    bright = np.unravel_index(np.argmax(cell), cell.shape)
    dark = np.unravel_index(np.argmin(cell), cell.shape)
    gap = (wl > 1320) & (wl < 1450) | (wl > 1790) & (wl < 1960)   # water vapour gaps

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    for m in methods:
        hsi = cubes[m][0]
        for (rr, cc), style, tag in ((bright, "-", "clair"), (dark, "--", "sombre")):
            spectrum = hsi[:, r0 + rr, c0 + cc].astype(float)
            spectrum[gap] = np.nan
            label = f"{LABELS[m]} — pixel {tag}"
            axes[0].plot(wl, spectrum, style, color=COLOURS[m], lw=1.2, label=label)
            axes[1].plot(wl, spectrum / np.nanmean(spectrum), style, color=COLOURS[m], lw=1.2)
    axes[0].set_title("Réflectance de deux pixels de 10 m du même pixel EMIT de 60 m", fontsize=9)
    axes[1].set_title("Même chose divisée par la moyenne : la forme du spectre", fontsize=9)
    for ax in axes:
        ax.set_xlabel("longueur d'onde (nm)")
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("réflectance")
    axes[0].legend(fontsize=7, ncol=1)
    inset = axes[1].inset_axes((0.40, 0.06, 0.36, 0.40))
    for m in methods:
        hsi = cubes[m][0]
        for (rr, cc), style in ((bright, "-"), (dark, "--")):
            spectrum = hsi[:, r0 + rr, c0 + cc].astype(float)
            keep = (wl >= 2100) & (wl <= 2400)
            inset.plot(wl[keep], spectrum[keep] / np.nanmean(spectrum[keep]), style,
                       color=COLOURS[m], lw=1)
    inset.set_title("zoom 2100–2400 nm (argiles, carbonates)", fontsize=7)
    inset.tick_params(labelsize=6)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    print("written", out, "cell", where, "NIR contrast", round(best, 3))


if __name__ == "__main__":
    main()
