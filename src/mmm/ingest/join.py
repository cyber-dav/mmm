"""Puts the additional files next to sales and spend, and checks that they agree."""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from mmm.config import ClientConfig, ExtraConfig, ExtraKind
from mmm.ingest.extras import (
    CHANNEL,
    KINDS,
    ORDERS,
    SEARCH_CONSOLE,
    SEARCHES,
    complete_profit,
    plain,
    read_extra,
    split_customers,
)
from mmm.ingest.schema import (
    AUTOMATIC_EMAILS,
    CLICKS,
    DATE,
    DISCOUNTS,
    EMAIL_VALUE,
    EMAILS,
    GROSS_SALES,
    IMPRESSIONS,
    NO_ZONE,
    PROMOTION,
    SALES,
    SALES_CHANNEL,
    SEO,
    SEO_BRAND,
    SEO_GENERIC,
    SPEND,
    ZONE,
    DataError,
    media_column,
)
from mmm.ingest.validation import Issue
from mmm.reporting.formats import channel_name

ZONES, SALES_CHANNELS = "zonas", "canales_venta"
# Two files of the same shop never add up to the cent: returns and time zones move sales.
MAX_GAP = 0.05
MIN_COST_COVERAGE = 0.9
# Without emails for this long at either end, the file is probably incomplete.
QUIET_DAYS = 56
Range = tuple[pd.Timestamp, pd.Timestamp]


@dataclass
class Joined:
    """Main table with new columns, the tables that go apart, and the findings."""

    table: pd.DataFrame
    extras: dict[str, pd.DataFrame] = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)

    def warn(self, code: str, message: str) -> None:
        """Note something that the user should look at."""
        self.issues.append(Issue("warning", code, message))


def discount_share(table: pd.DataFrame) -> pd.DataFrame:
    """Turn the amounts discounted by the shop into the average discount of each period."""
    if DISCOUNTS not in table:
        return table.drop(columns=[GROSS_SALES], errors="ignore")
    if GROSS_SALES not in table:
        raise DataError("Para usar los descuentos hace falta también la columna de ventas brutas")
    if PROMOTION in table:
        raise DataError("La promoción está dos veces: como porcentaje y como importe descontado")
    gross = table[GROSS_SALES]
    share = (table[DISCOUNTS].fillna(0.0).abs() / gross.where(gross > 0)).fillna(0.0)
    out = table.drop(columns=[GROSS_SALES, DISCOUNTS])
    out[PROMOTION] = share.clip(upper=1.0)
    return out


def join_extras(
    table: pd.DataFrame,
    config: ClientConfig,
    locate: Callable[[str], Path],
    by_region: list[pd.DataFrame],
    days: Range,
) -> Joined:
    """Read every additional file and add it to the table of the client.

    Args:
        table: Sales and spend, one row per period.
        config: Configuration of the client.
        locate: Finds a file of the client from its name.
        by_region: Spend by day, channel and region from the platforms, converted.
        days: First and last day of the sales file.
    """
    joined = Joined(table)
    files = {extra.kind: _read(extra, locate) for extra in config.extras}
    if "customers" in files:
        _customers(joined, files["customers"], config)
    if "profit" in files:
        _profit(joined, files["profit"], config)
    _emails(joined, files, config, days)
    _search_console(joined, files, config)
    if "trends" in files:
        _trends(joined, files["trends"], config)
    if "sales_channels" in files:
        _sales_channels(joined, files["sales_channels"], config)
    if "region_spend" in files:
        by_region = [*by_region, _named_channels(files["region_spend"], config)]
    if "regions" in files:
        _zones(joined, files["regions"], by_region, config, days)
    elif by_region:
        joined.warn(
            "regions_without_sales",
            "Hay gasto por zona, pero faltan las ventas por zona, así que no se puede usar",
        )
    return joined


def _read(extra: ExtraConfig, locate: Callable[[str], Path]) -> pd.DataFrame:
    """All the parts of a file, refusing days that come in two of them."""
    if extra.kind == "trends" and extra.more_files:
        raise DataError(
            "Google Trends calcula su índice de nuevo en cada descarga, así que no se pueden unir "
            "varias. Descarga todo el periodo de una vez"
        )
    parts = [read_extra(locate(name), extra) for name in (extra.file, *extra.more_files)]
    seen: set[pd.Timestamp] = set()
    for part in parts:
        if shared := seen & set(part[DATE]):
            raise DataError(
                f"Los archivos de {KINDS[extra.kind].label} tienen días repetidos, el primero "
                f"{min(shared):%d/%m/%Y}. Descarga cada parte con fechas distintas"
            )
        seen |= set(part[DATE])
    return pd.concat(parts, ignore_index=True)


def _weekly_rows(dates: pd.Series, label: str) -> bool:
    """Whether the file has one row per week, which must then start on Monday."""
    found = dates.drop_duplicates().sort_values()
    if len(found) < 3 or found.dt.day_of_week.nunique() > 1:
        return False
    if found.iloc[0].day_of_week != 0:
        raise DataError(
            f"El archivo de {label} va por semanas que no empiezan en lunes. Descárgalo por día"
        )
    return True


def _mondays(days: pd.DatetimeIndex) -> pd.DatetimeIndex:
    return days - pd.to_timedelta(days.day_of_week, unit="D")


def _by_period(
    rows: pd.DataFrame, table: pd.DataFrame, config: ClientConfig, label: str, sparse: bool = False
) -> pd.DataFrame:
    """Add rows up to the periods of the table. Periods that the file does not cover are empty.

    A day without rows between the first and the last one is a day with nothing to tell.
    ``sparse`` files, such as emails, are never taken for weekly ones.
    """
    totals = rows.groupby(DATE).sum(min_count=1)
    if config.frequency == "daily" or sparse or not _weekly_rows(rows[DATE], label):
        every = pd.date_range(totals.index.min(), totals.index.max(), freq="D")
        missing = every.difference(pd.DatetimeIndex(totals.index))
        totals = totals.reindex(every)
        totals.loc[missing] = 0.0
        if config.frequency == "weekly":
            groups = totals.groupby(_mondays(every))
            totals = groups.sum().where(groups.count() == groups.size().max())
            totals = totals[groups.size() == 7]
    return totals.reindex(pd.DatetimeIndex(table[DATE])).reset_index(drop=True)


def _add(joined: Joined, columns: pd.DataFrame, label: str) -> None:
    if clash := sorted(set(map(str, columns)) & set(map(str, joined.table))):
        raise DataError(f"Estos datos están en dos archivos: {', '.join(clash)}. Deja solo uno")
    table = joined.table.reset_index(drop=True)
    empty = columns.isna().any(axis=1)
    if empty.all():
        raise DataError(f"El archivo de {label} no coincide en fechas con las ventas")
    joined.table = pd.concat([table, columns], axis=1)
    if empty.any():
        joined.warn(
            "extra_coverage",
            f"Faltan datos de {label} en {int(empty.sum())} de {len(empty)} periodos. Esos "
            "periodos no se tienen en cuenta al usar este dato",
        )


def _compare(joined: Joined, amounts: pd.Series, label: str) -> None:
    """Warn if a split of the sales does not add up to the sales."""
    known = amounts.notna()
    total = float(joined.table.loc[known.to_numpy(), SALES].sum())
    if total <= 0:
        return
    gap = float(amounts[known].sum()) / total - 1
    if abs(gap) > MAX_GAP:
        joined.warn(
            "extra_total",
            f"El archivo de {label} suma un {abs(gap):.0%} {'más' if gap > 0 else 'menos'} que el "
            "de ventas en las mismas fechas. Comprueba que los dos usan ventas netas y los "
            "mismos países",
        )


def _customers(joined: Joined, rows: pd.DataFrame, config: ClientConfig) -> None:
    label = KINDS["customers"].label
    split, unknown = split_customers(rows)
    columns = _by_period(split, joined.table, config, label)
    _add(joined, columns, label)
    known = float(split[["ventas_nuevos", "ventas_recurrentes"]].sum().sum())
    if known + unknown > 0 and unknown / (known + unknown) > MAX_GAP:
        joined.warn(
            "unknown_customers",
            f"El {unknown / (known + unknown):.0%} de las ventas no dice si el cliente es nuevo "
            "o recurrente",
        )
    else:
        _compare(joined, columns["ventas_nuevos"] + columns["ventas_recurrentes"], label)


def _profit(joined: Joined, rows: pd.DataFrame, config: ClientConfig) -> None:
    label = KINDS["profit"].label
    columns = _by_period(complete_profit(rows), joined.table, config, label)
    _add(joined, columns, label)
    known = columns["ventas_con_coste"].notna()
    sales = float(joined.table.loc[known.to_numpy(), SALES].sum())
    covered = float(columns.loc[known, "ventas_con_coste"].sum())
    if covered <= 0:
        joined.warn("no_costs", "Ningún producto vendido tiene su coste apuntado en la tienda")
    elif sales > 0 and covered / sales < MIN_COST_COVERAGE:
        joined.warn(
            "missing_costs",
            f"Solo el {covered / sales:.0%} de las ventas tiene apuntado el coste del producto. "
            "El margen se calcula con esa parte y puede no valer para el resto",
        )


def _emails(
    joined: Joined, files: dict[ExtraKind, pd.DataFrame], config: ClientConfig, days: Range
) -> None:
    """Campaigns and automatic emails, and the sales that the email tool claims for both."""
    kinds: dict[ExtraKind, str] = {"emails": EMAILS, "email_flows": AUTOMATIC_EMAILS}
    found = {kind: _sent(joined, files[kind], kind, config) for kind in kinds if kind in files}
    for kind, columns in found.items():
        label = KINDS[kind].label
        if not columns[kinds[kind]].any():
            raise DataError(f"Los envíos de {label} no coinciden en fechas con las ventas")
        _add(joined, columns[[kinds[kind]]], label)
        first, last = files[kind][DATE].min(), files[kind][DATE].max()
        quiet = pd.Timedelta(days=QUIET_DAYS)
        if first > days[0] + quiet or last < days[1] - quiet:
            joined.warn(
                f"{kind}_coverage",
                f"Solo hay {label} del {first:%d/%m/%Y} al {last:%d/%m/%Y}. Fuera de esas fechas "
                "se cuenta como que no se envió ninguno. Comprueba que es así",
            )
    valued = [columns[EMAIL_VALUE] for columns in found.values() if EMAIL_VALUE in columns]
    if valued and len(valued) == len(found):
        joined.table[EMAIL_VALUE] = sum(valued[1:], valued[0]).to_numpy()
    elif valued:
        joined.warn(
            "email_value",
            "Solo uno de los dos archivos de correos dice cuánto vendió, así que no se comparan "
            "las ventas que se atribuye la herramienta de envíos",
        )


def _sent(
    joined: Joined, rows: pd.DataFrame, kind: ExtraKind, config: ClientConfig
) -> pd.DataFrame:
    """Emails by period. The file only lists what was sent, so a day without a row is a zero."""
    label = KINDS[kind].label
    rows = rows.fillna(0.0)
    if kind == "email_flows":  # unlike campaigns, they go out every day
        found = rows[DATE].drop_duplicates()
        by_week = len(found) >= 3 and found.dt.day_of_week.nunique() == 1
        by_month = len(found) >= 3 and (found.dt.day == 1).all()
        if by_month or (by_week and (config.frequency == "daily" or found.iloc[0].day_of_week)):
            raise DataError(
                f"El archivo de {label} no va por días. Descárgalo con la opción «Daily»"
            )
    # A week at the edges is not complete in the file, and its emails would be lost.
    when = rows[DATE]
    if config.frequency == "weekly":
        when = when - pd.to_timedelta(when.dt.day_of_week, unit="D")
    sent = rows.drop(columns=[DATE]).groupby(when).sum()
    return sent.reindex(pd.DatetimeIndex(joined.table[DATE])).fillna(0.0).reset_index(drop=True)


def _search_console(
    joined: Joined, files: dict[ExtraKind, pd.DataFrame], config: ClientConfig
) -> None:
    """Free searches in Google, with and without the name of the shop."""
    found = {}
    for kind in SEARCH_CONSOLE:
        if kind in files:
            rows = files[kind]
            days = rows[DATE].nunique()
            if days < 0.9 * ((rows[DATE].max() - rows[DATE].min()).days + 1):
                raise DataError(
                    f"El archivo de {KINDS[kind].label} no va por días. En Search Console, elige "
                    "la vista diaria del gráfico antes de exportar"
                )
            found[kind] = _by_period(rows, joined.table, config, KINDS[kind].label)
    if not found:
        return
    total, brand = found.get("search"), found.get("search_brand")
    metrics = [CLICKS, IMPRESSIONS]
    if total is None or brand is None:
        name, alone = (SEO, total) if brand is None else (SEO_BRAND, brand)
        assert alone is not None
        columns = alone[metrics].add_prefix(f"{name}_")
        joined.warn(
            "search_split",
            "De Search Console falta el archivo "
            + ("de la marca" if brand is None else "sin filtros")
            + ". Con los dos se separa quien busca la tienda por su nombre de quien la descubre",
        )
    else:
        generic = total[metrics] - brand[metrics]
        both = generic.notna().all(axis=1)
        if (generic[both].sum() < 0).any():
            raise DataError(
                "El archivo de Search Console de la marca tiene más búsquedas que el que no lleva "
                "filtros. Comprueba que no estén cambiados"
            )
        columns = pd.concat(
            [
                brand[metrics].add_prefix(f"{SEO_BRAND}_"),
                generic.clip(lower=0.0).add_prefix(f"{SEO_GENERIC}_"),
            ],
            axis=1,
        ).where(both)
        if both.any() and bool((generic[both] == 0).all(axis=None)):
            raise DataError("Los dos archivos de Search Console son iguales. Revisa el filtro")
    empty = columns.isna().any(axis=1)
    if empty.all():
        raise DataError("Search Console no coincide en fechas con las ventas")
    joined.table = pd.concat([joined.table.reset_index(drop=True), columns], axis=1)
    if empty.any():
        first = max(rows[DATE].min() for kind, rows in files.items() if kind in SEARCH_CONSOLE)
        last = min(rows[DATE].max() for kind, rows in files.items() if kind in SEARCH_CONSOLE)
        joined.warn(
            "search_coverage",
            f"Search Console tiene datos del {first:%d/%m/%Y} al {last:%d/%m/%Y}, así que faltan "
            f"{int(empty.sum())} de {len(empty)} periodos. Es normal en históricos largos, porque "
            "solo guarda 16 meses. Esos periodos quedan vacíos, no en cero",
        )


def _trends(joined: Joined, rows: pd.DataFrame, config: ClientConfig) -> None:
    name = config.brand_searches.column if config.brand_searches else "busquedas_marca"
    if name in joined.table:
        raise DataError("Las búsquedas de la marca están en dos archivos. Deja solo uno")
    index = rows.groupby(DATE)[SEARCHES].mean().sort_index()
    steps = index.index.to_series().diff().dropna().dt.days
    if steps.empty or steps.max() > 7:
        raise DataError(
            "El archivo de Google Trends no va por días ni por semanas. Elige un periodo de cinco "
            "años o menos al descargarlo"
        )
    length = int(steps.max())
    start = pd.Timestamp(index.index.min())
    end = pd.Timestamp(index.index.max()) + pd.Timedelta(days=length - 1)
    daily = index.reindex(pd.date_range(start, end)).ffill(limit=length - 1 or None)
    if config.frequency == "weekly":
        groups = daily.groupby(_mondays(pd.DatetimeIndex(daily.index)))
        # Its weeks start on Sunday, so the last one never fills one of ours.
        daily = groups.mean()[groups.size() >= 4]
    values = daily.reindex(pd.DatetimeIndex(joined.table[DATE])).reset_index(drop=True)
    if values.isna().any():
        raise DataError(
            f"Google Trends solo tiene datos del {start:%d/%m/%Y} al {end:%d/%m/%Y} y "
            "las ventas van más allá. Descárgalo con todo el periodo de las ventas"
        )
    joined.table = joined.table.reset_index(drop=True).assign(**{name: values})
    if (zeros := float((values == 0).mean())) > 0.2:
        joined.warn(
            "few_searches",
            f"Google Trends da cero en el {zeros:.0%} de los periodos. La marca se busca poco y "
            "este dato puede confundir más que ayudar",
        )


def _sales_channels(joined: Joined, rows: pd.DataFrame, config: ClientConfig) -> None:
    label = KINDS["sales_channels"].label
    names = rows[SALES_CHANNEL].replace("", "Sin indicar")
    shown = names.groupby(names.map(plain)).first()
    rows = rows.assign(**{SALES_CHANNEL: names.map(plain).map(shown)})
    wide = rows.pivot_table(index=DATE, columns=SALES_CHANNEL, values=SALES, aggfunc="sum")
    wide = wide.fillna(0.0).reset_index()
    wide.columns.name = None
    periods = _by_period(wide, joined.table, config, label)
    if periods.isna().any(axis=1).all():
        raise DataError(f"El archivo de {label} no coincide en fechas con las ventas")
    _compare(joined, periods.sum(axis=1, skipna=False), label)
    long = periods.assign(**{DATE: joined.table[DATE].to_numpy()}).melt(
        id_vars=DATE, var_name=SALES_CHANNEL, value_name=SALES
    )
    joined.extras[SALES_CHANNELS] = (
        long.dropna().sort_values([DATE, SALES_CHANNEL]).reset_index(drop=True)
    )


def _named_channels(rows: pd.DataFrame, config: ClientConfig) -> pd.DataFrame:
    """Channels of the file as the configuration calls them."""
    known = {plain(channel_name(name)): name for name in config.channel_names}
    known |= {name: name for name in config.channel_names}
    names = rows[CHANNEL].map(plain).map(known)
    if names.isna().any():
        unknown = rows.loc[names.isna(), CHANNEL].iloc[0]
        raise DataError(f"El gasto por zona tiene un canal que no conozco: «{unknown}»")
    return rows.assign(canal=names)


def _zones(
    joined: Joined,
    rows: pd.DataFrame,
    by_region: list[pd.DataFrame],
    config: ClientConfig,
    days: Range,
) -> None:
    """Daily sales and spend of each region, for experiments and the geographic model."""
    label = KINDS["regions"].label
    found = rows[DATE].drop_duplicates()
    if len(found) > 2 and found.dt.day_of_week.nunique() == 1:
        raise DataError(f"El archivo de {label} debe ir por días, no por semanas")
    first, last = max(rows[DATE].min(), days[0]), min(rows[DATE].max(), days[1])
    if first > last:
        raise DataError(f"El archivo de {label} no coincide en fechas con las ventas")
    amounts = [column for column in (SALES, ORDERS) if column in rows]
    sales = rows.groupby([DATE, ZONE])[amounts].sum()
    spend = pd.concat(by_region, ignore_index=True) if by_region else None
    zones = set(rows[ZONE]) | (set(spend[ZONE]) if spend is not None else set())
    grid = pd.MultiIndex.from_product(
        [pd.date_range(first, last, freq="D"), sorted(zones)], names=[DATE, ZONE]
    )
    table = sales.reindex(grid, fill_value=0.0)
    for name in config.channel_names:
        column = media_column(name, SPEND)
        own = spend[spend["canal"] == name] if spend is not None else None
        if own is None or own.empty:
            table[column] = float("nan")  # unknown, which is not the same as nothing spent
            continue
        values = own.groupby([DATE, ZONE])[SPEND].sum().reindex(grid, fill_value=0.0)
        day = grid.get_level_values(DATE)
        table[column] = values.where((day >= own[DATE].min()) & (day <= own[DATE].max()))
        _compare_spend(joined, own, name, (first, last), config)
    result = table.reset_index()
    joined.extras[ZONES] = result
    inside = rows[rows[DATE].between(first, last)]
    periods = _by_period(inside[[DATE, SALES]], joined.table, config, label)
    _compare(joined, periods[SALES], label)
    total = float(result[SALES].sum())
    lost = float(result.loc[result[ZONE] == NO_ZONE, SALES].sum())
    if total > 0 and lost / total > MAX_GAP:
        joined.warn("sales_without_zone", f"El {lost / total:.0%} de las ventas no tiene zona")
    if spend is not None:
        selling = set(rows.loc[rows[SALES] > 0, ZONE])
        idle = spend[~spend[ZONE].isin(selling | {NO_ZONE}) & (spend[SPEND] > 0)]
        if not idle.empty:
            top = idle.groupby(ZONE)[SPEND].sum().sort_values(ascending=False).index[:5]
            joined.warn(
                "zones_without_sales",
                f"Hay gasto en zonas sin ventas: {', '.join(map(str, top))}. Puede que cada "
                "plataforma las llame de otra forma",
            )


def _compare_spend(
    joined: Joined, own: pd.DataFrame, name: str, days: Range, config: ClientConfig
) -> None:
    """Warn if the spend by region is not the spend of the channel."""
    length = pd.Timedelta(days=6 if config.frequency == "weekly" else 0)
    first, last = max(own[DATE].min(), days[0]), min(own[DATE].max(), days[1])
    dates = joined.table[DATE]
    inside = joined.table[(dates >= first) & (dates + length <= last)]
    if inside.empty:
        return
    span = own[DATE].between(inside[DATE].min(), inside[DATE].max() + length)
    total, split = float(inside[media_column(name, SPEND)].sum()), float(own.loc[span, SPEND].sum())
    if total > 0 and abs(split / total - 1) > MAX_GAP:
        joined.warn(
            "zone_spend_total",
            f"El gasto por zona de {channel_name(name)} suma un {abs(split / total - 1):.0%} "
            f"{'más' if split > total else 'menos'} que su informe normal",
        )
