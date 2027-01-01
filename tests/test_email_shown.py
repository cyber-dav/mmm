"""The campaigns by email in the report, the screens and Excel."""

from types import SimpleNamespace
from typing import Any

import pytest

from mmm.config import ClientConfig
from mmm.reporting import report

CONFIG = ClientConfig.model_validate({"client": "a", "channels": [{"name": "meta_ads"}]})
FOUND: dict[str, Any] = {
    "ventas": 40_000.0,
    "ventas_minimo": 20_000.0,
    "ventas_maximo": 60_000.0,
    "porcentaje": 0.04,
    "porcentaje_minimo": 0.02,
    "porcentaje_maximo": 0.06,
    "atribuidas": 90_000.0,
    "fiable": True,
}


def section(monkeypatch: pytest.MonkeyPatch, found: dict[str, Any] | None) -> str:
    monkeypatch.setattr(report, "email_facts", lambda run, model: found)
    return report._email(SimpleNamespace(), CONFIG, SimpleNamespace())  # type: ignore[arg-type]


def test_the_report_gives_the_estimate_and_its_range(monkeypatch: pytest.MonkeyPatch) -> None:
    text = section(monkeypatch, FOUND)
    assert "40.000 €, con un rango de 20.000" in text
    assert "4,0 % (2,0 a 6,0 %)" in text


def test_emails_that_go_with_promotions_have_no_figure(monkeypatch: pytest.MonkeyPatch) -> None:
    text = section(monkeypatch, FOUND | {"fiable": False})
    assert "No concluyente" in text
    assert "40.000" not in text


def test_without_emails_there_is_no_section(monkeypatch: pytest.MonkeyPatch) -> None:
    assert section(monkeypatch, None) == ""
