"""How much to spend in total, with curves known by hand."""

import json
from typing import cast

import numpy as np
import pandas as pd
import pytest

from mmm.config import ClientConfig
from mmm.features.transforms import Array
from mmm.models.base import BaseMMM
from mmm.optimization.profit import next_euro
from mmm.optimization.total import total_budget
from mmm.pipeline import needs_other_way


class Curves:
    """Two channels that saturate, with sales of ``effect * spend / (spend + 100)``."""

    def __init__(self, effect: float, doubt: float = 0.05) -> None:
        self.effect, self.doubt = effect, doubt
        self.spend = pd.DataFrame(100.0, index=range(60), columns=["a", "b"])
        self.spend.iloc[10] = 400.0

    def training_spend(self) -> pd.DataFrame:
        return self.spend

    def steady_draws(self, spend: Array) -> Array:
        noise = np.exp(np.random.default_rng(0).normal(0, self.doubt, (400, 1, 2)))
        return np.asarray(noise * self.effect * spend / (spend + 100), dtype=float)

    def roas_draws(self) -> tuple[Array, Array]:
        draws = (self.steady_draws(np.full((1, 2), 101)) - self.steady_draws(np.full((1, 2), 100)))[
            :, 0
        ]
        return draws, draws


def model(effect: float, doubt: float = 0.05) -> BaseMMM:
    return cast(BaseMMM, Curves(effect, doubt))


def test_less_is_advised_when_the_last_euros_lose_money() -> None:
    # Each channel earns most where 0.5 * 400 * 100 / (s + 100)^2 = 1, that is, at 41.
    found = total_budget([model(400)], margin=0.5)
    assert found.verdict == "gastar_menos"
    assert found.best == pytest.approx(100)
    assert found.high is not None and found.high < found.usual == 200
    at_best = found.levels.set_index("gasto")["beneficio"]
    assert at_best[found.best] == pytest.approx(0.5 * 2 * 400 / 3 - 100, rel=0.02)


def test_more_is_advised_when_the_next_euros_earn() -> None:
    found = total_budget([model(2000)], margin=0.5)
    assert found.verdict == "gastar_mas"
    assert found.low is not None and found.low > found.usual
    assert (found.plans.max() <= 150 + 1e-6).all()


def test_the_usual_amount_is_kept_when_it_is_the_best() -> None:
    assert total_budget([model(800, doubt=0.01)], margin=0.5).verdict == "mantener"


def test_nothing_is_advised_in_doubt_or_with_blockers() -> None:
    assert total_budget([model(800, doubt=1.0)], margin=0.5).verdict == "no concluyente"
    blocked = total_budget([model(400)], margin=0.5, blockers=["Falta historial"])
    assert blocked.verdict == "bloqueado"
    assert blocked.best is None


def test_two_calculations_must_agree() -> None:
    both = [model(2000), model(400)]
    assert total_budget(both, margin=0.5).verdict == "no concluyente"
    assert set(next_euro(both, 0.5)["resultado"]) == {"dudoso"}
    assert set(next_euro([model(2000), model(1500)], 0.5)["resultado"]) == {"gana"}


def test_channels_that_cannot_be_measured_stay_as_they_are() -> None:
    found = total_budget([model(2000)], margin=0.5, fixed=["a"])
    assert set(found.plans["a"].round(6)) == {100}
    held = total_budget([model(2000)], margin=0.5, held=["a"])
    assert held.plans["a"].max() == pytest.approx(100)


def test_the_advice_can_be_saved() -> None:
    saved = json.loads(json.dumps(total_budget([model(400)], margin=0.5).to_dict()))
    assert saved["verdict"] == "gastar_menos"
    assert len(saved["levels"]) == len(saved["plans"])


@pytest.mark.parametrize(
    ("channels", "shared", "expected"), [(3, False, True), (2, False, False), (3, True, False)]
)
def test_when_to_calculate_twice(channels: int, shared: bool, expected: bool) -> None:
    config = ClientConfig(
        client="x",
        channels=[{"name": f"c{i}"} for i in range(channels)],  # type: ignore[misc]
        demand_unsure=True,
        shared_demand=shared,
    )
    assert needs_other_way(config) is expected
