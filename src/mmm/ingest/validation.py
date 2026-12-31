"""Checks on the canonical table. Errors block; warnings travel to the report."""

from dataclasses import asdict, dataclass
from typing import Literal

import numpy as np
import pandas as pd

from mmm.config import ClientConfig
from mmm.ingest.oddities import OddWeek, by_week, odd_sales, odd_spend
from mmm.ingest.schema import (
    CLICKS,
    CONVERSIONS,
    DATE,
    FACTS,
    GEO,
    IMPRESSIONS,
    SALES,
    SPEND,
    media_column,
    required_columns,
)
from mmm.reporting.formats import channel_name

MIN_YEARS = 2.0
MIN_SPEND_VARIATION = 0.15
MAX_CORRELATION = 0.9
TRACKING_FACTOR = 2.0
# Findings that forbid budget recommendations with high confidence.
BLOCKS_RECOMMENDATIONS = {"short_history", "low_spend_variation", "no_spend"}
MAX_LISTED = 4


@dataclass(frozen=True)
class Issue:
    """A finding about the data, with a message for the end user."""

    level: Literal["error", "warning"]
    code: str
    message: str

    @property
    def blocks_recommendations(self) -> bool:
        """Whether it forbids budget recommendations with high confidence."""
        return self.level == "error" or self.code in BLOCKS_RECOMMENDATIONS

    def to_dict(self) -> dict[str, str]:
        """Return the finding as a plain dictionary."""
        return asdict(self)


def allows_recommendations(issues: list[Issue]) -> bool:
    """Whether the data supports budget recommendations with high confidence."""
    return not any(issue.blocks_recommendations for issue in issues)


def validate(table: pd.DataFrame, config: ClientConfig) -> list[Issue]:
    """Run every check and return the findings, errors first."""
    if missing := [c for c in required_columns(config) if c not in table]:
        return [Issue("error", "missing_columns", f"Faltan columnas: {', '.join(missing)}")]
    if table.empty:
        return [Issue("error", "empty", "La tabla no tiene filas")]
    issues: list[Issue] = []
    groups = table.groupby(GEO) if GEO in table else [("", table)]
    for geo, group in groups:
        prefix = f"[{geo!s}] " if geo else ""
        ordered = group.sort_values(DATE).reset_index(drop=True)
        found = _structure(ordered, config)
        if not found:
            found = [
                *_history(ordered, config),
                *_media(ordered, config),
                *_oddities(ordered, config),
            ]
        issues += [Issue(i.level, i.code, prefix + i.message) for i in found]
    return sorted(issues, key=lambda issue: issue.level != "error")


def _structure(table: pd.DataFrame, config: ClientConfig) -> list[Issue]:
    issues = []
    dates = table[DATE]
    if dates.isna().any():
        return [Issue("error", "missing_dates", "Hay filas sin fecha")]
    if dates.duplicated().any():
        day = dates[dates.duplicated()].iloc[0].date()
        issues.append(Issue("error", "duplicated_dates", f"La fecha {day} está repetida"))
    if config.frequency == "weekly" and (dates.dt.day_of_week != 0).any():
        issues.append(Issue("error", "not_monday", "Las semanas deben empezar en lunes"))
    else:
        step = "W-MON" if config.frequency == "weekly" else "D"
        gaps = pd.date_range(dates.min(), dates.max(), freq=step).difference(pd.Index(dates))
        if len(gaps):
            issues.append(
                Issue("error", "gaps", f"Faltan {len(gaps)} fechas, la primera {gaps[0].date()}")
            )
    controls = {control.name for control in config.controls}
    numeric = table.drop(columns=[DATE, GEO, *FACTS], errors="ignore")
    for column in numeric:
        values = pd.to_numeric(numeric[column], errors="coerce")
        if not np.isfinite(values).all():
            issues.append(
                Issue("error", "missing_values", f"«{column}» tiene valores vacíos o no válidos")
            )
        elif column not in controls and (values < 0).any():
            day = dates[values < 0].iloc[0].date()
            issues.append(Issue("error", "negative", f"«{column}» es negativo el {day}"))
    if config.brand_searches and table[config.brand_searches.column].nunique() < 2:
        name = config.brand_searches.column
        issues.append(
            Issue("error", "constant_searches", f"«{name}» no cambia nunca. Revisa los datos")
        )
    return issues


def _history(table: pd.DataFrame, config: ClientConfig) -> list[Issue]:
    issues = []
    per_year = 52 if config.frequency == "weekly" else 365
    years = len(table) / per_year
    if years < MIN_YEARS:
        issues.append(
            Issue(
                "warning",
                "short_history",
                f"Solo hay {years:.1f} años de datos y hacen falta al menos {MIN_YEARS:.0f}. "
                "No se darán recomendaciones de presupuesto con confianza alta",
            )
        )
    if (table[SALES] == 0).any():
        count = int((table[SALES] == 0).sum())
        issues.append(
            Issue("warning", "zero_sales", f"Hay {count} periodos con ventas a cero. Compruébalos")
        )
    return issues


def _media(table: pd.DataFrame, config: ClientConfig) -> list[Issue]:
    issues = []
    active = []
    for channel in config.channel_names:
        spend = table[media_column(channel, SPEND)].astype(float)
        if (spend == 0).all():
            issues.append(
                Issue(
                    "warning",
                    "no_spend",
                    f"{channel_name(channel)} no tiene gasto en ningún periodo",
                )
            )
            continue
        active.append(media_column(channel, SPEND))
        if zeros := int((spend == 0).sum()):
            issues.append(
                Issue(
                    "warning",
                    "zero_spend",
                    f"{channel_name(channel)} no tiene gasto en {zeros} de {len(spend)} periodos. "
                    "Es normal si estuvo parado; si no, falta información",
                )
            )
        if spend.std() / spend.mean() < MIN_SPEND_VARIATION:
            issues.append(
                Issue(
                    "warning",
                    "low_spend_variation",
                    f"El gasto de {channel_name(channel)} casi no cambia, así que no se puede "
                    "medir bien su efecto",
                )
            )
        issues += _tracking(table, channel, config)
    correlation = table[active].astype(float).corr().to_numpy()
    for i, first in enumerate(active):
        for j, second in enumerate(active[i + 1 :], start=i + 1):
            if correlation[i, j] > MAX_CORRELATION:
                names = [
                    channel_name(column.removesuffix(f"_{SPEND}")) for column in (first, second)
                ]
                issues.append(
                    Issue(
                        "warning",
                        "correlated_channels",
                        f"{names[0]} y {names[1]} suben y bajan a la vez. El modelo no podrá "
                        "separar bien cuánto aporta cada uno",
                    )
                )
    return issues


def _oddities(table: pd.DataFrame, config: ClientConfig) -> list[Issue]:
    """Weeks that nothing in the data explains. They end up credited to some channel."""
    weeks = by_week(table, config)
    issues = []
    sales, jump = odd_sales(weeks, config)
    if jump is not None:
        issues.append(
            Issue(
                "warning",
                "sales_jump",
                f"Desde la semana del {jump.date:%d/%m/%Y}, más o menos, las ventas quedan un "
                f"{abs(jump.gap):.0%} por {'encima' if jump.gap > 0 else 'debajo'} de lo que "
                "venían siendo y ningún dato lo explica. Mira qué cambió: precios, web, "
                "catálogo, países o cómo se cuentan las ventas",
            )
        )
    if sales:
        issues.append(
            Issue(
                "warning",
                "odd_sales",
                f"Ventas muy raras que ningún dato explica: {_listed(sales)}. Si hubo falta de "
                "stock, un pedido grande, una promoción o un fallo de la web, apúntalo. Si no, "
                "el modelo puede dar esas ventas a un canal que no las consiguió",
            )
        )
    for channel in config.channel_names:
        if spend := odd_spend(weeks, channel, config.commercial_date_names):
            when = ", ".join(f"{week.date:%d/%m/%Y}" for week in spend[:MAX_LISTED])
            issues.append(
                Issue(
                    "warning",
                    "odd_spend",
                    f"El gasto de {channel_name(channel)} es más de cinco veces el habitual en la "
                    f"semana del {when}. Comprueba que no sobre un cero",
                )
            )
    return issues


def _listed(weeks: list[OddWeek]) -> str:
    """The biggest gaps, in order of date."""
    biggest = sorted(weeks, key=lambda week: -abs(week.gap))[:MAX_LISTED]
    words = [f"{w.date:%d/%m/%Y} ({w.gap:+.0%})" for w in sorted(biggest, key=lambda w: w.date)]
    rest = len(weeks) - len(biggest)
    return "semanas del " + ", ".join(words) + (f" y {rest} más" if rest else "")


def _tracking(table: pd.DataFrame, channel: str, config: ClientConfig) -> list[Issue]:
    """Flag lasting jumps in ratios that should be stable."""
    window = 6 if config.frequency == "weekly" else 28
    ratios = (
        (CONVERSIONS, CLICKS, "conversiones por clic"),
        (IMPRESSIONS, SPEND, "impresiones por euro"),
    )
    issues = []
    for top, bottom, label in ratios:
        columns = [media_column(channel, metric) for metric in (top, bottom)]
        if not set(columns) <= set(table.columns):
            continue
        numerator, denominator = (table[column].astype(float) for column in columns)
        valid = denominator > 0
        ratio = (numerator[valid] / denominator[valid]).reset_index(drop=True)
        dates = table.loc[valid, DATE].reset_index(drop=True)
        if len(ratio) < 2 * window or ratio.max() == 0:
            continue
        # Medians ignore short peaks such as Black Friday.
        floor = ratio[ratio > 0].median() / 1000
        medians = ratio.rolling(window).median().clip(lower=floor)
        change = np.log(medians.shift(-window) / medians).abs()
        if change.max() > np.log(TRACKING_FACTOR):
            day = dates.iloc[int(change.idxmax()) + 1].date()
            issues.append(
                Issue(
                    "warning",
                    "tracking_change",
                    f"{channel_name(channel)}: las {label} cambian de golpe hacia el {day}. Puede "
                    "ser un cambio en la medición y no en el rendimiento",
                )
            )
    return issues
