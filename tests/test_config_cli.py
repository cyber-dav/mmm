from pathlib import Path

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from mmm.cli import app
from mmm.config import ClientConfig, load_config

DEFAULT = Path(__file__).parents[1] / "config" / "default.yaml"


def test_default_config_loads() -> None:
    assert load_config(DEFAULT).client == "ejemplo"


def test_retired_options_do_not_break_old_analyses() -> None:
    old = {"client": "a", "channels": [{"name": "a"}], "zones_by_hand": False, "zone_evidence": []}
    assert ClientConfig.model_validate(old).client == "a"
    with pytest.raises(ValidationError):
        ClientConfig.model_validate(old | {"zones_by_hand": True})


@pytest.mark.parametrize(
    "extra",
    [
        {"channels": [{"name": "a"}, {"name": "a"}]},
        {"channels": [{"name": "a", "adstock": "other"}]},
        {"channels": []},
        {"channels": [{"name": "a"}], "typo": 1},
    ],
)
def test_invalid_configs_are_rejected(extra: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ClientConfig.model_validate({"client": "x", **extra})


def test_cli_check_config(tmp_path: Path) -> None:
    runner = CliRunner()
    assert runner.invoke(app, ["check-config", "--config", str(DEFAULT)]).exit_code == 0
    bad = tmp_path / "bad.yaml"
    bad.write_text("client: x\nchannels: []\n", encoding="utf-8")
    assert runner.invoke(app, ["check-config", "--config", str(bad)]).exit_code == 1
