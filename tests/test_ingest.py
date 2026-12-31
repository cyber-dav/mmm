import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from typer.testing import CliRunner

from mmm.cli import app
from mmm.config import ClientConfig, ControlConfig, load_config, save_config
from mmm.features.design import Design
from mmm.ingest.build import build_dataset
from mmm.ingest.schema import DataError
from mmm.ingest.validation import Issue, validate
from mmm.synthetic import SyntheticData, generate

CONFIG = {
    "client": "tienda",
    "channels": [{"name": "meta_ads"}, {"name": "google_ads"}, {"name": "youtube"}],
    "controls": [{"name": "precio_medio"}],
    "sources": [
        {"platform": "meta_ads", "file": "meta.csv", "channel": "meta_ads"},
        {
            "platform": "google_ads",
            "file": "google.csv",
            "channel": "google_ads",
            "rules": [{"contains": "youtube", "channel": "youtube"}],
        },
    ],
}


def write_client(raw: Path, days: int = 21, start: str = "2024-01-01") -> Path:
    folder = raw / "tienda"
    folder.mkdir(parents=True)
    dates = pd.date_range(start, periods=days).strftime("%Y-%m-%d")
    pd.DataFrame({"fecha": dates, "ventas": 100.5, "precio_medio": 20.5}).to_csv(
        folder / "ventas.csv", index=False
    )
    pd.DataFrame({"Day": dates, "Amount spent (EUR)": 10.5, "Impressions": 1000}).to_csv(
        folder / "meta.csv", index=False
    )
    google = [
        {"Day": day, "Campaign": name, "Cost": cost, "Clicks": 5}
        for day in dates
        for name, cost in (("Search", 7.5), ("YouTube", 2.5))
    ]
    pd.DataFrame(google).to_csv(folder / "google.csv", index=False)
    return folder


def config(**changes: object) -> ClientConfig:
    return ClientConfig.model_validate({**CONFIG, **changes})


def codes(issues: list[Issue], level: str | None = None) -> set[str]:
    return {issue.code for issue in issues if level in (None, issue.level)}


def test_builds_weekly_table(tmp_path: Path) -> None:
    write_client(tmp_path)
    data = build_dataset(config(), tmp_path)
    assert not data.has_errors
    assert len(data.table) == 3
    row = data.table.iloc[0]
    assert row["ventas"] == pytest.approx(7 * 100.5)
    assert row["precio_medio"] == pytest.approx(20.5)
    assert row["meta_ads_gasto"] == pytest.approx(73.5)
    assert row["youtube_gasto"] == pytest.approx(17.5)
    assert "meta_ads_clics" not in data.table  # Meta did not report it


def test_daily_and_partial_weeks(tmp_path: Path) -> None:
    write_client(tmp_path, days=20, start="2024-01-03")
    assert len(build_dataset(config(frequency="daily"), tmp_path).table) == 20
    weekly = build_dataset(config(), tmp_path)
    assert len(weekly.table) == 2
    assert "partial_weeks" in codes(weekly.issues)


def test_raw_files_are_untouched_and_hash_tracks_them(tmp_path: Path) -> None:
    folder = write_client(tmp_path)
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    first = build_dataset(config(), tmp_path).data_hash
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before
    assert build_dataset(config(), tmp_path).data_hash == first
    text = (folder / "ventas.csv").read_text().replace("100.5", "101.5", 1)
    (folder / "ventas.csv").write_text(text)
    assert build_dataset(config(), tmp_path).data_hash != first


def test_missing_day_and_empty_cell(tmp_path: Path) -> None:
    folder = write_client(tmp_path)
    original = (folder / "ventas.csv").read_text()
    lines = original.splitlines()
    (folder / "ventas.csv").write_text("\n".join(lines[:5] + lines[6:]))
    with pytest.raises(DataError, match="Faltan 1 días"):
        build_dataset(config(), tmp_path)
    (folder / "ventas.csv").write_text(original.replace("100.5", "", 1))
    assert "missing_values" in codes(build_dataset(config(), tmp_path).issues, "error")


def test_clients_cannot_read_each_other(tmp_path: Path) -> None:
    write_client(tmp_path)
    (tmp_path / "otro").mkdir()
    (tmp_path / "otro" / "ventas.csv").write_text("fecha,ventas\n2024-01-01,1\n")
    with pytest.raises(DataError, match="fuera de la carpeta"):
        build_dataset(config(sales_file="../otro/ventas.csv"), tmp_path)


def test_partial_export_warns(tmp_path: Path) -> None:
    folder = write_client(tmp_path, days=42)
    lines = (folder / "meta.csv").read_text().splitlines()
    (folder / "meta.csv").write_text("\n".join([lines[0], *lines[22:]]))
    data = build_dataset(config(), tmp_path)
    assert "export_coverage" in codes(data.issues)
    assert data.table["meta_ads_gasto"].iloc[0] == 0


def test_geo_table(tmp_path: Path) -> None:
    folder = tmp_path / "tienda"
    folder.mkdir()
    weeks = pd.date_range("2024-01-01", periods=4, freq="W-MON").strftime("%Y-%m-%d")
    pd.DataFrame(
        [
            {"fecha": week, "geo": geo, "ventas": 10, "meta_ads_gasto": 1}
            for geo in ("Madrid", "Sevilla")
            for week in weeks
        ]
    ).to_csv(folder / "ventas.csv", index=False)
    cfg = config(channels=[{"name": "meta_ads"}], sources=[], controls=[])
    data = build_dataset(cfg, tmp_path)
    assert len(data.table) == 8
    assert any("[Madrid]" in issue.message for issue in data.issues)


def test_validation_errors() -> None:
    shop = generate("base")

    def check(table: pd.DataFrame) -> set[str]:
        return codes(validate(table, shop.config), "error")

    table = shop.table
    assert check(table.drop(index=5)) == {"gaps"}
    assert "duplicated_dates" in check(pd.concat([table, table.iloc[[3]]]))
    assert check(table.assign(meta_ads_gasto=-1.0)) == {"negative"}
    assert check(table.assign(ventas=np.nan)) == {"missing_values"}
    assert check(table.drop(columns="tiktok_gasto")) == {"missing_columns"}
    assert check(table.assign(fecha=table["fecha"] + pd.Timedelta(days=1))) == {"not_monday"}
    assert check(table.iloc[:0]) == {"empty"}


def test_tracking_break_and_paused_channel() -> None:
    shop = generate("base")
    table = shop.table.copy()
    table.loc[80:, "meta_ads_conversiones_plataforma"] *= 0.3
    found = [i for i in validate(table, shop.config) if i.code == "tracking_change"]
    assert len(found) == 1
    expected = table["fecha"].iloc[80]
    day = pd.Timestamp(found[0].message.split("hacia el ")[1][:10])
    assert abs((day - expected).days) <= 21
    table = shop.table.copy()
    table.loc[10:20, "tiktok_gasto"] = 0
    table["youtube_gasto"] = 0
    assert {"zero_spend", "no_spend"} <= codes(validate(table, shop.config))


def test_cli_ingest_and_synth(tmp_path: Path) -> None:
    runner = CliRunner()
    write_client(tmp_path / "raw")
    path = tmp_path / "tienda.yaml"
    path.write_text(yaml.safe_dump(CONFIG))
    out = tmp_path / "processed"
    args = ["ingest", "--config", str(path), "--raw-dir", str(tmp_path / "raw")]
    result = runner.invoke(app, [*args, "--out-dir", str(out)])
    assert result.exit_code == 0, result.output
    metadata = json.loads((out / "tienda" / "metadata.json").read_text())
    assert metadata["allows_recommendations"] is False
    assert len(metadata["data_hash"]) == 64

    (tmp_path / "raw" / "tienda" / "meta.csv").unlink()
    assert runner.invoke(app, args).exit_code == 1
    synth = ["synth", "--out-dir", str(tmp_path / "s"), "--scenario"]
    assert runner.invoke(app, [*synth, "short"]).exit_code == 0
    assert runner.invoke(app, [*synth, "nope"]).exit_code == 1


def test_google_export_without_account_total_warns(tmp_path: Path) -> None:
    folder = write_client(tmp_path)
    assert "unverified_total" in codes(build_dataset(config(), tmp_path).issues, "warning")

    text = (folder / "google.csv").read_text()
    (folder / "google.csv").write_text(text + "Total: Account,,210.0,210\n")
    assert "unverified_total" not in codes(build_dataset(config(), tmp_path).issues)


def test_spend_in_another_currency_is_converted_by_date(tmp_path: Path) -> None:
    folder = write_client(tmp_path)
    meta = (folder / "meta.csv").read_text().replace("EUR", "USD")
    (folder / "meta.csv").write_text(meta)
    source = {"platform": "meta_ads", "file": "meta.csv", "channel": "meta_ads", "currency": "USD"}

    fixed = build_dataset(config(sources=[{**source, "exchange_rate": 2}]), tmp_path)
    assert fixed.table["meta_ads_gasto"].iloc[0] == pytest.approx(2 * 73.5)

    start = fixed.table["fecha"].iloc[0]
    rates = f"fecha,cambio\n{start.date()},2.5\n{(start + pd.Timedelta(days=7)).date()},3.5\n"
    (folder / "cambio.csv").write_text(rates + f"{(start + pd.Timedelta(days=14)).date()},4.5\n")
    by_date = config(sources=[{**source, "exchange_rate_file": "cambio.csv"}])
    spend = build_dataset(by_date, tmp_path).table["meta_ads_gasto"]
    assert spend.tolist() == pytest.approx([2.5 * 73.5, 3.5 * 73.5, 4.5 * 73.5])

    (folder / "cambio.csv").write_text("fecha,cambio\n2030-01-01,2.5\n")
    with pytest.raises(DataError, match="no cubre"):
        build_dataset(by_date, tmp_path)
    with pytest.raises(ValueError, match="solo uno"):
        config(sources=[source])


def test_campaigns_left_out_on_purpose_are_accepted_with_a_warning(tmp_path: Path) -> None:
    folder = write_client(tmp_path)
    text = (folder / "google.csv").read_text()
    (folder / "google.csv").write_text(text + "Total: Account,,999.0,999\n")
    source = {"platform": "google_ads", "file": "google.csv", "channel": "google_ads"}

    with pytest.raises(DataError, match="pausadas"):
        build_dataset(config(sources=[source]), tmp_path)
    data = build_dataset(config(sources=[{**source, "partial": True}]), tmp_path)
    assert "partial_export" in codes(data.issues)


def test_commercial_dates_and_stock_reach_the_model(tmp_path: Path) -> None:
    folder = write_client(tmp_path)
    sales = pd.read_csv(folder / "ventas.csv").assign(sin_stock=[0.0] * 14 + [0.5] * 7)
    sales.to_csv(folder / "ventas.csv", index=False)
    week = {"name": "amor_y_amistad", "periods": [{"start": "2024-01-08", "end": "2024-01-14"}]}
    settings = config(controls=[{"name": "sin_stock"}], commercial_dates=[week])
    table = build_dataset(settings, tmp_path).table
    assert table["amor_y_amistad"].tolist() == [0, 1, 0]
    assert table["sin_stock"].tolist() == [0, 0, 0.5]
    assert {"amor_y_amistad", "sin_stock"} <= set(Design.from_table(table, settings).columns)
    save_config(settings, tmp_path / "c.yaml")
    assert load_config(tmp_path / "c.yaml") == settings


def _odd_codes(shop: SyntheticData, table: pd.DataFrame) -> set[str]:
    return {issue.code for issue in validate(table, shop.config)}


@pytest.mark.parametrize(
    ("column", "first", "last", "factor", "code"),
    [
        ("ventas", 60, 64, 0.4, "odd_sales"),
        ("ventas", 60, 60, 2.0, "odd_sales"),
        ("ventas", 60, 155, 1.35, "sales_jump"),
        ("tiktok_gasto", 60, 60, 10.0, "odd_spend"),
    ],
)
def test_unexplained_weeks_are_reported(
    column: str, first: int, last: int, factor: float, code: str
) -> None:
    shop = generate("base", 3)
    table = shop.table.copy()
    table.loc[first:last, column] *= factor
    assert code in _odd_codes(shop, table)


@pytest.mark.parametrize("scenario", ["hidden_demand", "demand_driven", "correlated", "s_curve"])
def test_ordinary_sales_are_not_odd(scenario: str) -> None:
    for seed in range(5):
        shop = generate(scenario, seed)
        assert not _odd_codes(shop, shop.table) & {"odd_sales", "sales_jump"}


def test_noted_stockout_is_not_odd() -> None:
    shop = generate("base", 3)
    table = shop.table.assign(sin_stock=0.0)
    table.loc[60:64, "ventas"] *= 0.4
    table.loc[60:64, "sin_stock"] = 0.6
    control = ControlConfig(name="sin_stock", expected_sign="negative")
    config = shop.config.model_copy(update={"controls": [*shop.config.controls, control]})
    assert "odd_sales" not in {issue.code for issue in validate(table, config)}
