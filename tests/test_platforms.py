"""The export layouts here are hand-made from public documentation, not real files."""

from pathlib import Path

import pandas as pd
import pytest

from mmm.config import SourceConfig, load_config
from mmm.ingest.platforms import read_export
from mmm.ingest.schema import DataError

META = """Inicio del informe,Fin del informe,Nombre de la campaña,Importe gastado (EUR),\
Impresiones,Clics en el enlace,Compras
2024-01-01,2024-01-31,,60.75,6000,60,6
2024-01-01,2024-01-01,Ventas,10.25,1000,10,1
2024-01-01,2024-01-01,Marca,20.25,2000,20,
2024-01-02,2024-01-02,Ventas,30.25,3000,30,3
"""
GOOGLE = """Informe de campañas
1 de enero de 2024 - 2 de enero de 2024
Día\tCampaña\tCódigo de moneda\tCoste\tImpr.\tClics\tConversiones
2024-01-01\tSearch marca\tEUR\t1.234,50\t10.000\t100\t5,5
2024-01-01\tYouTube prospecting\tEUR\t100,00\t50.000\t10\t0,0
2024-01-02\tSearch marca\tEUR\t10,00\t1.000\t9\t1,0
Total: Campañas\t --\tEUR\t1.344,50\t61.000\t119\t6,5
"""


def read(
    tmp_path: Path, text: str, platform: str, weekly: bool = False, **options: object
) -> pd.DataFrame:
    path = tmp_path / "export.csv"
    path.write_text(text, encoding="utf-8")
    source = SourceConfig.model_validate(
        {"platform": platform, "file": "export.csv", "channel": platform, **options}
    )
    return read_export(path, source, "EUR", weekly)


def test_meta_sums_campaigns_and_drops_account_total(tmp_path: Path) -> None:
    table = read(tmp_path, META, "meta_ads")
    assert table["gasto"].tolist() == [30.5, 30.25]
    assert table["conversiones_plataforma"].tolist() == [1.0, 3.0]


def test_google_skips_preamble_and_totals_and_splits_youtube(tmp_path: Path) -> None:
    rules = [{"contains": "youtube", "channel": "youtube"}]
    table = read(tmp_path, GOOGLE, "google_ads", rules=rules).set_index(["fecha", "canal"])
    day = pd.Timestamp("2024-01-01")
    assert table.loc[(day, "google_ads"), "gasto"] == 1234.5
    assert table.loc[(day, "youtube"), "impresiones"] == 50_000
    assert table["gasto"].sum() == 1344.5


def test_campaign_called_total_is_kept(tmp_path: Path) -> None:
    text = "Day,Campaign,Cost\n2024-01-01,Total: look,5.50\nTotal: Account,,5.50\n"
    assert read(tmp_path, text, "google_ads")["gasto"].tolist() == [5.5]


def test_custom_column_name(tmp_path: Path) -> None:
    text = "Fecha,Inversión\n2024-01-01,5.5\n"
    columns = {"fecha": "Fecha", "gasto": "Inversión"}
    assert read(tmp_path, text, "google_ads", columns=columns)["gasto"].tolist() == [5.5]


def test_whole_weeks_only_for_weekly_clients(tmp_path: Path) -> None:
    text = "Reporting starts,Reporting ends,Amount spent (EUR)\n2024-01-01,2024-01-07,5.5\n"
    assert read(tmp_path, text, "meta_ads", weekly=True)["gasto"].tolist() == [5.5]
    with pytest.raises(DataError, match="varios días"):
        read(tmp_path, text, "meta_ads")
    google = "Week,Cost\n2024-01-01,5.5\n"
    assert read(tmp_path, google, "google_ads", weekly=True)["gasto"].tolist() == [5.5]
    with pytest.raises(DataError, match="por día"):
        read(tmp_path, google, "google_ads")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("Campaign,Cost\nx,1\n", "no encuentro"),
        ("Day,Cost\n,1\n", "fecha"),
        ("Day,Cost,Currency code\n2024-01-01,1,USD\n", "USD"),
        ("Day,Cost\n2024-01-01,1,7\n", "columnas"),
    ],
)
def test_unusable_exports_raise(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(DataError, match=message):
        read(tmp_path, text, "google_ads")


def test_meta_currency_in_header(tmp_path: Path) -> None:
    with pytest.raises(DataError, match="USD"):
        read(tmp_path, META.replace("EUR", "USD"), "meta_ads")


def test_rules_need_campaign_column(tmp_path: Path) -> None:
    rules = [{"contains": "a", "channel": "b"}]
    with pytest.raises(DataError, match="campaña"):
        read(tmp_path, "Day,Cost\n2024-01-01,1\n", "google_ads", rules=rules)


def test_google_export_that_leaves_campaigns_out_is_rejected(tmp_path: Path) -> None:
    complete = GOOGLE + "Total: Cuenta\t --\tEUR\t1.344,50\t61.000\t119\t6,5\n"
    filtered = GOOGLE + "Total: Cuenta\t --\tEUR\t1.500,00\t70.000\t130\t7,0\n"

    assert read(tmp_path, complete, "google_ads")["gasto"].sum() == 1344.5
    with pytest.raises(DataError, match="pausadas"):
        read(tmp_path, filtered, "google_ads")


def test_template_rules_separate_brand_generic_and_demand_gen(tmp_path: Path) -> None:
    template = load_config(Path(__file__).parents[1] / "config" / "default.yaml")
    google = next(source for source in template.sources if source.platform == "google_ads")
    names = {
        "PMAX_SINMARCA": "google_generica",
        "SEARCH_BRAND": "google_marca",
        "SHOPPING_MARCA": "google_marca",
        "Demand Gen verano": "demand_gen",
        "Search zapatos": "google_generica",
        "YouTube video": "youtube",
    }
    rows = "".join(f"2024-01-01,{name},{2**i}.00\n" for i, name in enumerate(names))
    text = f"Day,Campaign,Cost\n{rows}"
    rules = [rule.model_dump() for rule in google.rules]
    table = read(tmp_path, text, "google_ads", channel=google.channel, rules=rules)
    expected: dict[str, float] = {}
    for i, channel in enumerate(names.values()):
        expected[channel] = expected.get(channel, 0) + 2**i
    assert table.set_index("canal")["gasto"].to_dict() == expected
