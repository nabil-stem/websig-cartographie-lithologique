"""Independent check of the unmixing with the NASA EMIT mineral map (EMITL2BMIN), Youssoufia.

Takes an unmixing job of the application run on the EMIT-only cube of Youssoufia
(data/jobs/<job>/abundances.tif + unmixing_report.json), puts its abundance maps on the grid of
the EMIT reflectance (nearest neighbour), and for each endmember reports which NASA families are
found where that endmember dominates (abundance >= 0.5). Also draws the report figure: endmember
spectra and abundance maps.

Usage (lab venv, from lab/):
    .venv/Scripts/python.exe indicators/compare_unmixing.py <unmixing_job_id>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import rasterio  # noqa: E402
from rasterio.warp import Resampling, reproject  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from indicators.l2b import SITES, load  # noqa: E402
from indicators.run_indicators import MIN_DEPTH, OUT, family_of  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SHORT = {1: "carbonates", 2: "chlorite/talc", 3: "argiles", 4: "alunite", 5: "silice",
         6: "oxydes Fe"}


def main() -> None:
    job = ROOT / "data" / "jobs" / sys.argv[1]
    report = json.loads((job / "unmixing_report.json").read_text("utf-8"))
    maps = load("youssoufia")
    family = np.vectorize(family_of)(maps.names)
    ids, depth = maps.ids[2], maps.depth[2]
    nasa = np.where((ids >= 0) & (depth >= MIN_DEPTH), family[np.maximum(ids, 0)], 0)
    with rasterio.open(SITES["youssoufia"][1]) as ref:
        dst_crs, dst_transform, shape = ref.crs, ref.transform, (ref.height, ref.width)
    with rasterio.open(job / "abundances.tif") as src:
        abundance = np.full((src.count, *shape), np.nan, dtype="float32")
        for b in range(src.count):
            reproject(src.read(b + 1).astype("float32"), abundance[b], src_transform=src.transform,
                      src_crs=src.crs, src_nodata=src.nodata, dst_transform=dst_transform,
                      dst_crs=dst_crs, dst_nodata=np.nan, resampling=Resampling.nearest)

    rows = []
    for k, em in enumerate(report["endmembers"]):
        dominant = (abundance[k] >= 0.5) & (nasa > 0)
        counts = {SHORT[c]: int(np.sum(nasa[dominant] == c)) for c in SHORT}
        total = max(1, sum(counts.values()))
        feature = em.get("absorption") or {}
        rows.append({"membre": em["label"], "titre": em["title"],
                     "creux_nm": feature.get("position_nm"), "famille_creux": feature.get("family"),
                     "part_scene": em["mean_abundance"], "pixels_domines": int(dominant.sum()),
                     **{f"NASA_{k2}_%": round(100 * v / total, 1) for k2, v in counts.items()}})
    df = pd.DataFrame(rows)
    OUT.mkdir(exist_ok=True)
    df.to_csv(OUT / "unmixing_vs_nasa_youssoufia.csv", index=False)
    print(df.drop(columns="titre").to_string())

    # Figure: spectra + four abundance maps (the four largest diagnostic/non-diagnostic members).
    wl = np.array(report["wavelengths_nm"])
    order = np.argsort([-em["mean_abundance"] for em in report["endmembers"]])[:4]
    fig = plt.figure(figsize=(12, 6.2))
    grid = fig.add_gridspec(2, 4, width_ratios=[1.6, 1, 1, 0.08])
    ax = fig.add_subplot(grid[:, 0])
    colours = plt.cm.tab10(np.arange(len(report["endmembers"])))
    for k, em in enumerate(report["endmembers"]):
        spectrum = np.array(em["spectrum"])
        nasa_share = {key[5:-2]: v for key, v in rows[k].items() if key.startswith("NASA_")}
        top = max(nasa_share, key=nasa_share.get)
        dip = (f"creux {rows[k]['creux_nm']:.0f} nm" if em.get("diagnostic")
               else "pas de creux net")
        ax.plot(wl, spectrum, color=colours[k], lw=2 if k in order else 1,
                label=f"{em['label']} : {dip} ; NASA : {top} {nasa_share[top]:.0f} %")
    ax.set_xlabel("longueur d'onde (nm)")
    ax.set_ylabel("réflectance")
    ax.set_title("Membres purs : les spectres « purs » trouvés dans l'image", fontsize=9)
    ax.legend(fontsize=6.5, loc="lower left")
    ax.grid(alpha=0.3)
    image = None
    for i, k in enumerate(order):
        a = fig.add_subplot(grid[i // 2, 1 + i % 2])
        image = a.imshow(np.ma.masked_invalid(abundance[k]), cmap="viridis", vmin=0, vmax=1)
        em = report["endmembers"][k]
        a.set_title(f"{em['label']} — {100 * em['mean_abundance']:.0f} % de la zone", fontsize=8,
                    color=colours[k])
        a.set_xticks([])
        a.set_yticks([])
    fig.colorbar(image, cax=fig.add_subplot(grid[:, 3]), label="proportion dans le pixel")
    fig.suptitle("Matrice d'abondance (Youssoufia, EMIT seul, 60 m) : la proportion de chaque "
                 "membre pur, pixel par pixel", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "fig_membres_abondances_youssoufia.png", dpi=150)
    print("figure written")


if __name__ == "__main__":
    main()
