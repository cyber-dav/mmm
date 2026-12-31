"""Client report: plain language first, technical detail at the end."""

import base64
import mimetypes
from collections.abc import Sequence
from html import escape
from pathlib import Path
from string import Template
from typing import Any

import numpy as np
import pandas as pd

from mmm.config import ClientConfig
from mmm.evaluation.checks import MIN_MEASURABLE, Check, passes
from mmm.evaluation.sensitivity import CONFIDENT, order_probability
from mmm.ingest.schema import DATE, SALES
from mmm.models.base import interval
from mmm.models.pymc_marketing_model import PyMCMarketingMMM
from mmm.optimization.advice import Advice, advice
from mmm.optimization.experiments import ERROR
from mmm.reporting import charts
from mmm.reporting.formats import between, channel_name, compact, money, number, percent
from mmm.runs import GOOGLE, Run

TEMPLATE = Path(__file__).with_name("template.html")
CHECK_NAMES = {
    "rhat": "Convergencia (R-hat)",
    "ess": "Muestras efectivas",
    "divergences": "Divergencias",
    "posterior_predictive": "Ajuste a las ventas",
    "plausibility": "Resultados razonables",
    "channel_share": "Peso de un canal",
    "roas_range": "ROAS fuera de lo habitual",
    "weak_evidence": "Canal con pocas pruebas",
    "sign": "Sentido de los efectos",
    "backtest": "Predicción de semanas no vistas",
    "sensitivity": "Cambio de supuestos",
    "draft": "Cálculo completo",
    "fit": "Cálculo",
}
STATUS_NAMES = {"ok": "Correcto", "aviso": "Aviso", "fallo": "Fallo"}
NOT_PROOF = (
    "Descartan errores de cálculo y malas predicciones, pero no demuestran que el reparto entre "
    "canales sea exacto."
)
LIMITATIONS = (
    "<strong>Son estimaciones, no medidas.</strong> El modelo busca qué reparto encaja con el "
    "histórico. Que dos cosas ocurran a la vez no demuestra que una cause la otra.",
    "<strong>Si se invierte más justo cuando ya se iba a vender más</strong>, como en rebajas, "
    "parte de esas ventas puede acabar atribuida a los anuncios.",
    "<strong>Los canales pequeños no se miden bien.</strong> Con alrededor del 1 o 2 % de las "
    "ventas, el resultado depende más de los supuestos del modelo que de los datos.",
    "<strong>Mira los rangos, no el punto.</strong> Si los rangos de dos canales se solapan "
    "mucho, no se puede asegurar cuál rinde más. En nuestras pruebas, el valor real cayó casi "
    "siempre dentro del rango, pero no siempre.",
    "<strong>La mejor comprobación es un experimento</strong>, como apagar un canal unas semanas "
    "en parte del país. Su resultado se puede añadir al modelo para afinarlo.",
)


def build_report(run: Run) -> str:
    """Write the report of a run as a single HTML page."""
    config, table, model = run.config(), run.dataset().table, run.model()
    checks = run.checks()
    budget = _current_budget(run)
    parts = {
        "unit": _unit(config),
        "title": escape(f"Qué aporta la publicidad a {config.brand.name or config.client}"),
        "subtitle": escape(_subtitle(config, table)),
        "color": config.brand.color,
        "logo": _logo(config.brand.logo),
        "status": _status(checks),
        "advice": _advice(config, advice(run, model)),
        "summary": _summary(run, config, model, budget),
        **_contributions(config, model),
        **_returns(model),
        "google": _google(run),
        "curves": _curves(config, model),
        "budget": _budget(config, budget),
        "limitations": "".join(f"<li>{text}</li>" for text in _limitations(run)),
        "checks": _checks(checks),
        "fit_chart": _fit(table, model),
        "backtest": _backtest(run.read_table("backtest.csv")),
        "sensitivity": _sensitivity(run.read_table("sensitivity.csv")),
        "controls": _controls(config, model),
        "metadata": _metadata(run, config),
    }
    return Template(TEMPLATE.read_text(encoding="utf-8")).substitute(parts)


def _current_budget(run: Run) -> dict[str, Any] | None:
    """Saved allocation, blocked if a later check found a reason to."""
    if not (run.folder / "budget.json").is_file():
        return None
    budget = dict(run.read_json("budget.json"))
    if reasons := run.blockers():
        budget |= {"verdict": "bloqueado", "reasons": reasons}
    return budget


def _subtitle(config: ClientConfig, table: pd.DataFrame) -> str:
    first, last = table[DATE].iloc[0], table[DATE].iloc[-1]
    unit = "semanas" if config.frequency == "weekly" else "días"
    return f"Del {first:%d/%m/%Y} al {last:%d/%m/%Y} · {len(table)} {unit}"


def _logo(path: str | None) -> str:
    if path is None:
        return ""
    kind = mimetypes.guess_type(path)[0] or "image/png"
    data = base64.b64encode(Path(path).read_bytes()).decode("ascii")
    return f'<img alt="" src="data:{kind};base64,{data}">'


def _unit(config: ClientConfig) -> str:
    return "semana" if config.frequency == "weekly" else "día"


def _status(checks: list[Check]) -> str:
    if not passes(checks):
        kind, title = "fallo", "No entregar al cliente: hay comprobaciones sin superar"
        text = (
            "Los resultados pueden ser incorrectos. No se recomienda ningún cambio de presupuesto."
        )
    elif any(check.status == "aviso" for check in checks):
        kind, title = "aviso", "Comprobaciones superadas, con avisos"
        text = f"Alguna conclusión no está clara. {NOT_PROOF}"
    else:
        kind, title = "ok", "Comprobaciones superadas"
        text = NOT_PROOF
    reasons = "".join(
        f"<li>{escape(check.message)}</li>" for check in checks if check.status == kind != "ok"
    )
    return f'<div class="status {kind}"><strong>{title}</strong>{text}<ul>{reasons}</ul></div>'


ACTIONS = {
    "subir": "Subir",
    "bajar": "Bajar",
    "mantener": "Mantener",
    "probar": "Probar antes de mover",
}
CERTAINTY = {
    "clara": "Seguridad alta: lo respalda un experimento",
    "probable": "Seguridad limitada: los datos apuntan ahí, pero puede fallar sin un experimento",
    "dudosa": "Seguridad baja: los datos no bastan para decidir",
    None: "No hay un cambio que compense",
}


PAYS = {
    "gana": "gana dinero",
    "pierde": "pierde dinero",
    "dudoso": "no está claro si gana o pierde dinero",
}
DESIGNS = {
    "apagar": "Apaga ese canal en la mitad de las zonas durante al menos cuatro semanas, déjalo "
    "igual en la otra mitad y compara las ventas.",
    "subir_y_bajar": "Durante al menos cuatro semanas, gasta la mitad en la mitad de las zonas y "
    "un 50 % más en la otra mitad. El gasto total no cambia. Después compara las ventas.",
}


def _advice(config: ClientConfig, given: Advice) -> str:
    """What to do now, before any chart."""
    out = "<h2>Qué hacer ahora</h2>"
    if given.blockers:
        return (
            f"{out}<p><strong>No muevas el presupuesto con este análisis.</strong> Antes hay que "
            "resolver las comprobaciones de arriba.</p>"
        )
    unit, moves = _unit(config), {"subir", "bajar"}
    if any(c.action in moves for c in given.channels):
        out += (
            "<p>Gasta lo mismo en total, repartido de otra forma. Empieza por un cambio pequeño, "
            "mantenlo cuatro semanas y sigue solo si las ventas responden.</p>"
        )
    else:
        out += (
            "<p><strong>Mantén el reparto actual.</strong> Con estos datos no hay un cambio que "
            "venda más con suficiente seguridad.</p>"
        )
    if any(c.action in moves and c.certainty != "clara" for c in given.channels):
        out += (
            "<p><strong>Tómalo como una prueba, no como una certeza.</strong> En nuestros ensayos "
            "con las tiendas inventadas más realistas, lo que de verdad traía "
            f"un {_coin(config)} más quedó fuera del rango calculado en unos 4 "
            "de cada 10 casos.</p>"
        )
    order = ["subir", "bajar", "probar", "mantener"]
    for c in sorted(given.channels, key=lambda c: order.index(c.action)):
        usual, step, target = (money(x, config.currency) for x in (c.usual, c.step, c.target))
        text = f"Sigue en {usual} por {unit}."
        if c.action in moves:
            text = f"De {usual} a <strong>{step} por {unit}</strong>."
            if target != step:
                text += f" Si funciona, hasta {target}."
        low, high = (number(x, 1) for x in c.next_euro)
        out += (
            f'<div class="advice {c.action}"><h3>{escape(channel_name(c.channel))}</h3>'
            f"<strong>{ACTIONS[c.action]}</strong><p>{text}</p>"
            f'<p class="note">{CERTAINTY[c.certainty]}. Según el cálculo, '
            f"un {_coin(config)} más traería entre "
            f"{low} y {high} en ventas.{_pays(config, c.pays, given.break_even)}</p></div>"
        )
    if given.test:
        name = escape(channel_name(given.test))
        out += (
            f"<p><strong>Qué afinaría más el resultado:</strong> una prueba con {name}. "
            f"{DESIGNS[given.test_design or 'apagar']} Es donde más dinero depende de un dato "
            f"poco seguro.{_narrowing(given.test_width)}</p>"
        )
    return out


def _pays(config: ClientConfig, pays: str | None, needed: float | None) -> str:
    """Whether the next euro earns money, if the margin of the client is known."""
    if pays is None or needed is None:
        return ""
    return (
        f" Con tu margen hacen falta {number(needed, 1)} para no perder, así que "
        f"<strong>{PAYS[pays]}</strong>, según el modelo."
    )


def _narrowing(width: tuple[float, float] | None) -> str:
    if width is None or width[1] >= width[0]:
        return ""
    return (
        f" El rango de su siguiente euro sería alrededor de un "
        f"{percent(1 - width[1] / width[0])} más estrecho, si la prueba mide con un error del "
        f"{percent(ERROR)}."
    )


def _coin(config: ClientConfig) -> str:
    return {"EUR": "euro", "USD": "dólar"}.get(config.currency, config.currency)


def _summary(
    run: Run, config: ClientConfig, model: PyMCMarketingMMM, budget: dict[str, Any] | None
) -> str:
    if not passes(run.checks()):
        return (
            "<li>Las cifras de este informe son provisionales y no permiten sacar "
            "conclusiones.</li>"
        )
    sales = float(run.dataset().table[SALES].sum())
    _, low, high = interval(model.media_draws().sum(axis=(1, 2)))
    share = between(percent(low / sales), percent(high / sales))
    items = [
        f"<strong>La publicidad de pago aportó {share} de las ventas</strong>, "
        f"{between(*_moneys(low, high, config))} en todo el periodo.",
        _ranking(model),
    ]
    if budget is not None:
        items.append(_budget_sentence(config, budget))
    return "".join(f"<li>{item}</li>" for item in items)


def _moneys(low: float, high: float, config: ClientConfig) -> tuple[str, str]:
    return money(low, config.currency), money(high, config.currency)


def _ranking(model: PyMCMarketingMMM) -> str:
    """Say which channel returns more only if the data can tell them apart."""
    order = order_probability(model.roas_draws()[1])
    names = [channel_name(name) for name in model.channels]
    clear = []
    for i, name in enumerate(names):
        beaten = [other for j, other in enumerate(names) if order[i, j] > CONFIDENT]
        if beaten:
            *rest, last = beaten
            clear.append(f"{name} más que {', '.join(rest)}{' y ' if rest else ''}{last}")
    if not clear:
        return (
            "<strong>No concluyente: no está claro en qué canal rinde más el siguiente "
            "euro.</strong> Los rangos se solapan. Un experimento ayudaría a decidirlo."
        )
    return (
        f"<strong>Qué canal rinde más con el siguiente euro:</strong> {escape('; '.join(clear))}."
    )


def _table(header: Sequence[str], rows: Sequence[Sequence[str]], kind: str = "") -> str:
    head = "".join(f"<th>{escape(cell)}</th>" for cell in header)
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f'<table class="{kind}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def _colors(model: PyMCMarketingMMM) -> dict[str, int]:
    return charts.slots([channel_name(name) for name in model.channels])


def _contributions(config: ClientConfig, model: PyMCMarketingMMM) -> dict[str, str]:
    parts = model.contributions()
    total = float(parts["media"].sum())
    chart: list[charts.Row] = []
    rows = []
    for row in parts.to_dict("records"):
        name, low, high = channel_name(str(row["canal"])), row["minimo"], row["maximo"]
        share = f"{percent(low / total)} a {percent(high / total)}"
        if row["canal"] in model.channels:
            chart.append((name, row["media"] / total, low / total, high / total, share))
        rows.append((name, share, " a ".join(_moneys(low, high, config))))
    return {
        "contributions_chart": charts.ranges(
            sorted(chart, key=lambda r: -r[1]),
            percent,
            "Parte de las ventas que aporta cada canal",
            colors=_colors(model),
        ),
        "contributions_table": _table(("Canal", "Parte de las ventas", "Ventas"), rows),
    }


def _returns(model: PyMCMarketingMMM) -> dict[str, str]:
    table = model.roas().to_dict("records")
    out, columns = {}, []
    for metric, key, title in (
        ("roas_marginal", "marginal_chart", "Ventas que daría el siguiente euro"),
        ("roas", "roas_chart", "Ventas por cada euro gastado"),
    ):
        rows: list[charts.Row] = []
        for row in table:
            value, low, high = row[metric], row[f"{metric}_minimo"], row[f"{metric}_maximo"]
            words = f"{number(low, 1)} a {number(high, 1)}"
            rows.append((channel_name(str(row["canal"])), value, low, high, words))
        columns.append([row[4] for row in rows])
        ordered = sorted(rows, key=lambda r: -r[1])
        out[key] = charts.ranges(ordered, compact, title, 1.0, _colors(model))
    names = [channel_name(str(row["canal"])) for row in table]
    header = ("Canal", "El siguiente euro", "De media (ROAS)")
    out["roas_table"] = _table(header, list(zip(names, *columns, strict=True)))
    return out


def _google(run: Run) -> str:
    """Separate reading for Google, if the client has brand searches."""
    if not (run.folder / GOOGLE).is_file():
        return ""
    reading = run.read_json(GOOGLE)
    failed = [check["message"] for check in reading["checks"] if check["status"] == "fallo"]
    out = "<h2>Google, medido aparte</h2>"
    if failed or not passes(run.checks()):
        reasons = "".join(f"<li>{escape(reason)}</li>" for reason in failed)
        text = "Este cálculo no ha superado sus comprobaciones y no se muestran sus cifras."
        if not failed:
            text = "El análisis tiene comprobaciones sin superar y no se muestran estas cifras."
        return f"{out}<p>{text}</p><ul>{reasons}</ul>"
    rows = [
        (
            channel_name(row["canal"]),
            f"{number(row['roas_marginal_minimo'], 1)} a {number(row['roas_marginal_maximo'], 1)}",
            f"{number(row['roas_minimo'], 1)} a {number(row['roas_maximo'], 1)}",
        )
        for row in reading["channels"]
    ]
    small = [channel_name(row["canal"]) for row in reading["channels"] if not row["medible"]]
    out += (
        "<p>Quien busca la tienda por su nombre ya venía con intención de comprar. Este segundo "
        "cálculo tiene en cuenta cuánta gente la busca, para no apuntar a Google ventas que "
        "habrían llegado igual. <strong>Para Google, usa estas cifras en lugar de las "
        "anteriores.</strong> No se pueden sumar a las de los demás canales.</p>"
        f'<div class="scroll">{_table(("Canal", "El siguiente euro", "De media (ROAS)"), rows)}'
        '</div><p class="note">En nuestras pruebas con tiendas inventadas, este cálculo se '
        "equivoca menos con Google, pero todavía suele salir alto.</p>"
    )
    if small:
        out += (
            f"<p><strong>{escape(' y '.join(small))}:</strong> puede que "
            f"{'venda' if len(small) == 1 else 'vendan'} menos del "
            f"{percent(MIN_MEASURABLE)} del total, demasiado poco para medirlo bien. Toma sus "
            "cifras como orientativas.</p>"
        )
    return out


def _curves(config: ClientConfig, model: PyMCMarketingMMM) -> str:
    spend = model.training_spend()
    curves = model.response_curves()
    top = float(curves["maximo"].max())
    colors = _colors(model)
    out = []
    for channel in model.channels:
        rows = curves[curves["canal"] == channel]
        name = channel_name(channel)
        spent, sales, low, high = (
            rows[column].to_numpy(dtype=float) for column in ("gasto", "ventas", "minimo", "maximo")
        )
        now, seen = float(spend[channel].mean()), float(spend[channel].max())
        title = f"Ventas de {name} según su gasto, en {config.currency}"
        svg = charts.curve(spent, sales, low, high, now, seen, top, compact, title, colors[name])
        out.append(f"<figure><h3>{escape(name)}</h3>{svg}</figure>")
    return "".join(out)


def _budget_sentence(config: ClientConfig, budget: dict[str, Any]) -> str:
    _, low, high = budget["gain"]
    amounts = " y ".join(_moneys(low, high, config))
    if budget["verdict"] == "recomendado":
        return (
            f"<strong>Repartir el mismo presupuesto de otra forma daría más ventas</strong>, según "
            f"el modelo: entre {amounts} más por {_unit(config)}."
        )
    if budget["verdict"] == "bloqueado":
        return "<strong>No se recomienda ningún reparto de presupuesto</strong> con este análisis."
    if budget["verdict"] == "desaconsejado":
        return f"<strong>Este reparto vendería menos</strong>: el cambio sería de {amounts}."
    return (
        f"<strong>No concluyente: no está claro que otro reparto venda más.</strong> El cambio "
        f"estaría entre {amounts} por {_unit(config)}."
    )


def _budget(config: ClientConfig, budget: dict[str, Any] | None) -> str:
    if budget is None:
        return ""
    reasons = "".join(f"<li>{escape(reason)}</li>" for reason in budget["reasons"])
    out = f"<h2>Reparto del presupuesto</h2><p>{_budget_sentence(config, budget)}</p>"
    out += f"<ul>{reasons}</ul>"
    if budget["verdict"] == "bloqueado":  # numbers would be read as advice
        return out
    rows = [
        (
            channel_name(row["canal"]),
            money(row["gasto_actual"], config.currency),
            money(row["gasto_nuevo"], config.currency),
            " a ".join(_moneys(row["cambio_minimo"], row["cambio_maximo"], config)),
        )
        for row in budget["channels"]
    ]
    header = ("Canal", "Reparto habitual", "Reparto probado", "Cambio en ventas")
    note = (
        f"Cantidades por {_unit(config)}. El reparto habitual es el de los últimos 13 periodos, "
        "con el mismo total. Busca más ventas, no más beneficio."
    )
    return f'{out}<div class="scroll">{_table(header, rows)}</div><p class="note">{note}</p>'


def _limitations(run: Run) -> list[str]:
    return [*LIMITATIONS, *(escape(issue.message) + "." for issue in run.dataset().issues)]


def _checks(checks: list[Check]) -> str:
    rows = [(CHECK_NAMES.get(c.name, c.name), STATUS_NAMES[c.status], c.message) for c in checks]
    return _table(("Comprobación", "Resultado", "Detalle"), rows, "text")


def _fit(table: pd.DataFrame, model: PyMCMarketingMMM) -> str:
    expected = model.fitted_values()
    return charts.fit_lines(
        [f"{date:%d/%m/%y}" for date in table[DATE]],
        table[SALES].to_numpy(dtype=float),
        np.maximum(expected["minimo"].to_numpy(dtype=float), 0),
        expected["maximo"].to_numpy(dtype=float),
        compact,
        "Ventas reales y rango esperado",
    )


def _backtest(result: pd.DataFrame | None) -> str:
    if result is None:
        return ""
    rows = [
        (
            f"{pd.Timestamp(row['desde']):%d/%m/%Y} a {pd.Timestamp(row['hasta']):%d/%m/%Y}",
            percent(row["mape"], 1),
            percent(row["wmape"], 1),
            number(row["r2"], 2),
            percent(row["cobertura_90"]),
            percent(row["wmape_repetir"], 1) if pd.notna(row["wmape_repetir"]) else "Sin datos",
        )
        for row in result.to_dict("records")
    ]
    header = ("Periodo", "MAPE", "WMAPE", "R²", "Dentro del rango", "WMAPE al repetir otro año")
    return (
        "<h3>Predicción de periodos que el modelo no había visto</h3>"
        f'<div class="scroll">{_table(header, rows)}</div>'
    )


def _sensitivity(result: pd.DataFrame | None) -> str:
    if result is None or result.empty:
        return ""
    rows = [
        (
            row["cambio"],
            f"{channel_name(row['mejor'])} por encima de {channel_name(row['peor'])}",
            percent(row["probabilidad"]),
            percent(row["probabilidad_con_cambio"]),
        )
        for row in result.to_dict("records")
    ]
    header = ("Supuesto cambiado", "Conclusión", "Probabilidad", "Con el cambio")
    return (
        "<h3>Qué pasa con otros supuestos</h3>"
        f'<div class="scroll">{_table(header, rows, "text")}</div>'
    )


def _controls(config: ClientConfig, model: PyMCMarketingMMM) -> str:
    rows = [
        (
            channel_name(str(row["variable"])),
            " a ".join(_moneys(row["minimo"], row["maximo"], config)),
        )
        for row in model.control_effects().to_dict("records")
    ]
    return _table(("Factor", "Efecto en ventas"), rows)


def _metadata(run: Run, config: ClientConfig) -> str:
    data = run.metadata
    rows = [
        ("Identificador", run.id),
        ("Fecha", str(data["created"])),
        ("Huella de los datos", str(data["data_hash"])[:16]),
        ("Versión del código", str(data["code_version"])),
        ("Motor", str(data["engine"])),
        ("Semilla", str(data["seed"])),
        ("Supuestos de partida", config.priors),
        ("Saturación y ventana de arrastre", f"{config.saturation}, {config.adstock_window}"),
        ("Experimentos incluidos", str(len(config.experiments))),
        ("Nivel de los rangos", "90 %"),
    ]
    return _table(("Dato", "Valor"), rows, "text")
