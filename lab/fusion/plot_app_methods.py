"""Figure: the three 10 m methods of the application on the same real area (report figure).

Reads the fused cubes written by lab/pipeline/run_fusion_methods.py (data/jobs/<job>/), crops one
window and shows, per method, the EMIT colour image at 10 m and the carbonate absorption depth
(CO3, 2330 nm) — the quantity a geologist reads to map limestones and dolomites.

Usage (lab venv, from lab/):
    .venv/Scripts/python.exe fusion/plot_app_methods.py pipeline/khouribga_fusion_methods.json \
        fusion/results/fig_app_methods_khouribga.png [row col size]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import rasterio  # noqa: E402
from geocore.m4_segmentation.spectral_features import FEATURES, band_depth  # noqa: E402
from rasterio.windows import Window  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
LABELS = {"bilinear": "Bilinéaire", "hybrid": "Hybride", "cnmf": "CNMF"}


def read(job: str, window: Window):
    folder = ROOT / "data" / "jobs" / job
    meta = json.loads((folder / "fused_cube_bands.json").read_text("utf-8"))
    with rasterio.open(folder / "fused_cube.tif") as src:
        data = src.read(window=window).astype("float32")
    data[data == meta["nodata"]] = np.nan
    data /= meta["scale"]
    bands = meta["bands"]
    hsi = [i for i, b in enumerate(bands) if b["source"] == "HSI"]
    s2 = {b["name"]: i for i, b in enumerate(bands) if b["source"] == "Sentinel-2"}
    wl = np.array([bands[i]["wavelength_nm"] for i in hsi])
    return data[hsi], wl, {k: data[i] for k, i in s2.items()}


def stretch(rgb: np.ndarray) -> np.ndarray:
    lo, hi = np.nanpercentile(rgb, [2, 98])
    return np.clip((rgb - lo) / (hi - lo), 0, 1)


def main() -> None:
    runs = json.loads(Path(sys.argv[1]).read_text("utf-8"))["runs"]
    out = Path(sys.argv[2])
    row, col, size = (int(v) for v in sys.argv[3:6]) if len(sys.argv) > 5 else (900, 900, 500)
    window = Window(col, row, size, size)
    methods = [m for m in ("bilinear", "hybrid", "cnmf") if m in runs]
    cubes = {m: read(runs[m]["job_id"], window) for m in methods}
    _, wl, s2 = cubes[methods[0]]
    nearest = [int(np.argmin(np.abs(wl - w))) for w in (650, 560, 470)]
    depth = {m: band_depth(wl, np.moveaxis(c[0], 0, -1), FEATURES["co3_2330"])
             for m, c in cubes.items()}
    vmax = np.nanpercentile(np.concatenate([d.ravel() for d in depth.values()]), 99)

    fig, axes = plt.subplots(2, len(methods) + 1, figsize=(3.3 * (len(methods) + 1), 6.8))
    axes[0, 0].imshow(stretch(np.dstack([s2["B04"], s2["B03"], s2["B02"]])))
    axes[0, 0].set_title("Sentinel-2 (10 m)\nréférence visuelle", fontsize=9)
    axes[1, 0].axis("off")
    axes[1, 0].text(0.02, 0.5, "Ligne du bas : profondeur du creux\ndes carbonates (2330 nm).\n"
                    "Clair = beaucoup de carbonate.\nUne bonne méthode garde le\nmême contraste "
                    "que la\nbilinéaire (= ce que mesure\nEMIT), avec plus de netteté.",
                    fontsize=8.5, va="center")
    for k, m in enumerate(methods, start=1):
        hsi = cubes[m][0]
        axes[0, k].imshow(stretch(np.dstack([hsi[i] for i in nearest])))
        axes[0, k].set_title(f"EMIT à 10 m — {LABELS[m]}", fontsize=9)
        axes[1, k].imshow(depth[m], cmap="magma", vmin=0, vmax=vmax)
        axes[1, k].set_title(f"Creux CO₃ — {LABELS[m]}", fontsize=9)
    for ax in axes.ravel():
        ax.set_xticks([])
        ax.set_yticks([])
    fig.suptitle(f"Même zone de {size * 10 / 1000:.0f} km × {size * 10 / 1000:.0f} km, "
                 "trois façons de passer EMIT de 60 m à 10 m", fontsize=10)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    print("written", out)


if __name__ == "__main__":
    main()
