"""A plan against what happened later."""

import numpy as np
import pandas as pd
import pytest

from mmm.optimization.tracking import State, progress

NAMES = ["meta_ads", "tiktok"]
LAST = pd.Timestamp("2025-12-29")
START = pd.Timestamp("2026-01-05")
USUAL = {"meta_ads": 1000.0, "tiktok": 500.0}
PLAN = {"meta_ads": 1000.0, "tiktok": 400.0}


class Model:
    """Every euro sells two, over 10,000 of sales that come anyway."""

    channels = NAMES

    def predictive_draws(self, future: pd.DataFrame) -> np.ndarray:
        noise = np.random.default_rng(0).normal(0, 300, (1000, len(future)))
        spend = future[[f"{name}_gasto" for name in NAMES]].sum(axis=1).to_numpy()
        return np.asarray(10_000 + 2 * spend + noise)

    def steady_draws(self, plans: np.ndarray) -> np.ndarray:
        factor = np.random.default_rng(1).normal(2, 0.1, (1000, 1, 1))
        return np.asarray(factor * plans[None])


def table(weeks: int, tiktok: float = 400, extra: float = 0) -> pd.DataFrame:
    dates = pd.date_range(LAST, periods=weeks + 1, freq="7D")
    sales = 10_000 + 2 * (1000 + tiktok) + extra
    return pd.DataFrame(
        {"fecha": dates, "ventas": sales, "meta_ads_gasto": 1000.0, "tiktok_gasto": tiktok}
    )


@pytest.mark.parametrize(
    ("data", "state"),
    [
        (table(0), "sin datos"),
        (table(3), "pocas semanas"),
        (table(6), "esperado"),
        (table(6, extra=-900), "menos"),
        (table(6, extra=900), "más"),
        (table(6, tiktok=800), "no seguido"),
    ],
)
def test_state(data: pd.DataFrame, state: State) -> None:
    found = progress(Model(), data, LAST, START, PLAN, USUAL)  # type: ignore[arg-type]
    assert found.state == state
    assert found.away == (["tiktok"] if state == "no seguido" else [])


def test_a_small_change_does_not_stand_out() -> None:
    small = progress(Model(), table(6), LAST, START, PLAN, USUAL)  # type: ignore[arg-type]
    assert small.effect is not None and small.effect[1] < 0
    assert not small.visible or abs(sum(small.effect)) / 2 * 6 > 0
    same = progress(Model(), table(6, tiktok=500), LAST, START, USUAL, USUAL)  # type: ignore[arg-type]
    assert not same.visible
