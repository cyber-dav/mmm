"""How much to spend in total, given what the client earns with each sale.

The usual budget is compared with others from half to one and a half times as large. In each
one the money is split in the best way, so what is compared is the amount and not the split.
Only the first purchase counts: a shop whose customers come back can afford more.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from mmm.features.transforms import Array
from mmm.models.base import LEVEL, BaseMMM, interval
from mmm.optimization.budget import DEFAULT_RANGE, _best_split, usual_plan
from mmm.optimization.profit import CONFIDENT, break_even, pooled

TotalVerdict = Literal["gastar_menos", "gastar_mas", "mantener", "no concluyente", "bloqueado"]
LEVELS = tuple(round(0.5 + 0.1 * i, 1) for i in range(11))


@dataclass(frozen=True)
class TotalBudget:
    """Advice on the total budget, in money per period.

    Attributes:
        levels: One row per amount: ``nivel`` (multiple of the usual one), ``gasto``,
            ``ventas`` (caused by advertising) and ``beneficio`` (margin of those sales minus
            spend), both with range, ``mejora`` (profit compared with the usual amount, with
            range) and ``probabilidad`` of that improvement being positive.
        plans: Spend of each channel (columns) at each level (rows, same order).
        verdict: What to do with the total.
        low: Lowest recommended amount. None without a recommendation.
        high: Highest recommended amount.
        best: Amount with the highest expected profit among the recommended ones.
        usual: Current amount.
        reasons: Warnings, and why there is no recommendation.
    """

    levels: pd.DataFrame
    plans: pd.DataFrame
    verdict: TotalVerdict
    usual: float
    low: float | None = None
    high: float | None = None
    best: float | None = None
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Plain types, to save it with the analysis."""
        return {
            "verdict": self.verdict,
            "usual": self.usual,
            "low": self.low,
            "high": self.high,
            "best": self.best,
            "reasons": self.reasons,
            "levels": self.levels.to_dict("records"),
            "plans": self.plans.to_dict("records"),
        }


def total_budget(
    models: Sequence[BaseMMM],
    margin: float,
    held: Collection[str] = (),
    fixed: Collection[str] = (),
    blockers: list[str] | None = None,
    level: float = LEVEL,
) -> TotalBudget:
    """Find which total budgets earn clearly more than the usual one.

    Args:
        models: Fitted model, or several ways of calculating the same shop. With several,
            all of them have to agree and the ranges cover them all.
        margin: Share of each sale left before advertising.
        held: Channels that cannot get more than usual.
        fixed: Channels that stay as usual, because they cannot be measured.
        blockers: Reasons not to recommend anything.
        level: Probability inside the ranges.
    """
    break_even(margin)
    usual = usual_plan(models[0])
    multiples, plans = _plans(models, usual, held, fixed)
    spend = plans.sum(axis=1)
    sales = [m.steady_draws(plans).sum(axis=2) for m in models]
    profit = [margin * s - spend for s in sales]
    now = multiples.index(1.0)
    better = [p - p[:, [now]] for p in profit]
    chance = np.array([(b > 0).mean(axis=0) for b in better])
    # The least favourable calculation decides, for better and for worse.
    sure, sure_worse = chance.min(axis=0) >= CONFIDENT, chance.max(axis=0) <= 1 - CONFIDENT
    mixed = [pooled(part) for part in (sales, profit, better)]
    rows = []
    for i, multiple in enumerate(multiples):
        row = {"nivel": multiple, "gasto": float(spend[i])}
        for label, draws in zip(("ventas", "beneficio", "mejora"), mixed, strict=True):
            mean, low, high = interval(draws[:, i], level)
            row |= {label: mean, f"{label}_minimo": low, f"{label}_maximo": high}
        rows.append(row | {"probabilidad": float(chance[:, i].mean())})
    levels = pd.DataFrame(rows)
    table = pd.DataFrame(plans, columns=usual.index)
    reasons = list(blockers or [])
    if reasons:
        return TotalBudget(levels, table, "bloqueado", float(usual.sum()), reasons=reasons)

    improvement = levels["mejora"].to_numpy(dtype=float)
    position = np.arange(len(multiples))
    sides: dict[TotalVerdict, NDArray[np.bool_]] = {
        "gastar_menos": sure & (position < now),
        "gastar_mas": sure & (position > now),
    }
    verdict = max(sides, key=lambda side: np.where(sides[side], improvement, -np.inf).max())
    if not sides[verdict].any():
        around = [i for i in (now - 1, now + 1) if 0 <= i < len(multiples)]
        if sure_worse[around].all():
            return TotalBudget(levels, table, "mantener", float(usual.sum()))
        reasons.append(
            "Ningún presupuesto gana con claridad más dinero que el de ahora: con estos datos "
            "no se puede decir si conviene gastar más o menos"
        )
        return TotalBudget(levels, table, "no concluyente", float(usual.sum()), reasons=reasons)
    chosen = sides[verdict]
    return TotalBudget(
        levels,
        table,
        verdict,
        float(usual.sum()),
        low=float(spend[chosen].min()),
        high=float(spend[chosen].max()),
        best=float(spend[np.where(chosen, improvement, -np.inf).argmax()]),
        reasons=reasons,
    )


def _plans(
    models: Sequence[BaseMMM], usual: pd.Series, held: Collection[str], fixed: Collection[str]
) -> tuple[list[float], Array]:
    """Best split of each amount, keeping channels within the usual limits."""
    amounts = usual.to_numpy(dtype=float)
    total = float(amounts.sum())
    seen = models[0].training_spend().max().to_numpy(dtype=float)
    low, high = amounts * DEFAULT_RANGE[0], np.minimum(amounts * DEFAULT_RANGE[1], seen)
    for j, name in enumerate(usual.index):
        if name in fixed:
            low[j] = high[j] = amounts[j]
        elif name in held:
            high[j] = amounts[j]
    multiples, plans = [], []
    for multiple in LEVELS:
        budget = multiple * total
        if low.sum() > budget * (1 + 1e-9) or high.sum() < budget * (1 - 1e-9):
            continue
        multiples.append(multiple)
        plans.append(_best_split(models[0], budget, low, high))
    return multiples, np.array(plans)
