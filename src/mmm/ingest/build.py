"""Builds the canonical table of a client from its raw files, which are only read."""

import hashlib
import json
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path

import pandas as pd

from mmm.config import ClientConfig
from mmm.features.calendar import calendar_features
from mmm.ingest.join import discount_share, join_extras
from mmm.ingest.platforms import MONEY, has_account_total, read_export
from mmm.ingest.readers import parse_dates, parse_numbers, read_rows
from mmm.ingest.schema import DATE, GEO, SPEND, DataError, aggregation, media_column
from mmm.ingest.validation import Issue, allows_recommendations, validate

RATE = "cambio"


@dataclass(frozen=True)
class Dataset:
    """Canonical table with its findings and the fingerprint of its sources."""

    table: pd.DataFrame
    issues: list[Issue]
    data_hash: str
    # Tables that do not have one row per period: «zonas» and «canales_venta».
    extras: dict[str, pd.DataFrame] = field(default_factory=dict)

    @property
    def has_errors(self) -> bool:
        """Whether any finding prevents using the data."""
        return any(issue.level == "error" for issue in self.issues)

    def save(self, folder: Path) -> None:
        """Write the table and its metadata to the client's processed folder."""
        folder.mkdir(parents=True, exist_ok=True)
        self.table.to_csv(folder / "dataset.csv", index=False)
        for old in folder.glob("extra_*.csv"):
            old.unlink()
        for name, extra in self.extras.items():
            extra.to_csv(folder / f"extra_{name}.csv", index=False)
        metadata = {
            "data_hash": self.data_hash,
            "table_hash": hashlib.sha256((folder / "dataset.csv").read_bytes()).hexdigest(),
            "extras": {
                name: hashlib.sha256((folder / f"extra_{name}.csv").read_bytes()).hexdigest()
                for name in self.extras
            },
            "rows": len(self.table),
            "allows_recommendations": allows_recommendations(self.issues),
            "issues": [issue.to_dict() for issue in self.issues],
        }
        (folder / "metadata.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
        )


def load_dataset(folder: Path) -> Dataset:
    """Read a dataset written by ``Dataset.save``, checking that nobody edited it."""
    table_path, metadata_path = folder / "dataset.csv", folder / "metadata.json"
    if not table_path.is_file() or not metadata_path.is_file():
        raise DataError(f"No hay datos preparados en {folder}. Ejecuta antes «mmm ingest»")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    if metadata.get("table_hash") != hashlib.sha256(table_path.read_bytes()).hexdigest():
        raise DataError(f"{table_path} ha cambiado desde que se preparó. Repite «mmm ingest»")
    extras = {}
    for name, mark in metadata.get("extras", {}).items():
        path = folder / f"extra_{name}.csv"
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != mark:
            raise DataError(f"{path} ha cambiado desde que se preparó. Repite «mmm ingest»")
        extras[name] = pd.read_csv(path, parse_dates=[DATE])
    table = pd.read_csv(table_path, parse_dates=[DATE])
    issues = [Issue(**issue) for issue in metadata["issues"]]
    return Dataset(table, issues, metadata["data_hash"], extras)


def client_file(raw_dir: Path, client: str, name: str) -> Path:
    """Locate a raw file, refusing paths outside the client's own folder."""
    folder = (raw_dir / client).resolve()
    path = (folder / name).resolve()
    if not path.is_relative_to(folder):
        raise DataError(f"{name} está fuera de la carpeta del cliente {client}")
    if not path.is_file():
        raise DataError(f"No encuentro el archivo {path}")
    return path


def read_table(
    path: Path,
    columns: dict[str, str] | None = None,
    decimal: str | None = None,
    date_format: str | None = None,
) -> pd.DataFrame:
    """Read a sales or canonical CSV with its header in the first row.

    Args:
        path: CSV file.
        columns: Original header to canonical name. The rest are ignored.
        decimal: Decimal separator, when the file does not reveal it.
        date_format: Date format, when the file does not reveal it.
    """
    header, *body = read_rows(path)
    if columns:
        if missing := sorted(set(columns) - set(header)):
            raise DataError(f"{path.name}: faltan columnas: {', '.join(missing)}")
        keep = [i for i, name in enumerate(header) if name in columns]
        width = len(header)
        header = [columns[header[i]] for i in keep]
        if any(len(row) != width for row in body if any(row)):
            raise DataError(
                f"{path.name}: hay filas con distinto número de columnas que la cabecera"
            )
        body = [[row[i] for i in keep] for row in body if any(row)]
    if DATE not in header:
        raise DataError(f"{path.name}: falta la columna «{DATE}»")
    if len(header) != len(set(header)):
        raise DataError(f"{path.name}: hay columnas con el mismo nombre")
    body = [row for row in body if any(row)]
    if not body:
        raise DataError(f"{path.name}: no tiene filas de datos")
    if any(len(row) != len(header) for row in body):
        raise DataError(f"{path.name}: hay filas con distinto número de columnas que la cabecera")
    text = pd.DataFrame(body, columns=header)
    labels = [column for column in (DATE, GEO) if column in header]
    table = parse_numbers(text.drop(columns=labels), path.name, decimal)
    if GEO in header:
        table.insert(0, GEO, text[GEO])
    table.insert(0, DATE, parse_dates(text[DATE], path.name, date_format))
    return table


def daily_rates(path: Path, dates: pd.Series) -> pd.Series:
    """Exchange rate of each date; days without one, such as Sundays, use the last known."""
    table = read_table(path)
    if RATE not in table or (table[RATE].isna() | (table[RATE] <= 0)).any():
        raise DataError(f"{path.name}: hace falta la columna «{RATE}» con valores positivos")
    if table[DATE].duplicated().any():
        raise DataError(f"{path.name}: hay fechas repetidas")
    rates = table.set_index(DATE)[RATE].sort_index()
    first, last = rates.index.min(), rates.index.max() + pd.Timedelta(days=7)
    if dates.min() < first or dates.max() > last:
        raise DataError(f"{path.name}: no cubre todas las fechas del informe de anuncios")
    known = rates.reindex(pd.DatetimeIndex(dates), method="ffill")
    return pd.Series(known.to_numpy(), index=dates.index)


def to_weeks(table: pd.DataFrame, config: ClientConfig) -> tuple[pd.DataFrame, list[Issue]]:
    """Add days up to Monday-based weeks, dropping incomplete ones at the edges."""
    keys = [GEO] if GEO in table else []
    groups = [group for _, group in table.groupby(GEO)] if keys else [table]
    if all(set(group[DATE].diff().dropna().dt.days) == {7} for group in groups):
        if (table[DATE].dt.day_of_week == 0).all():
            return table, []
        raise DataError("Las semanas deben empezar en lunes. Envía los datos por día o por lunes")
    week = table[DATE] - pd.to_timedelta(table[DATE].dt.day_of_week, unit="D")
    expected = pd.date_range(table[DATE].min(), table[DATE].max(), freq="D")
    for group in groups:
        if group[DATE].duplicated().any():
            raise DataError("Hay días repetidos en los datos de ventas")
        if len(gaps := expected.difference(pd.Index(group[DATE]))):
            raise DataError(
                f"Faltan {len(gaps)} días en los datos de ventas, el primero {gaps[0].date()}"
            )
    values = [str(column) for column in table if column not in (DATE, GEO)]
    grouped = table.assign(**{DATE: week}).groupby([*keys, DATE])
    # skipna=False: an empty cell must surface as an error, not count as zero.
    weekly = grouped[values].agg(
        {
            column: (lambda s, how=how: getattr(s, how)(skipna=False))
            for column, how in aggregation(config, values).items()
        }
    )
    complete = grouped.size() == 7
    issues = []
    if dropped := int((~complete).sum()):
        issues.append(
            Issue("warning", "partial_weeks", f"Semanas incompletas descartadas: {dropped}")
        )
    return weekly[complete].reset_index(), issues


def build_dataset(config: ClientConfig, raw_dir: Path) -> Dataset:
    """Read, combine and validate all the raw files of a client."""
    weekly = config.frequency == "weekly"
    paths = [client_file(raw_dir, config.client, config.sales_file)]
    table = read_table(
        paths[0], config.sales_columns, config.sales_decimal, config.sales_date_format
    )
    issues: list[Issue] = []
    days = (table[DATE].min(), table[DATE].max())
    if weekly:
        table, issues = to_weeks(table, config)
    if config.sources and GEO in table:
        raise DataError("Los informes de Meta y Google no se pueden combinar todavía con «geo»")
    table = discount_share(table)

    exports = []
    by_region = []
    for source in config.sources:
        files = [
            client_file(raw_dir, config.client, name) for name in (source.file, *source.more_files)
        ]
        paths += files
        path = files[0]
        currency = source.currency or config.currency
        parts = [(file.name, read_export(file, source, currency, weekly)) for file in files]
        issues += _check_parts(parts)
        export = pd.concat([part for _, part in parts], ignore_index=True)
        regional = [client_file(raw_dir, config.client, name) for name in source.region_files]
        paths += regional
        zones = [
            (file.name, read_export(file, source, currency, False, by_region=True))
            for file in regional
        ]
        issues += _check_parts(zones)
        region = pd.concat([part for _, part in zones], ignore_index=True) if zones else None
        rates = None
        if source.exchange_rate_file:
            rates = client_file(raw_dir, config.client, source.exchange_rate_file)
            paths.append(rates)
        for spent in (export, region):
            if spent is None:
                continue
            money = [column for column in MONEY if column in spent]
            rate = daily_rates(rates, spent[DATE]) if rates else source.exchange_rate or 1.0
            spent[money] = spent[money].mul(rate, axis=0)
        if region is not None:
            by_region.append(region)
        issues += _coverage(export, table, path.name, weekly)
        if source.partial:
            issues.append(
                Issue(
                    "warning",
                    "partial_export",
                    f"{path.name} deja campañas fuera a propósito. Las ventas que consigan se "
                    "atribuirán a otros canales o a la base",
                )
            )
        elif source.platform == "google_ads" and not all(map(has_account_total, files)):
            issues.append(
                Issue(
                    "warning",
                    "unverified_total",
                    f"{path.name} no trae el total de la cuenta, así que no se puede saber si "
                    "faltan campañas. Compara el gasto con el que muestra Google Ads",
                )
            )
        exports.append(export)
    if exports:
        table = _merge_exports(table, pd.concat(exports, ignore_index=True), weekly)

    if config.extras or by_region:
        if GEO in table:
            raise DataError("Los archivos adicionales no se pueden combinar todavía con «geo»")

        def locate(name: str) -> Path:
            paths.append(client_file(raw_dir, config.client, name))
            return paths[-1]

        joined = join_extras(table, config, locate, by_region, days)
        table, extras = joined.table, joined.extras
        issues += joined.issues
    else:
        extras = {}

    if table.empty:
        raise DataError("No queda ninguna semana completa en los datos de ventas")
    order = [DATE, *([GEO] if GEO in table else [])]
    table = table.sort_values(order).reset_index(drop=True)
    calendar = calendar_features(table[DATE], config.country, weekly, config.commercial_dates)
    if clash := sorted(set(map(str, calendar)) & set(map(str, table))):
        raise DataError(f"Estas columnas las calcula la herramienta, quítalas: {', '.join(clash)}")
    table = pd.concat([table, calendar], axis=1)
    issues = validate(table, config) + issues
    return Dataset(table, issues, _fingerprint(paths), extras)


def _check_parts(parts: list[tuple[str, pd.DataFrame]]) -> list[Issue]:
    """Refuse days that come in two files, and warn when there are days in none."""
    issues = []
    parts = sorted(parts, key=lambda part: part[1][DATE].min())
    for (name, part), (after, following) in pairwise(parts):
        if shared := set(part[DATE]) & set(following[DATE]):
            raise DataError(
                f"{name} y {after} tienen días repetidos, el primero {min(shared):%d/%m/%Y}. "
                "Descarga cada parte con fechas distintas para no contar dos veces el gasto"
            )
        last, first = part[DATE].max(), following[DATE].min()
        if (first - last).days > 7:
            issues.append(
                Issue(
                    "warning",
                    "gap_between_files",
                    f"Entre {name} y {after} no hay datos del {last:%d/%m/%Y} al "
                    f"{first:%d/%m/%Y}. Se contará como si no se hubiera gastado nada",
                )
            )
    return issues


def _coverage(export: pd.DataFrame, table: pd.DataFrame, name: str, weekly: bool) -> list[Issue]:
    """Warn when an export starts later or ends earlier than sales."""
    last_day = table[DATE].max() + pd.Timedelta(days=6 if weekly else 0)
    slack = pd.Timedelta(days=7)
    first, last = export[DATE].min(), export[DATE].max()
    if weekly and (export[DATE].dt.day_of_week == 0).all():
        last += pd.Timedelta(days=6)
    if first <= table[DATE].min() + slack and last >= last_day - slack:
        return []
    return [
        Issue(
            "warning",
            "export_coverage",
            f"{name} solo tiene datos del {first.date()} al {last.date()}. Fuera de esas fechas "
            "se cuenta como gasto cero. Comprueba que es así",
        )
    ]


def _merge_exports(table: pd.DataFrame, exports: pd.DataFrame, weekly: bool) -> pd.DataFrame:
    if weekly:
        exports[DATE] -= pd.to_timedelta(exports[DATE].dt.day_of_week, unit="D")
    metrics = [column for column in exports if column not in (DATE, "canal")]
    # min_count=1 keeps a metric empty when no file of that channel reports it.
    totals = exports.groupby([DATE, "canal"])[metrics].sum(min_count=1).reset_index()
    frames = []
    for metric in map(str, metrics):
        frame = totals.pivot(index=DATE, columns="canal", values=metric)
        frame.columns = pd.Index([media_column(str(channel), metric) for channel in frame])
        frames.append(frame)
    wide = pd.concat(frames, axis=1).dropna(axis="columns", how="all")
    if clash := sorted(set(map(str, wide)) & set(map(str, table))):
        raise DataError(f"Estas columnas están en ventas y en los informes: {', '.join(clash)}")
    merged = table.merge(wide, how="left", left_on=DATE, right_index=True)
    added = [str(column) for column in wide]
    merged[added] = merged[added].fillna(0.0)
    if not merged[[c for c in added if c.endswith(f"_{SPEND}")]].to_numpy().any():
        raise DataError("Las fechas de los informes no coinciden con las de ventas")
    return merged


def _fingerprint(paths: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()
