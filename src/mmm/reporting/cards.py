"""Cards that explain each number with the same six answers."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from mmm.config import ClientConfig
from mmm.features.transforms import Array
from mmm.models.base import interval
from mmm.optimization.advice import Advice, ChannelAdvice
from mmm.optimization.profit import UNCLEAR as DOUBTFUL
from mmm.reporting.formats import brief, channel_name, estimate, money, number, percent, span
from mmm.reporting.words import DESIGNS, coin, phrases, unit

# Out of how many equally likely results the odds are told.
DOTS = 20


@dataclass(frozen=True)
class Card:
    """What a number says, what to do with it and where it comes from.

    Attributes:
        title: Name of the number.
        value: The best estimate.
        span: Its range, which always goes next to it.
        says: What it says, in one sentence.
        do: What to do with it.
        read: How to read it.
        sure: How sure it is.
        source: Which data and which calculation it comes from.
        clear: What would settle it.
        dots: Equally likely results, from lowest to highest.
        needed: Result from which the channel pays for itself.
    """

    title: str
    value: str
    span: str
    says: str
    do: str
    read: str
    sure: str
    source: str
    clear: str
    dots: list[float] = field(default_factory=list)
    needed: float | None = None


@dataclass(frozen=True)
class Origin:
    """Data behind every number of a run."""

    config: ClientConfig
    periods: int
    first: str
    last: str
    factors: list[str]

    def text(self) -> str:
        """Where the numbers come from."""
        plural = {"semana": "semanas", "día": "días"}[unit(self.config)]
        out = (
            f"De comparar las ventas y el gasto de {self.periods} {plural}, del {self.first} al "
            f"{self.last}. El cálculo mira qué ventas suben y bajan al mover el gasto de cada canal"
        )
        if self.factors:
            *rest, last = self.factors
            names = f"{', '.join(rest)} y {last}" if rest else last
            out += f", una vez descontado lo que explican {names}"
        return f"{out}."

    def tested(self, channel: str) -> str:
        """Whether an experiment backs a channel."""
        if any(experiment.channel == channel for experiment in self.config.experiments):
            return " Usa también la prueba que hiciste con este canal."
        return " No hay ninguna prueba de este canal que lo confirme."


def dots(draws: Array) -> list[float]:
    """Equally likely results that sum up the draws."""
    return [float(x) for x in np.quantile(draws, (np.arange(DOTS) + 0.5) / DOTS)]


def _times(draws: Array, needed: float) -> int:
    return sum(value >= needed for value in dots(draws))


def _width(low: float, high: float) -> str:
    """How sure a range is, by its width."""
    if low <= 0 or high / low > 3:
        return "Poca. El rango es muy ancho"
    if high / low > 1.8:
        return "Media. El rango es ancho"
    return "Bastante, para un cálculo sin pruebas: el rango es estrecho"


UNCLEAR = ". No concluyente"
MIDDLE = " La primera cifra es la mejor estimación, no un dato seguro: vale cualquiera del rango."


def _three(draws: Array, digits: int | None = None) -> tuple[str, str, str]:
    """Best estimate and ends, as shares or with some decimals."""
    return tuple(  # type: ignore[return-value]
        percent(x) if digits is None else number(x, digits) for x in interval(draws)
    )


NOT_ALWAYS = (
    "En nuestros ensayos con tiendas inventadas, el valor real cayó casi siempre dentro del "
    "rango, pero no siempre."
)


def share_card(origin: Origin, c: ChannelAdvice, says: str, total: Array, share: Array) -> Card:
    """Sales that a channel brought."""
    name, currency = channel_name(c.channel), origin.config.currency
    ends = _three(share)
    amounts = (money(x, currency) for x in interval(total))
    return Card(
        title=f"Ventas que trajo {name}",
        value=ends[0],
        span=span(*ends[1:]) + (UNCLEAR if c.weak else ""),
        says=f"De cada 100 vendidos en la tienda, {name} trajo {_plain(ends)}. En dinero, "
        f"{estimate(*amounts)}, en todo el periodo.",
        do=says,
        read="Es lo que se habría dejado de vender sin este canal. No es lo que dice la "
        "plataforma, que suele apuntarse también a quien iba a comprar igual. Un canal grande "
        "no es por eso un canal rentable: para eso mira el siguiente euro.",
        sure=f"{_width(float(np.quantile(share, 0.05)), float(np.quantile(share, 0.95)))}. "
        f"{NOT_ALWAYS}",
        source=origin.text() + origin.tested(c.channel),
        clear="Una prueba con este canal en parte de las zonas.",
        dots=dots(share),
    )


def _plain(ends: tuple[str, str, str]) -> str:
    return estimate(*(end.removesuffix(" %") for end in ends))


def average_card(
    origin: Origin,
    c: ChannelAdvice,
    says: str,
    draws: Array,
    needed: float | None,
    claimed: float | None,
) -> Card:
    """Average ROAS of a channel."""
    name, money_name = channel_name(c.channel), coin(origin.config)
    _, low, high = interval(draws)
    ends = _three(draws, 1)
    read = (
        "Mira el conjunto de lo gastado, desde el primer "
        f"{money_name} hasta el último. Los primeros suelen rendir más que los últimos, así que "
        "este dato sirve para juzgar el pasado, no para decidir si subir o bajar."
    )
    if claimed is not None:
        read += (
            f" La plataforma dice {number(claimed, 1)}. No coincide porque ella cuenta a todo el "
            "que vio o pulsó un anuncio y compró, aunque fuera a comprar igual; aquí solo cuentan "
            "las ventas que suben cuando sube el gasto."
        )
    return Card(
        title=f"ROAS medio de {name}",
        value=ends[0],
        span=span(*ends[1:]) + (UNCLEAR if c.weak else ""),
        says=f"Cada {money_name} gastado en {name} trajo de media {ends[0]} en ventas, con un "
        f"rango de {span(*ends[1:])}.",
        do=f"No lo uses para mover el presupuesto. {says}",
        read=read + _versus(draws, needed),
        sure=f"{_width(low, high)}. En nuestros ensayos este dato suele salir algo alto, sobre "
        "todo en canales pequeños.",
        source=origin.text() + origin.tested(c.channel) + " Después divide las ventas del canal "
        "entre su gasto.",
        clear="Una prueba con este canal en parte de las zonas.",
        dots=dots(draws),
        needed=needed,
    )


def _versus(draws: Array, needed: float | None) -> str:
    if needed is None:
        return (
            " Falta saber el margen de la tienda para decir si gana dinero: añádelo en Datos, "
            "paso Preguntas."
        )
    return (
        f" Con tu margen hacen falta {number(needed, 1)} para no perder dinero. En "
        f"{_times(draws, needed)} de cada {DOTS} resultados posibles se llega."
    )


def next_card(
    origin: Origin, c: ChannelAdvice, given: Advice, draws: Array, seen: tuple[float, float]
) -> Card:
    """Sales of one more euro in a channel."""
    config, name = origin.config, channel_name(c.channel)
    says = phrases(config, c, given.break_even)
    ends = _three(draws, 1)
    clear = "Una prueba con este canal en parte de las zonas."
    if given.test == c.channel:
        clear = f"La prueba que más ayudaría ahora mismo. {DESIGNS[given.test_design or 'apagar']}"
    return Card(
        title=f"Lo que traería un {coin(config)} más en {name}",
        value=ends[0],
        span=span(*ends[1:]) + (UNCLEAR if c.weak and c.pays == DOUBTFUL else ""),
        says=f"Si gastaras un {coin(config)} más en {name}, venderías {ends[0]} más, con un "
        f"rango de {span(*ends[1:])}.",
        do=f"{says.title}. {says.how}",
        read="Es el dato para decidir si subir o bajar, porque habla de lo que pasaría a partir "
        "de lo que gastas hoy." + _versus(draws, given.break_even),
        sure=f"{says.certainty}. En los ensayos más realistas, el valor real quedó fuera del "
        "rango en unos 4 de cada 10 casos.",
        source=f"{origin.text()}{origin.tested(c.channel)} Con eso dibuja cuánto se vende con "
        f"cada nivel de gasto y mide la pendiente en el nivel actual. El gasto de {name} fue "
        f"de {money(seen[0], config.currency)} a {money(seen[1], config.currency)} por "
        f"{unit(config)}; fuera de ahí no sabe nada.",
        clear=clear,
        dots=dots(draws),
        needed=given.break_even,
    )


def lag_card(origin: Origin, c: ChannelAdvice, first: Array) -> Card:
    """How soon the ads of a channel sell."""
    config, name = origin.config, channel_name(c.channel)
    _, low, high = interval(first)
    ends = _three(first)
    period = {"semana": "la misma semana", "día": "el mismo día"}[unit(config)]
    return Card(
        title=f"Cuándo vende {name}",
        value=ends[0],
        span=span(*ends[1:]),
        says=f"De lo que vende un anuncio de {name}, el {brief(*ends)} llega {period}. El "
        "resto llega después.",
        do=f"No juzgues un cambio en {name} por los primeros días. Espera al menos cuatro semanas.",
        read="Hay gente que ve el anuncio hoy y compra más tarde. Cuanto más bajo sea este dato, "
        "más tarda en notarse un cambio de presupuesto, al subir y al bajar.",
        sure=f"{_width(low, high)}. Es de los datos que peor se miden sin pruebas.",
        source=origin.text() + " Para cada canal prueba distintos retrasos y se queda con los "
        "que mejor explican las ventas.",
        clear="Apagar el canal unas semanas en parte de las zonas y ver cuánto tardan en bajar "
        "las ventas.",
        dots=dots(first),
    )


def ads_card(origin: Origin, share: Array, total: Array, headline: Sequence[str]) -> Card:
    """Sales brought by all the paid channels."""
    ends = _three(share)
    amounts = (money(x, origin.config.currency) for x in interval(total))
    return Card(
        title="Ventas que trajo la publicidad",
        value=ends[0],
        span=span(*ends[1:]),
        says=f"De cada 100 vendidos, la publicidad de pago trajo {_plain(ends)}. En dinero, "
        f"{estimate(*amounts)}, en todo el periodo.",
        do=" ".join(headline),
        read="El resto se habría vendido igual a corto plazo: gente que ya conoce la tienda, "
        "promociones, temporada, visitas orgánicas. No significa que se pueda apagar la "
        "publicidad para siempre, porque el cálculo no ve los efectos de años.",
        sure=f"{_width(float(np.quantile(share, 0.05)), float(np.quantile(share, 0.95)))}. "
        "El total de la publicidad se mide mejor que cada canal por separado.",
        source=origin.text() + " Suma lo que trajo cada canal de pago.",
        clear="Pruebas con los canales más grandes.",
        dots=dots(share),
    )


def to_dict(card: Card) -> dict[str, Any]:
    """Card ready for the page."""
    return {**vars(card), "sure": card.sure + MIDDLE, "dots": [round(x, 4) for x in card.dots]}
