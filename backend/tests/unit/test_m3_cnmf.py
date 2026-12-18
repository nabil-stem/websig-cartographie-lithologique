"""CNMF fusion option (cnmf.py) and its two-pass integration in fuse_to_cog."""

import json

import numpy as np
import pytest
import rasterio
from pyproj import Transformer
from rasterio.transform import array_bounds, from_bounds, from_origin

from geocore.m3_coregistration import cnmf
from geocore.m3_coregistration.fusion import fuse_to_cog
from geocore.m3_coregistration.grid import common_grid_from_bounds
from geocore.m3_coregistration.model import ShiftModel

WL = np.linspace(450.0, 2400.0, 24)
# Three materials with distinct shapes (a carbonate-like dip at 2330 nm, a clay-like one at 2200).
ENDMEMBERS = np.stack([
    0.25 + 0.10 * (WL / 2400),
    0.45 - 0.15 * np.exp(-((WL - 2330) / 40) ** 2),
    0.35 + 0.05 * np.sin(WL / 300) - 0.12 * np.exp(-((WL - 2200) / 35) ** 2),
], axis=1)                                                     # (B, 3)
S2_NAMES = ["B02", "B04", "B08", "B11", "B12"]
S2_CENTRES = np.array([490.0, 665.0, 842.0, 1610.0, 2190.0])
S2_WIDTH = np.array([65.0, 30.0, 115.0, 90.0, 180.0])


def response() -> np.ndarray:
    """Gaussian Sentinel-2 responses on the HSI bands, rows summing to 1."""
    r = np.exp(-0.5 * ((WL[None] - S2_CENTRES[:, None]) / (S2_WIDTH[:, None] / 2.355)) ** 2)
    return r / r.sum(1, keepdims=True)


def centers(transform, shape):
    row, col = np.indices(shape, dtype=float)
    return transform.c + (col + 0.5) * transform.a, transform.f + (row + 0.5) * transform.e


def base(x, y):
    """Smooth abundances (visible at 60 m), summing to 1."""
    a = np.stack([1.2 + np.sin((x - 500_000) / 500), 1.2 + np.cos((y - 3_620_000) / 650),
                  np.full_like(x, 1.0)])
    return a / a.sum(0)


def detail(x, y):
    """10 m detail (period 40 m), zero-sum over the materials: invisible at 60 m."""
    d = 0.12 * np.sin(2 * np.pi * x / 40) * np.sin(2 * np.pi * y / 40)
    return np.stack([d, -d, np.zeros_like(d)])


@pytest.fixture(scope="module")
def scene():
    shape = (240, 240)
    msi_transform = from_origin(500_000, 3_620_040, 10, 10)
    x, y = centers(msi_transform, shape)
    bounds = array_bounds(*shape, msi_transform)
    geo = Transformer.from_crs("EPSG:32629", "EPSG:4326", always_xy=True).transform_bounds(
        bounds[0] - 360, bounds[1] - 360, bounds[2] + 360, bounds[3] + 360)
    hsi_transform = from_bounds(*geo, width=54, height=54)
    lon, lat = centers(hsi_transform, (54, 54))
    nx, ny = Transformer.from_crs("EPSG:4326", "EPSG:32629", always_xy=True).transform(lon, lat)
    abundances = base(x, y) + detail(x, y)
    truth = np.einsum("bk,krc->brc", ENDMEMBERS, abundances)
    return {
        "msi": np.einsum("kb,brc->krc", response(), truth).astype("float32"),
        "msi_transform": tuple(msi_transform)[:6], "msi_crs": "EPSG:32629",
        "msi_band_names": S2_NAMES, "msi_wavelengths_nm": S2_CENTRES,
        "hsi": np.einsum("bk,krc->brc", ENDMEMBERS, base(nx, ny)).astype("float32"),
        "hsi_transform": tuple(hsi_transform)[:6], "hsi_crs": "EPSG:4326",
        "hsi_wavelengths_nm": WL, "hsi_good": np.ones(len(WL), bool),
        "hsi_fwhm_nm": np.full(len(WL), 8.5),
        "grid60": common_grid_from_bounds(bounds, "EPSG:32629"),
        "_truth": truth,
    }


def fused(scene, path, **kwargs):
    args = {k: v for k, v in scene.items() if not k.startswith("_")}
    model = ShiftModel("translation", np.array([0.0]), np.array([0.0]))
    result = fuse_to_cog(path, **args, model=model, backend="cpu", **kwargs)
    with rasterio.open(result.path) as src:
        data = src.read().astype("float64") / 10_000
    data[data == -0.9999] = np.nan
    return result, data[len(S2_NAMES):]


INNER = (slice(None), slice(12, -12), slice(12, -12))      # away from the footprint edge


def rmse(a, b):
    return float(np.sqrt(np.nanmean((a[INNER] - b[INNER]) ** 2)))


def test_cnmf_recovers_10m_mixtures_and_reports_its_fit(scene, tmp_path):
    _, bilinear = fused(scene, tmp_path / "b.tif")
    result, rebuilt = fused(scene, tmp_path / "c.tif", sharpening="cnmf")
    err_b, err_c = rmse(bilinear, scene["_truth"]), rmse(rebuilt, scene["_truth"])
    assert err_c < 0.5 * err_b, (err_c, err_b)
    assert np.isfinite(rebuilt[INNER]).all()
    meta = json.loads(result.bands_json_path.read_text("utf-8"))["sharpening"]
    assert meta["method"] == "cnmf" and meta["endmembers"] >= 3
    assert meta["refined_pixels"] > 0 and meta["block_iterations"] == cnmf.BLOCK_ITERATIONS
    assert set(meta["response_rel_error"]) == set(S2_NAMES)
    assert meta["backend"].startswith("cpu")


def test_cnmf_result_does_not_depend_on_the_block_layout(scene, tmp_path):
    _, small = fused(scene, tmp_path / "s.tif", sharpening="cnmf", rows_per_block=17)
    _, whole = fused(scene, tmp_path / "w.tif", sharpening="cnmf", rows_per_block=240)
    np.testing.assert_allclose(small, whole, atol=2e-4, equal_nan=True)   # int16 step = 1e-4


def test_cnmf_keeps_upsampled_emit_where_sentinel2_is_missing(scene, tmp_path):
    holed = dict(scene)
    holed["msi"] = scene["msi"].copy()
    holed["msi"][:, 100:140, 100:140] = np.nan
    _, bilinear = fused(holed, tmp_path / "b.tif")
    _, rebuilt = fused(holed, tmp_path / "c.tif", sharpening="cnmf")
    np.testing.assert_allclose(rebuilt[:, 100:140, 100:140], bilinear[:, 100:140, 100:140],
                               atol=1e-4)


def test_block_abundances_do_not_depend_on_chunks_or_threads(monkeypatch):
    rng = np.random.default_rng(3)
    m, k, rows, cols = 4, 6, 12, 25
    spectra = rng.uniform(0.05, 0.6, (k, m)).astype("float32")
    fit = cnmf.CnmfFit(
        endmembers=rng.uniform(0.05, 0.6, (9, m)).astype("float32"),
        abundance_lr=np.zeros((m, 2, 2), "float32"),
        ms_endmembers=np.vstack([spectra, np.full((1, m), 0.01, "float32")]),
        ms_offset=np.zeros(k, "float32"), delta=0.01, iterations=1, block_iterations=60,
        fit_pixels=1, hsi_fit_rmse=0.0, response_rel_error=np.zeros(k),
        ms_names=[f"B{i}" for i in range(k)])
    truth = rng.dirichlet(np.ones(m), rows * cols).T.astype("float32")
    ms = (spectra @ truth).reshape(k, rows, cols)
    ms[:, 0, 0] = np.nan
    start = np.full((m, rows, cols), 1 / m, "float32")
    prepared = cnmf.prepare_blocks(fit)
    whole, usable = cnmf.block_abundances(prepared, ms, start)
    monkeypatch.setattr(cnmf, "_CHUNK_PIXELS", 37)     # 300 pixels: 8 full chunks + a short one
    chunked, usable_chunked = cnmf.block_abundances(prepared, ms, start, threads=3)
    np.testing.assert_allclose(chunked, whole, atol=2e-5)
    np.testing.assert_array_equal(usable_chunked, usable)
    assert not usable[0, 0] and usable.sum() == rows * cols - 1


def test_aggregate_to_lr_averages_each_60m_pixel():
    sums = np.zeros((2, 2, 3))
    counts = np.zeros((2, 3))
    abundances = np.arange(2 * 4 * 6, dtype="float32").reshape(2, 4, 6)
    row, col = np.mgrid[0:4, 0:6].astype(float)
    lr_row, lr_col = (row + 0.5) / 2 - 0.5, (col + 0.5) / 2 - 0.5      # ratio 2
    valid = np.ones((4, 6), bool)
    valid[0, 0] = False
    cnmf.aggregate_to_lr(sums, counts, abundances, lr_row, lr_col, valid)
    assert counts.tolist() == [[3, 4, 4], [4, 4, 4]]
    mean = cnmf.mean_from_sums(sums, counts, min_count=4)
    assert np.isnan(mean[:, 0, 0]).all()                  # only 3 of its 4 pixels were unmixed
    np.testing.assert_allclose(mean[0, 1, 2], abundances[0, 2:4, 4:6].mean())


def test_fit_cnmf_validates_its_inputs():
    with pytest.raises(ValueError, match="trop peu"):
        cnmf.fit_cnmf(np.ones((5, 4, 4)), np.ones((3, 4, 4)), ["a", "b", "c"])
    with pytest.raises(ValueError, match="same grid"):
        cnmf.fit_cnmf(np.ones((5, 4, 4)), np.ones((3, 4, 5)), ["a", "b", "c"])
