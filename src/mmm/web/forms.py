"""What the user fills in for each client, and how it becomes a configuration."""

import re
import unicodedata
from typing import Literal

from pydantic import Field

from mmm.config import (
    BrandConfig,
    CampaignRule,
    ChannelConfig,
    ClientConfig,
    ControlConfig,
    SourceConfig,
    StrictModel,
)
from mmm.ingest.schema import DATE, OPTIONAL_METRICS, ORGANIC_METRIC, SALES, SPEND
from mmm.reporting.formats import NAMES

Kind = Literal["fecha", "ventas", "gasto", "promocion", "organico", "control", "medicion", "no"]
Platform = Literal["meta_ads", "google_ads"]
PROMOTION = "promocion"
DATE_WORDS = {"fecha", "dia", "date", "day"}
SALES_WORDS = {
    "ventas", "ventas_totales", "ventas_netas", "ingresos", "facturacion",
    "total_sales", "net_sales", "sales", "revenue",
}  # fmt: skip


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


class SourceForm(StrictModel):
    """Export from an advertising platform and how to read it."""

    file: str
    original: str
    account_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    campaigns: list[str] = Field(default_factory=list)
    exchange_rate: float | None = Field(default=None, gt=0)
    exchange_rate_file: str | None = None
    exchange_rate_original: str | None = None
    partial: bool = False
    rules: list[RuleForm] = Field(default_factory=list)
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
    sources: dict[Platform, SourceForm] = Field(default_factory=dict)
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
        "organico": f"organico_{ORGANIC_METRIC}",
    }
    if role.kind in fixed:
        return fixed[role.kind]
    name = _identifier(role.name, role.column)
    return f"{name}_{SPEND}" if role.kind == "gasto" else name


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
    sources = []
    for platform, source in form.sources.items():
        rules = [
            CampaignRule(contains=rule.contains, channel=_identifier(rule.name, rule.contains))
            for rule in source.rules
            if rule.contains.strip()
        ]
        channels += [platform, *(rule.channel for rule in rules)]
        foreign = source.account_currency not in (None, form.currency)
        if foreign and not (source.exchange_rate or source.exchange_rate_file):
            raise FormError(
                f"La cuenta de {NAMES[platform]} está en {source.account_currency} y la tienda en "
                f"{form.currency}. Indica el cambio"
            )
        fixed = foreign and not source.exchange_rate_file
        sources.append(
            SourceConfig(
                platform=platform,
                file=source.file,
                channel=platform,
                rules=rules,
                currency=source.account_currency if foreign else None,
                exchange_rate=source.exchange_rate if fixed else None,
                exchange_rate_file=source.exchange_rate_file if foreign else None,
                partial=source.partial,
                decimal=source.decimal,
                date_format=source.date_format,
            )
        )
    if not channels:
        raise FormError(
            "Falta el gasto en publicidad. Sube el informe de Meta o de Google, o indica qué "
            "columnas del archivo de ventas son gasto"
        )
    controls = [
        ControlConfig(name=PROMOTION, expected_sign="positive")
        if role.kind == "promocion"
        else ControlConfig(name=slug(role.name))
        for role in used
        if role.kind in ("promocion", "control")
    ]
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
        sales_file=form.sales.file,
        sales_columns=columns,
        sales_decimal=form.sales.decimal,
        sales_date_format=form.sales.date_format,
        sources=sources,
        brand=BrandConfig(name=form.name, color=form.color, logo=form.logo),
    )
