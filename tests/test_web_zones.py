"""Optional files and tests by zone, from the page."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from starlette.testclient import TestClient

from mmm.web.app import create_app

ZONES = [f"zona {i}" for i in range(12)]
DAYS = pd.date_range("2024-01-01", periods=700)
OFF = {"changed": ["zona_0", "zona_3", "zona_7"], "start": "2025-10-06", "end": "2025-11-16"}
Ask = Callable[..., Any]


def files() -> dict[str, bytes]:
    random = np.random.default_rng(0)
    shares = np.linspace(1, 3, len(ZONES)) / np.linspace(1, 3, len(ZONES)).sum()
    level = 20_000 * (1 + 0.1 * np.sin(np.arange(len(DAYS)) / 20))
    spend = np.outer(np.full(len(DAYS), 3000.0), shares)
    off = np.array([zone.replace(" ", "_") in OFF["changed"] for zone in ZONES])
    inside = (pd.Timestamp(str(OFF["start"])) <= DAYS) & (pd.Timestamp(str(OFF["end"])) >= DAYS)
    spend[np.ix_(inside, off)] = 0
    sales = np.outer(level, shares) + 3 * spend
    sales = sales * random.normal(1, 0.02, sales.shape)
    day = np.repeat(DAYS.strftime("%Y-%m-%d"), len(ZONES))
    zone = np.tile(ZONES, len(DAYS))
    regions = pd.DataFrame({"fecha": day, "zona": zone, "ventas": sales.ravel().round(2)})
    paid = pd.DataFrame(
        {"fecha": day, "zona": zone, "canal": "TikTok", "gasto": spend.ravel().round(2)}
    )
    shop = pd.DataFrame(
        {
            "fecha": DAYS.strftime("%Y-%m-%d"),
            "ventas": regions.groupby("fecha")["ventas"].sum().round(2).to_numpy(),
            "tiktok_gasto": spend.sum(axis=1).round(2),
        }
    )
    tables = {"sales": shop, "extra-regions": regions, "extra-region_spend": paid}
    return {kind: table.to_csv(index=False).encode() for kind, table in tables.items()}


@pytest.fixture
def ask(tmp_path: Path) -> Ask:
    web = TestClient(create_app(tmp_path), base_url="http://localhost", headers={"x-mmm": "1"})

    def request(method: str, path: str = "", **more: Any) -> Any:
        return web.request(method, f"/api/clients{path}", **more).json()

    request("POST", json={"name": "Uno", "country": "ES", "currency": "EUR"})
    return request


def load(ask: Ask) -> None:
    for kind, content in files().items():
        state = ask("POST", f"/uno/files/{kind}", files={"file": ("a.csv", content)})
        assert "error" not in state, state
    checked = ask("POST", "/uno/check")
    assert checked["ok"], checked


def test_zones_are_needed(ask: Ask) -> None:
    assert ask("GET", "/uno/zones")["zones"] == []
    answer = ask("POST", "/uno/zones/propose", json={"channel": "tiktok", "design": "apagar"})
    assert "Faltan las ventas por zona" in answer["error"]


def test_a_test_by_zone_from_start_to_end(ask: Ask) -> None:
    load(ask)
    shown = ask("GET", "/uno/zones")
    assert len(shown["zones"]) == len(ZONES)
    assert sum(item["share"] for item in shown["zones"]) == pytest.approx(1)
    assert shown["spend"] == ["tiktok"]

    found = ask("POST", "/uno/zones/propose", json={"channel": "tiktok", "design": "apagar"})
    assert len(found["tests"]) > 1
    assert found["tests"][found["best"]]["start"] > shown["last"]

    test = {"channel": "tiktok", "design": "apagar", **OFF}
    assert "al menos" in ask("POST", "/uno/zones/tests", json=test | {"end": "2025-10-12"})["error"]
    kept = ask("POST", "/uno/zones/tests", json=test)["tests"][0]
    later = test | {"start": "2026-02-02", "end": "2026-03-15"}
    waiting = ask("POST", "/uno/zones/tests", json=later)["tests"][0]
    refused = ask("POST", f"/uno/zones/tests/{waiting['id']}/measure")
    assert "los datos por zona llegan hasta" in refused["error"]
    assert len(ask("DELETE", f"/uno/zones/tests/{waiting['id']}")["tests"]) == 1

    result = ask("POST", f"/uno/zones/tests/{kept['id']}/measure")["tests"][0]["result"]
    assert result["roas"][1] < 3 < result["roas"][2]
    assert ask("POST", f"/uno/zones/tests/{kept['id']}/use")["tests"][0]["used"]
    given = ask("GET", "/uno")["form"]["experiments"][0]
    assert given["channel"] == "tiktok" and given["low"] < given["high"] < 0
    assert ask("POST", "/uno/check")["ok"]


def test_optional_file_can_be_corrected_and_removed(ask: Ask) -> None:
    load(ask)
    form = ask("GET", "/uno")["form"]
    assert set(form["extras"]) == {"regions", "region_spend"}
    del form["extras"]["region_spend"]
    assert set(ask("PUT", "/uno", json=form)["form"]["extras"]) == {"regions"}
    assert ask("GET", "/uno")["checked"] is False
    wrong = ask("POST", "/uno/files/extra-otra", files={"file": ("a.csv", b"a,b\n1,2")})
    assert wrong["error"]
