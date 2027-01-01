"""Files with the spend of channels without a known report, such as TikTok."""

from pathlib import Path

import pandas as pd
import pytest

from mmm.config import SourceConfig
from mmm.ingest.platforms import describe_spend, read_export
from mmm.ingest.schema import DataError


def read(tmp_path: Path, text: str, weekly: bool = False, channel: str = "tiktok") -> pd.DataFrame:
    path = tmp_path / "gasto.csv"
    path.write_text(text, encoding="utf-8")
    _, columns, currency = describe_spend(path)
    source = SourceConfig(platform="other", file=path.name, channel=channel, columns=columns)
    return read_export(path, source, currency or "EUR", weekly)


def test_days_of_several_campaigns_are_added(tmp_path: Path) -> None:
    text = "Campaign name,By Day,Cost,Currency\nA,2026-11-13,10.5,USD\nB,2026-11-13,4.5,USD\n"
    text += "A,2026-11-14,2.25,USD\nTotal of 2 results,-,17.25,USD\n"
    table = read(tmp_path, text)
    assert table["gasto"].tolist() == [15.0, 2.25]
    assert set(table["canal"]) == {"tiktok"}


def test_lines_above_the_titles_and_the_signature_are_skipped(tmp_path: Path) -> None:
    text = '"Report Name: Campaigns"\n"Rows: 2"\n\n"Time period","Spend","Clicks"\n'
    text += '"2026-11-13","1,200.50","35"\n"2026-11-14","80.00","3"\n'
    text += '"@2026 Microsoft Corporation. All rights reserved. "\n'
    assert read(tmp_path, text)["gasto"].tolist() == [1200.5, 80.0]


def test_english_dates_and_times_at_midnight(tmp_path: Path) -> None:
    text = 'Date,Total cost\n"Nov 2, 2026",10.50\n2026-11-03 00:00:00,20.25\n'
    assert read(tmp_path, text)["fecha"].dt.day.tolist() == [2, 3]


@pytest.mark.parametrize("step", ["W-SUN", "MS"])
def test_totals_by_week_or_month_are_refused(tmp_path: Path, step: str) -> None:
    days = pd.date_range("2026-01-01", periods=8, freq=step)
    text = "fecha;gasto\n" + "".join(f"{day:%Y-%m-%d};10\n" for day in days)
    with pytest.raises(DataError, match=r"una fila por (semana|mes)"):
        read(tmp_path, text, weekly=True)
    # Influencers are paid by publication.
    assert len(read(tmp_path, text, weekly=True, channel="influencers")) == 8


def test_spend_without_a_date_is_not_lost_in_silence(tmp_path: Path) -> None:
    with pytest.raises(DataError, match="sin fecha"):
        read(tmp_path, "fecha;gasto\n2026-11-13;10\n;25\n2026-11-14;5\n")
    # The total of the file is not spend.
    assert read(tmp_path, "fecha;gasto\n2026-11-13;10\n2026-11-14;5\n;15\n")["gasto"].sum() == 15


def test_unknown_titles_are_offered_to_choose(tmp_path: Path) -> None:
    path = tmp_path / "raro.csv"
    path.write_text("Informe\nJour,Montant,Nom\n2026-11-13,10.5,A\n", encoding="utf-8")
    titles, columns, currency = describe_spend(path)
    assert titles == ["Jour", "Montant", "Nom"]
    assert not columns and currency is None
    chosen = {"fecha": "Jour", "gasto": "Montant"}
    source = SourceConfig(platform="other", file=path.name, channel="tiktok", columns=chosen)
    assert read_export(path, source, "EUR", weekly=False)["gasto"].tolist() == [10.5]


def test_something_that_is_not_a_table_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "nota.csv"
    path.write_text("hola\n", encoding="utf-8")
    with pytest.raises(DataError, match="fila de títulos"):
        describe_spend(path)
