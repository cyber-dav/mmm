"""The commands one after another, as a user would type them."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from mmm.cli import _parse_limits, app
from mmm.optimization.budget import Limits
from mmm.runs import Run


def mmm(*arguments: object) -> Result:
    return CliRunner().invoke(app, [str(argument) for argument in arguments])


def test_limits_are_read_or_explained() -> None:
    assert _parse_limits("a=1:2, b=3,c=:4,d=5:") == {
        "a": Limits(1, 2),
        "b": Limits(3, 3),
        "c": Limits(None, 4),
        "d": Limits(5, None),
    }
    assert _parse_limits("") == {}
    for wrong in ("a", "a=", "a=x", "a=:", "a=1,a=2", "a=1.000.000"):
        with pytest.raises(ValueError, match="No entiendo"):
            _parse_limits(wrong)


def test_missing_steps_are_explained(tmp_path: Path) -> None:
    assert mmm("synth", "--scenario", "short", "--out-dir", tmp_path).exit_code == 0
    config = tmp_path / "short" / "config.yaml"

    unprepared = mmm("fit", "--config", config, "--processed-dir", tmp_path / "no")
    assert unprepared.exit_code == 1
    assert "mmm ingest" in unprepared.output
    unfitted = mmm("report", "--runs-dir", tmp_path / "runs")
    assert unfitted.exit_code == 1
    assert "mmm fit" in unfitted.output


def test_runs_of_two_clients_are_never_confused(tmp_path: Path) -> None:
    for client, day in (("a", 1), ("a", 2), ("b", 3)):
        folder = tmp_path / client / f"{client}-2026010{day}"
        folder.mkdir(parents=True)
        (folder / "metadata.json").write_text("{}")
        if client == "a":
            assert Run.find(tmp_path, None).id == folder.name

    assert Run.find(tmp_path, "a-20260101").folder.parent.name == "a"
    with pytest.raises(ValueError, match="varios clientes"):
        Run.find(tmp_path, None)
    with pytest.raises(ValueError, match="No existe"):
        Run.find(tmp_path, "c")


@pytest.mark.slow
def test_whole_flow_with_a_quick_fit(tmp_path: Path) -> None:
    shop, processed, runs = tmp_path / "base", tmp_path / "processed", tmp_path / "runs"
    config = shop / "config.yaml"
    assert mmm("synth", "--out-dir", tmp_path).exit_code == 0
    raw = {path: path.read_bytes() for path in (shop / "raw").rglob("*.csv")}

    steps = [
        ("ingest", "--config", config, "--raw-dir", shop / "raw", "--out-dir", processed),
        ("fit", "--config", config, "--processed-dir", processed, "--runs-dir", runs, "--quick"),
        ("backtest", "--runs-dir", runs, "--folds", 1),
        ("optimize", "--budget", 60000, "--periods", 4, "--runs-dir", runs),
        ("what-if", "--spend", "tiktok=0", "--runs-dir", runs),
        ("report", "--runs-dir", runs),
    ]
    for step in steps:
        result = mmm(*step)
        assert result.exit_code == 0, result.output

    run = Run.find(runs, None)
    metadata = run.metadata
    assert metadata["draft"] is True
    assert len(metadata["data_hash"]) == 64
    assert metadata["code_version"].startswith("0.1.0")
    # A quick fit is never good enough to move money.
    assert json.loads((run.folder / "budget.json").read_text())["verdict"] == "bloqueado"
    html = (run.folder / "report.html").read_text(encoding="utf-8")
    assert "No entregar al cliente" in html
    assert "Predicción de periodos" in html
    assert "$" not in html.split("<script>")[0]
    assert {path: path.read_bytes() for path in raw} == raw

    assert mmm("optimize", "--budget", 10, "--constraints", "x=1", "--runs-dir", runs).exit_code
    assert mmm("what-if", "--spend", "tiktok=1:2", "--runs-dir", runs).exit_code

    (processed / "sintetico" / "dataset.csv").write_text("fecha\n")
    edited = mmm("fit", "--config", config, "--processed-dir", processed)
    assert "ha cambiado" in edited.output
