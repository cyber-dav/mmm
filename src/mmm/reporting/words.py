"""Advice in words, the same ones in the report and in the application."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from mmm.config import ClientConfig
from mmm.optimization.advice import FIRST_STEP, Advice, ChannelAdvice
from mmm.optimization.experiments import ERROR
from mmm.optimization.profit import LOSES
from mmm.reporting.formats import channel_name, money, number, percent, span

DESIGNS = {
    "apagar": "Apaga ese canal en la mitad de las zonas durante al menos cuatro semanas, déjalo "
    "igual en la otra mitad y compara las ventas.",
    "subir_y_bajar": "Durante al menos cuatro semanas, gasta la mitad en la mitad de las zonas y "
    "un 50 % más en la otra mitad. El gasto total no cambia. Después compara las ventas.",
}
PAYS = {
    "gana": "gana dinero",
    "pierde": "pierde dinero",
    "dudoso": "no está claro si gana o pierde dinero",
}


@dataclass(frozen=True)
class Phrases:
    """What to do with a channel: the decision, how to do it, how sure it is and why."""

    title: str
    how: str
    certainty: str
    why: str


def unit(config: ClientConfig) -> str:
    """Name of a period."""
    return "semana" if config.frequency == "weekly" else "día"


def coin(config: ClientConfig) -> str:
    """Name of one unit of the client's currency."""
    return {"EUR": "euro", "USD": "dólar"}.get(config.currency, config.currency)


def phrases(config: ClientConfig, c: ChannelAdvice, needed: float | None) -> Phrases:
    """Explain the advice of a channel."""
    usual, step, target = (money(x, config.currency) for x in (c.usual, c.step, c.target))
    period, change = unit(config), c.step - c.usual
    if not change:
        title = "Probar antes de mover" if c.action == "probar" else "Mantener"
        how = f"Sigue en {usual} por {period}."
        if c.action == "probar":
            how = f"Sigue en {usual} por {period} hasta hacer una prueba."
        if c.weak:
            certainty = "Seguridad baja: los datos no bastan para saber cuánto vende este canal"
        elif c.action == "probar":
            certainty = "Seguridad baja: los datos no bastan para decidir"
        elif c.held:
            certainty = (
                "No conviene subirlo sin una prueba: quien busca tu marca muchas veces iba a "
                "comprar igual"
            )
        else:
            certainty = "No hay un cambio que compense"
    else:
        verb = "subir" if change > 0 else "bajar"
        title = f"Probar a {verb}" if c.action == "probar" else verb.capitalize()
        how = f"De {usual} a {step} por {period}"
        how += " durante cuatro semanas." if c.action == "probar" else "."
        if target != step:
            how += f" Si las ventas responden, hasta {target}."
        if c.certainty == "clara":
            certainty = "Seguridad alta: lo respalda un experimento"
        elif c.action == "bajar" and c.weak:
            certainty = (
                "No sabemos cuánto vende, pero casi seguro que lo último que gastas no llega a "
                "pagar lo que cuesta"
            )
        elif c.action == "bajar" and c.zones == "cambia":
            certainty = (
                "Seguridad buena: lo dicen las ventas por zona. En nuestros ensayos con tiendas "
                "inventadas acertaron los 16 avisos de este tipo"
            )
        elif c.action == "bajar":
            certainty = (
                "Seguridad buena: en nuestros ensayos con tiendas inventadas, este aviso acertó "
                "en 41 de 43 casos"
            )
        else:
            certainty = (
                "Seguridad limitada: los datos apuntan ahí, pero puede fallar sin un experimento"
            )
    ends = span(*(number(x, 1) for x in c.next_euro))
    likely = f"{ends} " if c.likely is None else f"{number(c.likely, 1)} (rango de {ends}) "
    why = f"Según el cálculo, un {coin(config)} más traería {likely}en ventas."
    if c.pays is not None and needed is not None:
        why += f" Con tu margen hacen falta {number(needed, 1)} para no perder"
        if c.zones == "cambia" and c.pays == LOSES:
            why += (
                ". Eso solo no lo aclara, pero al comparar unas zonas con otras sale que "
                "pierde dinero."
            )
        elif c.zones == "cambia":
            why += (
                ". Parece que gana dinero, pero la comparación entre zonas no lo confirma: "
                "no está claro."
            )
        else:
            why += f", así que {PAYS[c.pays]}, según el modelo."
            if c.zones == "coincide":
                why += " Al comparar unas zonas con otras sale lo mismo."
    return Phrases(title, how, certainty, why)


def headline(
    config: ClientConfig, given: Advice, total: Mapping[str, Any] | None = None
) -> list[str]:
    """The decision about the whole budget, in one or two sentences.

    Args:
        config: Configuration of the client.
        given: Advice by channel, which goes first.
        total: Advice on the total, as ``TotalBudget.to_dict``, for when no channel stands out.
    """
    if given.blockers:
        return [
            "No muevas el presupuesto con este análisis.",
            "Antes hay que resolver las comprobaciones pendientes.",
        ]
    usual, step = given.total
    amounts = [money(x, config.currency) for x in (usual, step)]
    if total and total["verdict"] == "gastar_menos" and step >= usual * 0.99:
        first = max(total["best"], usual * (1 - FIRST_STEP))
        return [
            f"Gasta menos en total: de {amounts[0]} a {money(first, config.currency)} por "
            f"{unit(config)}.",
            "Ningún canal pierde dinero con claridad por sí solo, pero todos juntos sí gastan de "
            "más. En Presupuesto está el reparto. Solo cuenta la primera compra: si tus clientes "
            "repiten, puedes gastar algo más.",
        ]
    if all(c.step == c.usual for c in given.channels):
        return [
            "Mantén el reparto actual.",
            "Con estos datos no hay un cambio que venda más con suficiente seguridad.",
        ]
    if step < usual * 0.99:
        return [
            f"Gasta menos en total: de {amounts[0]} a {amounts[1]} por {unit(config)}.",
            "Hay canales donde lo último que gastas trae menos de lo que cuesta con tu margen. "
            "Quítalo de ahí y no lo pongas en otro sitio hasta saber dónde gana dinero. Solo "
            "cuenta la primera compra de cada cliente.",
        ]
    if step > usual * 1.01:
        return [
            f"Puedes gastar algo más: de {amounts[0]} a {amounts[1]} por {unit(config)}.",
            "Hazlo como prueba de cuatro semanas y sigue solo si las ventas responden.",
        ]
    return [
        "Gasta lo mismo en total, repartido de otra forma.",
        "Empieza por un cambio pequeño, mantenlo cuatro semanas y sigue solo si las ventas "
        "responden.",
    ]


def caution(config: ClientConfig, given: Advice) -> str:
    """Why a change to test is not a certainty, if there is any."""
    if not any(c.action == "probar" and c.step != c.usual for c in given.channels):
        return ""
    return (
        "En nuestros ensayos con las tiendas inventadas más realistas, lo que de verdad traía "
        f"un {coin(config)} más quedó fuera del rango calculado en unos 4 de cada 10 casos."
    )


def experiment_words(given: Advice) -> str:
    """Which experiment would help most, and what it would bring."""
    if not given.test:
        return ""
    text = (
        f"Una prueba con {channel_name(given.test)}. {DESIGNS[given.test_design or 'apagar']} "
        "Es donde más dinero depende de un dato poco seguro."
    )
    width = given.test_width
    if width is not None and width[1] < width[0]:
        text += (
            " El rango de su siguiente euro sería alrededor de un "
            f"{percent(1 - width[1] / width[0])} más estrecho, si la prueba mide con un error del "
            f"{percent(ERROR)}."
        )
    return text
