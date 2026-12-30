from pathlib import Path

import pandas as pd
import pytest

from mmm.ingest.readers import parse_dates, parse_numbers, read_rows
from mmm.ingest.schema import DataError


def numbers(*values: str, decimal: str | None = None) -> list[float]:
    return parse_numbers(pd.DataFrame({"x": values}), "f.csv", decimal)["x"].tolist()


def test_number_formats() -> None:
    assert numbers("1.234,56", "1.234", "7") == [1234.56, 1234.0, 7.0]
    assert numbers("1,234.56", "1,234") == [1234.56, 1234.0]
    assert numbers("1,234,567") == [1234567.0]
    assert numbers("0.125", "2,000") == [0.125, 2000.0]
    assert numbers("1234.567") == [1234.567]
    assert numbers("12,5 €", "-3") == [12.5, -3.0]
    assert numbers("1.234", decimal=",") == [1234.0]
    assert pd.isna(numbers("--")[0])


@pytest.mark.parametrize("values", [("1.234",), ("1,5", "1.5"), ("abc",), ("1.234", "5")])
def test_ambiguous_or_bad_numbers_raise(values: tuple[str, ...]) -> None:
    with pytest.raises(DataError):
        numbers(*values)


def test_dates() -> None:
    def parse(*values: str) -> list[str]:
        return parse_dates(pd.Series(values), "f.csv").dt.strftime("%Y-%m-%d").tolist()

    assert parse("2024-03-04") == ["2024-03-04"]
    assert parse("04/03/2024", "25/03/2024") == ["2024-03-04", "2024-03-25"]
    assert parse("03/04/2024", "03/25/2024") == ["2024-03-04", "2024-03-25"]
    for bad in (("03/04/2024",), ("soon",), ("25/03/2024", "03/25/2024")):
        with pytest.raises(DataError):
            parse(*bad)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
@pytest.mark.parametrize("separator", [",", ";", "\t"])
def test_encodings_and_separators(tmp_path: Path, encoding: str, separator: str) -> None:
    path = tmp_path / "f.csv"
    path.write_text(f"Día{separator}Coste\n2024-01-01{separator}5\n", encoding=encoding)
    assert read_rows(path) == [["Día", "Coste"], ["2024-01-01", "5"]]


def test_empty_file(tmp_path: Path) -> None:
    (tmp_path / "f.csv").touch()
    with pytest.raises(DataError):
        read_rows(tmp_path / "f.csv")
