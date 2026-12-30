import numpy as np
import pytensor.tensor as pt
import pytensor.xtensor as ptx
import pytest

from mmm.models.adstock import PerChannelAdstock

L_MAX = 6
ALPHA, LAM, K = 0.5, 3.0, 2.5


def impulse_response(kinds: list[str], normalize: bool = True) -> np.ndarray:
    x = np.zeros((10, len(kinds)))
    x[0] = 1.0

    def param(value: float) -> object:
        return ptx.as_xtensor(np.full(len(kinds), value), dims=("channel",))

    out = PerChannelAdstock(kinds=kinds, l_max=L_MAX, normalize=normalize).function(
        ptx.as_xtensor(pt.as_tensor_variable(x), dims=("date", "channel")),
        alpha=param(ALPHA),
        lam=param(LAM),
        k=param(K),
        dim="date",
    )
    return np.asarray(out.transpose("date", "channel").eval())


def expected_geometric() -> np.ndarray:
    weights = ALPHA ** np.arange(L_MAX)
    return weights / weights.sum()


def expected_weibull() -> np.ndarray:
    # Weibull density on periods 1..L_MAX, min-max scaled, written independently.
    t = np.arange(1, L_MAX + 1)
    density = (K / LAM) * (t / LAM) ** (K - 1) * np.exp(-((t / LAM) ** K))
    scaled = (density - density.min()) / (density.max() - density.min())
    return scaled / scaled.sum()


@pytest.mark.parametrize("kinds", [["geometric", "weibull"], ["weibull", "geometric"]])
def test_each_channel_uses_its_own_kernel(kinds: list[str]) -> None:
    out = impulse_response(kinds)
    expected = {"geometric": expected_geometric(), "weibull": expected_weibull()}
    for column, kind in enumerate(kinds):
        np.testing.assert_allclose(out[:L_MAX, column], expected[kind], atol=1e-10)
        np.testing.assert_allclose(out[L_MAX:, column], 0, atol=1e-10)


def test_weibull_peak_is_delayed_and_geometric_is_not() -> None:
    out = impulse_response(["geometric", "weibull"])
    assert out[:, 0].argmax() == 0
    assert out[:, 1].argmax() > 0


def test_round_trip_keeps_kinds() -> None:
    adstock = PerChannelAdstock(kinds=["weibull", "geometric"], l_max=L_MAX)
    assert PerChannelAdstock.from_dict(adstock.to_dict()) == adstock


def test_unused_parameters() -> None:
    adstock = PerChannelAdstock(kinds=["weibull", "geometric"], l_max=L_MAX)
    assert adstock.unused_parameters(["tv", "search"]) == {
        "tv": ["alpha"],
        "search": ["lam", "k"],
    }


def test_invalid_kinds() -> None:
    with pytest.raises(ValueError):
        PerChannelAdstock(kinds=["other"], l_max=L_MAX)
    with pytest.raises(ValueError):
        PerChannelAdstock(kinds=[], l_max=L_MAX)
