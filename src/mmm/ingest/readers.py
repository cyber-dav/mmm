"""CSV reading that never guesses silently: ambiguous numbers or dates raise."""

import csv
import datetime as dt
import io
import re
import zipfile
from pathlib import Path

import pandas as pd

from mmm.ingest.schema import DataError

EMPTY = {"", "-", "--", "nan"}
MAX_UNZIPPED = 100 * 1024 * 1024


def read_rows(path: Path) -> list[list[str]]:
    """Read a CSV or Excel file as text rows, detecting encoding and separator."""
    raw = path.read_bytes()
    if raw.startswith(b"PK"):
        return _only_sheet(_sheets(raw, path.name), path.name)
    return _text_rows(raw, path.name)


def read_tables(path: Path) -> list[list[list[str]]]:
    """Every table of a file: the sheets of an Excel, or the CSV files inside a ZIP."""
    raw = path.read_bytes()
    if not raw.startswith(b"PK"):
        return [_text_rows(raw, path.name)]
    if not is_bundle(raw):
        return list(_sheets(raw, path.name).values())
    with zipfile.ZipFile(io.BytesIO(raw)) as bundle:
        inside = [item for item in bundle.infolist() if item.filename.lower().endswith(".csv")]
        if sum(item.file_size for item in inside) > MAX_UNZIPPED:
            raise DataError(f"{path.name}: el contenido del ZIP es demasiado grande")
        return [_text_rows(bundle.read(item), path.name) for item in inside if item.file_size]


def is_bundle(raw: bytes) -> bool:
    """Whether it is a ZIP with files, and not an Excel, which is also a ZIP inside."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as bundle:
            return "[Content_Types].xml" not in bundle.namelist()
    except zipfile.BadZipFile:
        return False


def _text_rows(raw: bytes, name: str) -> list[list[str]]:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252")
    lines = text.splitlines()
    if not lines:
        raise DataError(f"El archivo {name} está vacío")
    # The separator is the one that splits the widest line into most columns.
    separator = max(";\t,", key=lambda sep: max(line.count(sep) for line in lines[:20]))
    return [[cell.strip() for cell in row] for row in csv.reader(lines, delimiter=separator)]


def _sheets(raw: bytes, name: str) -> dict[str, list[list[str]]]:
    """Rows of each sheet with data."""
    from openpyxl import load_workbook

    try:
        # read_only trusts the size written in the file, which some exports get wrong.
        book = load_workbook(io.BytesIO(raw), data_only=True)
    except Exception as error:
        raise DataError(f"{name}: no se puede abrir como Excel. Guárdalo como CSV") from error
    sheets = {}
    for sheet in book.worksheets:
        rows = [[_cell_text(cell) for cell in row] for row in sheet.iter_rows(values_only=True)]
        rows = [row for row in rows if any(row)]
        if rows:
            width = max(i for row in rows for i, cell in enumerate(row) if cell) + 1
            sheets[sheet.title] = [row[:width] for row in rows]
    if not sheets:
        raise DataError(f"El archivo {name} está vacío")
    return sheets


def _only_sheet(sheets: dict[str, list[list[str]]], name: str) -> list[list[str]]:
    """The only sheet with data. Several of them would be a guess, so they raise."""
    if len(sheets) > 1:
        raise DataError(
            f"{name}: tiene datos en varias hojas ({', '.join(sheets)}). Deja solo la que quieres "
            "usar"
        )
    return next(iter(sheets.values()))


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return value.date().isoformat() if value.time() == dt.time() else value.isoformat(" ")
    if isinstance(value, float):
        # Enough decimals to tell the decimal point from a thousands separator.
        return str(int(value)) if value.is_integer() else f"{value:.6f}"
    return str(value).strip()


def _decimal_evidence(value: str) -> str | None:
    """Return the decimal separator that a number reveals, if any."""
    digits = value.lstrip("-")
    if "," in digits and "." in digits:
        return "," if digits.rfind(",") > digits.rfind(".") else "."
    for sep, other in ((",", "."), (".", ",")):
        if sep in digits:
            head, _, tail = digits.partition(sep)
            if sep in tail:
                return other
            return sep if len(tail) != 3 or head in ("", "0") or len(head) > 3 else None
    return None


def parse_numbers(frame: pd.DataFrame, source: str, decimal: str | None = None) -> pd.DataFrame:
    """Convert text columns to numbers using one decimal separator per file."""
    clean = frame.apply(
        lambda column: column.astype(str).str.replace(r"[\s\u00a0€$%]", "", regex=True)
    )
    values = [value for value in clean.to_numpy().ravel() if value.lower() not in EMPTY]
    if bad := [value for value in values if not re.fullmatch(r"-?[\d.,]*\d[\d.,]*", value)]:
        raise DataError(f"{source}: hay valores que no son números, por ejemplo «{bad[0]}»")
    evidence = {found for value in values if (found := _decimal_evidence(value))}
    if decimal is None:
        if len(evidence) > 1:
            raise DataError(
                f"{source}: mezcla coma y punto como separador decimal. "
                "Indica el correcto con «decimal» en la configuración"
            )
        if not evidence and any("," in value or "." in value for value in values):
            example = next(value for value in values if "," in value or "." in value)
            raise DataError(
                f"{source}: no se puede saber si «{example}» son miles o decimales. "
                "Indica el separador con «decimal» en la configuración"
            )
        decimal = next(iter(evidence), ".")
    thousands = "." if decimal == "," else ","

    def convert(value: str) -> float:
        if value.lower() in EMPTY:
            return float("nan")
        try:
            return float(value.replace(thousands, "").replace(decimal, "."))
        except ValueError as error:
            raise DataError(f"{source}: número no reconocido «{value}»") from error

    return pd.DataFrame({column: clean[column].map(convert) for column in clean}, dtype=float)


def parse_dates(values: pd.Series, source: str, date_format: str | None = None) -> pd.Series:
    """Convert text to dates, refusing day/month orders that cannot be told apart."""
    text = values.astype(str).str.strip()
    if date_format is None:
        if text.str.fullmatch(r"\d{4}-\d{2}-\d{2}").all():
            date_format = "%Y-%m-%d"
        else:
            parts = text.str.extract(r"^(\d{1,2})([/.-])(\d{1,2})\2(\d{4})$")
            if parts.isna().to_numpy().any():
                example = text[parts.isna().any(axis=1)].iloc[0]
                raise DataError(f"{source}: fecha no reconocida «{example}»")
            first, second = parts[0].astype(int), parts[2].astype(int)
            if (first > 12).any() == (second > 12).any():
                raise DataError(
                    f"{source}: no se distingue el día del mes en las fechas. "
                    "Usa AAAA-MM-DD o indica «date_format» en la configuración"
                )
            sep = parts[1].iloc[0]
            order = ("%d", "%m") if (first > 12).any() else ("%m", "%d")
            date_format = sep.join([*order, "%Y"])
    try:
        return pd.to_datetime(text, format=date_format)
    except ValueError as error:
        raise DataError(f"{source}: hay fechas que no siguen un mismo formato") from error
