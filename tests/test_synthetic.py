from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mmm.config import load_config
from mmm.ingest.validation import allows_recommendations, validate
from mmm.synthetic import SCENARIOS, generate


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_parts_add_up_to_sales(name: str) -> None:
    data = generate(name)
    parts = data.contributions.drop(columns="fecha").sum(axis=1)
    np.testing.assert_allclose(parts, data.table["ventas"])
    assert (data.table["ventas"] > 0).all()
    assert not [issue for issue in validate(data.table, data.config) if issue.level == "error"]


def test_same_seed_same_shop() -> None:
    pd.testing.assert_frame_equal(generate(seed=1).table, generate(seed=1).table)
    assert not generate(seed=1).table.equals(generate(seed=2).table)


def test_marginal_roas_is_below_average_and_useless_channel_is_zero() -> None:
    data = generate("useless_channel")
    assert data.roas["tiktok"] == data.marginal_roas["tiktok"] == 0
    for channel in ("meta_ads", "google_ads", "youtube"):
        assert 0 < data.marginal_roas[channel] < data.roas[channel]


@pytest.mark.parametrize(
    ("scenario", "code"),
    [
        ("short", "short_history"),
        ("flat_spend", "low_spend_variation"),
        ("correlated", "correlated_channels"),
    ],
)
def test_difficult_shops_trigger_their_warning(scenario: str, code: str) -> None:
    data = generate(scenario)
    assert code in {issue.code for issue in validate(data.table, data.config)}


def test_recommendations_gate() -> None:
    allowed = {
        name: allows_recommendations(validate(generate(name).table, generate(name).config))
        for name in SCENARIOS
    }
    assert [name for name, ok in allowed.items() if not ok] == ["short", "flat_spend"]


@pytest.mark.parametrize("seed", range(20))
def test_good_shop_has_no_warnings(seed: int) -> None:
    data = generate("base", seed)
    assert validate(data.table, data.config) == []


def test_save(tmp_path: Path) -> None:
    generate("short").save(tmp_path)
    assert {p.name for p in tmp_path.iterdir()} == {
        "raw",
        "config.yaml",
        "true_contributions.csv",
        "truth.json",
    }
    assert (tmp_path / "raw" / "sintetico" / "ventas.csv").is_file()
    assert load_config(tmp_path / "config.yaml").client == "sintetico"


def test_hidden_demand_moves_spend_but_is_not_in_the_table() -> None:
    data = generate("hidden_demand")
    hidden = data.contributions["demanda_oculta"]
    assert "demanda_oculta" not in data.table
    assert np.corrcoef(hidden, np.log(data.table["meta_ads_gasto"]))[0, 1] > 0.4


def test_meta_raises_brand_search_spend() -> None:
    def link(name: str) -> float:
        shops = [generate(name, seed) for seed in range(10)]
        pairs = [
            np.corrcoef(shop.contributions["meta_ads"], shop.table["google_marca_gasto"])
            for shop in shops
        ]
        return float(np.mean([pair[0, 1] for pair in pairs]))

    assert link("meta_drives_search") > 0.4 > 0.2 > abs(link("brand_search"))
