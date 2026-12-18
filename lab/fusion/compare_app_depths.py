"""Do the 10 m methods keep EMIT's absorption maps? Real Khouribga scene, application outputs.

For each method, the 10 m band-depth maps (Fe3+ 900, Al-OH 2205, CO3 2330 nm) are averaged back to
60 m blocks and correlated with the same depth computed on the bilinear cube (= EMIT's own 60 m
measurement, only interpolated). A method that keeps EMIT's absorptions gives r close to 1.
Also reports, at 10 m, the correlation of each depth map with Sentinel-2 B08 (how much of the
"mineral" map is in fact Sentinel-2 texture).

Usage (lab venv, from lab/): .venv/Scripts/python.exe fusion/compare_app_depths.py \
    pipeline/khouribga_fusion_methods.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from rasterio.windows import Window

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plot_app_methods import read  # noqa: E402

from geocore.m4_segmentation.spectral_features import FEATURES, band_depth  # noqa: E402

KEYS = ("fe3_900", "aloh_2205", "co3_2330")


def blocks(a: np.ndarray, k: int = 6) -> np.ndarray:
    h, w = (a.shape[0] // k) * k, (a.shape[1] // k) * k
    return np.nanmean(a[:h, :w].reshape(h // k, k, w // k, k), axis=(1, 3))


def corr(a: np.ndarray, b: np.ndarray) -> float:
    ok = np.isfinite(a) & np.isfinite(b)
    return float(np.corrcoef(a[ok], b[ok])[0, 1])


def main() -> None:
    path = Path(sys.argv[1])
    runs = json.loads(path.read_text("utf-8"))["runs"]
    window = Window(300, 300, 1500, 1500)
    out = {}
    depth = {}
    for m in ("bilinear", "hybrid", "cnmf"):
        hsi, wl, s2 = read(runs[m]["job_id"], window)
        spectra = np.moveaxis(hsi, 0, -1)
        depth[m] = {k: band_depth(wl, spectra, FEATURES[k]) for k in KEYS}
        nir = s2["B08"]
    for m in ("bilinear", "hybrid", "cnmf"):
        out[m] = {k: {"r_60m_vs_emit": round(corr(blocks(depth[m][k]),
                                                  blocks(depth["bilinear"][k])), 3),
                      "r_10m_vs_s2_b08": round(corr(depth[m][k], nir), 3)} for k in KEYS}
    print(json.dumps(out, indent=1))
    (path.parent / f"{path.stem}_depths.json").write_text(json.dumps(out, indent=1), "utf-8")


if __name__ == "__main__":
    main()
