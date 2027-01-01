"""Readers for CSV files with the spend: Meta Ads Manager, Google Ads and any other channel."""

import re
import unicodedata
from pathlib import Path

import pandas as pd

from mmm.config import SourceConfig
from mmm.ingest.readers import parse_dates, parse_numbers, read_rows
from mmm.ingest.schema import (
    CLICKS,
    CONVERSIONS,
    DATE,
    IMPRESSIONS,
    SPEND,
    VALUE,
    ZONE,
    DataError,
)
from mmm.ingest.zones import zone_key

START, END, CAMPAIGN, CURRENCY = "start", "end", "campaign", "currency"
DAILY_EXPORT = {
    "meta_ads": "Desglose > Por tiempo > Día",
    "google_ads": "Segmentar > Tiempo > Día",
}
METRICS = (SPEND, IMPRESSIONS, CLICKS, CONVERSIONS, VALUE)
MONEY = (SPEND, VALUE)

# Header aliases, compared without accents, case or the currency suffix.
ALIASES: dict[str, dict[str, tuple[str, ...]]] = {
    "meta_ads": {
        DATE: ("day", "dia"),
        START: ("reporting starts", "inicio del informe"),
        END: ("reporting ends", "fin del informe"),
        CAMPAIGN: ("campaign name", "nombre de la campana"),
        SPEND: ("amount spent", "importe gastado"),
        IMPRESSIONS: ("impressions", "impresiones"),
        CLICKS: ("link clicks", "clics en el enlace", "clicks (all)", "clics (todos)"),
        CONVERSIONS: ("purchases", "compras", "website purchases", "compras en el sitio web"),
        VALUE: (
            "purchases conversion value",
            "valor de conversion de compras",
            "valor de conversion de las compras",
            "website purchases conversion value",
            "valor de conversion de compras en el sitio web",
        ),
        ZONE: ("region",),
        CURRENCY: ("currency", "divisa"),
    },
    "google_ads": {
        DATE: ("day", "dia", "week", "semana"),
        CAMPAIGN: ("campaign", "campana"),
        SPEND: ("cost", "coste", "costo"),
        IMPRESSIONS: ("impr.", "impressions", "impresiones"),
        CLICKS: ("clicks", "clics"),
        CONVERSIONS: ("conversions", "conversiones"),
        VALUE: (
            "conv. value",
            "conversion value",
            "valor de conv.",
            "valor conv.",
            "valor de conversion",
        ),
        ZONE: (
            "region",
            "region (user location)",
            "region (matched)",
            "region (ubicacion del usuario)",
            "region (coincidente)",
        ),
        CURRENCY: ("currency code", "codigo de moneda"),
    },
    # Any other channel. Few of these titles were seen in a real file, so the user can choose.
    "other": {
        DATE: (
            "fecha",
            "dia",
            "date",
            "day",
            "by day",
            "start date",
            "start date (in utc)",
            "fecha de inicio",
            "fecha de inicio (en utc)",
            "fecha de publicacion",
            "time period",
            "gregorian date",
            "periodo de tiempo",
        ),
        SPEND: (
            "gasto",
            "coste",
            "costo",
            "inversion",
            "importe",
            "cost",
            "spend",
            "spend in account currency",
            "amount spent",
            "importe gastado",
            "total spent",
            "total gastado",
            "gasto total",
            "total cost",
            "coste total",
            "costo total",
        ),
        IMPRESSIONS: ("impressions", "impresiones", "impr."),
        CLICKS: ("clicks", "clics"),
        CURRENCY: (
            "moneda",
            "divisa",
            "codigo de moneda",
            "currency",
            "currency code",
            "account currency",
            "order currency",
        ),
    },
}
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def _normalize(header: str) -> str:
    text = unicodedata.normalize("NFKD", header).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s*\([a-z]{3}\)$", "", text).strip()


def _find_columns(row: list[str], source: SourceConfig) -> dict[str, int]:
    aliases = {**ALIASES[source.platform]}
    for field, header in source.columns.items():
        if field not in aliases:
            raise DataError(f"«columns» no admite el campo {field}. Usa: {', '.join(aliases)}")
        aliases[field] = (_normalize(header),)
    normalized = [_normalize(cell) for cell in row]
    found: dict[str, int] = {}
    for field, names in aliases.items():
        for name in names:
            if name in normalized:
                found[field] = normalized.index(name)
                break
    return found


def _is_header(row: list[str], source: SourceConfig) -> bool:
    columns = _find_columns(row, source)
    return SPEND in columns and (DATE in columns or {START, END} <= set(columns))


def read_export(
    path: Path, source: SourceConfig, currency: str, weekly: bool, by_region: bool = False
) -> pd.DataFrame:
    """Read an export and return spend and metrics by date and channel.

    Args:
        path: CSV file.
        source: How to interpret it.
        currency: Currency of the ad account; any other one is rejected.
        weekly: Whether rows that cover one Monday-to-Sunday week are acceptable.
        by_region: Whether to keep the region of each row, which must be in the file.

    Returns:
        Long table with ``fecha``, ``canal``, ``zona`` if asked for, and the metrics found.
    """
    rows = read_rows(path)
    # Google Ads writes the title and the date range above the header.
    position = next((i for i, row in enumerate(rows[:20]) if _is_header(row, source)), None)
    if position is None:
        raise DataError(_no_header(path, source))
    header = rows[position]
    columns = _find_columns(header, source)
    if by_region and ZONE not in columns:
        raise DataError(f"{path.name}: falta la columna de región")
    date_at = columns[DATE if DATE in columns else START]
    by_week = DATE in columns and _normalize(header[columns[DATE]]) in ("week", "semana")
    body = [
        row
        for row in rows[position + 1 :]
        if len(row) == len(header) and not _is_total_row(row, date_at)
    ]
    dropped = [row for row in rows[position + 1 :] if len(row) != len(header) and any(row)]
    other = source.platform == "other"
    if other:  # some platforms sign the file in its last line
        body, dropped = [[row for row in part if not _is_remark(row)] for part in (body, dropped)]
    if any(not _is_total(" ".join(row).strip()) for row in dropped):
        raise DataError(f"{path.name}: hay filas con distinto número de columnas que la cabecera")
    table = pd.DataFrame(body, columns=range(len(header)))[list(columns.values())]
    table.columns = pd.Index(list(columns))

    if other:
        table[DATE] = table[DATE].map(_plain_date)
    dates = _row_dates(table, path.name, source, weekly)
    if other:
        _check_undated(table, dates, path.name, source)
        if source.channel != "influencers":  # paid by piece, so their days follow no pattern
            _check_daily(dates.dropna(), path.name, weekly)
    if by_week and not (weekly and (dates.dropna().dt.day_of_week == 0).all()):
        raise DataError(f"{path.name}: exporta el informe por día en lugar de por semana")
    table = table[dates.notna()]
    dates = dates[dates.notna()]
    if table.empty:
        raise DataError(f"{path.name}: no contiene filas con fecha")
    _check_currency(header[columns[SPEND]], table, path.name, currency)

    metrics = [metric for metric in METRICS if metric in columns]
    result = parse_numbers(table[metrics], path.name, source.decimal).fillna(0.0)
    if not source.partial and not by_region:
        spend = float(result[SPEND].sum())
        _check_account_total(rows[position + 1 :], columns[SPEND], spend, path, source)
    result.insert(0, "canal", _assign_channel(table, source, path.name))
    result.insert(0, DATE, dates)
    keys = [DATE, "canal"]
    if by_region:
        result.insert(0, ZONE, table[ZONE].map(zone_key))
        keys.append(ZONE)
    return result.groupby(keys, as_index=False).sum()


def describe_export(path: Path, source: SourceConfig) -> tuple[str | None, list[str]]:
    """Currency of the account, if the file says it, and names of its campaigns."""
    rows = read_rows(path)
    position = next((i for i, row in enumerate(rows[:20]) if _is_header(row, source)), None)
    if position is None:
        raise DataError(_no_header(path, source))
    header = rows[position]
    columns = _find_columns(header, source)
    body = [row for row in rows[position + 1 :] if len(row) == len(header)]
    date_at = columns[DATE if DATE in columns else START]
    body = [row for row in body if not _is_total_row(row, date_at)]
    found = set(re.findall(r"\(([A-Z]{3})\)\s*$", header[columns[SPEND]]))
    if CURRENCY in columns:
        found |= {row[columns[CURRENCY]] for row in body} - {"", "--"}
    names = {row[columns[CAMPAIGN]] for row in body} - {""} if CAMPAIGN in columns else set()
    return (found.pop() if len(found) == 1 else None), sorted(names)


def describe_spend(path: Path) -> tuple[list[str], dict[str, str], str | None]:
    """Titles of a file with the spend of a channel, the known ones, and its currency."""
    rows = read_rows(path)
    reading = SourceConfig(platform="other", file=path.name, channel="other")
    position = next((i for i, row in enumerate(rows[:20]) if _is_header(row, reading)), None)
    if position is None:  # the titles are in the first of the widest rows
        filled = [sum(map(bool, row)) for row in rows[:20]]
        position = filled.index(max(filled))
    header = rows[position]
    found = {
        field: header[at]
        for field, at in _find_columns(header, reading).items()
        if field in (DATE, SPEND, CURRENCY)
    }
    titles = [title for title in dict.fromkeys(header) if title]
    if len(titles) < 2 or not any(map(any, rows[position + 1 :])):
        raise DataError(
            f"{path.name}: debe tener una fila de títulos y, debajo, una fila por día con la "
            "fecha y el gasto"
        )
    currency = None
    if {DATE, SPEND} <= set(found):
        currency, _ = describe_export(path, reading)
    return titles, found, currency


def _is_remark(row: list[str]) -> bool:
    """A line with a single text, which is a note and not a day."""
    filled = [cell for cell in row if cell]
    return len(filled) == 1 and re.search(r"[^\W\d_]{3}", filled[0]) is not None


def _plain_date(text: str) -> str:
    """Date without a time at midnight, and with the English month as a number."""
    text = re.sub(r"[ T]0{1,2}:00(:00)?(\.0+)?$", "", text)
    if found := re.fullmatch(r"([A-Za-z]{3})[a-z]* (\d{1,2}), (\d{4})", text):
        month = found[1].lower()
        if month in MONTHS:
            return f"{found[3]}-{MONTHS.index(month) + 1:02d}-{int(found[2]):02d}"
    return text


def _check_undated(table: pd.DataFrame, dates: pd.Series, name: str, source: SourceConfig) -> None:
    """Refuse spend without a date, unless it is the total of the file."""
    spend = parse_numbers(table[[SPEND]], name, source.decimal)[SPEND].fillna(0.0)
    lost, kept = spend[dates.isna()], float(spend[dates.notna()].sum())
    if any(value and abs(value - kept) > max(0.01, 0.005 * kept) for value in lost):
        raise DataError(f"{name}: hay filas con gasto y sin fecha. Escribe el día de cada gasto")


def _check_daily(dates: pd.Series, name: str, weekly: bool) -> None:
    """Refuse totals by week or month, which would count as spent in a single day."""
    days = pd.Series(sorted(set(dates)))
    gaps = days.diff().dropna().dt.days
    if len(days) >= 6 and (gaps == 7).all() and not (weekly and days[0].day_of_week == 0):
        raise DataError(f"{name}: tiene una fila por semana. Descárgalo con una fila por día")
    if len(days) >= 4 and (gaps >= 28).all() and (days.dt.day == 1).all():
        raise DataError(f"{name}: tiene una fila por mes. Descárgalo con una fila por día")


def _no_header(path: Path, source: SourceConfig) -> str:
    if source.platform == "other":
        return (
            f"{path.name}: no encuentro las columnas de fecha y gasto. Indica cuáles son en el "
            "cuadro de ese canal"
        )
    return (
        f"{path.name}: no encuentro las columnas de fecha y gasto. Exporta el informe "
        f"desglosado por día ({DAILY_EXPORT[source.platform]}), o indica los nombres con "
        "«columns» en la configuración"
    )


def has_account_total(path: Path) -> bool:
    """Whether the file carries the account total, needed to notice missing campaigns."""
    return any(map(_is_account_total, read_rows(path)))


def _is_account_total(row: list[str]) -> bool:
    return any(re.match(r"total: (cuenta|account)$", _normalize(cell)) for cell in row)


def _check_account_total(
    rows: list[list[str]], spend_at: int, spend: float, path: Path, source: SourceConfig
) -> None:
    """Reject exports that leave campaigns out, using the account total Google adds."""
    totals = [row[spend_at] for row in rows if len(row) > spend_at and _is_account_total(row)]
    if not totals:
        return
    # The rest of the column tells which decimal separator the file uses.
    amounts = [row[spend_at] for row in rows if len(row) > spend_at]
    numbers = parse_numbers(pd.DataFrame({SPEND: amounts}), path.name, source.decimal)[SPEND]
    account = float(numbers[amounts.index(totals[0])])
    if account > 0 and abs(account - spend) / account > 0.005:
        raise DataError(
            f"{path.name}: las campañas suman {spend:.2f} y el total de la cuenta es "
            f"{account:.2f}. Quita los filtros del informe para incluir también las campañas "
            "pausadas y eliminadas"
        )


def _is_total(cell: str) -> bool:
    return bool(re.match(r"(grand )?total(es)?\b\s*(:|$|(of|de) \d)", _normalize(cell)))


def _is_total_row(row: list[str], date_position: int) -> bool:
    """A row with a real date is data, even if a campaign is called «Total»."""
    return any(map(_is_total, row)) and not row[date_position][:1].isdigit()


def _row_dates(table: pd.DataFrame, name: str, source: SourceConfig, weekly: bool) -> pd.Series:
    if DATE in table:
        text = table[DATE]
        present = ~text.isin(["", "-", "--"])
        return parse_dates(text[present], name, source.date_format).reindex(table.index)
    # Meta adds an account total: no campaign, and the whole date range or none.
    present = (table[START] != "") & (table[END] != "")
    if CAMPAIGN in table:
        present &= table[CAMPAIGN] != ""
    if not present.any():
        raise DataError(f"{name}: no contiene filas con fecha")
    both = parse_dates(
        pd.concat([table.loc[present, START], table.loc[present, END]], ignore_index=True),
        name,
        source.date_format,
    )
    half = int(present.sum())
    start = both.iloc[:half].set_axis(table.index[present])
    end = both.iloc[half:].set_axis(table.index[present])
    days = (end - start).dt.days + 1
    whole_week = weekly & (days == 7) & (start.dt.day_of_week == 0)
    if not ((days == 1) | whole_week).all():
        raise DataError(
            f"{name}: hay filas que cubren varios días. Exporta el informe con "
            f"{DAILY_EXPORT['meta_ads']}"
        )
    return start.reindex(table.index)


def _check_currency(spend_header: str, table: pd.DataFrame, name: str, expected: str) -> None:
    found = set(re.findall(r"\(([A-Z]{3})\)\s*$", spend_header))
    if CURRENCY in table:
        found |= set(table[CURRENCY]) - {"", "--"}
    if wrong := found - {expected}:
        raise DataError(f"{name}: está en {', '.join(sorted(wrong))} y se esperaba {expected}")


def _assign_channel(table: pd.DataFrame, source: SourceConfig, name: str) -> pd.Series:
    channel = pd.Series(source.channel, index=table.index)
    if not source.rules:
        return channel
    if CAMPAIGN not in table:
        raise DataError(f"{name}: las reglas por campaña necesitan la columna de campaña")
    pending = pd.Series(True, index=table.index)
    for rule in source.rules:  # the first rule that matches wins
        match = pending & table[CAMPAIGN].str.contains(rule.contains, case=False, regex=False)
        channel[match] = rule.channel
        pending &= ~match
    return channel
