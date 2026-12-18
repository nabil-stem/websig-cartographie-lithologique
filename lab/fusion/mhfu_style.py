"""Small CPU fusion experiment inspired by MHFu-former, NOT a paper reproduction.

Paper: Wang et al. (2025), https://doi.org/10.1016/j.jag.2025.104843.
Two shallow convolutional encoders, one windowed spatial/channel cross-attention
block and a residual decoder replace the paper's multiscale extraction, Swin and
convolutional branches, and spatial-spectral fusion attention. Channel tokens are
learned spectral mixtures, not individual wavelengths. No pretrained weights.
Training is scene-specific reduced-resolution Wald self-supervision: the observed
HSI is the target, both observed inputs are degraded once more with protocol.degrade.
The benchmark reference is never read. This training recipe is our simplification.
"""

from __future__ import annotations

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from fusion.protocol import WaldPair, crop_to_ratio, degrade

STEPS = 300
BATCH = 4
PATCH = 16
WIDTH = 24
WINDOW = 4
TILE = 64
HALO = 8  # two convolutions plus a window; multiple of WINDOW keeps the same grid
SEED = 0


class CompactFusion(nn.Module):
    """HSI queries attend to MSI keys/values along spatial and latent spectral axes."""

    def __init__(self, bands: int, ms_bands: int):
        super().__init__()
        self.hsi = nn.Sequential(nn.Conv2d(bands, WIDTH, 3, padding=1), nn.GELU())
        self.msi = nn.Sequential(nn.Conv2d(ms_bands, WIDTH, 3, padding=1), nn.GELU())
        self.position = nn.Parameter(torch.zeros(1, WINDOW**2, WIDTH))
        self.hnorm = nn.LayerNorm(WIDTH)
        self.mnorm = nn.LayerNorm(WIDTH)
        self.spatial = nn.MultiheadAttention(WIDTH, 2, batch_first=True)
        self.spectral = nn.MultiheadAttention(WINDOW**2, 2, batch_first=True)
        self.ffn = nn.Sequential(nn.LayerNorm(WIDTH), nn.Linear(WIDTH, 2 * WIDTH),
                                 nn.GELU(), nn.Linear(2 * WIDTH, WIDTH))
        self.decode = nn.Conv2d(WIDTH, bands, 3, padding=1)
        nn.init.zeros_(self.decode.weight)
        nn.init.zeros_(self.decode.bias)

    @staticmethod
    def windows(x: torch.Tensor) -> torch.Tensor:
        n, c, h, w = x.shape
        return (x.reshape(n, c, h // WINDOW, WINDOW, w // WINDOW, WINDOW)
                .permute(0, 2, 4, 3, 5, 1).reshape(-1, WINDOW**2, c))

    def forward(self, baseline: torch.Tensor, msi: torch.Tensor) -> torch.Tensor:
        n, _, h, w = baseline.shape
        padding = (0, (-w) % WINDOW, 0, (-h) % WINDOW)
        hs = F.pad(self.hsi(baseline), padding, mode="replicate")
        ms = F.pad(self.msi(msi), padding, mode="replicate")
        hp, wp = hs.shape[-2:]
        hs, ms = self.windows(hs), self.windows(ms)
        q, kv = self.hnorm(hs), self.mnorm(ms)
        spatial = self.spatial(q + self.position, kv + self.position, kv,
                               need_weights=False)[0]
        # Transpose: each learned spectral channel becomes a token of 4 x 4 samples.
        spectral = self.spectral(q.transpose(1, 2), kv.transpose(1, 2), kv.transpose(1, 2),
                                 need_weights=False)[0].transpose(1, 2)
        fused = hs + spatial + spectral
        fused = fused + self.ffn(fused)
        features = (fused.reshape(n, hp // WINDOW, wp // WINDOW, WINDOW, WINDOW, WIDTH)
                    .permute(0, 5, 1, 3, 2, 4).reshape(n, WIDTH, hp, wp))
        return baseline + self.decode(features[..., :h, :w])


def _tensor(cube: np.ndarray, scale: float) -> torch.Tensor:
    return torch.from_numpy(np.ascontiguousarray(cube.transpose(2, 0, 1) / scale,
                                                 dtype=np.float32)).unsqueeze(0)


def training_data(pair: WaldPair) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return twice-degraded HSI, reduced MSI, and observed HSI target (no HR truth)."""
    target = crop_to_ratio(pair.hsi_lr, pair.ratio)
    h, w = target.shape[:2]
    msi = degrade(pair.msi_hr, pair.ratio, pair.sigma)[:h, :w]
    return degrade(target, pair.ratio, pair.sigma), msi, target


def _fit_predict(pair: WaldPair, steps: int) -> np.ndarray:
    low, ms, target = training_data(pair)
    scale = max(float(np.sqrt(np.mean(pair.hsi_lr**2))), 1e-6)
    y, m = _tensor(target, scale), _tensor(ms, scale)
    base = F.interpolate(_tensor(low, scale), size=y.shape[-2:], mode="bilinear",
                         align_corners=False)
    model = CompactFusion(target.shape[-1], ms.shape[-1])
    optimizer = torch.optim.AdamW(model.parameters(), lr=2e-3, weight_decay=1e-4)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(steps, 1))
    rng = np.random.default_rng(SEED)
    ph, pw = min(PATCH, y.shape[-2]), min(PATCH, y.shape[-1])
    model.train()
    for _ in range(steps):
        coords = [(int(rng.integers(y.shape[-2] - ph + 1)),
                   int(rng.integers(y.shape[-1] - pw + 1))) for _ in range(BATCH)]
        b, x, truth = [torch.cat([t[..., r:r + ph, c:c + pw] for r, c in coords])
                       for t in (base, m, y)]
        optimizer.zero_grad(set_to_none=True)
        prediction = model(b, x)
        loss = F.mse_loss(prediction, truth)
        loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        schedule.step()

    h, w = pair.msi_hr.shape[:2]
    base = F.interpolate(_tensor(pair.hsi_lr, scale), size=(h, w), mode="bilinear",
                         align_corners=False)
    m = _tensor(pair.msi_hr, scale)
    out = np.empty((h, w, target.shape[-1]), dtype=np.float64)
    model.eval()
    with torch.inference_mode():
        for r in range(0, h, TILE):
            for c in range(0, w, TILE):
                r0, c0 = max(0, r - HALO), max(0, c - HALO)
                r1, c1 = min(h, r + TILE + HALO), min(w, c + TILE + HALO)
                pred = model(base[..., r0:r1, c0:c1], m[..., r0:r1, c0:c1])
                nr, nc = min(TILE, h - r), min(TILE, w - c)
                values = pred[0, :, r - r0:r - r0 + nr, c - c0:c - c0 + nc]
                out[r:r + nr, c:c + nc] = values.permute(1, 2, 0).numpy() * scale
    return out


def fuse(pair: WaldPair, *, steps: int = STEPS) -> np.ndarray:
    """Fit from the observed pair, then predict HR HSI; CPU, fixed seed and budget.

    Restore caller RNG/thread settings; torch is imported only when this optional
    method is requested by methods.py. No clipping or reference-based selection.
    """
    if steps < 0:
        raise ValueError("steps must be non-negative")
    threads = torch.get_num_threads()
    try:
        torch.set_num_threads(min(4, threads))
        with torch.random.fork_rng(devices=[]):
            torch.manual_seed(SEED)
            return _fit_predict(pair, steps)
    finally:
        torch.set_num_threads(threads)
