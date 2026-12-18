"""C5 bis — Does a model trained in one phosphate basin work in the other? Which input helps?

run_indicators.py showed that classifiers trained on Khouribga and applied to Youssoufia (and
back) on raw reflectance are poor. Both scenes differ in date, sun angle, moisture and
weathering, which mostly change brightness and the overall slope of the spectrum, not the
position of absorptions. Three inputs are compared on the same pixels:

* ``brut``: reflectance on all good bands (as in run_indicators.py);
* ``forme``: each spectrum divided by its mean (removes brightness);
* ``creux SWIR``: continuum-removed spectrum 2000-2450 nm (only absorption shapes).

Same families, same pixels (<= 1000 per family for training, stratified test), SVM / RF / XGB.
Run (lab venv):  .venv/Scripts/python.exe indicators/run_transfer.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from geocore.m5_unmixing.library import continuum_removed  # noqa: E402

from classification.run_classifiers import fit_predict  # noqa: E402
from classification.spatial_cv import labelled_pixels  # noqa: E402
from indicators.run_indicators import (  # noqa: E402
    CLASSIFIERS,
    OUT,
    TEST_PER_FOLD,
    balanced_scores,
    site_data,
    stratified_subset,
)


def features(x: np.ndarray, wl: np.ndarray, kind: str) -> np.ndarray:
    if kind == "brut":
        return x
    if kind == "forme":
        return x / np.maximum(x.mean(1, keepdims=True), 1e-6)
    swir = (wl >= 2000) & (wl <= 2450)
    return continuum_removed(np.maximum(x[:, swir], 1e-6), wl[swir])


def main() -> None:
    data = {site: site_data(site) for site in ("khouribga", "youssoufia")}
    rows = []
    rng = np.random.default_rng(1)
    for train_site, test_site in (("khouribga", "youssoufia"), ("youssoufia", "khouribga")):
        (lab_tr, cube_tr, wl), (lab_te, cube_te, wl_te) = data[train_site], data[test_site]
        assert np.allclose(wl, wl_te, atol=1.0)
        ptr, pte = labelled_pixels(lab_tr), labelled_pixels(lab_te)
        common = [c for c in np.unique(ptr.y)
                  if np.sum(ptr.y == c) >= 200 and np.sum(pte.y == c) >= 200]
        tr = np.concatenate([rng.permutation(np.flatnonzero(ptr.y == c))[:1000] for c in common])
        te = stratified_subset(np.flatnonzero(np.isin(pte.y, common)), pte.y, 4 * TEST_PER_FOLD,
                               rng)
        x_tr = cube_tr[:, ptr.rows[tr], ptr.cols[tr]].T
        x_te = cube_te[:, pte.rows[te], pte.cols[te]].T
        groups = (ptr.rows[tr] // 16) * 1000 + ptr.cols[tr] // 16
        for kind in ("brut", "forme", "creux SWIR"):
            f_tr, f_te = features(x_tr, wl, kind), features(x_te, wl, kind)
            for clf in CLASSIFIERS:
                t = time.time()
                pred, _ = fit_predict(clf, f_tr, ptr.y[tr], f_te, groups, True, 0)
                rows.append({"train": train_site, "test": test_site, "input": kind,
                             "classifier": clf, "families": len(common),
                             **balanced_scores(pte.y[te], pred, common),
                             "seconds": round(time.time() - t, 1)})
                print(rows[-1], flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "transfer_results.csv", index=False)
    print(df.pivot_table(index=["train", "input"], columns="classifier", values="AA").round(3))


if __name__ == "__main__":
    main()
