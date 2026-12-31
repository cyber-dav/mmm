"""Advice by channel: small balanced steps, and doubts said as doubts."""

from typing import Any

import numpy as np
import pandas as pd
import pytest

from mmm.optimization.advice import FIRST_STEP, Advice, build_advice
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
    assert [c.action for c in given.channels] == ["probar", "probar", "probar"]
    assert {c.certainty for c in given.channels} == {"probable"}
    assert sum(c.step for c in given.channels) == pytest.approx(sum(USUAL))
    assert sum(c.target for c in given.channels) == pytest.approx(sum(USUAL))
    assert all(abs(c.step / c.usual - 1) <= FIRST_STEP + 1e-9 for c in given.channels)


def test_only_an_experiment_makes_it_clear() -> None:
    given = build_advice(plan([1500, 400, 100]), draws(3, 1, 1), NAMES, {"meta_ads"})
    assert [c.certainty for c in given.channels] == ["clara", "probable", "probable"]
    assert [c.action for c in given.channels] == ["subir", "probar", "probar"]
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


def test_a_channel_without_enough_data_never_moves() -> None:
    given = build_advice(plan([1500, 400, 100]), draws(3, 1, 1), NAMES, set(), weak=["tiktok"])
    tiktok = given.channels[2]
    assert (tiktok.action, tiktok.certainty, tiktok.weak) == ("probar", "dudosa", True)
    assert tiktok.step == tiktok.usual
    assert sum(c.step for c in given.channels) == pytest.approx(sum(USUAL))


def profit(pays: list[str], new: list[float], *means: float, **more: Any) -> Advice:
    return build_advice(
        plan(new),
        draws(*means),
        NAMES,
        set(),
        pays=dict(zip(NAMES, pays, strict=True)),
        needed=2.0,
        **more,
    )


def test_money_leaves_what_loses_it_even_if_nobody_else_takes_it() -> None:
    given = profit(["dudoso", "pierde", "pierde"], [1000, 800, 200], 1.9, 1, 1, weak=["tiktok"])
    assert [c.action for c in given.channels] == ["probar", "bajar", "bajar"]
    assert given.total == (pytest.approx(2000), pytest.approx(1800))


def test_nothing_goes_to_a_channel_without_enough_data() -> None:
    given = profit(["gana"] * 3, USUAL, 3, 3, 3, weak=["tiktok"])
    assert [c.action for c in given.channels] == ["probar"] * 3
    assert [c.step for c in given.channels] == pytest.approx([1200, 960, 200])


def test_a_raise_is_a_test_and_a_doubtful_one_only_uses_freed_money() -> None:
    given = profit(["dudoso", "pierde", "gana"], [1500, 400, 200], 2.1, 1, 3)
    assert [c.action for c in given.channels] == ["probar", "bajar", "probar"]
    assert [c.step for c in given.channels] == pytest.approx([1160, 640, 240])


def test_held_and_never_seen_spend_limit_the_raise() -> None:
    top = np.array([1050.0, 800.0, 200.0])
    given = profit(["gana"] * 3, USUAL, 3, 3, 3, held=["google_ads"], highest=top)
    assert [c.step for c in given.channels] == pytest.approx([1000, 800, 200])
    assert [c.action for c in given.channels] == ["mantener"] * 3
