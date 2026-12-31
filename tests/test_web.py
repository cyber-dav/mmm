"""The application, through the same requests that its page makes."""

import json
import time
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from starlette.testclient import TestClient

from mmm.web.app import create_app
from mmm.web.forms import guess_role
from mmm.web.jobs import FILE, LOST_SECONDS, read_job

HEADERS = {"x-mmm": "1"}


@pytest.fixture
def web(tmp_path: Path) -> TestClient:
    return TestClient(create_app(tmp_path), base_url="http://localhost", headers=HEADERS)


def sales(days: int = 800) -> bytes:
    dates = pd.date_range("2023-01-02", periods=days)
    rows = [
        f"{day:%d/%m/%Y};{1000 + 37 * (i % 11)},50;{50 + 40 * (i // 7 % 5)};0;x"
        for i, day in enumerate(dates)
    ]
    return "\n".join(["Day;Total sales;Gasto en TikTok;Descuento;Notas", *rows]).encode()


def meta(days: int = 800) -> bytes:
    dates = pd.date_range("2023-01-02", periods=days)
    rows = [f"{day:%Y-%m-%d},Marca,{20 + 30 * (i // 7 % 3)}.25" for i, day in enumerate(dates)]
    return "\n".join(["Día,Nombre de la campaña,Importe gastado (USD)", *rows]).encode()


def upload(web: TestClient, client: str, kind: str, content: bytes, name: str = "a.csv") -> Any:
    return web.post(f"/api/clients/{client}/files/{kind}", files={"file": (name, content)})


def new(web: TestClient, name: str = "Café Ñandú") -> str:
    body = {"name": name, "country": "CO", "currency": "COP"}
    answer = web.post("/api/clients", json=body)
    assert answer.status_code == 200, answer.text
    return str(answer.json()["form"]["client"])


@pytest.mark.parametrize(
    ("header", "kind", "name"),
    [
        ("Día", "fecha", ""),
        ("Total sales", "ventas", ""),
        ("Gasto en TikTok", "gasto", "TikTok"),
        ("pinterest_gasto", "gasto", "Pinterest"),
        ("Descuento", "promocion", ""),
        ("organico_visitas", "organico", ""),
        ("meta_ads_clics", "medicion", "meta_ads_clics"),
        ("Notas", "no", ""),
    ],
)
def test_columns_are_recognised(header: str, kind: str, name: str) -> None:
    role = guess_role(header)
    assert (role.kind, role.name) == (kind, name)


def test_files_become_a_table(web: TestClient, tmp_path: Path) -> None:
    client = new(web)
    assert client == "cafe-nandu"
    assert upload(web, client, "sales", sales(), "ventas.csv").status_code == 200
    state = upload(web, client, "meta_ads", meta(), "meta.csv").json()
    source = state["form"]["sources"]["meta_ads"]
    assert source["account_currency"] == "USD"
    assert source["campaigns"] == ["Marca"]

    # The store sells in COP and the account is in USD.
    wrong = web.post(f"/api/clients/{client}/check")
    assert wrong.status_code == 400
    assert "Indica el cambio" in wrong.json()["error"]

    source["exchange_rate"] = 4000
    assert web.put(f"/api/clients/{client}", json=state["form"]).status_code == 200
    found = web.post(f"/api/clients/{client}/check").json()
    assert found["ok"]
    assert [chart["title"] for chart in found["charts"]] == [
        "Ventas", "Gasto en TikTok", "Gasto en Meta",
    ]  # fmt: skip
    table = pd.read_csv(tmp_path / "data" / "processed" / client / "dataset.csv")
    assert table["meta_ads_gasto"][0] == pytest.approx(7 * 20.25 * 4000)
    assert "Notas" not in table

    state = web.get(f"/api/clients/{client}").json()
    assert state["checked"]
    state["form"]["currency"] = "USD"
    assert not web.put(f"/api/clients/{client}", json=state["form"]).json()["checked"]
    refused = web.post(f"/api/clients/{client}/job", json={})
    assert "Revisa los datos" in refused.json()["error"]


def test_uploads_never_replace_earlier_ones(web: TestClient, tmp_path: Path) -> None:
    client = new(web)
    upload(web, client, "sales", sales(20))
    folder = tmp_path / "data" / "raw" / client
    before = {path: path.read_bytes() for path in folder.iterdir()}
    upload(web, client, "sales", sales(30))

    assert len(list(folder.iterdir())) == 2
    assert {path: path.read_bytes() for path in before} == before


@pytest.mark.parametrize(
    ("kind", "content", "message"),
    [
        ("sales", b"PK\x03\x04", "Excel"),
        ("sales", b"", "vac"),
        ("sales", b"fecha;fecha\n1;2", "repetido"),
        ("meta_ads", b"a,b\n1,2", "columnas de fecha y gasto"),
        ("logo", b"<svg/>", "PNG o JPG"),
        ("other", b"x", "desconocido"),
    ],
)
def test_wrong_files_are_explained(
    web: TestClient, kind: str, content: bytes, message: str
) -> None:
    answer = upload(web, new(web), kind, content)
    assert answer.status_code == 400
    assert message in answer.json()["error"]


def test_other_sites_and_other_folders_are_refused(web: TestClient) -> None:
    client = new(web)
    form = upload(web, client, "sales", sales(20)).json()["form"]
    form["sales"]["file"] = "../otro/ventas.csv"
    assert web.put(f"/api/clients/{client}", json=form).status_code == 400
    assert web.get("/api/clients/..%2F..%2Fsecret").status_code in (400, 404)
    assert web.get("/api/clients", headers={"host": "evil.example"}).status_code == 400
    outside = TestClient(web.app, base_url="http://localhost")
    assert outside.post("/api/demo").status_code == 403
    assert "Ya existe" in web.post(
        "/api/clients", json={"name": "cafe ñandu", "country": "ES", "currency": "EUR"}
    ).json()["error"]  # fmt: skip


def test_lost_calculations_do_not_hang(tmp_path: Path) -> None:
    job = {"state": "running", "beat": time.time() - LOST_SECONDS - 1}
    (tmp_path / FILE).write_text(json.dumps(job))
    found = read_job(tmp_path)
    assert found is not None
    assert found["state"] == "failed"


def wait(web: TestClient, client: str, state: str) -> dict[str, Any]:
    for _ in range(240):
        found: dict[str, Any] = web.get(f"/api/clients/{client}").json()
        if found["job"]["state"] != "running":
            break
        time.sleep(0.5)
    assert found["job"]["state"] == state, found["job"]
    return found


@pytest.mark.slow
def test_quick_calculation_from_the_page(web: TestClient) -> None:
    client = web.post("/api/demo").json()["form"]["client"]
    assert web.post(f"/api/clients/{client}/check").json()["ok"]

    web.post(f"/api/clients/{client}/job", json={"quick": True})
    again = web.post(f"/api/clients/{client}/job", json={"quick": True})
    assert "en marcha" in again.json()["error"]
    web.delete(f"/api/clients/{client}/job")
    wait(web, client, "cancelled")

    web.post(f"/api/clients/{client}/job", json={"quick": True})
    state = wait(web, client, "done")
    path = f"/api/clients/{client}/runs/{state['runs'][0]['id']}"
    assert "No entregar al cliente" in web.get(f"{path}/report").text
    # The dark look is only for the page: the file for the client stays light.
    look = "/static/report.css"
    assert look in web.get(f"{path}/report").text
    assert web.get(look).status_code == 200
    download = web.get(f"{path}/report?download=1")
    assert "attachment" in download.headers["content-disposition"]
    assert look not in download.text
    options = web.get(f"{path}/budget").json()
    assert options["blockers"]
    plan = {channel["channel"]: channel["usual"] for channel in options["channels"]}
    # A quick calculation never shows amounts that could be read as advice.
    for answer in (
        web.post(f"{path}/budget", json={"budget": sum(plan.values()), "limits": {}}),
        web.post(f"{path}/what-if", json={"plan": plan}),
    ):
        assert answer.json()["verdict"] == "bloqueado"
        assert "channels" not in answer.json()
    assert web.post(f"{path}/budget", json={"budget": -1}).status_code == 400
