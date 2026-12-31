"""Advice by channel: small balanced steps, and doubts said as doubts."""

import numpy as np
import pandas as pd
import pytest

from mmm.optimization.advice import FIRST_STEP, build_advice
from mmm.optimization.budget import Comparison, Verdict

NAMES = ["meta_ads", "google_ads", "tiktok"]
USUAL = [1000.0, 800.0, 200.0]


def plan(new: list[float], verdict: Verdict = "recomendado") -> Comparison:
    rows = pd.DataFrame({"canal": NAMES, "gasto_actual": USUAL, "gasto_nuevo": new})
    return Comparison(rows, (100.0, 10.0, 200.0), 0.97, verdict)


def draws(*means: float, noise: float = 0.05) -> np.ndarray:
    return np.random.default_rng(0).normal(means, noise, size=(2000, len(means)))


def test_first_step_is_small_and_keeps_the_total() -> None:
    given = build_advice(plan([1500, 400, 100]), draws(3, 1, 1), NAMES, set())
    assert [c.action for c in given.channels] == ["subir", "bajar", "bajar"]
    assert {c.certainty for c in given.channels} == {"probable"}
    assert sum(c.step for c in given.channels) == pytest.approx(sum(USUAL))
    assert sum(c.target for c in given.channels) == pytest.approx(sum(USUAL))
    assert all(abs(c.step / c.usual - 1) <= FIRST_STEP + 1e-9 for c in given.channels)


def test_only_an_experiment_makes_it_clear() -> None:
    given = build_advice(plan([1500, 400, 100]), draws(3, 1, 1), NAMES, {"meta_ads"})
    assert [c.certainty for c in given.channels] == ["clara", "probable", "probable"]
    assert given.test != "meta_ads"


def test_doubtful_changes_become_tests() -> None:
    marginal = draws(3, 1, 0)
    marginal[:, 2] = np.random.default_rng(1).normal(2.8, 2, size=len(marginal))
    given = build_advice(plan([1500, 400, 100]), marginal, NAMES, set())
    tiktok = given.channels[2]
    assert (tiktok.action, tiktok.certainty) == ("probar", "dudosa")
    assert tiktok.step == tiktok.target == tiktok.usual
    assert given.channels[0].target == pytest.approx(1400)  # only what Google leaves


def test_nothing_moves_without_a_recommended_plan() -> None:
    given = build_advice(plan([1500, 400, 100], "no concluyente"), draws(3, 1, 1), NAMES, set())
    assert {c.action for c in given.channels} == {"mantener"}
