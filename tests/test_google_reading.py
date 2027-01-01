"""Second fit for Google, with brand searches as a factor."""

from pathlib import Path

import pandas as pd
import pytest

from mmm.config import ClientConfig
from mmm.evaluation.checks import Check
from mmm.evaluation.google import google_config
from mmm.features.design import Design
from mmm.ingest.build import Dataset
from mmm.ingest.schema import aggregation
from mmm.ingest.validation import validate
from mmm.optimization.budget import Comparison
from mmm.pipeline import fit_run, google_warning, write_report
from mmm.reporting.report import _google
from mmm.runs import GOOGLE, Run
from mmm.synthetic.brand_search import BRAND, GENERIC, SEARCHES, generate_brand_shop

SHOP = generate_brand_shop("halo", 1)
CONFIG = ClientConfig.model_validate(
    SHOP.config.model_dump()
    | {
        "brand_searches": {"channels": [BRAND, GENERIC]},
        "experiments": [
            {"channel": name, "spend": 1, "spend_change": -1, "sales_change": -1, "sales_error": 1}
            for name in ("meta_ads", GENERIC)
        ],
    }
)


class FakeRun(Run):
    """Run whose checks are given instead of calculated."""

    def checks(self) -> list[Check]:
        return []

    def config(self) -> ClientConfig:
        return CONFIG


def test_searches_only_enter_the_second_fit() -> None:
    second = google_config(CONFIG)
    assert SEARCHES not in Design.from_table(SHOP.table, CONFIG).columns
    assert SEARCHES in Design.from_table(SHOP.table, second).columns
    assert [e.channel for e in second.experiments] == [GENERIC]
    assert aggregation(CONFIG, [SEARCHES])[SEARCHES] == "mean"


def test_bad_settings_and_data_are_explained() -> None:
    changes = {"controls": [{"name": SEARCHES}]}
    with pytest.raises(ValueError, match="quitaría mérito a Meta"):
        ClientConfig.model_validate(CONFIG.model_dump() | changes)
    with pytest.raises(ValueError, match="canales sin definir"):
        ClientConfig.model_validate(CONFIG.model_dump() | {"brand_searches": {"channels": ["x"]}})

    def codes(table: pd.DataFrame) -> set[str]:
        return {issue.code for issue in validate(table, CONFIG) if issue.level == "error"}

    assert codes(SHOP.table) == set()
    assert codes(SHOP.table.assign(**{SEARCHES: 0.0})) == {"constant_searches"}
    assert codes(SHOP.table.drop(columns=SEARCHES)) == {"missing_columns"}


@pytest.mark.parametrize("status", ["ok", "fallo"])
def test_report_hides_figures_that_fail_their_checks(tmp_path: Path, status: str) -> None:
    run = FakeRun(tmp_path)
    assert _google(run) == ""
    figures = {
        "roas": 3.1,
        "roas_marginal": 1.7,
        "roas_marginal_minimo": 1.2,
        "roas_marginal_maximo": 2.3,
    }
    row = {"canal": BRAND, "roas_minimo": 1, "roas_maximo": 7.7, "medible": False, **figures}
    check = {"name": "rhat", "status": status, "message": "motivo"}
    run.write_json(GOOGLE, {"channels": [row], "checks": [check]})
    html = _google(run)
    assert ("7,7" in html) == ("puede que venda menos" in html) == (status == "ok")
    assert ("motivo" in html) == (status == "fallo")


@pytest.mark.parametrize(("after", "warned"), [(150.0, True), (90.0, False)])
def test_plans_that_raise_google_are_flagged(tmp_path: Path, after: float, warned: bool) -> None:
    rows = pd.DataFrame({"canal": [GENERIC], "gasto_actual": [100.0], "gasto_nuevo": [after]})
    result = Comparison(rows, (1, 1, 1), 1, "recomendado")
    assert bool(google_warning(FakeRun(tmp_path), result)) == warned


@pytest.mark.slow
def test_second_fit_is_saved_with_the_run(tmp_path: Path) -> None:
    config = CONFIG.model_copy(update={"experiments": []})
    run = fit_run(config, Dataset(SHOP.table, [], "0" * 64), tmp_path, quick=True)
    reading = run.read_json(GOOGLE)
    assert [row["canal"] for row in reading["channels"]] == [GENERIC, BRAND]
    # A quick fit never passes, so its figures are not shown.
    assert "no se muestran" in write_report(run).read_text(encoding="utf-8")
