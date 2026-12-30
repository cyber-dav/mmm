import numpy as np
import pytensor.tensor as pt
import pytensor.xtensor as ptx
import pytest
from pymc_marketing.mmm.transformers import (
    geometric_adstock,
    hill_function,
    weibull_adstock,
)

from mmm.features.transforms import adstock, geometric_weights, hill, weibull_weights

RNG = np.random.default_rng(0)
X = RNG.gamma(2.0, 1.0, 40)


def x_tensor() -> object:
    return ptx.as_xtensor(pt.as_tensor_variable(X), dims=("date",))


@pytest.mark.parametrize("alpha", [0.0, 0.3, 0.9])
def test_geometric_matches_engine(alpha: float) -> None:
    engine = geometric_adstock(x_tensor(), alpha=alpha, l_max=8, normalize=True, dim="date")
    np.testing.assert_allclose(adstock(X, geometric_weights(alpha, 8)), engine.eval())


@pytest.mark.parametrize(("lam", "k"), [(3.0, 2.5), (1.5, 1.0), (4.0, 0.7)])
def test_weibull_matches_engine(lam: float, k: float) -> None:
    engine = weibull_adstock(x_tensor(), lam=lam, k=k, l_max=8, normalize=True, dim="date")
    np.testing.assert_allclose(adstock(X, weibull_weights(lam, k, 8)), engine.eval(), atol=1e-9)


@pytest.mark.parametrize("slope", [1.0, 2.0])
def test_hill_matches_engine(slope: float) -> None:
    np.testing.assert_allclose(hill(X, 0.8, slope), hill_function(x_tensor(), slope, 0.8).eval())


def test_basic_properties() -> None:
    for weights in (geometric_weights(0.5, 6), weibull_weights(3, 2, 6), weibull_weights(3, 2, 1)):
        assert weights.sum() == pytest.approx(1)
    assert hill(np.array([0.0, 2.0]), 2.0, 1.5).tolist() == [0.0, 0.5]


def test_weibull_weights_are_finite_when_every_density_underflows() -> None:
    weights = weibull_weights(lam=0.05, k=6.0, l_max=8)

    assert np.isfinite(weights).all()
    assert weights.sum() == pytest.approx(1)
