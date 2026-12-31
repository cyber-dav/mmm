"""Budget logic with known curves, so the best split can be checked by hand."""

from typing import cast

import numpy as np
import pandas as pd
import pytest

from mmm.config import ClientConfig, ExperimentConfig
from mmm.features.transforms import Array
from mmm.models.base import BaseMMM
from mmm.optimization.budget import Limits, compare, optimize, unproven, usual_plan


class Curves:
    """Hill curves whose effect varies between draws."""

    def __init__(
        self, effect: list[float], kappa: list[float], slope: float = 1, doubt: float = 0.05
    ) -> None:
        self.effect, self.kappa, self.slope = np.array(effect), np.array(kappa), slope
        self.doubt = doubt
        names = list("abc")[: len(effect)]
        self.spend = pd.DataFrame(100.0, index=range(60), columns=names)
        self.spend.iloc[10] = 400.0

    def training_spend(self) -> pd.DataFrame:
        return self.spend

    def steady_draws(self, spend: Array) -> Array:
        rng = np.random.default_rng(0)
        noise = np.exp(rng.normal(0, self.doubt, (400, 1, len(self.effect))))
        powered = spend**self.slope
        return np.asarray(
            noise * self.effect * powered / (powered + self.kappa**self.slope), dtype=float
        )


def model(*args: object, **kwargs: object) -> BaseMMM:
    return cast(BaseMMM, Curves(*args, **kwargs))  # type: ignore[arg-type]


FREE = {name: Limits(0, 400) for name in "abc"}


def new_plan(result: object) -> pd.Series:
    return result.channels.set_index("canal")["gasto_nuevo"]  # type: ignore[attr-defined, no-any-return]


def test_best_split_equalises_the_next_euro() -> None:
    result = optimize(model([1000, 500, 300], [100, 100, 100]), 300, FREE)
    plan = new_plan(result)
    returns = np.array([1000, 500, 300]) * 100 / (plan.to_numpy() + 100) ** 2

    assert plan.sum() == pytest.approx(300)
    assert returns.max() / returns.min() < 1.02
    assert result.verdict == "recomendado"
    assert result.gain[1] > 0


def test_s_curves_concentrate_the_money_instead_of_splitting_it() -> None:
    # Two identical channels that need 150 to start working: one at full power wins.
    result = optimize(
        model([1000, 1000], [150, 150], slope=4), 200, {k: Limits(0, 400) for k in "ab"}
    )

    assert sorted(new_plan(result)) == pytest.approx([0, 200])


def test_limits_are_respected() -> None:
    limits = {"a": Limits(maximum=120), "b": Limits.fixed(37), "c": Limits(0, 400)}
    plan = new_plan(optimize(model([1000, 500, 300], [100, 100, 100]), 300, limits))

    assert plan["a"] == pytest.approx(120)
    assert plan["b"] == 37
    assert plan.sum() == pytest.approx(300)


def test_without_limits_moves_are_moderate() -> None:
    plan = new_plan(optimize(model([1000, 100, 100], [100, 100, 100]), 300))

    assert plan.tolist() == pytest.approx([150, 75, 75], abs=1)


@pytest.mark.parametrize(
    ("budget", "limits", "message"),
    [
        (0, {}, "mayor que cero"),
        (300, {"a": Limits.fixed(500)}, "mínimos suman"),
        (300, {k: Limits(maximum=50) for k in "abc"}, "máximos solo"),
        (300, {"x": Limits(1, 2)}, "no existen"),
        (300, {"a": Limits(100, 50)}, "imposibles"),
    ],
)
def test_impossible_requests_are_explained(
    budget: float, limits: dict[str, Limits], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        optimize(model([1000, 500, 300], [100, 100, 100]), budget, limits)


def test_doubtful_gain_is_not_recommended() -> None:
    result = optimize(model([1000, 900, 950], [100, 100, 100], doubt=0.8), 300, FREE)

    assert result.verdict == "no concluyente"
    assert result.gain[1] < 0 < result.gain[2]
    assert "incluye el cero" in result.reasons[0]


def test_blockers_win_over_a_clear_gain() -> None:
    result = optimize(
        model([1000, 500, 300], [100, 100, 100]), 300, FREE, blockers=["Poco histórico"]
    )

    assert result.verdict == "bloqueado"
    assert result.reasons == ["Poco histórico"]


def test_what_if_compares_any_two_plans() -> None:
    fitted = model([1000, 500, 300], [100, 100, 100], doubt=0)
    usual = usual_plan(fitted)
    more = pd.Series({"c": 100.0, "a": 500.0, "b": 100.0})  # any order

    result = compare(fitted, more, usual)

    assert result.gain[0] == pytest.approx(1000 * 500 / 600 - 500)
    assert result.probability == 1
    assert "nunca visto en a" in result.reasons[0]
    with pytest.raises(ValueError, match="cada canal"):
        compare(fitted, more.drop("a"), usual)
    with pytest.raises(ValueError, match="cero o más"):
        compare(fitted, more * -1, usual)


def test_no_recent_spend_is_an_error() -> None:
    curves = Curves([1000, 500], [100, 100])
    curves.spend.iloc[-13:] = 0
    with pytest.raises(ValueError, match="reciente"):
        usual_plan(cast(BaseMMM, curves))


def test_a_plan_that_surely_sells_less_is_advised_against() -> None:
    fitted = model([1000, 500], [100, 100])
    usual = usual_plan(fitted)
    result = compare(fitted, usual * 0.2, usual)

    assert result.gain[2] < 0
    assert result.verdict == "desaconsejado"
    assert compare(fitted, usual * 0.2, usual, ["poco histórico"]).verdict == "bloqueado"


def test_brand_search_is_not_raised_without_an_experiment() -> None:
    best = model([300, 1000], [100, 100])
    free = new_plan(optimize(best, 200))
    held = optimize(best, 200, held=["b"])

    assert free["b"] > 101
    assert new_plan(held)["b"] <= 100 + 1e-6
    assert "experimento" in held.reasons[-1]

    channels = [{"name": "meta_ads"}, {"name": "google_marca"}]
    config = ClientConfig.model_validate({"client": "a", "channels": channels})
    test = ExperimentConfig(
        channel="google_marca", spend=10, spend_change=-10, sales_change=-5, sales_error=1
    )
    assert unproven(config) == ["google_marca"]
    assert unproven(config.model_copy(update={"experiments": [test]})) == []
