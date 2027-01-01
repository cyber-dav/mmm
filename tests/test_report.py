"""Formats, charts and the parts of the report that change with the verdict."""

import re
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from mmm.config import BrandConfig, ClientConfig, load_config, save_config
from mmm.evaluation.checks import Check
from mmm.optimization.advice import Advice, ChannelAdvice, _zones_say
from mmm.reporting.charts import curve, fit_lines, nice_ticks, ranges
from mmm.reporting.formats import brief, channel_name, compact, money, number, percent
from mmm.reporting.report import _advice, _budget, _logo, _status
from mmm.reporting.words import phrases

CONFIG = ClientConfig.model_validate({"client": "a", "channels": [{"name": "meta_ads"}]})


def test_spanish_formats() -> None:
    assert number(1234567.891, 1) == "1.234.567,9"
    assert number(-0.01, 1) == "0,0"
    assert money(12345, "EUR") == "12.300 €"
    assert money(999.6, "COP") == "1.000 COP"
    assert money(-7, "USD") == "-7 $"
    assert percent(0.123, 1) == "12,3 %"
    assert [compact(v) for v in (0, 1.5, 20, 1500, 20_000, 2_500_000)] == [
        "0", "1,5", "20", "1,5 mil", "20 mil", "2,5 M",
    ]  # fmt: skip
    assert channel_name("meta_ads") == "Meta"
    assert channel_name("canal_nuevo") == "Canal nuevo"


@pytest.mark.parametrize("top", [0.37, 1, 4.2, 9.99, 10, 12_345])
def test_axis_covers_the_data_with_round_steps(top: float) -> None:
    ticks = nice_ticks(top)

    assert ticks[0] == 0
    assert ticks[-1] >= top * 0.999
    assert 3 <= len(ticks) <= 7


def test_charts_escape_names_and_mark_unseen_spend() -> None:
    svg = ranges([("<b>", 2, 1, 3, "1 a 3")], compact, "Título", reference=1)
    assert "<b>" not in svg
    assert "&lt;b&gt;" in svg
    assert 'class="reference"' in svg

    spend = np.linspace(0, 100, 11)
    seen = curve(spend, spend, spend, spend, 50, 100, 100, compact, "Curva")
    beyond = curve(spend, spend, spend, spend, 50, 60, 100, compact, "Curva")
    assert "unseen" not in seen
    assert "unseen" in beyond

    line = np.array([1.0, 2.0, 3.0])
    assert "ventas 2" in fit_lines(["a", "b", "c"], line, line, line, compact, "Ajuste")


@pytest.mark.parametrize(
    ("status", "text"),
    [
        ("ok", "Comprobaciones superadas<"),
        ("aviso", "con avisos"),
        ("fallo", "No entregar al cliente"),
    ],
)
def test_status_depends_on_the_worst_check(status: str, text: str) -> None:
    checks = [Check("a", "ok", "bien"), Check("b", status, "motivo")]  # type: ignore[arg-type]
    html = _status(checks)

    assert text in html
    assert ("motivo" in html) == (status != "ok")


@pytest.mark.parametrize(
    ("verdict", "text", "shows_amounts"),
    [
        ("recomendado", "daría más ventas", True),
        ("no concluyente", "No concluyente", True),
        ("bloqueado", "No se recomienda", False),
    ],
)
def test_blocked_budgets_never_show_amounts(verdict: str, text: str, shows_amounts: bool) -> None:
    channel = {
        "canal": "meta_ads",
        "gasto_actual": 1000,
        "gasto_nuevo": 1500,
        "cambio": 15,
        "cambio_minimo": 10,
        "cambio_maximo": 20,
    }
    budget = {
        "verdict": verdict,
        "gain": [15, 10, 20],
        "reasons": ["porque <sí>"],
        "channels": [channel],
    }
    html = _budget(CONFIG, budget)

    assert text in html
    assert "porque &lt;sí&gt;" in html
    assert ("1.500 €" in html) == shows_amounts
    assert _budget(CONFIG, None) == ""


def test_logo_travels_inside_the_report(tmp_path: Path) -> None:
    (tmp_path / "logo.svg").write_text("<svg/>")
    config = CONFIG.model_copy(update={"brand": BrandConfig(name="Tienda", logo="logo.svg")})
    save_config(config, tmp_path / "config.yaml")

    logo = load_config(tmp_path / "config.yaml").brand.logo
    assert logo == str(tmp_path / "logo.svg")
    assert re.search(r'src="data:image/svg\+xml;base64,[\w=+/]+"', _logo(logo))
    assert _logo(None) == ""
    (tmp_path / "logo.svg").unlink()
    with pytest.raises(ValueError, match="No encuentro el logo"):
        load_config(tmp_path / "config.yaml")


def test_advice_says_whether_the_next_euro_pays_and_how_to_test() -> None:
    channel = ChannelAdvice("meta_ads", "mantener", None, 100, 100, 100, (1.4, 3.2), "dudoso")
    given = Advice([], [channel], "meta_ads", "subir_y_bajar", (1.8, 0.9), 2.5)
    html = _advice(CONFIG, given, None)

    assert "hacen falta 2,5 para no perder" in html
    assert "no está claro si gana o pierde dinero" in html
    assert "50 % más en la otra mitad" in html
    assert "un 50 % más estrecho" in html
    without_margin = _advice(CONFIG, Advice([], [replace(channel, pays=None)]), None)
    assert "margen" not in without_margin
    assert "afinaría" not in without_margin


def test_advice_says_what_the_zones_add() -> None:
    loses = ChannelAdvice("tiktok", "bajar", "probable", 100, 80, 80, (0.5, 3.2), "pierde")
    alone = phrases(CONFIG, loses, 2.5)
    assert "según el modelo" in alone.why
    changed = phrases(CONFIG, replace(loses, zones="cambia"), 2.5)
    assert "sale que pierde dinero" in changed.why
    assert "ventas por zona" in changed.certainty
    assert "sale lo mismo" in phrases(CONFIG, replace(loses, zones="coincide"), 2.5).why
    earns = replace(loses, action="mantener", step=100, pays="dudoso", zones="cambia")
    assert "no lo confirma" in phrases(CONFIG, earns, 2.5).why


def test_zones_are_mentioned_only_when_they_add_something() -> None:
    alone = {"a": "gana", "b": "dudoso", "c": "pierde", "d": "dudoso"}
    both = {"a": "dudoso", "b": "pierde", "c": "pierde", "d": "dudoso"}
    ranges = {"a": (1.0, 4.0), "b": (0.0, 2.0), "c": (0.0, 2.0), "d": (1.0, 4.0)}
    said = _zones_say(alone, both, ranges, 2.5)
    assert said == {"a": "cambia", "b": "cambia", "c": "coincide"}


@pytest.mark.parametrize(
    ("ends", "text"),
    [
        (("32 %", "22 %", "46 %"), "32 % (22 a 46 %)"),
        (("4,0", "1,2", "6,7"), "4,0 (1,2 a 6,7)"),
        (("1 €", "1 €", "1 €"), "1 €"),
    ],
)
def test_the_best_estimate_goes_before_its_range(ends: tuple[str, str, str], text: str) -> None:
    assert brief(*ends) == text
