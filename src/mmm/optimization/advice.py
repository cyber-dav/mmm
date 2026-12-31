"""What to do with each channel, how sure it is and which small step comes first.

It only orders what the model already knows: the best split of the usual budget and the
draws of the next euro. Nothing is called clear without an experiment on the channel,
because in realistic synthetic shops the range of the next euro often misses the truth.
"""

from dataclasses import dataclass
from typing import Literal

import numpy as np

from mmm.features.transforms import Array
from mmm.models.base import BaseMMM, interval
from mmm.optimization.budget import Comparison, optimize, usual_plan
from mmm.runs import Run

Action = Literal["subir", "bajar", "mantener", "probar"]
Certainty = Literal["clara", "probable", "dudosa"]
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
        action: ``probar`` means that the model would move it, but is not sure enough.
        certainty: How sure the direction of the change is. None without a change.
        usual: Current spend.
        step: Spend of the first step.
        target: Spend that the model prefers, to be reached only if sales respond.
        next_euro: Range of the sales that one more euro would bring.
    """

    channel: str
    action: Action
    certainty: Certainty | None
    usual: float
    step: float
    target: float
    next_euro: tuple[float, float]


@dataclass(frozen=True)
class Advice:
    """Advice for every channel.

    Attributes:
        blockers: Reasons not to give any. If there are, ``channels`` is empty.
        channels: What to do with each channel.
        test: Channel where an experiment would settle most money, if there is a doubt.
    """

    blockers: list[str]
    channels: list[ChannelAdvice]
    test: str | None = None


def advice(run: Run, model: BaseMMM) -> Advice:
    """Advice of a finished run, for the usual budget."""
    if blockers := run.blockers():
        return Advice(blockers, [])
    usual = usual_plan(model)
    tested = {experiment.channel for experiment in run.config().experiments}
    return build_advice(
        optimize(model, float(usual.sum())),
        model.roas_draws()[1],
        list(usual.index),
        tested,
    )


def build_advice(plan: Comparison, marginal: Array, names: list[str], tested: set[str]) -> Advice:
    """Turn the best plan into steps.

    Args:
        plan: Best split of the usual budget.
        marginal: Draws of the next euro, with one column per channel.
        names: Channels, in the order of the columns.
        tested: Channels with an experiment.
    """
    rows = plan.channels.set_index("canal").loc[names]
    usual = rows["gasto_actual"].to_numpy(dtype=float)
    change = rows["gasto_nuevo"].to_numpy(dtype=float) - usual
    wanted = np.abs(change) > SMALL * np.maximum(usual, 1e-9)
    if plan.verdict != "recomendado":
        wanted[:] = False
    change = np.where(wanted, change, 0.0)

    chance = np.zeros(len(names))
    up, down = np.maximum(change, 0), np.maximum(-change, 0)
    if up.sum() and down.sum():
        gains = marginal @ (up / up.sum())
        losses = marginal @ (down / down.sum())
        for j in range(len(names)):
            better = marginal[:, j] > losses if change[j] > 0 else marginal[:, j] < gains
            chance[j] = better.mean()
    sure = wanted & (chance > PROBABLE)
    up, down = np.where(sure, up, 0), np.where(sure, down, 0)
    # The same money leaves some channels and reaches others.
    moved = min(up.sum(), down.sum())
    if moved:
        move = up * moved / up.sum() - down * moved / down.sum()
        most = float(np.max(np.abs(move) / np.maximum(usual, 1e-9)))
        first = move * min(1.0, FIRST_STEP / most)
    else:
        move = first = np.zeros(len(names))

    channels = []
    for j, name in enumerate(names):
        action: Action = "mantener"
        certainty: Certainty | None = None
        if move[j]:
            action = "subir" if move[j] > 0 else "bajar"
            certainty = "clara" if chance[j] > CLEAR and name in tested else "probable"
        elif wanted[j]:
            action, certainty = "probar", "dudosa"
        _, low, high = interval(marginal[:, j])
        channels.append(
            ChannelAdvice(
                name,
                action,
                certainty,
                float(usual[j]),
                float(usual[j] + first[j]),
                float(usual[j] + move[j]),
                (low, high),
            )
        )
    width = [
        0.0 if c.channel in tested else (c.next_euro[1] - c.next_euro[0]) * c.usual
        for c in channels
    ]
    test = names[int(np.argmax(width))] if any(width) else None
    return Advice([], channels, test)
