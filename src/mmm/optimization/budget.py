"""Budget allocation and what-if scenarios, always with their uncertainty.

Plans are judged by the sales per period they reach once kept for as long as the carryover
lasts. Sales, not profit, are maximised, and the total budget is taken as given.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
import pandas as pd

from mmm.config import ClientConfig
from mmm.features.transforms import Array
from mmm.models.base import LEVEL, BaseMMM, interval
from mmm.reporting.formats import channel_name

Verdict = Literal["recomendado", "no concluyente", "desaconsejado", "bloqueado"]
STEPS = 400
BRAND_CHANNELS = {"google_marca"}
# Without explicit limits, how far a channel may move from its share of the budget.
DEFAULT_RANGE = (0.5, 1.5)


@dataclass(frozen=True)
class Limits:
    """Money per period that a channel may receive. A fixed amount has equal limits."""

    minimum: float | None = None
    maximum: float | None = None

    @classmethod
    def fixed(cls, amount: float) -> "Limits":
        """Exact amount."""
        return cls(amount, amount)


@dataclass(frozen=True)
class Comparison:
    """A plan against the reference plan, per period.

    Attributes:
        channels: Spend and sales of each channel in both plans, with intervals.
        gain: Mean and interval of the extra sales of the plan.
        probability: Probability that the plan sells more than the reference.
        verdict: Whether it can be recommended.
        reasons: Why it cannot, if that is the case, and other warnings.
    """

    channels: pd.DataFrame
    gain: tuple[float, float, float]
    probability: float
    verdict: Verdict
    reasons: list[str] = field(default_factory=list)


def usual_plan(model: BaseMMM, budget: float | None = None, periods: int = 13) -> pd.Series:
    """Average spend of the last periods, rescaled to a budget if given."""
    recent = model.training_spend().tail(periods).mean()
    if recent.sum() <= 0:
        raise ValueError("No hay gasto reciente con el que comparar")
    return recent if budget is None else recent * budget / recent.sum()


def compare(
    model: BaseMMM,
    plan: pd.Series,
    reference: pd.Series,
    blockers: list[str] | None = None,
    level: float = LEVEL,
) -> Comparison:
    """Estimate what a plan would sell against another one.

    Args:
        model: Fitted model.
        plan: Spend per period of each channel.
        reference: Plan to compare with, usually the current one.
        blockers: Reasons not to recommend anything, such as too little history.
        level: Probability inside the intervals.
    """
    spend = model.training_spend()
    names = list(spend.columns)
    for given in (plan, reference):
        if set(given.index) != set(names) or not np.isfinite(given).all() or (given < 0).any():
            raise ValueError(
                f"El plan debe dar un gasto de cero o más a cada canal: {', '.join(names)}"
            )
    plan, reference = plan[names], reference[names]
    draws = model.steady_draws(np.stack([plan.to_numpy(float), reference.to_numpy(float)]))
    change = draws[:, 0] - draws[:, 1]
    rows = []
    for j, name in enumerate(names):
        rows.append(
            {
                "canal": name,
                "gasto_actual": float(reference[name]),
                "gasto_nuevo": float(plan[name]),
                **_labelled("ventas_actual", draws[:, 1, j], level),
                **_labelled("ventas_nuevo", draws[:, 0, j], level),
                **_labelled("cambio", change[:, j], level),
            }
        )
    total = change.sum(axis=1)
    gain = interval(total, level)
    reasons = list(blockers or [])
    verdict: Verdict = "recomendado"
    if reasons:
        verdict = "bloqueado"
    elif gain[2] < 0:
        verdict = "desaconsejado"
        reasons.append("Todo el rango es negativo: lo más probable es que venda menos")
    elif gain[1] <= 0:
        verdict = "no concluyente"
        reasons.append(
            "El rango de la mejora incluye el cero: con estos datos no se puede asegurar que "
            "venda más"
        )
    beyond = [name for name in names if plan[name] > spend[name].max()]
    if beyond:
        reasons.append(f"Gasto nunca visto en {', '.join(beyond)}: el resultado es una suposición")
    return Comparison(pd.DataFrame(rows), gain, float((total > 0).mean()), verdict, reasons)


def optimize(
    model: BaseMMM,
    budget: float,
    limits: dict[str, Limits] | None = None,
    blockers: list[str] | None = None,
    level: float = LEVEL,
    held: Collection[str] = (),
    fixed: Collection[str] = (),
) -> Comparison:
    """Find the split of a budget per period with the highest expected sales.

    Channels without limits may move between 50 % and 150 % of their usual share, and
    never above the highest spend seen in training, where the curve is unknown. Those in
    ``held`` never get more than usual, unless a limit says so: see ``unproven``.
    Those in ``fixed`` keep their usual share, because their effect is not known.

    Returns:
        The best plan compared with splitting the same budget as usual.
    """
    if budget <= 0:
        raise ValueError("El presupuesto debe ser mayor que cero")
    reference = usual_plan(model, budget)
    held = [name for name in held if name not in fixed]
    default = _held(reference, held)
    default |= {name: Limits(float(reference[name]), float(reference[name])) for name in fixed}
    low, high = _bounds(model, reference, {**default, **(limits or {})})
    if low.sum() > budget * (1 + 1e-9):
        raise ValueError(f"Los mínimos suman {low.sum():.0f}, más que el presupuesto")
    if high.sum() < budget * (1 - 1e-9):
        raise ValueError(
            f"Con los máximos solo se pueden colocar {high.sum():.0f} de {budget:.0f} por "
            "periodo. Sin un máximo indicado, el tope es el mayor gasto visto en el histórico"
        )
    plan = pd.Series(_best_split(model, budget, low, high), index=reference.index)
    result = compare(model, plan, reference, blockers, level)
    if held:
        result.reasons.append(
            f"{', '.join(channel_name(name) for name in held)} no sube de lo habitual: el modelo "
            "suele darle ventas que habrían llegado igual. Hace falta un experimento para subirlo"
        )
    if fixed:
        result.reasons.append(
            f"{', '.join(channel_name(name) for name in fixed)} no se mueve: los datos no bastan "
            "para medirlo. Primero hay que probarlo"
        )
    return result


def unproven(config: ClientConfig) -> list[str]:
    """Channels that must not get more money without an experiment.

    The model gives brand search many times what it truly sells: those people were coming
    anyway. In eight synthetic shops with that channel, all the plans raised it and were
    recommended, and seven of them sold less. Without raising it, none was recommended.
    """
    tested = {experiment.channel for experiment in config.experiments}
    return [name for name in config.channel_names if name in BRAND_CHANNELS - tested]


def _held(reference: pd.Series, held: Collection[str]) -> dict[str, Limits]:
    return {name: Limits(maximum=float(reference[name])) for name in held}


def _labelled(name: str, draws: Array, level: float) -> dict[str, float]:
    mean, low, high = interval(draws, level)
    return {name: mean, f"{name}_minimo": low, f"{name}_maximo": high}


def _bounds(model: BaseMMM, reference: pd.Series, limits: dict[str, Limits]) -> tuple[Array, Array]:
    if unknown := set(limits) - set(reference.index):
        raise ValueError(f"Hay límites de canales que no existen: {', '.join(sorted(unknown))}")
    highest = model.training_spend().max()
    low, high = [], []
    for name, usual in reference.items():
        given = limits.get(str(name), Limits())
        top = min(usual * DEFAULT_RANGE[1], float(highest[str(name)]))
        bottom = min(usual * DEFAULT_RANGE[0], top)
        # An explicit limit wins over the default one on the other side.
        if given.maximum is not None:
            top, bottom = given.maximum, min(bottom, given.maximum)
        if given.minimum is not None:
            bottom = given.minimum
            top = max(top, bottom) if given.maximum is None else top
        if bottom < 0 or bottom > top:
            raise ValueError(f"Límites imposibles para {name}: de {bottom:.0f} a {top:.0f}")
        low.append(bottom)
        high.append(top)
    return np.array(low, dtype=float), np.array(high, dtype=float)


def _best_split(model: BaseMMM, budget: float, low: Array, high: Array) -> Array:
    """Best split of one budget: see ``best_splits``."""
    return best_splits(model, [budget], low, high)[0]


def best_splits(model: BaseMMM, budgets: Sequence[float], low: Array, high: Array) -> list[Array]:
    """Share out the money above the minimums, exactly on a grid of ``STEPS`` parts.

    S-shaped curves have several local optima, so all the splits of the grid are
    covered channel by channel instead of climbing from a starting point. The same pass
    solves every budget below the largest one.
    """
    largest = max(budgets)
    free = largest - low.sum()
    if free <= largest * 1e-9:
        return [low for _ in budgets]
    step = free / STEPS
    extra = np.arange(STEPS + 1) * step
    room = high - low
    # Offering slightly more than fits is cut to the maximum, so no money is left out.
    offered = low + np.minimum(extra[:, None], room)
    sales = model.steady_draws(offered).mean(axis=0)
    sales = np.where(extra[:, None] <= room + step, sales, -np.inf)
    best, choices = sales[:, 0], []
    for j in range(1, len(low)):
        totals = np.full((STEPS + 1, STEPS + 1), -np.inf)
        for k in range(STEPS + 1):
            totals[k:, k] = best[: STEPS + 1 - k] + sales[k, j]
        choices.append(totals.argmax(axis=1))
        best = totals.max(axis=1)
    plans = []
    for budget in budgets:
        parts = np.zeros(len(low), dtype=int)
        left = max(int((budget - low.sum()) / step + 1e-6), 0)
        for j in range(len(low) - 1, 0, -1):
            parts[j] = choices[j - 1][left]
            left -= parts[j]
        parts[0] = left
        plan = low + np.minimum(parts * step, room)
        # Cutting to a maximum may leave less than a step per channel: give it where it fits.
        for j in np.argsort(plan - high):
            plan[j] += min(budget - plan.sum(), high[j] - plan[j])
        plans.append(np.asarray(plan, dtype=float))
    return plans
