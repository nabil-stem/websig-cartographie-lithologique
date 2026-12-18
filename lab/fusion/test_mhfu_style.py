"""Check self-supervision isolation, CPU training, and residual fusion contracts."""

from dataclasses import replace

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from fusion.methods import bilinear  # noqa: E402
from fusion.mhfu_style import CompactFusion, fuse, training_data  # noqa: E402
from fusion.protocol import degrade, simulate  # noqa: E402


@pytest.fixture
def pair():
    rng = np.random.default_rng(14)
    cube = 0.2 + rng.random((36, 42, 12)) * 0.3
    return simulate("small", cube, np.linspace(400, 2500, 12), ratio=2)


@pytest.mark.parametrize("blur", ["gaussian", "box"])
def test_training_degrades_only_observations(pair, blur):
    p = replace(pair, sigma=None if blur == "box" else pair.sigma, reference=None)
    low, ms, target = training_data(p)
    np.testing.assert_array_equal(target, p.hsi_lr[:, :20])
    np.testing.assert_allclose(low, degrade(target, p.ratio, p.sigma))
    np.testing.assert_allclose(ms, degrade(p.msi_hr, p.ratio, p.sigma)[:, :20])


def test_zero_steps_is_bilinear_with_odd_sizes(pair):
    fused = fuse(replace(pair, reference=None), steps=0)
    assert fused.shape == pair.reference.shape
    assert fused.dtype == np.float64
    np.testing.assert_allclose(fused, bilinear(pair), atol=2e-7)


def test_training_is_reference_independent_reproducible_and_restores_state(pair):
    state = torch.get_rng_state().clone()
    threads = torch.get_num_threads()
    first = fuse(pair, steps=8)
    second = fuse(replace(pair, reference=None), steps=8)
    np.testing.assert_array_equal(first, second)
    assert np.isfinite(first).all()
    assert not np.allclose(first, bilinear(pair), atol=1e-5)
    assert torch.equal(state, torch.get_rng_state())
    assert torch.get_num_threads() == threads


def test_both_cross_attention_branches_receive_training_gradients():
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(3)
        model = CompactFusion(12, 3)
        # The residual decoder starts at zero; open it to check both fusion paths.
        torch.nn.init.normal_(model.decode.weight, std=0.01)
        model(torch.rand(2, 12, 7, 9), torch.rand(2, 3, 7, 9)).square().mean().backward()
        for branch in (model.hsi[0], model.msi[0], model.spatial, model.spectral):
            assert all(p.grad is not None and torch.isfinite(p.grad).all()
                       for p in branch.parameters())
            assert sum(p.grad.abs().sum().item() for p in branch.parameters()) > 0
