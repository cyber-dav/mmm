"""Tests by zone: which zones and dates to choose, and what the test measured.

The zones that change are compared with the rest. Before the test, both groups keep a certain
proportion; during it, the rest tell how much the zones that change would have sold. The
measuring error is taken from the past: the same comparison is repeated on dates when nothing
was tested, where the right answer is zero.
"""

import datetime as dt
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from scipy.stats import t as student  # type: ignore[import-untyped]

from mmm.config import ALL_CHANNELS, CommercialDateConfig, ExperimentConfig
from mmm.features.calendar import calendar_features
from mmm.features.transforms import Array
from mmm.ingest.schema import DATE, NO_ZONE, SALES, SPEND, ZONE, DataError, media_column
from mmm.models.base import LEVEL

Mask = NDArray[np.bool_]
Design = Literal["apagar", "subir_y_bajar"]
# Weeks before a test used to compare both groups.
BEFORE = 8
# Weeks at the start that do not count, while the effect of the previous spend fades.
SETTLE = 1
DURATIONS = (4, 6, 8)
CANDIDATES = 400
# Smaller zones sell so little that they only add noise.
MIN_ZONE_SHARE = 0.002
# With an error above this share of what the channel sells, the test is not worth its cost.
USEFUL_ERROR = 0.35


@dataclass(frozen=True)
class ZoneTest:
    """A test ready to be carried out.

    Attributes:
        channel: Channel to change.
        design: ``apagar`` (off in ``changed``) or ``subir_y_bajar`` (half in ``changed`` and
            half more in ``compared``).
        changed: Zones where the channel is switched off or lowered.
        compared: Zones left as usual, or raised.
        start: First day, a Monday.
        end: Last day, a Sunday.
        weeks: Weeks that count, after the first ``SETTLE``.
        share: Part of the shop's sales in the zones of the test.
        error: Measuring error of the total sales during the weeks that count.
        relative_error: The same, as a share of the change in sales that is expected there.
            None if there is no estimate of it.
        useful: Whether the error is small enough. None if ``relative_error`` is unknown.
        notes: Warnings for the person who carries it out.
    """

    channel: str
    design: Design
    changed: list[str]
    compared: list[str]
    start: dt.date
    end: dt.date
    weeks: int
    share: float
    error: float
    relative_error: float | None = None
    useful: bool | None = None
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ZoneResult:
    """What a finished test measured, in totals of the weeks that count.

    Attributes:
        sales: Sales in the zones that changed.
        expected: Sales they would have had without the change.
        change: Difference: mean, low and high.
        level: Probability inside that range.
        spend: Spend in the zones that changed.
        expected_spend: Spend they would have had.
        roas: Sales lost or won for each euro of difference: mean, low and high.
        weeks: Weeks that count.
        share: Part of the shop's sales that those zones make.
        placebos: How many past dates the error comes from.
        weekly: ``fecha``, real and expected sales of the changed zones, before and during.
        notes: Warnings.
    """

    channel: str
    sales: float
    expected: float
    change: tuple[float, float, float]
    level: float
    spend: float
    expected_spend: float
    roas: tuple[float, float, float]
    weeks: int
    share: float
    placebos: int
    weekly: pd.DataFrame
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Plain types, to save it."""
        weekly = self.weekly.assign(fecha=self.weekly[DATE].dt.strftime("%Y-%m-%d"))
        return {**vars(self), "weekly": weekly.to_dict("records")}

    def experiment(self) -> ExperimentConfig:
        """The result as the model needs it: per week and for the whole shop.

        The engine only admits sales that move in the same direction as spend. If the test
        found nothing, or the opposite, the smallest possible change is given with its error,
        which says that the channel sells little.
        """
        whole = self.weeks * self.share
        spend_change = self.spend - self.expected_spend
        if abs(spend_change) < 0.05 * max(self.spend, self.expected_spend):
            raise DataError("El gasto apenas cambió en las zonas de la prueba: no mide nada")
        mean, low, high = self.change
        error = (high - low) / 2 / 1.645
        direction = float(np.sign(spend_change))
        moved = max(mean * direction, 0.1 * error)
        return ExperimentConfig(
            channel=self.channel,
            spend=self.expected_spend / whole,
            spend_change=spend_change / whole,
            sales_change=direction * moved / whole,
            sales_error=error / whole,
        )


def propose_tests(
    zones: pd.DataFrame,
    channel: str,
    design: Design = "apagar",
    after: dt.date | None = None,
    country: str = "ES",
    commercial: Sequence[CommercialDateConfig] = (),
    share: float = 0.3,
    excluded: Collection[str] = (),
    expected_roas: float | None = None,
    durations: Sequence[int] = DURATIONS,
    seed: int = 42,
) -> list[ZoneTest]:
    """Choose the zones and dates of a test, once per duration.

    Args:
        zones: One row per day and zone, with ``fecha``, ``zona``, ``ventas`` and, if known,
            the spend of each channel.
        channel: Channel to test, or ``ALL_CHANNELS`` to change all of them at once.
        design: What to do with it.
        after: The test starts after this day. The last one of the data if omitted.
        country: For public holidays and campaigns.
        commercial: Other dates with unusual sales, to be avoided.
        share: Part of the sales of the zones used that the ones switched off should have.
        excluded: Zones that must not be touched nor compared.
        expected_roas: What the channel is thought to sell per euro, to judge the error: its
            average ROAS when switching it off, and the marginal one when raising and lowering
            it, since what is measured then is the change around the usual spend.
        durations: Weeks that count.
        seed: Seed of the draw of candidate groups.

    Returns:
        One proposal per duration, from the shortest to the longest.
    """
    sales, spend = _by_week(zones, channel, None)
    total = float(sales.sum().sum())
    usable = [
        str(name)
        for name in sales
        if name not in {NO_ZONE, *excluded} and float(sales[name].sum()) >= MIN_ZONE_SHARE * total
    ]
    if len(usable) < 6:
        raise DataError(
            f"Solo hay {len(usable)} zonas con ventas suficientes, y hacen falta al menos 6 "
            "para comparar unas con otras"
        )
    last = sales.index[-1].date() + dt.timedelta(days=6)
    kept = sales[usable].to_numpy(dtype=float)
    share = 0.5 if design == "subir_y_bajar" else share
    size = kept.sum(axis=0) / kept.sum()
    rng = np.random.default_rng(seed)
    groups = _candidates(rng, size, share)
    found = []
    for weeks in durations:
        starts = _placebo_starts(len(kept), weeks)
        if len(starts) < 8:
            continue
        # The group is chosen with the older half and its error measured with the newer one,
        # because the best of many looks better than it is.
        old, new = starts[: len(starts) // 2], starts[len(starts) // 2 :]
        errors = [_spread(_gaps(kept, group, old, weeks)) for group in groups]
        group = groups[int(np.argmin(errors))]
        recent = kept[-13:]
        level = float(recent[:, group].sum(axis=1).mean()) * weeks
        error = _spread(_gaps(kept, group, new, weeks)) * level
        start = quiet_start(after or last, weeks + SETTLE, country, commercial)
        changed = [name for name, inside in zip(usable, group, strict=True) if inside]
        relative = None
        if expected_roas is not None and spend is not None:
            usual = float(spend[changed].tail(13).sum(axis=1).mean()) * weeks
            relative = error / (expected_roas * usual) if usual > 0 else None
        notes = [
            f"La primera semana no cuenta: todavía llegan ventas de los anuncios de antes. "
            f"Por eso dura {weeks + SETTLE} semanas"
        ]
        if (start - last).days > 60:
            notes.append(
                "Faltan más de dos meses hasta la fecha propuesta: repite la elección de zonas "
                "cuando se acerque"
            )
        found.append(
            ZoneTest(
                channel=channel,
                design=design,
                changed=changed,
                compared=[name for name in usable if name not in changed],
                start=start,
                end=start + dt.timedelta(days=7 * (weeks + SETTLE) - 1),
                weeks=weeks,
                share=float(recent[:, group].sum()) / float(sales.tail(13).sum().sum()),
                error=error,
                relative_error=relative,
                useful=None if relative is None else relative <= USEFUL_ERROR,
                notes=notes,
            )
        )
    if not found:
        raise DataError(
            "Hay poco historial por zona para saber cuánto falla la comparación: hacen falta "
            f"al menos {BEFORE + min(durations) + 8} semanas"
        )
    return found


def best_test(tests: Sequence[ZoneTest]) -> ZoneTest:
    """The shortest test that measures well enough, or the most exact one if none does."""
    for test in tests:
        if test.useful:
            return test
    return min(tests, key=lambda test: test.error / test.weeks)


def measure_test(
    zones: pd.DataFrame,
    channel: str,
    changed: Collection[str],
    start: dt.date,
    end: dt.date,
    excluded: Collection[str] = (),
    settle: int = SETTLE,
    level: float = LEVEL,
) -> ZoneResult:
    """Calculate what a finished test measured.

    Args:
        zones: Days and zones, including the test and the weeks before it.
        channel: Channel that was changed.
        changed: Zones where it was switched off or lowered. The rest are compared, also when
            they were raised.
        start: First day of the test.
        end: Last day of the test.
        excluded: Zones left out of the comparison.
        settle: Weeks at the start that do not count.
        level: Probability inside the ranges.
    """
    weeks = ((end - start).days + 1) // 7 - settle
    if weeks < 1:
        raise DataError(f"La prueba dura muy poco: hacen falta al menos {settle + 1} semanas")
    sales, spend = _by_week(zones, channel, start)
    if unknown := set(changed) - set(sales.columns):
        raise DataError(f"No hay ventas de estas zonas: {', '.join(sorted(unknown))}")
    if spend is None:
        raise DataError("Falta el gasto por zona de este canal, y sin él no se sabe cuánto cambió")
    usable = [str(z) for z in sales if z not in {NO_ZONE, *excluded}]
    group = np.array([name in changed for name in usable])
    if group.all():
        raise DataError("No quedan zonas con las que comparar")
    first = int((sales.index < pd.Timestamp(start)).sum())
    if first + settle + weeks > len(sales):
        raise DataError("Los datos no llegan hasta el final de la prueba")
    if first < BEFORE:
        raise DataError(f"Faltan datos de las {BEFORE} semanas anteriores a la prueba")
    kept, money = sales[usable].to_numpy(dtype=float), spend[usable].to_numpy(dtype=float)
    counted = slice(first + settle, first + settle + weeks)
    before = slice(first - BEFORE, first)

    rest = kept[:, ~group].sum(axis=1)
    mine = kept[:, group].sum(axis=1)
    ratio = mine[before].sum() / rest[before].sum()
    expected = float(rest[counted].sum() * ratio)
    real = float(mine[counted].sum())
    rest_spend = money[:, ~group].sum(axis=1)
    if rest_spend[before].sum() <= 0:
        raise DataError("Las zonas de comparación no tenían gasto en este canal")
    spend_ratio = money[before][:, group].sum() / rest_spend[before].sum()
    expected_spend = float(rest_spend[counted].sum() * spend_ratio)
    real_spend = float(money[counted][:, group].sum())

    starts = _placebo_starts(first, weeks, settle)
    notes = []
    if len(starts) >= 8:
        spread = _spread(_gaps(kept, group, starts, weeks, settle))
        # Dates that overlap say almost the same, so they count as fewer.
        independent = max(len(starts) / weeks, 2.0)
    else:
        raise DataError(
            "Hay poco historial por zona antes de la prueba para saber cuánto falla la "
            f"comparación: hacen falta al menos {BEFORE + settle + weeks + 7} semanas"
        )
    tail = float(student.ppf((1 + level) / 2, independent))
    mean = real - expected
    margin = tail * spread * expected
    change = (mean, mean - margin, mean + margin)
    difference = real_spend - expected_spend
    if abs(difference) < 0.05 * max(expected_spend, real_spend):
        notes.append("El gasto apenas cambió en las zonas de la prueba: no mide nada")
        roas = (float("nan"),) * 3
    else:
        ends = sorted((change[1] / difference, change[2] / difference))
        roas = (mean / difference, ends[0], ends[1])
        if ends[0] <= 0:
            notes.append(
                "El rango incluye el cero: la prueba no asegura que el canal venda algo en "
                "estas zonas"
            )
    window = slice(max(first - 26, 0), counted.stop)
    weekly = pd.DataFrame(
        {
            DATE: sales.index[window],
            "ventas": mine[window],
            "ventas_esperadas": rest[window] * ratio,
            "prueba": [i >= first for i in range(window.start, window.stop)],
        }
    )
    return ZoneResult(
        channel=channel,
        sales=real,
        expected=expected,
        change=change,
        level=level,
        spend=real_spend,
        expected_spend=expected_spend,
        roas=roas,
        weeks=weeks,
        share=float(mine[before].sum() / sales[before].sum().sum()),
        placebos=len(starts),
        weekly=weekly,
        notes=notes,
    )


def _by_week(
    zones: pd.DataFrame, channel: str, start: dt.date | None
) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    """Sales and spend by complete week (rows) and zone (columns).

    Weeks are counted from ``start``, or from Monday if there is none.
    """
    dates = pd.to_datetime(zones[DATE])
    origin = pd.Timestamp(start) if start else pd.Timestamp("2024-01-01")
    week = origin + pd.to_timedelta((dates - origin).dt.days // 7 * 7, unit="D")
    complete = dates.groupby(week).nunique()
    inside = week.isin(complete[complete == 7].index)

    def table(column: str) -> pd.DataFrame:
        values = zones[inside].groupby([week[inside], ZONE])[column].sum().unstack()
        return values.fillna(0.0).astype(float)

    column = media_column(channel, SPEND)
    if channel == ALL_CHANNELS:
        each = [name for name in zones if str(name).endswith(f"_{SPEND}")]
        # A channel without data by zone would leave the sum short without anybody noticing.
        whole = bool(each) and bool(zones[each].notna().any().all())
        zones = zones.assign(**{column: zones[each].sum(axis=1) if whole else np.nan})
    known = column in zones and zones[column].notna().any()
    return table(SALES), table(column) if known else None


def _candidates(rng: np.random.Generator, size: Array, share: float) -> list[Mask]:
    """Random groups of at least three zones with about the wanted share of the sales."""
    found: list[Mask] = []
    tolerance = 0.03
    for _ in range(50 * CANDIDATES):
        group = np.zeros(len(size), dtype=bool)
        for j in rng.permutation(len(size)):
            if size[group].sum() + size[j] <= share + tolerance:
                group[j] = True
        if abs(size[group].sum() - share) <= tolerance and 3 <= group.sum() <= len(size) - 3:
            found.append(group)
        if len(found) == CANDIDATES:
            break
    if not found:
        raise DataError(
            f"No hay forma de juntar zonas que sumen cerca del {share:.0%} de las ventas. Quita "
            "la zona más grande de la prueba"
        )
    return found


def _placebo_starts(length: int, weeks: int, settle: int = SETTLE) -> list[int]:
    """First weeks of the past where a test like this one would fit."""
    return list(range(BEFORE, length - weeks - settle + 1))


def _gaps(
    sales: Array, group: Mask, starts: Sequence[int], weeks: int, settle: int = SETTLE
) -> Array:
    """Relative error of the comparison on dates when nothing was tested."""
    mine = np.concatenate([[0.0], sales[:, group].sum(axis=1).cumsum()])
    rest = np.concatenate([[0.0], sales[:, ~group].sum(axis=1).cumsum()])
    s = np.asarray(starts)
    ratio = (mine[s] - mine[s - BEFORE]) / (rest[s] - rest[s - BEFORE])
    first = s + settle
    expected = (rest[first + weeks] - rest[first]) * ratio
    return np.asarray((mine[first + weeks] - mine[first]) / expected - 1, dtype=float)


def _spread(gaps: Array) -> float:
    """Typical size of the errors, whose right value is zero."""
    return float(np.sqrt(np.mean(gaps**2)))


def quiet_start(
    after: dt.date, weeks: int, country: str, commercial: Sequence[CommercialDateConfig]
) -> dt.date:
    """First Monday from which the whole test avoids campaigns, within half a year."""
    first = after + dt.timedelta(days=(7 - after.weekday()) % 7 or 7)
    mondays = pd.Series(pd.date_range(first, periods=26 + weeks, freq="7D"))
    table = calendar_features(mondays, country, weekly=True, commercial=commercial)
    busy = table.drop(columns="festivos").sum(axis=1).to_numpy()
    load = [busy[i : i + weeks].sum() for i in range(26)]
    return pd.Timestamp(mondays[int(np.argmin(load))]).date()
