"""A run with everything that needs more than one calculation, with a quick fit."""

from pathlib import Path

import pytest

from mmm.ingest.build import Dataset
from mmm.ingest.join import ZONES
from mmm.pipeline import fit_run, total_run
from mmm.synthetic.customers import with_customers
from mmm.synthetic.zones import generate_zones


@pytest.mark.slow
def test_a_run_saves_every_extra_reading(tmp_path: Path) -> None:
    zones = generate_zones("two_years", 7, spend_differences=0.3)
    shop = with_customers(zones.shop).shop
    config = shop.config.model_copy(
        update={
            "margin": 0.5,
            "demand_unsure": True,
            "zones_by_hand": True,
            "dips": ["promocion"],
        }
    )
    run = fit_run(config, Dataset(shop.table, [], "abc123", {ZONES: zones.daily}), tmp_path, True)

    assert len(run.ways()) == 2
    assert {row["canal"] for row in run.read_json("customers.json")["channels"]} == set(
        config.channel_names
    )
    assert run.read_json("zones.json")["channels"]
    assert run.config().zone_evidence
    promotions = run.read_table("promotions.csv")
    assert promotions is not None and promotions["promocion"].tolist() == ["promocion"]

    total = total_run(run)
    assert total is not None
    # A quick fit is never good enough to advise anything.
    assert total.verdict == "bloqueado"
    assert len(run.read_json("total.json")["levels"]) >= 6
