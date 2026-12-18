"""NASA EMIT L2B mineral identifications (Tetracorder) resampled onto the application's EMIT grid.

The L2B product is in raw sensor geometry; its ``location/glt_x|glt_y`` table (1-based, 0 = no
pixel) gives, for every cell of a north-up lon/lat grid (``geotransform``), the raw pixel to use.
The application's EMIT cube (``data/interim/emit_*/reflectance.tif``, EPSG:4326, 0.00055°) is
another north-up lon/lat grid of almost the same step: each of its pixels takes the L2B pixel of
the nearest GLT cell (position error <= half a cell, about 30 m).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
L2B = ROOT / "lab" / "data" / "emit_l2b"
SITES = {
    "khouribga": ("EMIT_L2B_MIN_002_20220819T140214",
                  ROOT / "data/interim/emit_20220819T140214_khouribga-center/reflectance.tif"),
    "youssoufia": ("EMIT_L2B_MIN_002_20230816T145151",
                   ROOT / "data/interim/emit_20230816T145151_youssoufia/reflectance.tif"),
}


@dataclass
class MineralMaps:
    site: str
    names: np.ndarray             # (312,) Tetracorder reference names, indexed by mineral id
    group_of: np.ndarray          # (312,) 1 = ~1 um (iron) features, 2 = ~2 um (SWIR) features
    ids: dict[int, np.ndarray]    # group -> (rows, cols) mineral id on the app grid, -1 = none
    depth: dict[int, np.ndarray]  # group -> (rows, cols) band depth, NaN = none
    transform: object
    shape: tuple[int, int]


def load(site: str) -> MineralMaps:
    import netCDF4
    import rasterio

    granule, cube = SITES[site]
    with rasterio.open(cube) as src:
        transform, shape = src.transform, src.shape
    rows, cols = np.mgrid[0:shape[0], 0:shape[1]]
    lon = transform.c + (cols + 0.5) * transform.a
    lat = transform.f + (rows + 0.5) * transform.e

    with netCDF4.Dataset(L2B / f"{granule}.nc") as d:
        gt = np.asarray(d.getncattr("geotransform"), dtype=float)
        glt_x = np.asarray(d["location/glt_x"][:])
        glt_y = np.asarray(d["location/glt_y"][:])
        meta = d["mineral_metadata"]
        names = np.asarray(meta["name"][:])
        group_of = np.asarray(meta["group"][:])
        raw = {g: (np.ma.filled(d[f"group_{g}_mineral_id"][:], -9999).astype(int),
                   np.ma.filled(d[f"group_{g}_band_depth"][:], np.nan).astype("float32"))
               for g in (1, 2)}

    gcol = np.floor((lon - gt[0]) / gt[1]).astype(int)
    grow = np.floor((lat - gt[3]) / gt[5]).astype(int)
    inside = (grow >= 0) & (grow < glt_x.shape[0]) & (gcol >= 0) & (gcol < glt_x.shape[1])
    rx = np.zeros(shape, dtype=int)
    ry = np.zeros(shape, dtype=int)
    rx[inside] = glt_x[grow[inside], gcol[inside]]
    ry[inside] = glt_y[grow[inside], gcol[inside]]
    has = inside & (rx > 0) & (ry > 0)
    ids, depth = {}, {}
    for g, (mid, bd) in raw.items():
        out_id = np.full(shape, -1, dtype=int)
        out_bd = np.full(shape, np.nan, dtype="float32")
        out_id[has] = mid[ry[has] - 1, rx[has] - 1]
        out_bd[has] = bd[ry[has] - 1, rx[has] - 1]
        none = (out_id < 0) | ~np.isfinite(out_bd) | (out_bd <= 0)
        out_id[none] = -1
        out_bd[none] = np.nan
        ids[g], depth[g] = out_id, out_bd
    return MineralMaps(site, names, group_of, ids, depth, transform, shape)
