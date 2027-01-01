import io
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from mmm.config import ClientConfig
from mmm.ingest.build import Dataset, build_dataset, load_dataset
from mmm.ingest.schema import DataError
from mmm.ingest.zones import zone_key
from mmm.web.workspace import Workspace

DAYS = pd.date_range("2024-01-01", periods=28)
TEXT = [f"{day:%Y-%m-%d}" for day in DAYS]


def write(folder: Path, name: str, rows: object) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(folder / name, index=False)


def build(tmp_path: Path, files: dict[str, object], **changes: object) -> Dataset:
    folder = tmp_path / "tienda"
    write(folder, "ventas.csv", {"fecha": TEXT, "ventas": 100.0, "meta_ads_gasto": 10.0})
    configs = []
    for kind, rows in files.items():
        write(folder, f"{kind}.csv", rows)
        configs.append({"kind": kind, "file": f"{kind}.csv"})
    base = {"client": "tienda", "channels": [{"name": "meta_ads"}], "extras": configs}
    return build_dataset(ClientConfig.model_validate({**base, **changes}), tmp_path)


def codes(dataset: Dataset) -> set[str]:
    return {issue.code for issue in dataset.issues}


def by_customer(new: float = 30.0, returning: float = 70.0) -> pd.DataFrame:
    rows = [(day, who, x) for day in TEXT for who, x in (("New", new), ("Returning", returning))]
    return pd.DataFrame(rows, columns=["Day", "New or returning customer", "Net sales"])


def test_new_and_returning_sales_by_week(tmp_path: Path) -> None:
    dataset = build(tmp_path, {"customers": by_customer()})
    assert dataset.table["ventas_nuevos"].tolist() == [210.0] * 4
    assert dataset.table["ventas_recurrentes"].tolist() == [490.0] * 4
    assert not dataset.has_errors
    assert "extra_total" not in codes(dataset)


def test_split_that_does_not_match_sales_warns(tmp_path: Path) -> None:
    assert "extra_total" in codes(build(tmp_path, {"customers": by_customer(new=60.0)}))


def test_uncovered_weeks_are_empty_and_not_zero(tmp_path: Path) -> None:
    rows = by_customer()
    dataset = build(tmp_path, {"customers": rows[rows["Day"] >= "2024-01-10"]})
    assert dataset.table["ventas_nuevos"].isna().tolist() == [True, True, False, False]
    assert not dataset.has_errors
    assert "extra_coverage" in codes(dataset)


def test_day_without_new_customers_counts_as_zero(tmp_path: Path) -> None:
    rows = by_customer()
    hole = (rows["Day"] == "2024-01-10") & (rows.iloc[:, 1] == "New")
    dataset = build(tmp_path, {"customers": rows[~hole]})
    assert dataset.table["ventas_nuevos"].tolist() == [210.0, 180.0, 210.0, 210.0]


def test_profit_fills_what_is_missing_and_warns_about_costs(tmp_path: Path) -> None:
    rows = {"Day": TEXT, "Cost of goods sold": 30.0, "Gross profit": 20.0}
    dataset = build(tmp_path, {"profit": rows})
    assert dataset.table["ventas_con_coste"].tolist() == [350.0] * 4
    assert dataset.table["beneficio_bruto"].tolist() == [140.0] * 4
    assert "missing_costs" in codes(dataset)


def test_blank_cost_leaves_the_week_empty(tmp_path: Path) -> None:
    rows = pd.DataFrame({"Day": TEXT, "Cost of goods sold": 30.0, "Gross profit": 70.0})
    rows.loc[3, "Cost of goods sold"] = np.nan
    table = build(tmp_path, {"profit": rows}).table
    assert table["coste_producto"].isna().tolist() == [True, False, False, False]


def test_losses_are_allowed(tmp_path: Path) -> None:
    rows = {"Day": TEXT, "Cost of goods sold": 130.0, "Gross profit": -30.0}
    dataset = build(tmp_path, {"profit": rows})
    assert not dataset.has_errors
    assert dataset.table["beneficio_bruto"].iloc[0] == -210.0


def test_emails_of_every_monday_are_not_taken_for_weeks(tmp_path: Path) -> None:
    rows = {
        "Message send date time": ["2024-01-08 10:00:00", "2024-01-22 10:00:00"],
        "Total recipients": [500, 700],
    }
    controls = [{"name": "correos_enviados", "aggregate": "sum"}]
    dataset = build(tmp_path, {"emails": rows}, controls=controls)
    assert dataset.table["correos_enviados"].tolist() == [0.0, 500.0, 0.0, 700.0]
    assert not dataset.has_errors


def test_sales_channels_go_apart(tmp_path: Path) -> None:
    rows = [(day, name, 50.0) for day in TEXT for name in ("Online Store", "Amazon")]
    dataset = build(
        tmp_path,
        {"sales_channels": pd.DataFrame(rows, columns=["Day", "Sales channel", "Net sales"])},
    )
    table = dataset.extras["canales_venta"]
    assert list(table.columns) == ["fecha", "canal_venta", "ventas"]
    assert len(table) == 8
    assert table["ventas"].sum() == dataset.table["ventas"].sum()


def regions(names: tuple[str, str] = ("Bogotá, D.C.", "Antioquia")) -> pd.DataFrame:
    rows = [(day, name, 50.0) for day in TEXT for name in names]
    return pd.DataFrame(rows, columns=["Day", "Shipping region", "Net sales"])


def platform(tmp_path: Path, spend: float = 5.0, currency: str = "EUR") -> dict[str, object]:
    folder = tmp_path / "tienda"
    head = f"Amount spent ({currency})"
    write(folder, "meta.csv", {"Day": TEXT, "Campaign name": "A", head: 10.0})
    rows = [(day, zone, spend) for day in TEXT for zone in ("Bogota", "Antioquia Department")]
    write(folder, "meta-zonas.csv", pd.DataFrame(rows, columns=["Day", "Region", head]))
    write(folder, "otra.csv", {"fecha": TEXT, "ventas": 100.0})
    source = {
        "platform": "meta_ads",
        "file": "meta.csv",
        "channel": "meta_ads",
        "region_files": ["meta-zonas.csv"],
    }
    channels = [{"name": "meta_ads"}, {"name": "tiktok"}]
    write(folder, "otra.csv", {"fecha": TEXT, "ventas": 100.0, "tiktok_gasto": 1.0})
    return {"sources": [source], "sales_file": "otra.csv", "channels": channels}


def test_regions_join_sales_and_spend_by_day(tmp_path: Path) -> None:
    dataset = build(tmp_path, {"regions": regions()}, **platform(tmp_path))
    zones = dataset.extras["zonas"]
    assert list(zones.columns) == ["fecha", "zona", "ventas", "meta_ads_gasto", "tiktok_gasto"]
    assert len(zones) == 2 * 28
    assert set(zones["zona"]) == {"bogota", "antioquia"}
    assert zones["meta_ads_gasto"].tolist() == [5.0] * 56
    assert zones["tiktok_gasto"].isna().all()  # unknown, not zero
    # The regional report is a split of the normal one, not more spend.
    assert dataset.table["meta_ads_gasto"].tolist() == [70.0] * 4
    assert not codes(dataset) & {"zone_spend_total", "zones_without_sales", "extra_total"}


def test_regional_spend_is_converted_too(tmp_path: Path) -> None:
    changes = platform(tmp_path, currency="USD")
    changes["sources"][0] |= {"currency": "USD", "exchange_rate": 2.0}  # type: ignore[index]
    zones = build(tmp_path, {"regions": regions()}, **changes).extras["zonas"]
    assert zones["meta_ads_gasto"].tolist() == [10.0] * 56


def test_regional_spend_that_does_not_add_up_warns(tmp_path: Path) -> None:
    dataset = build(tmp_path, {"regions": regions()}, **platform(tmp_path, spend=3.0))
    assert "zone_spend_total" in codes(dataset)


def test_regions_with_other_names_warn(tmp_path: Path) -> None:
    changes = platform(tmp_path)
    dataset = build(tmp_path, {"regions": regions(("Madrid", "Antioquia"))}, **changes)
    assert "zones_without_sales" in codes(dataset)


def test_own_file_of_regional_spend(tmp_path: Path) -> None:
    rows = [(day, "Antioquia", "Meta", 10) for day in TEXT[:14]]
    spend = pd.DataFrame(rows, columns=["fecha", "zona", "canal", "gasto"])
    zones = build(tmp_path, {"regions": regions(), "region_spend": spend}).extras["zonas"]
    known = zones[zones["fecha"] < "2024-01-15"]
    assert known.groupby("zona")["meta_ads_gasto"].sum().to_dict() == {
        "antioquia": 140.0,
        "bogota": 0.0,
    }
    assert zones[zones["fecha"] >= "2024-01-15"]["meta_ads_gasto"].isna().all()


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("Bogotá, D.C.", "bogota"),
        ("Bogota, Colombia", "bogota"),
        ("Distrito Capital de Bogotá", "bogota"),
        ("Valle del Cauca Department", "valle_del_cauca"),
        ("Departamento de Antioquia", "antioquia"),
        ("Norte de Santander", "norte_de_santander"),
        ("Unknown", "sin_zona"),
        ("", "sin_zona"),
    ],
)
def test_same_region_with_other_name(name: str, key: str) -> None:
    assert zone_key(name) == key


def trends(tmp_path: Path, text: str) -> dict[str, object]:
    folder = tmp_path / "tienda"
    folder.mkdir(parents=True)
    (folder / "trends.csv").write_text(text, encoding="utf-8")
    channels = [{"name": "meta_ads"}, {"name": "google_ads"}]
    write(folder, "otra.csv", {"fecha": TEXT, "ventas": 100.0, "meta_ads_gasto": 10.0,
                               "google_ads_gasto": range(28)})  # fmt: skip
    return {
        "sales_file": "otra.csv",
        "channels": channels,
        "brand_searches": {"channels": ["google_ads"]},
        "extras": [{"kind": "trends", "file": "trends.csv"}],
    }


def test_trends_weeks_from_sunday_become_weeks_from_monday(tmp_path: Path) -> None:
    text = "Category: All categories\n\nWeek,mi tienda: (Colombia)\n2023-12-31,7\n2024-01-07,14\n"
    text += "2024-01-14,<1\n2024-01-21,21\n"
    dataset = build(tmp_path, {}, **trends(tmp_path, text))
    expected = [(7 * 6 + 14) / 7, (14 * 6 + 0.5) / 7, (0.5 * 6 + 21) / 7, 21.0]
    assert dataset.table["busquedas_marca"].tolist() == pytest.approx(expected)
    assert not dataset.has_errors


def test_trends_that_do_not_cover_sales_are_refused(tmp_path: Path) -> None:
    text = "Week,x\n2023-12-31,7\n2024-01-07,14\n"
    with pytest.raises(DataError, match="más allá"):
        build(tmp_path, {}, **trends(tmp_path, text))


def test_monthly_trends_are_refused(tmp_path: Path) -> None:
    text = "Month,x\n2023-12-01,7\n2024-01-01,14\n".replace("Month", "Day")
    with pytest.raises(DataError, match="cinco"):
        build(tmp_path, {}, **trends(tmp_path, text))


def test_parts_with_the_same_day_are_refused(tmp_path: Path) -> None:
    write(tmp_path / "tienda", "b.csv", by_customer())
    extra = {"kind": "customers", "file": "customers.csv", "more_files": ["b.csv"]}
    with pytest.raises(DataError, match="repetidos"):
        build(tmp_path, {"customers": by_customer()}, extras=[extra])


def test_tables_are_saved_and_read_back(tmp_path: Path) -> None:
    dataset = build(tmp_path, {"regions": regions(), "customers": by_customer()})
    folder = tmp_path / "out"
    dataset.save(folder)
    again = load_dataset(folder)
    pd.testing.assert_frame_equal(again.extras["zonas"], dataset.extras["zonas"])
    with (folder / "extra_zonas.csv").open("a", encoding="utf-8") as file:
        file.write("x\n")
    with pytest.raises(DataError, match="ha cambiado"):
        load_dataset(folder)


def test_platform_value_is_read_and_converted(tmp_path: Path) -> None:
    folder = tmp_path / "tienda"
    write(folder, "v.csv", {"fecha": TEXT, "ventas": 100.0})
    write(folder, "meta.csv", {"Day": TEXT, "Amount spent (USD)": 10.0,
                               "Purchases conversion value": 25.0})  # fmt: skip
    source = {"platform": "meta_ads", "file": "meta.csv", "channel": "meta_ads",
              "currency": "USD", "exchange_rate": 2.0}  # fmt: skip
    dataset = build(tmp_path, {}, sources=[source], sales_file="v.csv")
    assert dataset.table["meta_ads_valor"].tolist() == [350.0] * 4


def test_shopify_discounts_become_the_promotion(tmp_path: Path) -> None:
    space = Workspace(tmp_path)
    form = space.create("Tienda", "ES", "EUR")
    sales = pd.DataFrame(
        {"Day": TEXT, "Gross sales": 200.0, "Discounts": -20.0, "Net sales": 180.0,
         "Total sales": 210.0, "tiktok_gasto": range(28)}
    )  # fmt: skip
    form.sales = space.add_sales(form.client, "s.csv", sales.to_csv(index=False).encode())
    dataset = space.prepare(form)
    assert dataset.table["promocion"].tolist() == pytest.approx([0.1] * 4)
    assert dataset.table["ventas"].tolist() == [180.0 * 7] * 4
    assert not {"descuentos", "ventas_brutas"} & set(dataset.table)


def test_excel_and_extras_in_the_application(tmp_path: Path) -> None:
    space = Workspace(tmp_path)
    form = space.create("Tienda", "ES", "EUR")
    book = io.BytesIO()
    sales = pd.DataFrame({"Fecha": DAYS, "Ventas": 100.125, "tiktok_gasto": range(28)})
    sales.to_excel(book, index=False)
    form.sales = space.add_sales(form.client, "ventas.xlsx", book.getvalue())
    emails = pd.DataFrame({"Send date": TEXT[:3], "Total recipients": [5, 6, 7]})
    form.extras["emails"] = space.add_extra(
        form.client, "emails", "correos.csv", emails.to_csv(index=False).encode()
    )
    dataset = space.prepare(form)
    assert not dataset.has_errors
    assert dataset.table["ventas"].iloc[0] == pytest.approx(700.875)
    assert dataset.table["correos_enviados"].tolist() == [18.0, 0.0, 0.0, 0.0]


def test_excel_with_two_sheets_is_not_guessed(tmp_path: Path) -> None:
    space = Workspace(tmp_path)
    form = space.create("Tienda", "ES", "EUR")
    book = io.BytesIO()
    with pd.ExcelWriter(book) as writer:
        for name in ("a", "b"):
            pd.DataFrame({"Fecha": DAYS, "Ventas": 1}).to_excel(writer, sheet_name=name)
    with pytest.raises(DataError, match="varias hojas"):
        space.add_sales(form.client, "x.xlsx", book.getvalue())


def search(days: list[str], clicks: int) -> str:
    rows = [f"{day},{clicks},{clicks * 10},10%,3.2" for day in days]
    return "\n".join(["Date,Clicks,Impressions,CTR,Position", *rows])


def bundle(tables: dict[str, str]) -> bytes:
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as file:
        for name, text in tables.items():
            file.writestr(name, text)
    return raw.getvalue()


def search_console(tmp_path: Path, **contents: bytes | str) -> Any:
    folder = tmp_path / "tienda"
    folder.mkdir(parents=True, exist_ok=True)
    extras = []
    for kind, content in contents.items():
        raw = content.encode() if isinstance(content, str) else content
        (folder / f"{kind}.dat").write_bytes(raw)
        extras.append({"kind": kind, "file": f"{kind}.dat"})
    return extras


def test_search_console_splits_brand_from_the_rest(tmp_path: Path) -> None:
    queries = "Top queries,Clicks,Impressions,CTR,Position\nzapatos,5,9,1%,2"
    total = bundle({"Queries.csv": queries, "Dates.csv": search(TEXT, 10)})
    contents = search_console(tmp_path, search=total, search_brand=search(TEXT, 4))
    table = build(tmp_path, {}, extras=contents).table
    assert table["seo_marca_clics"].tolist() == [28.0] * 4
    assert table["seo_generico_clics"].tolist() == [42.0] * 4
    assert table["seo_generico_impresiones"].tolist() == [420.0] * 4


def test_search_console_only_keeps_16_months(tmp_path: Path) -> None:
    late = [day for day in TEXT if day >= "2024-01-10"]
    contents = search_console(tmp_path, search=search(late, 10))
    dataset = build(tmp_path, {}, extras=contents)
    assert dataset.table["seo_clics"].isna().tolist() == [True, True, False, False]
    assert not dataset.has_errors
    assert {"search_coverage", "search_split"} <= codes(dataset)


@pytest.mark.parametrize(
    ("total", "brand", "message"),
    [
        (search(TEXT, 4), search(TEXT, 10), "cambiados"),
        (search(TEXT, 4), search(TEXT, 4), "iguales"),
        (search(TEXT[::7], 4), search(TEXT, 2), "no va por días"),
        (bundle({"Queries.csv": "Query,Clicks\na,1", "B.csv": "Page,Clicks\nb,1"}), "", "fechas"),
    ],
)
def test_wrong_search_console_files(
    tmp_path: Path, total: bytes | str, brand: str, message: str
) -> None:
    contents = {"search": total} | ({"search_brand": brand} if brand else {})
    with pytest.raises(DataError, match=message):
        build(tmp_path, {}, extras=search_console(tmp_path, **contents))


def test_automatic_emails_go_apart_and_the_claimed_sales_together(tmp_path: Path) -> None:
    campaigns = {"Send date": ["2024-01-10"], "Total recipients": [500], "Conversion value": [90]}
    flows = pd.DataFrame(
        [(day, name, 5, 2.5) for day in TEXT for name in ("Carrito", "Bienvenida")],
        columns=["Day", "Flow Name", "Delivered", "Conversion value"],
    )
    table = build(tmp_path, {"emails": campaigns, "email_flows": flows}).table
    assert table["correos_automaticos"].tolist() == [70.0] * 4
    assert table["correos_enviados"].sum() == 500
    assert table["email_valor"].sum() == pytest.approx(90 + 4 * 35)


def test_automatic_emails_by_month_are_refused(tmp_path: Path) -> None:
    rows = {"Day": ["2024-01-01", "2024-02-01", "2024-03-01"], "Delivered": [5, 6, 7]}
    with pytest.raises(DataError, match="Daily"):
        build(tmp_path, {"email_flows": rows})


def test_search_console_zip_from_the_page(tmp_path: Path) -> None:
    space = Workspace(tmp_path)
    client = space.create("Tienda", "ES", "EUR").client
    text = "Fecha,Clics,Impresiones,CTR,Posición\n2024-01-01,1,2,50%,1"
    content = bundle({"Consultas.csv": "Consultas principales,Clics\na,1", "Fechas.csv": text})
    extra = space.add_extra(client, "search", "rendimiento.zip", content)
    assert extra.file.endswith(".zip")
    roles = {column.column: column.role for column in extra.columns if column.role}
    assert roles == {"Fecha": "fecha", "Clics": "clics", "Impresiones": "impresiones"}
    book = io.BytesIO()
    with pd.ExcelWriter(book) as writer:
        for name in ("Consultas", "Fechas"):
            frame = pd.DataFrame({name[:-1]: ["2024-01-01"], "Clics": [1], "Impresiones": [2]})
            frame.to_excel(writer, sheet_name=name, index=False)
    extra = space.add_extra(client, "search", "rendimiento.xlsx", book.getvalue())
    assert extra.columns[0].column == "Fecha"
