"""Break-even of the next euro and choice of experiment, with curves known by hand."""

from typing import cast

import numpy as np
import pandas as pd
import pytest

from mmm.features.transforms import Array
from mmm.models.base import BaseMMM
from mmm.optimization.experiments import plan_experiments
from mmm.optimization.profit import break_even, next_euro


class Lines:
    """Channels that always return the same per euro, each with its own doubt."""

    def __init__(self, returns: list[float], doubt: list[float], spend: list[float]) -> None:
        rng = np.random.default_rng(1)
        self.draws = np.array(returns) + rng.normal(size=(2000, len(returns))) * np.array(doubt)
        self.spend = pd.DataFrame([spend] * 60, columns=list("abc")[: len(returns)])

    def training_spend(self) -> pd.DataFrame:
        return self.spend

    def roas_draws(self, increase: float = 0.01) -> tuple[Array, Array]:
        return self.draws, self.draws

    def steady_draws(self, spend: Array) -> Array:
        return np.asarray(self.draws[:, None, :] * spend[None], dtype=float)


def model(*args: list[float]) -> BaseMMM:
    return cast(BaseMMM, Lines(*args))


def test_a_wide_range_is_clear_if_it_is_on_one_side() -> None:
    result = next_euro(model([5, 1, 2.5], [0.8, 0.2, 0.8], [10, 10, 10]), margin=0.4)
    assert result["minimo_rentable"].tolist() == pytest.approx([2.5] * 3)
    assert result["resultado"].tolist() == ["gana", "pierde", "dudoso"]


@pytest.mark.parametrize("margin", [0, -0.1, 40])
def test_impossible_margins_are_rejected(margin: float) -> None:
    with pytest.raises(ValueError, match="margen"):
        break_even(margin)


def test_the_experiment_goes_where_doubt_and_money_are() -> None:
    result = plan_experiments(model([3, 3, 3], [1, 0.1, 1], [100, 100, 10]))
    assert result["canal"].iloc[0] == "a"
    assert set(result["prueba"]) == {"apagar", "subir_y_bajar"}
    assert (result["ancho_despues"] <= result["ancho"] * 1.02).all()


def test_expected_narrowing_matches_the_normal_formula() -> None:
    first = plan_experiments(model([3.0], [1.0], [100.0]), error=1 / 3)
    # Doubt and measuring error have the same size, so the range shrinks by the root of two.
    assert (first["ancho_despues"] / first["ancho"]).iloc[0] == pytest.approx(0.707, abs=0.04)


def test_zones_only_make_the_reading_more_careful() -> None:
    lines = model([5, 5, 2.5], [0.8, 0.8, 0.8], [10, 10, 10])
    zones = {"a": (1.0, 6.0), "b": (3.0, 6.0), "c": (0.5, 2.0)}
    result = next_euro(lines, margin=0.4, zones=zones)
    assert result["resultado"].tolist() == ["dudoso", "gana", "pierde"]
    # A channel that is doubtful or loses money never becomes one that earns it.
    good = next_euro(model([1, 2.5], [0.2, 0.8], [10, 10]), 0.4, {"a": (4, 6), "b": (4, 6)})
    assert good["resultado"].tolist() == ["pierde", "dudoso"]
