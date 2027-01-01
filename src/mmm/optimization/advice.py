"""What to do with each channel, how sure it is and which small step comes first.

It only orders what the model already knows: whether the next euro pays for itself, the
best split of the usual budget and how much the data say about each channel. In realistic
synthetic shops "it loses money" was right 41 times out of 43 and "it makes money" 5 out of
9, so money is taken out with the first one, and put in only as a test unless an experiment
backs it.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace
from typing import Literal

import numpy as np

from mmm.evaluation.checks import weak_channels
from mmm.features.transforms import Array
from mmm.models.base import BaseMMM, interval
from mmm.optimization.budget import Comparison, optimize, unproven, usual_plan
from mmm.optimization.experiments import plan_experiments
from mmm.optimization.profit import EARNS, LOSES, break_even, next_euro, pooled
from mmm.runs import Run

Action = Literal["subir", "bajar", "mantener", "probar"]
Certainty = Literal["clara", "probable", "dudosa"]
ZoneSays = Literal["cambia", "coincide"]
# Changes smaller than this share of the usual spend are not worth making.
SMALL = 0.05
# Largest change of a channel in the first step, so that a mistake costs little.
FIRST_STEP = 0.2
PROBABLE, CLEAR = 0.9, 0.95


@dataclass(frozen=True)
class ChannelAdvice:
    """What to do with one channel, in money per period.

    Attributes:
        channel: Name in the configuration.
        action: ``probar`` is a change to make only for some weeks, while sales are watched.
            If ``step`` is the usual spend, there is not even a direction: it needs a test.
        certainty: How sure the direction of the change is. None without a change.
        usual: Current spend.
        step: Spend of the first step.
        target: Spend that the model prefers, to be reached only if sales respond.
        next_euro: Range of the sales that one more euro would bring.
        likely: Best estimate inside that range.
        pays: Whether that euro earns money with the client's margin: ``gana``, ``pierde``
            or ``dudoso``. None if the margin is not known.
        weak: Whether the data are not enough to measure the channel.
        held: Whether it is a channel that is not raised without an experiment.
        zones: Whether comparing zones changed ``pays`` or says the same. None if it adds
            nothing.
    """

    channel: str
    action: Action
    certainty: Certainty | None
    usual: float
    step: float
    target: float
    next_euro: tuple[float, float]
    pays: str | None = None
    weak: bool = False
    held: bool = False
    zones: ZoneSays | None = None
    likely: float | None = None


@dataclass(frozen=True)
class Advice:
    """Advice for every channel.

    Attributes:
        blockers: Reasons not to give any. If there are, ``channels`` is empty.
        channels: What to do with each channel.
        test: Channel where an experiment would settle most money, if there is a doubt.
        test_design: Best way of testing it: ``apagar`` or ``subir_y_bajar``.
        test_width: Width of the range of its next euro, today and expected after the test.
        break_even: Sales that a euro of advertising must bring to pay for itself.
    """

    blockers: list[str]
    channels: list[ChannelAdvice]
    test: str | None = None
    test_design: str | None = None
    test_width: tuple[float, float] | None = None
    break_even: float | None = None

    @property
    def total(self) -> tuple[float, float]:
        """Spend of all the channels, today and after the first step."""
        return sum(c.usual for c in self.channels), sum(c.step for c in self.channels)


def advice(run: Run, model: BaseMMM) -> Advice:
    """Advice of a finished run."""
    if blockers := run.blockers():
        return Advice(blockers, [])
    config = run.config()
    usual = usual_plan(model)
    tested = {experiment.channel for experiment in config.experiments}
    weak, held = set(weak_channels(model)) - tested, unproven(config)
    pays, ways = None, run.ways(model)
    zones: dict[str, ZoneSays] = {}
    if config.margin is not None:
        ranges = run.zone_ranges()
        alone, found = (next_euro(ways, config.margin, known) for known in (None, ranges))
        pays = dict(zip(found["canal"], found["resultado"], strict=True))
        zones = _zones_say(
            dict(zip(alone["canal"], alone["resultado"], strict=True)),
            pays,
            ranges,
            break_even(config.margin),
        )
    given = build_advice(
        optimize(model, float(usual.sum()), held=held, fixed=weak),
        pooled([way.roas_draws()[1] for way in ways]),
        list(usual.index),
        tested,
        weak,
        held,
        pays,
        None if config.margin is None else break_even(config.margin),
        model.training_spend().max().to_numpy(dtype=float),
        zones,
    )
    tests = plan_experiments(model)
    tests = tests[~tests["canal"].isin(tested)]
    if tests.empty:
        return replace(given, test=None)
    best = tests.iloc[0]
    return replace(
        given,
        test=str(best["canal"]),
        test_design=str(best["prueba"]),
        test_width=(float(best["ancho"]), float(best["ancho_despues"])),
    )


def build_advice(
    plan: Comparison,
    marginal: Array,
    names: list[str],
    tested: set[str],
    weak: Collection[str] = (),
    held: Collection[str] = (),
    pays: Mapping[str, str] | None = None,
    needed: float | None = None,
    highest: Array | None = None,
    zones: Mapping[str, ZoneSays] | None = None,
) -> Advice:
    """Turn the best plan into steps.

    Args:
        plan: Best split of the usual budget.
        marginal: Draws of the next euro, with one column per channel.
        names: Channels, in the order of the columns.
        tested: Channels with an experiment.
        weak: Channels that the data cannot measure. Money only leaves them if not even the
            best case pays for itself.
        held: Channels that never get more money without an experiment.
        pays: Whether the next euro of each channel earns money, if the margin is known.
        needed: Sales that a euro must bring to pay for itself, if the margin is known.
        highest: Highest spend seen in each channel, never exceeded.
        zones: What comparing zones added to ``pays``.
    """
    rows = plan.channels.set_index("canal").loc[names]
    usual = rows["gasto_actual"].to_numpy(dtype=float)
    change = rows["gasto_nuevo"].to_numpy(dtype=float) - usual
    small = SMALL * np.maximum(usual, 1e-9)
    fixed = np.array([name in weak for name in names])
    change = np.where((np.abs(change) > small) & ~fixed, change, 0.0)
    if plan.verdict != "recomendado":
        change[:] = 0
    if pays is None or needed is None:
        first, move, doubtful = _swap(change, usual, marginal)
    else:
        first, move, doubtful = _by_profit(
            change, usual, marginal, names, {*held, *weak}, pays, needed
        )
        if highest is not None:
            room = np.maximum(highest - usual, 0)
            first, move = np.minimum(first, room), np.minimum(move, room)

    channels = []
    for j, name in enumerate(names):
        action: Action = "mantener"
        certainty: Certainty | None = None
        if abs(first[j]) > small[j]:
            up, backed = first[j] > 0, name in tested
            # Taking money out of what loses it is safe. Anything else is a test.
            certain = backed or (not up and pays is not None)
            action = ("subir" if up else "bajar") if certain else "probar"
            certainty = "clara" if backed else "probable"
        elif name in weak or doubtful[j]:
            action, certainty = "probar", "dudosa"
            first[j] = move[j] = 0
        else:
            first[j] = move[j] = 0
        likely, low, high = interval(marginal[:, j])
        channels.append(
            ChannelAdvice(
                name,
                action,
                certainty,
                float(usual[j]),
                float(usual[j] + first[j]),
                float(usual[j] + move[j]),
                (low, high),
                None if pays is None else pays[name],
                name in weak,
                name in held,
                (zones or {}).get(name),
                likely,
            )
        )
    width = [
        0.0 if c.channel in tested else (c.next_euro[1] - c.next_euro[0]) * c.usual
        for c in channels
    ]
    test = names[int(np.argmax(width))] if any(width) else None
    return Advice([], channels, test, break_even=needed)


def _zones_say(
    alone: Mapping[str, str],
    both: Mapping[str, str],
    ranges: Mapping[str, tuple[float, float]],
    needed: float,
) -> dict[str, ZoneSays]:
    """What comparing zones added to the reading of the calculation alone."""
    said: dict[str, ZoneSays] = {}
    for name, (_, high) in ranges.items():
        if both.get(name) != alone.get(name):
            said[name] = "cambia"
        elif both.get(name) == LOSES and high < needed:
            said[name] = "coincide"
    return said


def _swap(change: Array, usual: Array, marginal: Array) -> tuple[Array, Array, Array]:
    """Without a margin: the same money leaves some channels and reaches better ones."""
    chance = np.zeros(len(usual))
    up, down = np.maximum(change, 0), np.maximum(-change, 0)
    if up.sum() and down.sum():
        gains = marginal @ (up / up.sum())
        losses = marginal @ (down / down.sum())
        for j in range(len(usual)):
            better = marginal[:, j] > losses if change[j] > 0 else marginal[:, j] < gains
            chance[j] = better.mean()
    sure = (change != 0) & (chance > PROBABLE)
    up, down = np.where(sure, up, 0), np.where(sure, down, 0)
    moved = min(up.sum(), down.sum())
    if not moved:
        return np.zeros(len(usual)), np.zeros(len(usual)), change != 0
    move = up * moved / up.sum() - down * moved / down.sum()
    most = float(np.max(np.abs(move) / np.maximum(usual, 1e-9)))
    return move * min(1.0, FIRST_STEP / most), move, (change != 0) & ~sure


def _by_profit(
    change: Array,
    usual: Array,
    marginal: Array,
    names: list[str],
    held: Collection[str],
    pays: Mapping[str, str],
    needed: float,
) -> tuple[Array, Array, Array]:
    """With a margin: less where the next euro loses money, even if nobody else gets it."""
    first, guess = np.zeros(len(names)), np.zeros(len(names), dtype=bool)
    doubtful = np.array([pays[name] not in (EARNS, LOSES) for name in names])
    for j, name in enumerate(names):
        likely = float((marginal[:, j] > needed).mean()) > 0.5
        if pays[name] == LOSES:
            first[j] = -FIRST_STEP * usual[j]
        elif name not in held and (pays[name] == EARNS or (likely and change[j] > 0)):
            first[j] = FIRST_STEP * usual[j]
            guess[j] = pays[name] != EARNS
    # A raise that may lose money only uses what is taken out of other channels.
    freed = -first[first < 0].sum()
    if first[guess].sum() > freed:
        first[guess] *= freed / first[guess].sum()
    # Where the plan goes further in the same direction, that is the place to stop.
    further = np.sign(change) == np.sign(first)
    move = np.where(further & (np.abs(change) > np.abs(first)), change, first)
    return first, move, doubtful
