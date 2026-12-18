"""C5 — Learning phosphate-basin mineral families from real EMIT pixels (labels: NASA EMIT L2B).

Why: the classifiers of C4 were compared on public scenes (fields, cities, Cuprite). Here they
learn from our own EMIT images of the Khouribga and Youssoufia phosphate basins, labelled pixel
by pixel by NASA's EMIT mineral product (Tetracorder, EMITL2BMIN v002). The labels are grouped
into the mineral families found in a phosphate series (carbonates, clays, silica = flint, ...).
They are NASA's automatic identifications, not field truth.

Experiments (results in results/*.csv, figures in results/*.png):
1. within one site, spatial block cross-validation (blocks of 16 px ~ 900 m, 5 folds, 2 px
   buffer), with 10, 30, 100, 300 and 1000 training pixels per family: how much data is needed;
2. across sites: trained on all of one basin (<= 1000 px per family), tested on the other;
3. the "spectral inspector" rule (the absorption reading of M5: position of the deepest SWIR
   absorption -> family), with no training at all, scored against the same labels.

Run (lab venv):  .venv/Scripts/python.exe indicators/run_indicators.py [--figures-only]
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from classification.run_classifiers import fit_predict  # noqa: E402
from classification.spatial_cv import labelled_pixels, spatial_block_folds  # noqa: E402
from indicators.l2b import SITES, load  # noqa: E402

OUT = Path(__file__).resolve().parent / "results"
MIN_DEPTH = 0.02           # NASA band depth below which an identification is not used as a label
TRAIN_SIZES = (10, 30, 100, 300, 1000)
TEST_PER_FOLD = 4000       # test pixels drawn per fold (stratified), to bound SVM prediction time
CLASSIFIERS = ("svm", "rf", "xgb")

# Families (code, French label) and the Tetracorder name prefixes that belong to them.
FAMILIES = [
    (1, "Carbonates (calcite, dolomite)", ("carbonate_", "talc+calcite", "talc+carbonate")),
    (2, "Mg-OH : chlorite, talc, épidote", ("chlorite_", "talc.", "epidote")),
    (3, "Argiles et micas Al-OH", ("kaolgrp_", "smectite_", "micagrp_", "illite")),
    (4, "Sulfates d'Al (alunite)", ("sulfate_", "alun")),
    (5, "Silice (calcédoine, opale)", ("sioh_",)),
    (6, "Oxydes de fer", ("fe3+", "fe2+")),
]
# M5's absorption families (rule of the spectral inspector) and the NASA families they cover.
RULE_TO_FAMILIES = {"CO₃ / Mg-OH": {1, 2}, "Al-OH": {3, 4}, "Fe-OH / Si-OH": {5}}


def family_of(name: str) -> int:
    for code, _, prefixes in FAMILIES:
        if any(name.startswith(p) or p in name for p in prefixes):
            return code
    return 0


def site_data(site: str):
    """Labels (rows, cols) 0 = none, reflectance (B, rows, cols) on good bands, wavelengths."""
    maps = load(site)
    family = np.vectorize(family_of)(maps.names)
    ids, depth = maps.ids[2], maps.depth[2]
    labels = np.where((ids >= 0) & (depth >= MIN_DEPTH), family[np.maximum(ids, 0)], 0)
    cube_path = SITES[site][1]
    meta = json.loads((cube_path.parent / "manifest.json").read_text("utf-8"))
    good = np.array([b["good"] for b in meta["bands"]])
    wl = np.array([b["wavelength_nm"] for b in meta["bands"]])[good]
    with rasterio.open(cube_path) as src:
        cube = src.read(list(np.flatnonzero(good) + 1)).astype("float32")
    valid = np.isfinite(cube).all(0) & (cube > -1).all(0)
    labels[~valid] = 0
    return labels, cube, wl


def stratified_subset(idx: np.ndarray, y: np.ndarray, n: int, rng) -> np.ndarray:
    classes = np.unique(y[idx])
    per = max(1, n // len(classes))
    keep = [rng.permutation(idx[y[idx] == c])[:per] for c in classes]
    return np.sort(np.concatenate(keep))


def balanced_scores(y_true, y_pred, classes) -> dict:
    recalls = [np.mean(y_pred[y_true == c] == c) for c in classes if np.any(y_true == c)]
    return {"OA": float(np.mean(y_true == y_pred)), "AA": float(np.mean(recalls))}


def within_site(site: str, labels, cube, rows: list) -> None:
    pixels = labelled_pixels(labels)
    x = cube[:, pixels.rows, pixels.cols].T
    y = pixels.y
    classes = [c for c in np.unique(y) if np.sum(y == c) >= 200]   # families with enough pixels
    keep = np.isin(y, classes)
    folds = spatial_block_folds(pixels, n_folds=5, block_size=16, buffer=2, seed=0)
    groups = (pixels.rows // 16) * 1000 + pixels.cols // 16
    rng = np.random.default_rng(0)
    for f, fold in enumerate(folds):
        train_all = fold.train[keep[fold.train]]
        test = stratified_subset(fold.test[keep[fold.test]], y, TEST_PER_FOLD, rng)
        for n in TRAIN_SIZES:
            train = np.concatenate([rng.permutation(train_all[y[train_all] == c])[:n]
                                    for c in classes])
            for clf in CLASSIFIERS:
                t = time.time()
                pred, _ = fit_predict(clf, x[train], y[train], x[test], groups[train], True, 0)
                rows.append({"experiment": "within_site", "site": site, "fold": f,
                             "train_per_family": n, "classifier": clf, "n_train": len(train),
                             "n_test": len(test), **balanced_scores(y[test], pred, classes),
                             "seconds": round(time.time() - t, 1)})
        print(site, "fold", f, "done", flush=True)


def across_sites(data: dict, rows: list) -> None:
    rng = np.random.default_rng(1)
    for train_site, test_site in (("khouribga", "youssoufia"), ("youssoufia", "khouribga")):
        lab_tr, cube_tr, _ = data[train_site]
        lab_te, cube_te, _ = data[test_site]
        ptr, pte = labelled_pixels(lab_tr), labelled_pixels(lab_te)
        common = [c for c in np.unique(ptr.y)
                  if np.sum(ptr.y == c) >= 200 and np.sum(pte.y == c) >= 200]
        tr = np.concatenate([rng.permutation(np.flatnonzero(ptr.y == c))[:1000] for c in common])
        te = stratified_subset(np.flatnonzero(np.isin(pte.y, common)), pte.y, 4 * TEST_PER_FOLD,
                               rng)
        x_tr = cube_tr[:, ptr.rows[tr], ptr.cols[tr]].T
        x_te = cube_te[:, pte.rows[te], pte.cols[te]].T
        groups = (ptr.rows[tr] // 16) * 1000 + ptr.cols[tr] // 16
        for clf in CLASSIFIERS:
            t = time.time()
            pred, _ = fit_predict(clf, x_tr, ptr.y[tr], x_te, groups, True, 0)
            rows.append({"experiment": "across_sites", "site": f"{train_site}->{test_site}",
                         "fold": -1, "train_per_family": 1000, "classifier": clf,
                         "n_train": len(tr), "n_test": len(te),
                         **balanced_scores(pte.y[te], pred, common),
                         "seconds": round(time.time() - t, 1)})
        print("across", train_site, "->", test_site, "done", flush=True)


def inspector_rule(site: str, labels, cube, wl, rows: list, sample: int = 20_000) -> dict:
    """M5's absorption reading on labelled pixels; agreement with NASA at the family level."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
    from geocore.m5_unmixing.library import absorption_feature

    pixels = labelled_pixels(labels)
    rng = np.random.default_rng(2)
    pick = rng.permutation(len(pixels.y))[:sample]
    confusion: dict[str, dict[int, int]] = {}
    hits = 0
    for i in pick:
        feature = absorption_feature(cube[:, pixels.rows[i], pixels.cols[i]], wl)
        family = feature["family"] if feature and feature["depth"] >= MIN_DEPTH else "aucune"
        truth = int(pixels.y[i])
        confusion.setdefault(family, {}).setdefault(truth, 0)
        confusion[family][truth] += 1
        hits += truth in RULE_TO_FAMILIES.get(family, set())
    # Can the rule tell carbonates (1) from chlorite/talc (2)? Both fall in "CO3 / Mg-OH".
    rows.append({"experiment": "inspector_rule", "site": site, "fold": -1, "train_per_family": 0,
                 "classifier": "règle d'absorption (M5)", "n_train": 0, "n_test": len(pick),
                 "OA": hits / len(pick), "AA": np.nan, "seconds": np.nan})
    return confusion


def figures(df: pd.DataFrame, data: dict) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap

    colours = ["#d9d9d9", "#4e79a7", "#59a14f", "#f28e2b", "#b07aa1", "#edc948", "#e15759"]
    fig, axes = plt.subplots(1, 2, figsize=(12, 5.2))
    for ax, site in zip(axes, ("khouribga", "youssoufia"), strict=True):
        ax.imshow(data[site][0], cmap=ListedColormap(colours), vmin=0, vmax=6,
                  interpolation="nearest")
        ax.set_title(site.capitalize(), fontsize=10)
        ax.axis("off")
    handles = [plt.Rectangle((0, 0), 1, 1, color=colours[c]) for c, _, _ in FAMILIES]
    fig.legend(handles + [plt.Rectangle((0, 0), 1, 1, color=colours[0])],
               [label for _, label, _ in FAMILIES] + ["non identifié / creux < 2 %"],
               loc="lower center", ncol=4, fontsize=8, frameon=False)
    fig.suptitle("Familles minérales identifiées par la NASA (produit EMIT L2B Minéraux)",
                 fontsize=10)
    fig.tight_layout(rect=(0, 0.08, 1, 0.96))
    fig.savefig(OUT / "fig_familles_nasa.png", dpi=150)
    plt.close(fig)

    within = df[df.experiment == "within_site"]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharey=True)
    names = {"svm": "SVM", "rf": "Random Forest", "xgb": "XGBoost"}
    for ax, site in zip(axes, ("khouribga", "youssoufia"), strict=True):
        sub = within[within.site == site].groupby(["classifier", "train_per_family"]).AA.mean()
        for clf in CLASSIFIERS:
            s = sub.loc[clf]
            ax.plot(s.index, 100 * s.values, marker="o", label=names[clf])
        ax.set_xscale("log")
        ax.set_xlabel("pixels d'apprentissage par famille")
        ax.set_title(site.capitalize(), fontsize=10)
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("exactitude équilibrée (%), validation par blocs")
    axes[0].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "fig_courbe_apprentissage.png", dpi=150)
    plt.close(fig)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    data = {site: site_data(site) for site in ("khouribga", "youssoufia")}
    if "--figures-only" in sys.argv:
        figures(pd.read_csv(OUT / "indicator_results.csv"), data)
        return
    counts = {site: {label: int(np.sum(d[0] == c)) for c, label, _ in FAMILIES}
              for site, d in data.items()}
    (OUT / "family_counts.json").write_text(json.dumps(counts, indent=1, ensure_ascii=False),
                                            "utf-8")
    print(json.dumps(counts, indent=1, ensure_ascii=False), flush=True)
    rows: list[dict] = []
    rule = {site: inspector_rule(site, *data[site], rows) for site in data}
    (OUT / "inspector_rule_confusion.json").write_text(
        json.dumps(rule, indent=1, ensure_ascii=False), "utf-8")
    across_sites(data, rows)
    pd.DataFrame(rows).to_csv(OUT / "indicator_results.csv", index=False)
    for site, (labels, cube, _) in data.items():
        within_site(site, labels, cube, rows)
        pd.DataFrame(rows).to_csv(OUT / "indicator_results.csv", index=False)
    df = pd.DataFrame(rows)
    figures(df, data)
    summary = (df[df.experiment == "within_site"]
               .groupby(["site", "classifier", "train_per_family"])[["OA", "AA"]].mean().round(3))
    print(summary.to_string())
    print(df[df.experiment != "within_site"].to_string())


if __name__ == "__main__":
    main()
