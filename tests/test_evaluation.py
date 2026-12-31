"""Evaluation logic, with an instant fake model whose errors are chosen by each test."""

from pathlib import Path
from typing import Any, Self

import numpy as np
import pandas as pd
import pytest

from mmm.config import ClientConfig, ControlConfig, ReviewConfig
from mmm.evaluation.backtest import backtest, backtest_check
from mmm.evaluation.checks import (
    fit_check,
    passes,
    plausibility_checks,
    sampling_checks,
)
from mmm.evaluation.metrics import mape, r2, wmape
from mmm.evaluation.recovery import recovery, recovery_failures
from mmm.evaluation.sensitivity import alternatives, sensitivity, sensitivity_check
from mmm.models.base import Array, BaseMMM
from mmm.synthetic import SyntheticData, generate


class FakeModel(BaseMMM):
    """Knows the truth and distorts it by a factor for each channel."""

    def __init__(
        self,
        shop: SyntheticData,
        factors: dict[str, float] | None = None,
        quality: dict[str, float] | None = None,
        promotion: float = 5000,
    ) -> None:
        self.shop = shop
        self.factors = factors or {}
        self.quality = quality or {"rhat": 1.0, "ess": 1000, "divergences": 0}
        self.promotion = promotion

    def _factor(self, channel: str) -> Array:
        return self.factors.get(channel, 1.0) * np.linspace(0.9, 1.1, 101)

    def fit(self, table: pd.DataFrame) -> Self:
        self.trained = len(table)
        return self

    def _around(self, sales: pd.Series) -> pd.DataFrame:
        return pd.DataFrame({"media": sales * 1.1, "minimo": sales * 0.9, "maximo": sales * 1.3})

    def predict(self, future: pd.DataFrame, level: float = 0.9) -> pd.DataFrame:
        return self._around(future["ventas"])

    def fitted_values(self, level: float = 0.9) -> pd.DataFrame:
        return self._around(self.shop.table["ventas"])

    def sampling_quality(self) -> dict[str, float]:
        return self.quality

    def control_draws(self) -> dict[str, Array]:
        return {"promocion": np.full(101, self.promotion)}

    def control_effects(self, level: float = 0.9) -> pd.DataFrame:
        value = self.promotion
        row = {"variable": "promocion", "media": value, "minimo": value - 1, "maximo": value + 1}
        return pd.DataFrame([row])

    def media_draws(self, spend: pd.DataFrame | None = None) -> Array:
        truth = [self.shop.contributions[c.name].to_numpy() for c in self.shop.channels]
        factors = np.stack([self._factor(c.name) for c in self.shop.channels], axis=1)
        return np.asarray(factors[:, None, :] * np.stack(truth, axis=1)[None], dtype=float)

    def steady_draws(self, spend: Array) -> Array:
        raise NotImplementedError

    def training_spend(self) -> pd.DataFrame:
        raise NotImplementedError

    def contributions(self, level: float = 0.9) -> pd.DataFrame:
        total = self.media_draws().mean(axis=0).sum(axis=0)
        names = [c.name for c in self.shop.channels]
        share = total / self.shop.table["ventas"].sum()
        return pd.DataFrame(
            {"canal": names, "media": total, "minimo": total * 0.9, "porcentaje": share}
        )

    def roas_draws(self, increase: float = 0.01) -> tuple[Array, Array]:
        names = [c.name for c in self.shop.channels]
        factors = np.stack([self._factor(name) for name in names], axis=1)
        average = np.array([self.shop.roas[name] for name in names])
        marginal = np.array([self.shop.marginal_roas[name] for name in names])
        return factors * average, factors * marginal

    def roas(self, level: float = 0.9) -> pd.DataFrame:
        average, marginal = self.roas_draws()
        names = [c.name for c in self.shop.channels]
        return pd.DataFrame(
            {"canal": names, "roas": average.mean(0), "roas_marginal": marginal.mean(0)}
        )

    def response_curves(self, multipliers: Array | None = None, level: float = 0.9) -> pd.DataFrame:
        assert multipliers is not None
        rows = []
        for c in self.shop.channels:
            amounts = multipliers * self.shop.table[f"{c.name}_gasto"].mean()
            x = amounts / self.shop.max_spend[c.name]
            sales = self._factor(c.name).mean() * c.effect * x / (x + c.kappa)
            rows += [(c.name, a, s) for a, s in zip(amounts, sales, strict=True)]
        return pd.DataFrame(rows, columns=["canal", "gasto", "ventas"])

    def save(self, folder: Path) -> None:
        raise NotImplementedError

    @classmethod
    def load(cls, folder: Path) -> Self:
        raise NotImplementedError


@pytest.fixture(scope="module")
def shop() -> SyntheticData:
    return generate("base")


def statuses(checks: list[Any]) -> dict[str, str]:
    return {check.name: check.status for check in checks}


def test_error_measures() -> None:
    actual, predicted = np.array([100.0, 0.0, 300.0]), np.array([110.0, 10.0, 270.0])

    assert mape(actual, predicted) == pytest.approx(0.1)
    assert wmape(actual, predicted) == pytest.approx(50 / 400)
    assert r2(actual, actual) == 1
    assert r2(actual, np.full(3, actual.mean())) == pytest.approx(0)


@pytest.mark.parametrize(
    ("quality", "failed"),
    [
        ({"rhat": 1.0, "ess": 1000, "divergences": 0}, None),
        ({"rhat": 1.01, "ess": 1000, "divergences": 0}, "rhat"),
        ({"rhat": 1.0, "ess": 399, "divergences": 0}, "ess"),
        ({"rhat": 1.0, "ess": 1000, "divergences": 1}, "divergences"),
    ],
)
def test_bad_sampling_blocks_the_result(
    shop: SyntheticData, quality: dict[str, float], failed: str | None
) -> None:
    checks = sampling_checks(FakeModel(shop, quality=quality))

    assert [check.name for check in checks if check.status == "fallo"] == (
        [failed] if failed else []
    )
    assert passes(checks) == (failed is None)


def test_too_perfect_a_fit_is_suspicious(shop: SyntheticData) -> None:
    assert fit_check(FakeModel(shop), shop.table).status == "aviso"


def test_implausible_results_warn(shop: SyntheticData) -> None:
    config = shop.config.model_copy(
        update={
            "review": ReviewConfig(max_channel_share=0.1, max_roas=2),
            "controls": [ControlConfig(name="promocion", expected_sign="positive")],
        }
    )
    assert statuses(plausibility_checks(FakeModel(shop), shop.config)) == {"plausibility": "ok"}
    found = statuses(plausibility_checks(FakeModel(shop, promotion=-5000), config))
    assert found == {"channel_share": "aviso", "roas_range": "aviso", "sign": "fallo"}


def test_channel_that_may_sell_nothing_is_flagged(shop: SyntheticData) -> None:
    tiny = FakeModel(shop, factors={"tiktok": 0.1})
    checks = plausibility_checks(tiny, shop.config)
    weak = [check.message for check in checks if check.name == "weak_evidence"]
    assert len(weak) == 1 and weak[0].startswith("TikTok")


def test_backtest_never_trains_with_the_future(shop: SyntheticData) -> None:
    trained: list[FakeModel] = []

    def factory() -> FakeModel:
        trained.append(FakeModel(shop))
        return trained[-1]

    result = backtest(factory, shop.table, horizon=13, folds=3)

    assert [model.trained for model in trained] == [117, 130, 143]
    assert result["wmape"].tolist() == pytest.approx([0.1] * 3)
    assert (result["cobertura_90"] == 1).all()
    assert result["hasta"].iloc[-1] == shop.table["fecha"].iloc[-1]
    with pytest.raises(ValueError, match="poco histórico"):
        backtest(factory, shop.table, horizon=40, folds=2)


def test_backtest_is_judged_against_repeating_last_year() -> None:
    result = pd.DataFrame({"wmape": [0.1], "wmape_repetir": [0.2]})

    assert backtest_check(result, 0.15).status == "ok"
    assert backtest_check(result, 0.05).status == "fallo"
    assert backtest_check(result.assign(wmape_repetir=0.05), 0.15).status == "aviso"


def test_exam_accepts_the_truth_and_rejects_errors(shop: SyntheticData) -> None:
    assert recovery_failures(recovery(FakeModel(shop), shop)) == []

    wrong = recovery_failures(recovery(FakeModel(shop, {"google_ads": 1.5}), shop))
    assert any("google_ads: error del +50%" in reason for reason in wrong)
    assert any("google_ads: la verdad queda fuera" in reason for reason in wrong)
    assert any("google_ads: error del 50% en la curva" in reason for reason in wrong)
    # A small channel is not expected to be accurate, but its range must hold the truth.
    small = recovery_failures(recovery(FakeModel(shop, {"tiktok": 1.5}), shop))
    assert small == ["tiktok: la verdad queda fuera del rango"]


def test_a_conclusion_that_flips_is_a_failure(shop: SyntheticData) -> None:
    reference = FakeModel(shop)

    def stable(config: ClientConfig) -> FakeModel:
        return FakeModel(shop)

    def fragile(config: ClientConfig) -> FakeModel:
        factors = {"meta_ads": 0.1} if config.adstock_window == 4 else {}
        return FakeModel(shop, factors)

    kept = sensitivity(stable, shop.config, shop.table, reference)
    flipped = sensitivity(fragile, shop.config, shop.table, reference)

    assert set(kept["cambio"]) == set(alternatives(shop.config))
    assert sensitivity_check(kept).status == "ok"
    assert sensitivity_check(flipped).status == "fallo"
    assert "arrastre más corto" in sensitivity_check(flipped).message
    assert sensitivity_check(kept.iloc[:0]).status == "aviso"
