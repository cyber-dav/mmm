"""Files with more facts about the shop: new customers, profit, regions, emails...

Each kind of file has roles, the meanings that its columns can have. They are recognised
from the usual headers, or given in the configuration.
"""

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from mmm.config import ExtraConfig, ExtraKind
from mmm.ingest.readers import EMPTY, parse_dates, parse_numbers, read_rows, read_tables
from mmm.ingest.schema import (
    AUTOMATIC_EMAILS,
    CLICKS,
    DATE,
    EMAIL_VALUE,
    EMAILS,
    IMPRESSIONS,
    SALES,
    SALES_CHANNEL,
    SPEND,
    ZONE,
    DataError,
)
from mmm.ingest.zones import zone_key

ORDERS = "pedidos"
CUSTOMER, CHANNEL, SEARCHES = "tipo_cliente", "canal", "busquedas"
TEXT = (CUSTOMER, CHANNEL, ZONE, SALES_CHANNEL)
NEW = {"new", "first_time", "first_time_customer", "nuevo", "nuevos", "cliente_nuevo", "primera"}
RETURNING = {
    "returning", "returning_customer", "recurrente", "recurrentes", "cliente_recurrente",
    "habitual", "repetidor",
}  # fmt: skip
_DAY = ("fecha", "dia", "date", "day", "semana", "week")
# From the best to the worst: net of returns and without taxes first.
_SALES = (
    "ventas_netas", "net_sales", "ventas", "sales", "ventas_totales", "total_sales", "ingresos",
)  # fmt: skip
_ORDERS = ("pedidos", "orders")
_EMAIL_VALUE = (
    "conversion_value", "valor_de_conversion", "placed_order_value", "revenue", "ingresos",
    "ventas_atribuidas",
)  # fmt: skip
_SEARCH = {
    DATE: _DAY,
    CLICKS: ("clicks", "clics"),
    IMPRESSIONS: ("impressions", "impresiones"),
}
SEARCH_CONSOLE = ("search", "search_brand")


@dataclass(frozen=True)
class Kind:
    """What a kind of file must have.

    Attributes:
        label: How the user knows it.
        roles: Usual headers of each meaning, from the best to the worst.
        needs: Groups of meanings. All of one group must be in the file.
    """

    label: str
    roles: dict[str, tuple[str, ...]]
    needs: tuple[tuple[str, ...], ...]


KINDS: dict[ExtraKind, Kind] = {
    "customers": Kind(
        "clientes nuevos y recurrentes",
        {
            DATE: _DAY,
            CUSTOMER: (
                "new_or_returning_customer",
                "cliente_nuevo_o_recurrente",
                "tipo_cliente",
                "tipo_de_cliente",
                "customer_type",
                "nuevo_o_recurrente",
            ),
            SALES: _SALES,
            "ventas_nuevos": (
                "ventas_nuevos",
                "ventas_clientes_nuevos",
                "total_sales_first_time",
            ),
            "ventas_recurrentes": (
                "ventas_recurrentes",
                "ventas_clientes_recurrentes",
                "total_sales_returning",
            ),
            "clientes_nuevos": ("clientes_nuevos", "nuevos_clientes", "new_customers"),
        },
        ((DATE, CUSTOMER, SALES), (DATE, "ventas_nuevos", "ventas_recurrentes")),
    ),
    "profit": Kind(
        "coste y beneficio",
        {
            DATE: _DAY,
            "coste_producto": (
                "coste_producto",
                "cost_of_goods_sold",
                "cogs",
                "coste_de_los_productos_vendidos",
                "costo_de_los_productos_vendidos",
                "costo_de_los_bienes_vendidos",
                "coste_de_los_bienes_vendidos",
                "coste_de_ventas",
                "costo_de_ventas",
            ),
            "ventas_con_coste": (
                "ventas_con_coste",
                "net_sales_with_cost_recorded",
                "ventas_netas_con_costo_registrado",
                "ventas_netas_con_coste_registrado",
            ),
            "beneficio_bruto": (
                "beneficio_bruto",
                "gross_profit",
                "ganancia_bruta",
                "utilidad_bruta",
            ),
        },
        (
            (DATE, "coste_producto", "beneficio_bruto"),
            (DATE, "coste_producto", "ventas_con_coste"),
            (DATE, "beneficio_bruto", "ventas_con_coste"),
        ),
    ),
    "regions": Kind(
        "ventas por zona",
        {
            DATE: _DAY,
            ZONE: (
                "shipping_region",
                "region_de_envio",
                "zona",
                "region",
                "departamento",
                "provincia",
                "estado",
                "billing_region",
            ),
            SALES: _SALES,
            ORDERS: _ORDERS,
        },
        ((DATE, ZONE, SALES),),
    ),
    "region_spend": Kind(
        "gasto por zona",
        {
            DATE: _DAY,
            ZONE: ("zona", "region", "departamento", "provincia", "estado"),
            CHANNEL: ("canal", "channel", "plataforma", "platform"),
            SPEND: ("gasto", "spend", "coste", "costo", "cost", "importe_gastado"),
        },
        ((DATE, ZONE, CHANNEL, SPEND),),
    ),
    "sales_channels": Kind(
        "ventas por canal de venta",
        {
            DATE: _DAY,
            SALES_CHANNEL: (
                "sales_channel",
                "canal_de_ventas",
                "canal_de_venta",
                "canal_venta",
                "order_sales_channel",
                "canal",
            ),
            SALES: _SALES,
        },
        ((DATE, SALES_CHANNEL, SALES),),
    ),
    "emails": Kind(
        "correos y mensajes enviados",
        {
            DATE: (
                "message_send_date_time",
                "fecha_y_hora_de_envio_de_mensaje",
                "fecha_y_hora_de_envio_del_mensaje",
                "send_date",
                "send_time",
                "fecha_de_envio",
                "fecha_envio",
                *_DAY,
            ),
            EMAILS: (
                "total_recipients",
                "recipients",
                "destinatarios",
                "destinatarios_totales",
                "total_de_destinatarios",
                "correos_enviados",
                "enviados",
                "correos",
                "sent",
                "delivered",
                "entregados",
            ),
            EMAIL_VALUE: _EMAIL_VALUE,
        },
        ((DATE, EMAILS),),
    ),
    "email_flows": Kind(
        "correos automáticos",
        {
            DATE: (*_DAY, "week_starting_on"),
            AUTOMATIC_EMAILS: (
                "delivered",
                "entregados",
                "total_recipients",
                "recipients",
                "destinatarios",
                "correos_automaticos",
                "enviados",
                "correos",
                "sent",
            ),
            EMAIL_VALUE: _EMAIL_VALUE,
        },
        ((DATE, AUTOMATIC_EMAILS),),
    ),
    "search": Kind("Search Console", _SEARCH, ((DATE, CLICKS, IMPRESSIONS),)),
    "search_brand": Kind("Search Console, marca", _SEARCH, ((DATE, CLICKS, IMPRESSIONS),)),
    "trends": Kind(
        "búsquedas en Google Trends",
        {DATE: (*_DAY, "time", "tiempo", "hora"), SEARCHES: ("busquedas_marca", "busquedas")},
        ((DATE, SEARCHES),),
    ),
}


def plain(header: str) -> str:
    """Header without accents, capitals or symbols, to compare it."""
    text = unicodedata.normalize("NFKD", header).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"\([a-z]{3}\)\s*$", "", text)
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


def recognise(kind: ExtraKind, header: list[str]) -> dict[str, str]:
    """Meaning of each column whose header is known. Each meaning is given only once."""
    names = {plain(column): column for column in reversed(header) if column}
    found: dict[str, str] = {}
    for role, aliases in KINDS[kind].roles.items():
        column = next((names[a] for a in aliases if a in names and names[a] not in found), None)
        if column is not None:
            found[column] = role
    if kind == "trends" and DATE in found.values() and SEARCHES not in found.values():
        rest = [column for column in header if column and column not in found]
        rest = [column for column in rest if plain(column) not in ("ispartial", "es_parcial")]
        if len(rest) == 1:  # the header is the search itself, such as "zapatos: (Colombia)"
            found[rest[0]] = SEARCHES
    return found


def complete(kind: ExtraKind, roles: set[str]) -> bool:
    """Whether these meanings are enough to use the file."""
    return any(set(group) <= roles for group in KINDS[kind].needs)


def find_header(kind: ExtraKind, rows: list[list[str]]) -> int:
    """Position of the titles. Google Trends, for one, writes other lines above them."""
    best, most = 0, -1
    for i, row in enumerate(rows[:20]):
        known = len(recognise(kind, row))
        if known > most and sum(map(bool, row)) > 1:
            best, most = i, known
    return best


def extra_rows(kind: ExtraKind, path: Path) -> list[list[str]]:
    """Rows of a file. Search Console gives several tables, and only one goes by day."""
    if kind not in SEARCH_CONSOLE:
        return read_rows(path)
    tables = read_tables(path)
    for rows in tables:
        if rows and complete(kind, set(recognise(kind, rows[find_header(kind, rows)]).values())):
            return rows
    if len(tables) == 1:  # the user can still say what each column is
        return tables[0]
    raise DataError(
        f"{path.name}: no trae la tabla por fechas. Descárgalo desde el informe Rendimiento de "
        "Search Console, con la vista por día"
    )


def read_extra(path: Path, extra: ExtraConfig) -> pd.DataFrame:
    """Read one file with its meanings as column names and without adding anything up."""
    rows = extra_rows(extra.kind, path)
    label = KINDS[extra.kind].label
    if extra.columns:
        at = next((i for i, row in enumerate(rows[:20]) if set(extra.columns) <= set(row)), None)
        if at is None:
            missing = ", ".join(sorted(extra.columns))
            raise DataError(f"{path.name}: no encuentro las columnas {missing}")
        meaning = extra.columns
    else:
        at = find_header(extra.kind, rows)
        meaning = recognise(extra.kind, rows[at])
    if unknown := set(meaning.values()) - set(KINDS[extra.kind].roles):
        raise DataError(f"{path.name}: «{sorted(unknown)[0]}» no sirve para {label}")
    if len(set(meaning.values())) != len(meaning):
        raise DataError(f"{path.name}: hay dos columnas con el mismo significado")
    if not complete(extra.kind, set(meaning.values())):
        wanted = " o ".join(", ".join(group) for group in KINDS[extra.kind].needs)
        raise DataError(f"{path.name}: para {label} hacen falta estas columnas: {wanted}")
    header, body = rows[at], [row for row in rows[at + 1 :] if any(row)]
    if any(len(row) != len(header) for row in body):
        raise DataError(f"{path.name}: hay filas con distinto número de columnas que la cabecera")
    places = {role: header.index(column) for column, role in meaning.items()}
    # Rows without a date are totals.
    body = [row for row in body if row[places[DATE]][:1].isdigit()]
    if not body:
        raise DataError(f"{path.name}: no tiene filas con fecha")
    text = pd.DataFrame({role: [row[i] for row in body] for role, i in places.items()})
    # Klaviyo gives the time of each email too.
    days = text[DATE].str.replace(r"[T ]\d{1,2}:\d{2}.*$", "", regex=True)
    if extra.kind == "trends":
        text[SEARCHES] = text[SEARCHES].replace("<1", "0.5")
    labels = [role for role in places if role in TEXT]
    numbers = text.drop(columns=[DATE, *labels])
    amounts = parse_numbers(numbers, path.name, extra.decimal)
    blank = numbers.map(lambda value: value.lower() in EMPTY)
    amounts = amounts.mask(blank, float("nan"))
    result = pd.concat([text[labels], amounts], axis=1)
    result.insert(0, DATE, parse_dates(days, path.name, extra.date_format))
    if ZONE in result:
        result[ZONE] = result[ZONE].map(zone_key)
    return result


def split_customers(table: pd.DataFrame) -> tuple[pd.DataFrame, float]:
    """One column for each type of customer, and the sales of no known type."""
    if CUSTOMER not in table:
        return table.drop(columns=[SALES], errors="ignore"), 0.0
    kinds = table[CUSTOMER].map(plain)
    out = table[[DATE]].copy()
    out["ventas_nuevos"] = table[SALES].where(kinds.isin(NEW), 0.0)
    out["ventas_recurrentes"] = table[SALES].where(kinds.isin(RETURNING), 0.0)
    known = kinds.isin(NEW | RETURNING)
    if not known.any():
        examples = ", ".join(sorted(set(table[CUSTOMER]))[:3])
        raise DataError(f"No sé qué clientes son nuevos. El archivo dice: {examples}")
    if "clientes_nuevos" in table:
        out["clientes_nuevos"] = table["clientes_nuevos"].where(kinds.isin(NEW), 0.0)
    return out, float(table.loc[~known, SALES].sum())


def complete_profit(table: pd.DataFrame) -> pd.DataFrame:
    """Work out whichever of cost, profit and sales with a known cost is missing."""
    table = table.copy()
    if "ventas_con_coste" not in table:
        table["ventas_con_coste"] = table["coste_producto"] + table["beneficio_bruto"]
    if "beneficio_bruto" not in table:
        table["beneficio_bruto"] = table["ventas_con_coste"] - table["coste_producto"]
    if "coste_producto" not in table:
        table["coste_producto"] = table["ventas_con_coste"] - table["beneficio_bruto"]
    return table
