"""CNMF fusion (coupled non-negative matrix factorisation, Yokoya et al. 2012), block-streamed.

Idea: every pixel is a mixture of a few pure spectra (endmembers).
1. At 60 m, EMIT is unmixed: endmember spectra E (bands x m) and their proportions (abundances).
2. At 10 m, Sentinel-2 is unmixed with the *same* endmembers seen through the Sentinel-2 bands
   (R E, R = spectral response estimated from the data): this gives 10 m abundances.
3. The EMIT endmember spectra are refitted on the 60 m mean of those 10 m abundances, and the fused
   cube is E x (10 m abundances): EMIT spectra, Sentinel-2 detail.

How it runs within the application's memory budget (``fuse_to_cog``):
- ``fit_cnmf``: step 1 on the 60 m data (one NMF, as the reference);
- pass 1 over the 10 m blocks: abundances with the Sentinel-2 endmembers kept fixed
  (``block_abundances``). Every pixel is then solved independently, so a block-by-block run equals
  a full-image run, without seams. They go to a temporary file and are averaged per 60 m pixel
  (``aggregate_to_lr``); ``refine_endmembers`` is step 3; pass 2 writes E x abundances.
Differences from the reference implementation used in the lab (``lab/third_party/hif``): the
Sentinel-2 endmembers are not re-estimated at 10 m (measured: this re-estimation made the
simulations worse and changed nothing on Khouribga), and every block runs a fixed 800 iterations
(no per-block early stop). Measured in ``lab/fusion`` (``cnmf_app`` versus ``cnmf``): same quality
on the simulations (Indian Pines 2.08 deg vs 2.03, Cuprite 0.87 vs 0.86) and slightly better on
the real Khouribga pair (0.66 vs 0.67-0.68 deg).

Known behaviour (lab/fusion/RESULTS.md): CNMF is the most robust method on noisy simulations, but
its output is a low-rank reconstruction (m spectra); on the real Khouribga pair it weakens the
SWIR absorption depths more than the hybrid sharpening does. It is offered as an option.

Reference: N. Yokoya, T. Yairi, A. Iwasaki, "Coupled nonnegative matrix factorization unmixing for
hyperspectral and multispectral data fusion", IEEE TGRS 50(2), 2012.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from types import ModuleType

import numpy as np
from threadpoolctl import threadpool_limits

from geocore.m5_unmixing.algorithms import vca

CNMF_ENDMEMBERS = 30        # as the reference implementation (max(30, virtual dimensionality))
CNMF_ITERATIONS = 200       # inner iterations of each 60 m NMF stage, as the reference
# 10 m iterations per pixel (lab/fusion: 200 -> 800 brings the spectral angle from 2.43 to 2.08 deg
# on Indian Pines, 1.02 -> 0.87 on Cuprite; the reference reaches its result with joint updates).
BLOCK_ITERATIONS = 800
_TOLERANCE = 1e-8           # relative cost decrease that stops the NMF stages, as the reference
_RESPONSE_PIXELS = 20_000   # pixels used to estimate the Sentinel-2 spectral response
_EPS = 1e-9
# Pixels solved together on CPU: the arrays of one chunk fit in the cache of a core. On a 128 x 2389
# block (16 cores, Docker) the iterations take 1/12 of the time of one full-block product.
_CHUNK_PIXELS = 8192


@dataclass
class CnmfFit:
    """Everything the 10 m blocks need (kept on CPU, converted per backend)."""

    endmembers: np.ndarray          # (B, m) EMIT spectra of the endmembers
    abundance_lr: np.ndarray        # (m, h, w) 60 m abundances, NaN where the HSI has no data
    ms_endmembers: np.ndarray       # (K + 1, m) endmembers seen by Sentinel-2 + sum-to-one row
    ms_offset: np.ndarray           # (K,) additive offset of Sentinel-2 versus R E
    delta: float                    # weight of the sum-to-one row
    iterations: int                 # 60 m NMF stages
    block_iterations: int           # 10 m stage
    fit_pixels: int
    hsi_fit_rmse: float             # reflectance RMSE of E x abundances at 60 m
    response_rel_error: np.ndarray  # (K,) relative RMSE of Sentinel-2 predicted from EMIT
    ms_names: list[str]
    refined_pixels: int = 0         # 60 m pixels used by refine_endmembers (0 = not run)

    def summary(self) -> dict:
        return {
            "method": "cnmf", "endmembers": int(self.endmembers.shape[1]),
            "iterations": int(self.iterations), "block_iterations": int(self.block_iterations),
            "fit_pixels": int(self.fit_pixels),
            "hsi_fit_rmse": round(float(self.hsi_fit_rmse), 5),
            "refined_pixels": int(self.refined_pixels),
            "response_rel_error": {n: round(float(e), 4)
                                   for n, e in zip(self.ms_names, self.response_rel_error,
                                                   strict=True)},
        }


def estimate_response(hs: np.ndarray, ms: np.ndarray, *, seed: int = 0
                      ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Sentinel-2 band k ~ sum_b R[k, b] EMIT_b + offset_k, with R >= 0 (bounded least squares).

    hs (B, n) and ms (K, n) are co-located 60 m pixels. Returns R (K, B), offset (K,) and the
    relative RMSE of each band. Same model as the reference implementation's estimate_response.
    """
    from scipy.optimize import lsq_linear

    n = hs.shape[1]
    if n > _RESPONSE_PIXELS:
        keep = np.sort(np.random.default_rng(seed).choice(n, _RESPONSE_PIXELS, replace=False))
        hs, ms = hs[:, keep], ms[:, keep]
    a = np.column_stack([hs.T, np.ones(hs.shape[1])])
    lower = np.zeros(a.shape[1])
    lower[-1] = -np.inf
    response = np.zeros((ms.shape[0], hs.shape[0]))
    offset = np.zeros(ms.shape[0])
    error = np.zeros(ms.shape[0])
    for k, b in enumerate(ms):
        x = lsq_linear(a, b, bounds=(lower, np.full(a.shape[1], np.inf)), max_iter=500,
                       lsmr_tol="auto").x
        response[k], offset[k] = x[:-1], x[-1]
        error[k] = np.sqrt(np.mean((b - a @ x) ** 2)) / max(float(np.mean(b)), _EPS)
    return response, offset, error


def _cost(v: np.ndarray, w: np.ndarray, h: np.ndarray) -> float:
    return float(np.sum((v - w @ h) ** 2))


def _update_h(w, v, h):
    return h * ((w.T @ v) / np.maximum(w.T @ w @ h, _EPS))


def _update_w(w, v, h, rows: slice):
    out = w.copy()
    out[rows] *= (v[rows] @ h.T) / np.maximum(w[rows] @ (h @ h.T), _EPS)
    return out


def _refine(v, w, h, rows: slice, iterations: int):
    """Reference refinement stage: W rows alone, then W and H alternately.

    v (L, n), w (L, m), h (m, n), float64. Each loop stops when the relative cost decrease falls
    below the tolerance and keeps the last improving iterate, as the reference implementation.
    """
    cost0 = _cost(v[rows], w[rows], h)
    for _ in range(iterations):
        w_new = _update_w(w, v, h, rows)
        cost = _cost(v[rows], w_new[rows], h)
        if (cost0 - cost) / max(cost, 1e-12) < _TOLERANCE:
            break
        w, cost0 = w_new, cost
    for _ in range(iterations):
        h_new = _update_h(w, v, h)
        w_new = _update_w(w, v, h_new, rows)
        cost = _cost(v[rows], w_new[rows], h_new)
        if (cost0 - cost) / max(cost, 1e-12) < _TOLERANCE:
            break
        w, h, cost0 = w_new, h_new, cost
    return w, h


def fit_cnmf(
    hsi_lr: np.ndarray, ms_lr: np.ndarray, ms_names: list[str], *,
    n_endmembers: int = CNMF_ENDMEMBERS, iterations: int = CNMF_ITERATIONS,
    block_iterations: int = BLOCK_ITERATIONS, seed: int = 0,
) -> CnmfFit:
    """Step 1 on co-located 60 m pixels: hsi_lr (B, h, w), ms_lr (K, h, w), NaN = nodata."""
    hsi_lr, ms_lr = np.asarray(hsi_lr), np.asarray(ms_lr)
    if hsi_lr.ndim != 3 or ms_lr.ndim != 3 or hsi_lr.shape[1:] != ms_lr.shape[1:]:
        raise ValueError("hsi_lr and ms_lr must be (bands, rows, cols) on the same grid")
    if len(ms_names) != ms_lr.shape[0]:
        raise ValueError("one name per Sentinel-2 band is required")
    if iterations < 1 or block_iterations < 1 or n_endmembers < 2:
        raise ValueError("iterations >= 1 and n_endmembers >= 2 are required")
    bands, rows, cols = hsi_lr.shape
    k_ms = ms_lr.shape[0]
    hs = hsi_lr.reshape(bands, -1).astype("float64")
    ms = ms_lr.reshape(k_ms, -1).astype("float64")
    valid_h = np.isfinite(hs).all(0)
    valid = valid_h & np.isfinite(ms).all(0)
    n_valid = int(valid.sum())
    if n_valid < max(4 * n_endmembers, 100):   # VCA needs m pixels; the response is bounded
        raise ValueError(f"CNMF : trop peu de pixels clairs communs à 60 m ({n_valid})")
    hs_valid = np.maximum(hs[:, valid_h], 0.0)

    response, offset, response_error = estimate_response(
        np.maximum(hs[:, valid], 0.0), np.maximum(ms[:, valid], 0.0), seed=seed)
    ms_level = float(np.mean(np.maximum(ms[:, valid] - offset[:, None], 0.0)))
    # Sum-to-one weight: the reference implementation's formula (sqrt of the mean MS level).
    delta = 2.0 * np.sqrt(ms_level / 0.7455) / k_ms ** 3

    m = int(min(n_endmembers, bands, hs_valid.shape[1]))
    endmembers, _ = vca(hs_valid, m, seed=seed)
    w = np.vstack([np.maximum(endmembers, _EPS), np.full((1, m), delta)])
    v = np.vstack([hs_valid, np.full((1, hs_valid.shape[1]), delta)])
    h = np.full((m, hs_valid.shape[1]), 1.0 / m)

    # Abundances alone (endmembers fixed at the VCA spectra), then both alternately.
    wtv, gram = w.T @ v, w.T @ w
    cost0 = None
    for q in range(3 * iterations):
        h_new = h * (wtv / np.maximum(gram @ h, _EPS))
        if q % 10 == 9 or q == 3 * iterations - 1:   # cost every 10 steps: cheaper, same stop
            cost = _cost(hs_valid, w[:bands], h_new)
            if cost0 is not None and (cost0 - cost) / max(cost, 1e-12) < _TOLERANCE:
                break
            cost0 = cost
        h = h_new
    cost0 = _cost(hs_valid, w[:bands], h)
    for _ in range(iterations):
        w_new = _update_w(w, v, h, slice(0, bands))
        h_new = _update_h(w_new, v, h)
        cost = _cost(hs_valid, w_new[:bands], h_new)
        if (cost0 - cost) / max(cost, 1e-12) < _TOLERANCE:
            break
        w, h, cost0 = w_new, h_new, cost

    endmembers = w[:bands]
    abundance = np.full((m, rows * cols), np.nan, dtype="float32")
    abundance[:, valid_h] = h
    ms_endmembers = np.vstack([response @ endmembers, np.full((1, m), delta)])
    return CnmfFit(
        endmembers=endmembers.astype("float32"),
        abundance_lr=abundance.reshape(m, rows, cols),
        ms_endmembers=ms_endmembers.astype("float32"), ms_offset=offset.astype("float32"),
        delta=float(delta), iterations=int(iterations), block_iterations=int(block_iterations),
        fit_pixels=n_valid,
        hsi_fit_rmse=float(np.sqrt(np.mean((hs_valid - endmembers @ h) ** 2))),
        response_rel_error=response_error, ms_names=list(ms_names),
    )


def refine_endmembers(fit: CnmfFit, hsi_lr: np.ndarray, abundance_mean: np.ndarray) -> CnmfFit:
    """Step 3: refit the EMIT endmember spectra on the 60 m mean of the 10 m abundances.

    hsi_lr (B, h, w): the 60 m EMIT; abundance_mean (m, h, w): the 10 m abundances averaged over
    each 60 m pixel (NaN where not covered). The fused cube is then E' x (10 m abundances).
    """
    bands, m = fit.endmembers.shape
    y = np.asarray(hsi_lr, dtype="float64").reshape(bands, -1)
    h = np.asarray(abundance_mean, dtype="float64").reshape(m, -1)
    keep = np.isfinite(y).all(0) & np.isfinite(h).all(0)
    n = int(keep.sum())
    if n < 4 * m:
        return fit
    v = np.vstack([np.maximum(y[:, keep], 0.0), np.full((1, n), fit.delta)])
    w = np.vstack([fit.endmembers.astype("float64"), np.full((1, m), fit.delta)])
    w, _ = _refine(v, w, np.maximum(h[:, keep], _EPS), slice(0, bands), fit.iterations)
    return replace(fit, endmembers=w[:bands].astype("float32"), refined_pixels=n)


@dataclass
class CnmfBlock:
    """Device copies of the fit, built once and shared by every block."""

    xp: ModuleType
    endmembers: object      # (B, m)
    ms_endmembers: object   # (K + 1, m)
    gram: object            # (m, m)
    ms_offset: object       # (K, 1)
    delta: float
    iterations: int


def prepare_blocks(fit: CnmfFit, xp: ModuleType = np) -> CnmfBlock:
    w = xp.asarray(fit.ms_endmembers, dtype=xp.float32)
    return CnmfBlock(
        xp=xp, endmembers=xp.asarray(fit.endmembers, dtype=xp.float32), ms_endmembers=w,
        gram=w.T @ w, ms_offset=xp.asarray(fit.ms_offset, dtype=xp.float32)[:, None],
        delta=fit.delta, iterations=fit.block_iterations,
    )


def block_abundances(prepared: CnmfBlock, ms_hr, abundance_init, *, threads: int = 1):
    """10 m abundances of one block with the (fixed) Sentinel-2 endmembers.

    ms_hr (K, rows, cols): Sentinel-2; abundance_init (m, rows, cols): the 60 m abundances sampled
    at the 10 m pixels (start of the iterations). Every pixel is solved independently, so the
    result does not depend on the block layout (nor, on CPU, on the chunks solved by ``threads``).
    Returns (m, rows, cols) float32 and a (rows, cols) mask of the pixels where Sentinel-2 was
    usable (elsewhere the caller keeps the upsampled EMIT).
    """
    xp = prepared.xp
    k_ms, rows, cols = ms_hr.shape
    m = abundance_init.shape[0]
    n = rows * cols
    v = xp.asarray(ms_hr, dtype=xp.float32).reshape(k_ms, n) - prepared.ms_offset
    usable = xp.isfinite(v).all(axis=0)
    v = xp.where(usable, xp.maximum(v, 0.0), 0.0)
    v = xp.concatenate([v, xp.full((1, n), prepared.delta, dtype=xp.float32)])
    h = xp.asarray(abundance_init, dtype=xp.float32).reshape(m, n)
    h = xp.where(xp.isfinite(h).all(axis=0), xp.maximum(h, _EPS), 1.0 / m).astype(xp.float32)
    wtv = prepared.ms_endmembers.T @ v
    if xp is np:
        def solve(start: int) -> None:
            part = slice(start, start + _CHUNK_PIXELS)
            h_part, wtv_part = h[:, part].copy(), wtv[:, part].copy()
            for _ in range(prepared.iterations):
                h_part *= wtv_part / np.maximum(prepared.gram @ h_part, _EPS)
            h[:, part] = h_part

        # One BLAS thread per worker: nested BLAS threads would compete for the same cores.
        with threadpool_limits(1, "blas"), ThreadPoolExecutor(max(1, threads)) as pool:
            list(pool.map(solve, range(0, n, _CHUNK_PIXELS)))
    else:
        for _ in range(prepared.iterations):
            h *= wtv / xp.maximum(prepared.gram @ h, _EPS)
    return h.reshape(m, rows, cols), usable.reshape(rows, cols)


def reconstruct(prepared: CnmfBlock, abundances):
    """Fused spectra E x abundances: (m, rows, cols) -> (B, rows, cols) float32."""
    m, rows, cols = abundances.shape
    return (prepared.endmembers @ abundances.reshape(m, rows * cols)).reshape(-1, rows, cols)


def aggregate_to_lr(sums: np.ndarray, counts: np.ndarray, abundances: np.ndarray,
                    lr_row: np.ndarray, lr_col: np.ndarray, valid: np.ndarray) -> None:
    """Add a block's 10 m abundances to the 60 m pixel containing each 10 m pixel centre.

    sums (m, h, w) and counts (h, w) are accumulated in place. lr_row/lr_col (rows, cols) are the
    fractional 60 m coordinates of the block's pixels (the fusion sampling coordinates); valid
    (rows, cols) marks the pixels whose abundances were computed from Sentinel-2.
    """
    m, rows_lr, cols_lr = sums.shape
    r = np.rint(np.asarray(lr_row)).astype(np.int64).ravel()
    c = np.rint(np.asarray(lr_col)).astype(np.int64).ravel()
    a = np.asarray(abundances).reshape(m, -1)
    ok = (np.asarray(valid).ravel() & np.isfinite(a).all(0)
          & (r >= 0) & (r < rows_lr) & (c >= 0) & (c < cols_lr))
    index = r[ok] * cols_lr + c[ok]
    flat = sums.reshape(m, -1)
    for k in range(m):
        flat[k] += np.bincount(index, weights=a[k, ok], minlength=rows_lr * cols_lr)
    counts.reshape(-1)[:] += np.bincount(index, minlength=rows_lr * cols_lr)


def mean_from_sums(sums: np.ndarray, counts: np.ndarray, min_count: int) -> np.ndarray:
    """(m, h, w) mean abundance per 60 m pixel; NaN where fewer than min_count 10 m pixels."""
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = sums / counts[None]
    mean[:, counts < min_count] = np.nan
    return mean.astype("float32")
