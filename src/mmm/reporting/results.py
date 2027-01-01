"""Every figure of a run, ready for the screens of the application and for Excel."""

import json
from dataclasses import replace
from typing import Any

import numpy as np
import pandas as pd

from mmm.evaluation.checks import passes
from mmm.features.design import SHARED
from mmm.features.transforms import Array
from mmm.ingest.schema import DATE, SALES, SPEND, media_column
from mmm.models.base import interval
from mmm.models.pymc_marketing_model import PyMCMarketingMMM
from mmm.optimization.advice import ChannelAdvice, advice
from mmm.optimization.budget import usual_plan
from mmm.optimization.profit import pooled
from mmm.reporting import cards
from mmm.reporting.formats import channel_name, estimate, number
from mmm.reporting.shop import shop_facts
from mmm.reporting.words import caution, coin, experiment_words, headline, phrases, unit
from mmm.runs import GOOGLE, Run

RESULTS = "results.json"
# Raise it when the content changes, so that runs already made are read again.
VERSION = 3
# Points of each curve, up to half again the highest spend seen.
CURVE = np.linspace(0, 1.5, 31)
VALUE = "valor"


def results(run: Run, model: PyMCMarketingMMM | None = None) -> dict[str, Any]:
    """Read the figures of a run, or work them out the first time."""
    if (run.folder / RESULTS).is_file():
        saved = dict(run.read_json(RESULTS))
        if saved.get("version") == VERSION:
            return saved
    found = build_results(run, model or run.model())
    text = json.dumps(found, ensure_ascii=False, separators=(",", ":"))
    (run.folder / RESULTS).write_text(text, encoding="utf-8")
    return found


def build_results(run: Run, model: PyMCMarketingMMM) -> dict[str, Any]:
    """Work out every figure of a run."""
    config, table = run.config(), run.dataset().table
    media, sales = model.media_draws(), table[SALES].to_numpy(dtype=float)
    given = advice(run, model)
    known = given.channels or _without_advice(model)
    dates = pd.to_datetime(table[DATE])
    factors = list(dict.fromkeys(_factor(str(x)) for x in model.control_effects()["variable"]))
    origin = cards.Origin(
        config,
        len(table),
        f"{dates.iloc[0]:%d/%m/%Y}",
        f"{dates.iloc[-1]:%d/%m/%Y}",
        [*factors, "la época del año"],
    )
    average, _ = model.roas_draws()
    marginal = pooled([way.roas_draws()[1] for way in run.ways(model)])
    carry, spend = model.carryover_draws(), model.training_spend()
    curves = model.steady_draws(CURVE[:, None] * spend.max().to_numpy())
    expected = model.fitted_values()
    total = media.sum(axis=(1, 2))
    shop = shop_facts(run, model)
    whole, google = headline(config, given, shop["budget"]), _google(run)
    channels = []
    for j, (name, c) in enumerate(zip(model.channels, known, strict=True)):
        says = phrases(config, c, given.break_even)
        decision = f"{says.title}. {says.how}" if given.channels else whole[1]
        amounts, own = spend[name].to_numpy(dtype=float), media[:, :, j]
        part = own.sum(axis=1)
        claimed = _claimed(table, name)
        roas = average[:, j]
        shown = {
            "share": cards.share_card(origin, c, decision, part, part / sales.sum()),
            "roas": cards.average_card(origin, c, decision, roas, given.break_even, claimed),
            "next": cards.next_card(
                origin, c, given, marginal[:, j], (float(amounts.min()), float(amounts.max()))
            ),
            "lag": cards.lag_card(origin, c, carry[:, j, 0]),
        }
        if name in google:
            low, high, mid = (number(x, 1) for x in google[name]["next"])
            shown["next"] = replace(
                shown["next"],
                read=f"{shown['next'].read} Hay un segundo cálculo solo para Google, que tiene en "
                "cuenta cuánta gente busca la tienda por su nombre: da "
                f"{estimate(mid, low, high)}. Para Google fíjate más en ese, "
                "porque el general suele darle ventas de más.",
            )
        channels.append(
            {
                "channel": name,
                "name": channel_name(name),
                "slot": j + 1 if j < 8 else 0,
                "spend": _round(amounts),
                "sales": _bands(own),
                "total": _range(part),
                "share": _range(part / sales.sum(), 4),
                "roas": _range(roas, 3),
                "next": _range(marginal[:, j], 3),
                "carryover": [round(float(x), 4) for x in carry[:, j].mean(axis=0)],
                "claimed": claimed,
                "curve": {
                    "spend": _round(CURVE * amounts.max()),
                    **_bands(curves[:, :, j]),
                },
                "highest": float(amounts.max()),
                "usual": round(c.usual, 2),
                "advice": {
                    "action": c.action,
                    "certainty": c.certainty,
                    "pays": c.pays,
                    "weak": c.weak,
                    "held": c.held,
                    "step": round(c.step, 2),
                    "target": round(c.target, 2),
                    **vars(says),
                }
                if given.channels
                else None,
                "cards": {key: cards.to_dict(card) for key, card in shown.items()},
            }
        )
    return {
        "version": VERSION,
        "id": run.id,
        "created": run.metadata["created"],
        "draft": run.metadata["draft"],
        "currency": config.currency,
        "unit": unit(config),
        "coin": coin(config),
        "margin": config.margin,
        "needed": given.break_even or (1 / config.margin if config.margin else None),
        "passes": passes(run.checks()),
        "blockers": given.blockers,
        "checks": [check.to_dict() for check in run.checks()],
        "factors": origin.factors,
        "tested": sorted({experiment.channel for experiment in config.experiments}),
        "headline": whole,
        "caution": caution(config, given),
        "experiment": experiment_words(given),
        "test": given.test,
        "usual": round(sum(c.usual for c in known), 2),
        "step": round(sum(c.step for c in known), 2),
        "dates": [f"{date:%Y-%m-%d}" for date in dates],
        "sales": _round(sales),
        "expected": {
            "mid": _round(expected["media"].to_numpy()),
            "low": _round(expected["minimo"].to_numpy()),
            "high": _round(expected["maximo"].to_numpy()),
        },
        "ads": {
            "total": _range(total),
            "share": _range(total / sales.sum(), 4),
            "card": cards.to_dict(cards.ads_card(origin, total / sales.sum(), total, whole)),
        },
        "months": _months(dates, sales, spend, media),
        "google": google,
        "shop": shop,
        "channels": channels,
    }


def period(run: Run, model: PyMCMarketingMMM, start: str, end: str) -> dict[str, Any]:
    """Sales by origin between two dates, both included."""
    table = run.dataset().table
    dates = pd.to_datetime(table[DATE])
    chosen = ((dates >= pd.Timestamp(start)) & (dates <= pd.Timestamp(end))).to_numpy()
    if not chosen.any():
        raise ValueError("No hay datos entre esas fechas")
    return _part(
        table[SALES].to_numpy(dtype=float)[chosen],
        model.training_spend()[chosen],
        model.media_draws()[:, chosen],
    )


def _part(sales: Array, spend: pd.DataFrame, media: Array) -> dict[str, Any]:
    ads = media.sum(axis=(1, 2))
    return {
        "sales": round(float(sales.sum())),
        "base": _range(sales.sum() - ads),
        "ads": _range(ads),
        "channels": {
            str(name): _range(media[:, :, j].sum(axis=1))
            | {"spend": round(float(spend[name].sum()))}
            for j, name in enumerate(spend.columns)
        },
    }


def _months(
    dates: "pd.Series[pd.Timestamp]", sales: Array, spend: pd.DataFrame, media: Array
) -> list[dict[str, Any]]:
    keys = dates.dt.strftime("%Y-%m").to_numpy()
    out = []
    for key in dict.fromkeys(keys):
        rows = keys == key
        out.append({"month": key} | _part(sales[rows], spend[rows], media[:, rows]))
    return out


def _claimed(table: pd.DataFrame, name: str) -> float | None:
    """ROAS that the platform says, over the periods where it says something."""
    column = media_column(name, VALUE)
    if column not in table:
        return None
    given = table[column].notna()
    spend = float(table.loc[given, media_column(name, SPEND)].sum())
    return round(float(table.loc[given, column].sum()) / spend, 2) if spend > 0 else None


def _google(run: Run) -> dict[str, Any]:
    """Separate reading of the Google channels, if it exists and passed its checks."""
    if not (run.folder / GOOGLE).is_file():
        return {}
    reading = run.read_json(GOOGLE)
    if any(check["status"] == "fallo" for check in reading["checks"]):
        return {}
    return {
        row["canal"]: {
            key: [round(row[f"{metric}{end}"], 3) for end in ("_minimo", "_maximo", "")]
            for key, metric in (("next", "roas_marginal"), ("roas", "roas"))
        }
        for row in reading["channels"]
    }


def _without_advice(model: PyMCMarketingMMM) -> list[ChannelAdvice]:
    """Usual spend and next euro of a run that must not give advice."""
    usual = usual_plan(model)
    _, marginal = model.roas_draws()
    out = []
    for name, draws in zip(model.channels, marginal.T, strict=True):
        now = float(usual[name])
        mid, low, high = interval(draws)
        out.append(ChannelAdvice(name, "mantener", None, now, now, now, (low, high), likely=mid))
    return out


FACTORS = {
    "tendencia": "la tendencia",
    "festivos": "los festivos",
    "black_friday": "Black Friday",
    "navidad": "la Navidad",
    "promocion": "las promociones",
    "sin_stock": "la falta de stock",
    "organico_visitas": "las visitas orgánicas",
    SHARED: "los momentos en que suben todos los canales a la vez",
}


def _factor(name: str) -> str:
    return (
        "el día de la semana" if name.startswith("dia_") else FACTORS.get(name, channel_name(name))
    )


def _range(draws: Array, digits: int = 0) -> dict[str, float]:
    mid, low, high = interval(draws)
    return {"mid": round(mid, digits), "low": round(low, digits), "high": round(high, digits)}


def _bands(draws: Array) -> dict[str, list[float]]:
    low, high = np.quantile(draws, (0.05, 0.95), axis=0)
    return {"mid": _round(draws.mean(axis=0)), "low": _round(low), "high": _round(high)}


def _round(values: Array) -> list[float]:
    return [round(float(x), 1) for x in values]
