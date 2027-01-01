"""Calendar of fortnights, from the page."""

import datetime as dt
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from starlette.testclient import TestClient

from mmm.web.app import create_app

DAYS = pd.date_range("2023-01-02", periods=770)


@pytest.fixture
def web(tmp_path: Path) -> TestClient:
    page = TestClient(create_app(tmp_path), base_url="http://localhost", headers={"x-mmm": "1"})
    page.post("/api/clients", json={"name": "Uno", "country": "ES", "currency": "EUR"})
    return page


def ask(web: TestClient, method: str, path: str = "", body: Any = None) -> Any:
    return web.request(method, f"/api/clients/uno{path}", json=body).json()


def load(web: TestClient, frequency: str = "weekly") -> None:
    rows = [f"{day:%Y-%m-%d},{1000 + 9 * (day.day % 5)},100,50,0" for day in DAYS]
    text = "\n".join(["fecha,ventas,tiktok_gasto,pinterest_gasto,linkedin_gasto", *rows])
    web.post("/api/clients/uno/files/sales", files={"file": ("a.csv", text.encode())})
    form = ask(web, "GET")["form"]
    form["frequency"] = frequency
    for role in form["sales"]["columns"]:
        if role["column"] == "linkedin_gasto":
            role["kind"] = "no"
    form["channels"] = ["tiktok", "pinterest"]
    ask(web, "PUT", body=form)
    assert ask(web, "POST", "/check")["ok"]


def test_the_data_must_be_checked_first(web: TestClient) -> None:
    assert ask(web, "GET", "/calendar")["names"] == {}
    assert "Revisa antes" in ask(web, "POST", "/calendar/propose", {})["error"]


@pytest.mark.parametrize("frequency", ["weekly", "daily"])
def test_a_calendar_spends_the_same_as_usual(web: TestClient, frequency: str) -> None:
    load(web, frequency)
    assert ask(web, "GET", "/calendar")["names"] == {"tiktok": "TikTok", "pinterest": "Pinterest"}
    plan = ask(web, "POST", "/calendar/propose", {"from": "2026-02-10"})
    assert plan["start"] >= "2026-02-10"
    assert plan["usual"] == pytest.approx({"tiktok": 700, "pinterest": 350})
    assert sorted(row["tiktok"] for row in plan["rows"]) == pytest.approx([0] * 3 + [1400] * 3)
    assert plan["cost"] == pytest.approx(0.038 * 12 * 7 * 1018, rel=0.01)


def test_a_calendar_never_starts_in_the_past(web: TestClient) -> None:
    load(web)
    plan = ask(web, "POST", "/calendar/propose", {})
    assert dt.date.fromisoformat(plan["start"]) > dt.date.today()


def test_a_calendar_is_kept_and_removed(web: TestClient) -> None:
    load(web)
    body = {"excluded": ["pinterest"], "from": "2026-02-10"}
    kept = ask(web, "POST", "/calendar", body)["kept"]
    assert list(kept["plan"]["usual"]) == ["tiktok"]
    assert ask(web, "GET", "/calendar")["kept"] == kept
    assert ask(web, "DELETE", "/calendar")["kept"] is None


def test_wrong_choices_are_explained(web: TestClient) -> None:
    load(web)
    everything = {"excluded": ["tiktok", "pinterest"]}
    assert "al menos un canal" in ask(web, "POST", "/calendar/propose", everything)["error"]
    assert "fecha" in ask(web, "POST", "/calendar/propose", {"from": "mañana"})["error"]
