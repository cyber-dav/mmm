"""What the user fills in for each client, and how it becomes a configuration."""

import datetime as dt
import re
import unicodedata
from typing import Literal

from pydantic import Field

from mmm.config import (
    BrandConfig,
    BrandSearchConfig,
    CampaignRule,
    ChannelConfig,
    ClientConfig,
    CommercialDateConfig,
    ControlConfig,
    DateRange,
    ExperimentConfig,
    ExtraConfig,
    ExtraKind,
    SourceConfig,
    StrictModel,
)
from mmm.features.design import CALENDAR
from mmm.ingest.extras import KINDS, complete, recognise
from mmm.ingest.schema import (
    DATE,
    DISCOUNTS,
    EMAILS,
    GROSS_SALES,
    OPTIONAL_METRICS,
    ORGANIC_METRIC,
    PROMOTION,
    SALES,
    SPEND,
)
from mmm.ingest.validation import Issue
from mmm.reporting.formats import NAMES, channel_name

Kind = Literal[
    "fecha",
    "ventas",
    "gasto",
    "promocion",
    "descuento",
    "bruto",
    "organico",
    "busquedas",
    "stock",
    "control",
    "medicion",
    "no",
]
Platform = Literal["meta_ads", "google_ads"]
# What a file with the spend of any other channel has.
SpendColumn = Literal["fecha", "gasto", "currency"]
Question = Literal[
    "iva", "devoluciones", "paises", "presupuesto", "stock", "promociones", "pedidos"
]
SEARCHES = "busquedas_marca"
STOCK = "sin_stock"
GOOGLE = "google_ads"
REPORTS = ("meta_ads", GOOGLE)
GROSS_WORDS = {"ventas_brutas", "gross_sales"}
DISCOUNT_WORDS = {"descuentos", "discounts"}
GOOGLE_BRAND, GOOGLE_GENERIC = "google_marca", "google_generica"
# In "sinmarca" there is "marca", so what is not brand goes first.
NOT_BRAND = [
    f"{no}{gap}{brand}"
    for no, brand in (("sin", "marca"), ("no", "marca"), ("non", "brand"), ("no", "brand"))
    for gap in ("", " ", "-", "_")
]
BRAND = ["marca", "brand"]
# Answers with dates, and the factor that they become.
MARKS: dict[Question, tuple[str, str]] = {
    "stock": ("semanas_sin_stock", "productos agotados"),
    "promociones": ("promociones_apuntadas", "promociones"),
    "pedidos": ("pedidos_no_habituales", "pedidos fuera de lo normal"),
}
# What the client should know about the answer given. A "si" is not always good news.
NOTES: dict[tuple[Question, str], str] = {
    ("iva", "si"): "Las ventas llevan IVA, así que el ROAS sale más alto de lo que de verdad "
    "ingresa la tienda",
    ("devoluciones", "no"): "Las devoluciones no están descontadas, así que el ROAS cuenta "
    "ventas que luego se devolvieron",
    ("paises", "no"): "Las ventas incluyen países donde no se anuncia. Lo mejor es dejar solo "
    "los países con publicidad",
    ("presupuesto", "si"): "El presupuesto sube cuando se esperan más ventas. Con tres canales "
    "o más, si todos suben a la vez, el cálculo lo cuenta como más demanda. Aun así, sus cifras "
    "pueden salir altas: compruébalas con un experimento",
    ("presupuesto", "nose"): "Como no se sabe si el presupuesto sube con las ventas, se calcula "
    "de las dos formas y solo se aconseja lo que sale en las dos. Tarda algo más",
}
TOPICS: dict[Question, str] = {
    "iva": "IVA", "devoluciones": "devoluciones", "paises": "países", "stock": "stock",
    "promociones": "promociones", "pedidos": "pedidos fuera de lo normal",
    "presupuesto": "cambios de presupuesto",
}  # fmt: skip
# Not search campaigns: they do not wait for somebody to look for the shop.
NOT_SEARCH = ("youtube", "demand", "video", "display")
# Half of a range, in standard errors.
SPREAD = {"80": 1.282, "90": 1.645, "95": 1.96}
NET_SALES = {"ventas_netas", "net_sales"}
DATE_WORDS = {"fecha", "dia", "date", "day"}
SALES_WORDS = {
    "ventas", "ventas_totales", "ventas_netas", "ingresos", "facturacion",
    "total_sales", "net_sales", "sales", "revenue",
}  # fmt: skip


ROLE_NAMES = {
    "fecha": "Fecha",
    "ventas": "Ventas",
    "tipo_cliente": "Cliente nuevo o recurrente",
    "ventas_nuevos": "Ventas a clientes nuevos",
    "ventas_recurrentes": "Ventas a clientes que repiten",
    "clientes_nuevos": "Número de clientes nuevos",
    "coste_producto": "Coste de los productos vendidos",
    "ventas_con_coste": "Ventas con coste apuntado",
    "beneficio_bruto": "Beneficio bruto",
    "zona": "Zona",
    "pedidos": "Pedidos",
    "canal": "Canal de publicidad",
    "gasto": "Gasto",
    "canal_venta": "Canal de venta",
    "correos_enviados": "Mensajes enviados",
    "correos_automaticos": "Mensajes automáticos enviados",
    "email_valor": "Ventas que se atribuye la herramienta de correos",
    "clics": "Clics",
    "impresiones": "Impresiones",
    "busquedas": "Búsquedas de la marca",
}


class ColumnRole(StrictModel):
    """Meaning of one column of the sales file."""

    column: str
    kind: Kind = "no"
    name: str = ""


class SalesForm(StrictModel):
    """Sales file and how to read it."""

    file: str
    original: str
    columns: list[ColumnRole]
    samples: dict[str, str] = Field(default_factory=dict)
    decimal: Literal[",", "."] | None = None
    date_format: str | None = None


class RuleForm(StrictModel):
    """Campaigns that count as another channel."""

    contains: str = ""
    name: str = ""


class PeriodForm(StrictModel):
    """First and last day, while they are being filled in."""

    start: dt.date | None = None
    end: dt.date | None = None


class CommercialDateForm(StrictModel):
    """Strong sales date of the shop, with its days in each year."""

    name: str = ""
    periods: list[PeriodForm] = Field(default_factory=lambda: [PeriodForm()])


class AnswerForm(StrictModel):
    """Answer to one of the questions about the data. "nose" is "I do not know"."""

    value: Literal["si", "no", "nose"] | None = None
    periods: list[PeriodForm] = Field(default_factory=list)


class PartForm(StrictModel):
    """Another file of the same report, with other dates."""

    file: str
    original: str


class ExperimentForm(StrictModel):
    """Test made with a channel, with the totals of the whole test."""

    channel: str = ""
    weeks: float | None = Field(default=None, gt=0)
    # Part of the shop's sales in the zones of the test, in per cent.
    share: float | None = Field(default=None, gt=0, le=100)
    usual_spend: float | None = Field(default=None, ge=0)
    test_spend: float | None = Field(default=None, ge=0)
    # Sales that the change brought, and how sure that range is.
    low: float | None = None
    high: float | None = None
    level: Literal["80", "90", "95"] = "90"


class ExtraColumn(StrictModel):
    """Meaning of one column of an additional file. Empty if it is not used."""

    column: str
    role: str = ""


class Plan(StrictModel):
    """Spend per period of each channel that the user wants to keep or to carry out."""

    id: str
    name: str = Field(min_length=1, max_length=80)
    created: str
    # Analysis that it was made with.
    run: str
    spend: dict[str, float]
    usual: dict[str, float]
    # Lowest, highest and likeliest change in sales per period, and in profit if the margin is
    # known. Plans of earlier versions do not have the likeliest one.
    sales: tuple[float, float, float] | tuple[float, float]
    profit: tuple[float, float, float] | tuple[float, float] | None = None
    # First day of a plan that is being carried out. Without it, it is only an idea.
    start: dt.date | None = None


class ExtraForm(StrictModel):
    """Additional file: new customers, profit, regions, sales channels, emails or searches."""

    file: str
    original: str
    more: list[PartForm] = Field(default_factory=list)
    columns: list[ExtraColumn] = Field(default_factory=list)
    samples: dict[str, str] = Field(default_factory=dict)
    decimal: Literal[",", "."] | None = None
    date_format: str | None = None


class SourceForm(StrictModel):
    """Export from an advertising platform and how to read it."""

    file: str
    original: str
    more: list[PartForm] = Field(default_factory=list)
    # The same report split by region.
    regions: list[PartForm] = Field(default_factory=list)
    account_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    campaigns: list[str] = Field(default_factory=list)
    exchange_rate: float | None = Field(default=None, gt=0)
    exchange_rate_file: str | None = None
    exchange_rate_original: str | None = None
    partial: bool = False
    rules: list[RuleForm] = Field(default_factory=list)
    # Only for channels without a known report: titles of the file, and which one is each thing.
    titles: list[str] = Field(default_factory=list)
    columns: dict[SpendColumn, str] = Field(default_factory=dict)
    decimal: Literal[",", "."] | None = None
    date_format: str | None = None


class ClientForm(StrictModel):
    """Everything the user decides about a client."""

    client: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(min_length=1, max_length=80)
    color: str = Field(default="#257de0", pattern=r"^#[0-9a-fA-F]{6}$")
    logo: str | None = None
    country: str = Field(default="ES", pattern=r"^[A-Z]{2}$")
    currency: str = Field(default="EUR", pattern=r"^[A-Z]{3}$")
    frequency: Literal["weekly", "daily"] = "weekly"
    sales: SalesForm | None = None
    # By platform, or by channel when it has a file with its spend.
    sources: dict[str, SourceForm] = Field(default_factory=dict)
    extras: dict[ExtraKind, ExtraForm] = Field(default_factory=dict)
    commercial_dates: list[CommercialDateForm] = Field(default_factory=list)
    # Channels that the client works with. Empty in clients created before this existed.
    channels: list[str] = Field(default_factory=list)
    answers: dict[Question, AnswerForm] = Field(default_factory=dict)
    # Share of each sale left before advertising, from 0 to 1.
    margin: float | None = Field(default=None, gt=0, le=1)
    experiments: list[ExperimentForm] = Field(default_factory=list)
    checked: str | None = None


class FormError(ValueError):
    """Something is missing in the form. The message is meant for the user."""


def slug(text: str, separator: str = "_") -> str:
    """Plain identifier made from a name."""
    known = {label.lower(): name for name, label in NAMES.items()}
    if separator == "_" and text.strip().lower() in known:
        return known[text.strip().lower()]
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", separator, plain).strip(separator)


def guess_role(column: str) -> ColumnRole:
    """Most likely meaning of a column, from its header."""
    plain = slug(column)
    if plain in DATE_WORDS:
        return ColumnRole(column=column, kind="fecha")
    if plain in SALES_WORDS:
        return ColumnRole(column=column, kind="ventas")
    if plain.startswith("promo") or plain in {"descuento", "discount"}:
        return ColumnRole(column=column, kind="promocion")
    if plain.startswith("busquedas") or plain == "brand_searches":
        return ColumnRole(column=column, kind="busquedas")
    if plain in {STOCK, "falta_de_stock", "agotado", "agotados", "out_of_stock"}:
        return ColumnRole(column=column, kind="stock")
    for metric in OPTIONAL_METRICS:
        if plain.endswith(f"_{metric}"):
            return ColumnRole(column=column, kind="medicion", name=plain)
    spend = r"(.+)_(?:gasto|spend|coste|cost)|(?:gasto|coste)_(?:en_)?(.+)"
    if match := re.fullmatch(spend, plain):
        name = match[1] or match[2]
        return ColumnRole(column=column, kind="gasto", name=NAMES.get(name, _readable(name)))
    if plain.endswith(f"_{ORGANIC_METRIC}") or plain in {"visitas", "sesiones", "sessions"}:
        return ColumnRole(column=column, kind="organico")
    return ColumnRole(column=column)


def guess_roles(columns: list[str]) -> list[ColumnRole]:
    """Meaning of every column. With several sales columns only the best one is used."""
    roles = [guess_role(column) for column in columns]
    sales = [role for role in roles if role.kind == "ventas"]
    # Net of returns and without taxes, which is what the shop keeps.
    sales.sort(key=lambda role: slug(role.column) not in NET_SALES)
    best = sales[0] if sales else None
    for role in sales:
        if role is not best:
            role.kind = "no"
    # Discounts are an amount, so they only make sense next to the sales before them.
    gross = next((role for role in roles if slug(role.column) in GROSS_WORDS), None)
    discount = next((role for role in roles if slug(role.column) in DISCOUNT_WORDS), None)
    if gross and discount and not any(role.kind == "promocion" for role in roles):
        gross.kind, discount.kind = "bruto", "descuento"
    return roles


def uploaded_files(form: ClientForm) -> set[str]:
    """Names of every file of the client, as they are kept."""
    names = {form.sales.file} if form.sales else set()
    for source in form.sources.values():
        names |= {source.file, *(part.file for part in (*source.more, *source.regions))}
        if source.exchange_rate_file:
            names.add(source.exchange_rate_file)
    for extra in form.extras.values():
        names |= {extra.file, *(part.file for part in extra.more)}
    return names


def extra_columns(kind: ExtraKind, header: list[str]) -> list[ExtraColumn]:
    """Meaning of each column of an additional file, as far as it is known."""
    roles = recognise(kind, header)
    return [ExtraColumn(column=column, role=roles.get(column, "")) for column in header if column]


def extra_roles(kind: ExtraKind) -> dict[str, str]:
    """Meanings that the user can choose from, with a readable name."""
    return {role: ROLE_NAMES[role] for role in KINDS[kind].roles}


def _readable(name: str) -> str:
    return name.replace("_", " ").capitalize()


def _identifier(name: str, column: str) -> str:
    plain = slug(name)
    if not re.match(r"[a-z]", plain):
        raise FormError(f"Pon un nombre que empiece por una letra a la columna «{column}»")
    return plain


def _canonical(role: ColumnRole) -> str:
    fixed = {
        "fecha": DATE,
        "ventas": SALES,
        "promocion": PROMOTION,
        "descuento": DISCOUNTS,
        "bruto": GROSS_SALES,
        "busquedas": SEARCHES,
        "stock": STOCK,
        "organico": f"organico_{ORGANIC_METRIC}",
    }
    if role.kind in fixed:
        return fixed[role.kind]
    name = _identifier(role.name, role.column)
    return f"{name}_{SPEND}" if role.kind == "gasto" else name


def suggest_rules(campaigns: list[str]) -> list[RuleForm]:
    """Rules that split the Google campaigns by what they do, from their names."""
    others = [("demand gen", "demand_gen"), ("youtube", "youtube")]
    brand = [(text, GOOGLE_GENERIC) for text in NOT_BRAND] + [
        (text, GOOGLE_BRAND) for text in BRAND
    ]
    pending = [name.lower() for name in campaigns]
    rules: list[tuple[str, str]] = []
    for text, channel in others + brand:
        if any(text in name for name in pending):
            rules.append((text, channel))
            pending = [name for name in pending if text not in name]
    channels = {channel for _, channel in rules}
    # Without generic campaigns there is nothing to tell the brand apart from.
    if GOOGLE_BRAND not in channels or not (pending or GOOGLE_GENERIC in channels):
        rules = [rule for rule in rules if rule in others]
    return [RuleForm(contains=text, name=NAMES[channel]) for text, channel in rules]


def takes_file(form: ClientForm, channel: str) -> bool:
    """Whether a channel can have a file with its spend, without being a known platform."""
    return channel in form.channels and channel not in (*REPORTS, *FREE)


def own_channels(platform: str, source: SourceForm) -> list[str]:
    """Channels that a report feeds: the main one and those of its rules."""
    named = [slug(rule.name) for rule in source.rules if rule.contains.strip()]
    main: str = platform
    if platform == GOOGLE and set(named) & {GOOGLE_BRAND, GOOGLE_GENERIC}:
        main = GOOGLE_GENERIC
    return [main, *named]


# Channels without ads to pay for: their data comes in files of their own.
FREE: dict[str, tuple[ExtraKind, ...]] = {
    "email": ("emails", "email_flows"),
    "search_console": ("search", "search_brand"),
}


def tidy(form: ClientForm) -> None:
    """After an upload: use each spend once and note the channels that the files bring."""
    exported = {
        name
        for platform, source in form.sources.items()
        for name in (platform, *own_channels(platform, source))
    }
    roles = form.sales.columns if form.sales else []
    for role in roles:
        if role.kind == "gasto" and slug(role.name) in exported:
            role.kind = "no"  # the report has more detail than the column
    fed = [own_channels(platform, source) for platform, source in form.sources.items()]
    found = [name for names in fed for name in names]
    found += [slug(role.name) for role in roles if role.kind == "gasto"]
    free = [name for name, kinds in FREE.items() if any(kind in form.extras for kind in kinds)]
    form.channels = list(dict.fromkeys([*form.channels, *map(_family, found), *free]))


def _family(channel: str) -> str:
    """Google by itself, however its campaigns are split."""
    return GOOGLE if channel in (GOOGLE_BRAND, GOOGLE_GENERIC) else channel


def _require_channels(form: ClientForm, found: list[str]) -> None:
    for name, kinds in FREE.items():
        if name in form.channels and not any(kind in form.extras for kind in kinds):
            raise FormError(
                f"Falta el archivo de {channel_name(name)}. Súbelo en el paso Archivos o quita "
                "ese canal en el paso Canales"
            )
    known = {*map(_family, found), *FREE}
    missing = [name for name in form.channels if name not in known]
    if not missing:
        return
    names = " y ".join(channel_name(name) for name in missing)
    inside = [name for name in missing if name in ("youtube", "demand_gen")]
    if inside and GOOGLE in form.sources:
        how = (
            "Si sus campañas están en el informe de Google, sepáralas en «Más opciones y ayuda» "
            "de su cuadro."
        )
    else:
        how = "Sube su archivo en el paso Archivos."
    raise FormError(f"Falta el gasto de {names}. {how} Si no se usa, quítalo en el paso Canales")


def events(form: ClientForm) -> list[CommercialDateForm]:
    """Strong dates and the periods given in the answers."""
    marked = [
        CommercialDateForm(name=name, periods=answer.periods)
        for question, (name, _) in MARKS.items()
        if (answer := form.answers.get(question)) and answer.value == "si"
    ]
    return [*form.commercial_dates, *marked]


def notes(form: ClientForm) -> list[Issue]:
    """What the answers imply for the results."""
    values = {question: answer.value for question, answer in form.answers.items()}
    out = [
        Issue("warning", f"answer_{question}", text)
        for (question, value), text in NOTES.items()
        if values.get(question) == value
    ]
    open_ones = [
        text for question, text in TOPICS.items() if values.get(question) in (None, "nose")
    ]
    if open_ones:
        text = f"Queda por saber: {', '.join(open_ones)}. Puede cambiar el resultado"
        out.append(Issue("warning", "answers_missing", text))
    return out


def _commercial_dates(form: ClientForm, taken: set[str]) -> list[CommercialDateConfig]:
    for question, (_, label) in MARKS.items():
        answer = form.answers.get(question)
        if (
            answer
            and answer.value == "si"
            and not all(p.start and p.end for p in answer.periods or [PeriodForm()])
        ):
            raise FormError(f"Indica de qué día a qué día hubo {label}, en el paso Preguntas")
    out = []
    for date in events(form):
        name = slug(date.name)
        if not re.match(r"[a-z]", name):
            raise FormError("Pon un nombre que empiece por una letra a cada fecha fuerte")
        if name in CALENDAR:
            raise FormError(f"«{date.name}» ya se tiene en cuenta. Quítala de las fechas fuertes")
        if name in taken:
            raise FormError(f"«{date.name}» está repetida. Cambia el nombre de la fecha fuerte")
        taken = taken | {name}
        periods = []
        for period in date.periods:
            if period.start is None or period.end is None:
                raise FormError(f"Indica el primer y el último día de «{date.name}» cada año")
            if period.end < period.start:
                raise FormError(f"«{date.name}» acaba antes de empezar. Revisa sus días")
            periods.append(DateRange(start=period.start, end=period.end))
        if not periods:
            raise FormError(f"Indica los días de «{date.name}»")
        out.append(CommercialDateConfig(name=name, periods=periods))
    return out


def channels_of(form: ClientForm) -> list[str]:
    """Channels that the model will tell apart."""
    roles = form.sales.columns if form.sales else []
    names = [slug(role.name) for role in roles if role.kind == "gasto"]
    for platform, source in form.sources.items():
        names += own_channels(platform, source)
    return [name for name in dict.fromkeys(names) if name]


def _experiment(form: ClientForm, test: ExperimentForm, channels: list[str]) -> ExperimentConfig:
    """Amounts per week or day, for the whole shop, from the totals of a test."""
    if test.channel not in channels:
        raise FormError("Elige el canal de cada prueba, en el paso Preguntas")
    name = channel_name(test.channel)
    given = (test.weeks, test.share, test.usual_spend, test.test_spend, test.low, test.high)
    if any(value is None for value in given):
        raise FormError(f"Faltan datos de la prueba de {name}, en el paso Preguntas")
    weeks, share, usual, spent, low, high = (float(value or 0) for value in given)
    if usual == spent:
        raise FormError(f"En la prueba de {name} el gasto no cambió, así que no mide nada")
    if low >= high:
        raise FormError(
            f"En la prueba de {name}, el valor más bajo de las ventas debe ser menor que el más "
            "alto. Si es una bajada, los dos llevan el signo menos"
        )
    if (low + high) * (spent - usual) <= 0:
        raise FormError(
            f"En la prueba de {name}, gasto y ventas van en sentido contrario o no hubo efecto. "
            "El cálculo no puede usarla. Si bajó el gasto, escribe las ventas con signo menos"
        )
    periods = weeks * (1 if form.frequency == "weekly" else 7) * share / 100
    return ExperimentConfig(
        channel=test.channel,
        spend=usual / periods,
        spend_change=(spent - usual) / periods,
        sales_change=(low + high) / 2 / periods,
        sales_error=(high - low) / 2 / SPREAD[test.level] / periods,
    )


def _searched(channels: list[str], google: list[str]) -> BrandSearchConfig:
    """Channels read apart with the brand searches: the Google ones that answer a search."""
    found = [
        name
        for name in dict.fromkeys(channels)
        if (name in google or name.startswith("google"))
        and not any(word in name for word in NOT_SEARCH)
    ]
    if not found:
        raise FormError(
            "Las búsquedas de marca sirven para medir Google y falta su gasto. Sube el informe "
            "de Google o marca esa columna como «No usar»"
        )
    return BrandSearchConfig(column=SEARCHES, channels=found)


def _extra(kind: ExtraKind, extra: ExtraForm) -> ExtraConfig:
    columns = {item.column: item.role for item in extra.columns if item.role}
    if not complete(kind, set(columns.values())):
        names = " o ".join(
            ", ".join(ROLE_NAMES[role] for role in group) for group in KINDS[kind].needs
        )
        raise FormError(f"En «{extra.original}» indica estas columnas: {names}")
    return ExtraConfig(
        kind=kind,
        file=extra.file,
        more_files=[part.file for part in extra.more],
        columns=columns,
        decimal=extra.decimal,
        date_format=extra.date_format,
    )


def to_config(form: ClientForm) -> ClientConfig:
    """Build the configuration that the rest of the tool understands."""
    if form.sales is None:
        raise FormError("Falta el archivo de ventas")
    used = [role for role in form.sales.columns if role.kind != "no"]
    kinds = [role.kind for role in used]
    for kind, label in (("fecha", "la fecha"), ("ventas", "las ventas")):
        if kind not in kinds:
            raise FormError(f"Indica qué columna del archivo de ventas contiene {label}")
    columns = {role.column: _canonical(role) for role in used}
    names = list(columns.values())
    if repeated := sorted({name for name in names if names.count(name) > 1}):
        raise FormError(f"Hay varias columnas con el mismo significado: {', '.join(repeated)}")

    channels = [slug(role.name) for role in used if role.kind == "gasto"]
    in_sales = set(channels)
    sources = []
    google: list[str] = []
    repeated_in: list[str] = []
    in_both: list[str] = []
    from_files: set[str] = set()
    for platform, source in form.sources.items():
        name = channel_name(platform)
        if platform not in REPORTS and not {"fecha", "gasto"} <= set(source.columns):
            raise FormError(
                f"Indica qué columna del archivo de {name} es la fecha y cuál el gasto, en el paso "
                "Archivos"
            )
        rules = [
            CampaignRule(contains=rule.contains, channel=_identifier(rule.name, rule.contains))
            for rule in source.rules
            if rule.contains.strip()
        ]
        own = own_channels(platform, source)
        if twice := in_sales & {platform, *own}:
            repeated_in.append(name)
            in_both += [r.column for r in used if r.kind == "gasto" and slug(r.name) in twice]
        if twice := from_files & set(own):
            raise FormError(
                f"El gasto de {' y '.join(map(channel_name, sorted(twice)))} está dos veces: en su "
                "archivo y en las campañas separadas de otro informe. Quita uno de los dos"
            )
        from_files |= set(own)
        channels += own
        if platform == GOOGLE:
            google = own
        foreign = source.account_currency not in (None, form.currency)
        if foreign and not (source.exchange_rate or source.exchange_rate_file):
            raise FormError(
                f"La cuenta de {name} está en {source.account_currency} y la tienda en "
                f"{form.currency}. Indica el cambio"
            )
        fixed = foreign and not source.exchange_rate_file
        sources.append(
            SourceConfig(
                platform=platform if platform in REPORTS else "other",  # type: ignore[arg-type]
                file=source.file,
                columns={str(field): title for field, title in source.columns.items()},
                more_files=[part.file for part in source.more],
                region_files=[part.file for part in source.regions],
                channel=own[0],
                rules=rules,
                currency=source.account_currency if foreign else None,
                exchange_rate=source.exchange_rate if fixed else None,
                exchange_rate_file=source.exchange_rate_file if foreign else None,
                partial=source.partial,
                decimal=source.decimal,
                date_format=source.date_format,
            )
        )
    if repeated_in:
        columns_text = " y ".join(f"«{column}»" for column in in_both)
        raise FormError(
            f"El gasto de {' y '.join(repeated_in)} está dos veces: en el archivo de ventas "
            f"({columns_text}) y en su informe. Deja solo uno. Para usar el informe, marca esas "
            "columnas como «No usar» en «Ver o corregir las columnas». Para usar las columnas, "
            "quita el informe con el enlace que hay en «Más opciones y ayuda» de su cuadro"
        )
    if not channels:
        raise FormError(
            "Falta el gasto en publicidad. Sube el archivo de algún canal, o indica qué columnas "
            "del archivo de ventas son gasto"
        )
    _require_channels(form, channels)
    controls = [
        ControlConfig(name=PROMOTION, expected_sign="positive")
        if role.kind in ("promocion", "descuento")
        else ControlConfig(name=STOCK, expected_sign="negative")
        if role.kind == "stock"
        else ControlConfig(name=slug(role.name))
        for role in used
        if role.kind in ("promocion", "descuento", "stock", "control")
    ]
    if "emails" in form.extras:
        controls.append(ControlConfig(name=EMAILS, aggregate="sum", expected_sign="positive"))
    if "busquedas" in kinds and "trends" in form.extras:
        raise FormError(
            "Las búsquedas de la marca están en el archivo de ventas y en el de Google Trends. "
            "Deja solo uno"
        )
    searched = "busquedas" in kinds or "trends" in form.extras
    budget = form.answers.get("presupuesto")
    return ClientConfig(
        client=form.client,
        frequency=form.frequency,
        # Eight weeks, or four when working by day, where a longer window is too slow.
        adstock_window=8 if form.frequency == "weekly" else 28,
        country=form.country,
        currency=form.currency,
        channels=[ChannelConfig(name=name) for name in dict.fromkeys(channels)],
        organic=["organico"] if "organico" in kinds else [],
        controls=controls,
        commercial_dates=_commercial_dates(form, set(names)),
        brand_searches=_searched(channels, google) if searched else None,
        sales_file=form.sales.file,
        sales_columns=columns,
        sales_decimal=form.sales.decimal,
        sales_date_format=form.sales.date_format,
        sources=sources,
        extras=[_extra(kind, extra) for kind, extra in form.extras.items()],
        margin=form.margin,
        shared_demand=budget is not None and budget.value == "si",
        demand_unsure=budget is not None and budget.value == "nose",
        experiments=[_experiment(form, test, channels) for test in form.experiments],
        brand=BrandConfig(name=form.name, color=form.color, logo=form.logo),
    )
