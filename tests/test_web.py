"""The application, through the same requests that its page makes."""

import json
import time
from io import BytesIO
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from openpyxl import load_workbook
from starlette.testclient import TestClient

from mmm.config import ClientConfig, load_config
from mmm.web.app import create_app
from mmm.web.forms import guess_role, suggest_rules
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
        ("Búsquedas de marca", "busquedas", ""),
        ("Falta de stock", "stock", ""),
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


def google(days: int = 800, currency: str = "COP") -> bytes:
    names = ("BRAND ES", "PMax SINMARCA", "Demand Gen verano", "Shopping")
    rows = [
        f"{day:%Y-%m-%d},{name},{currency},{20 + 30 * ((i // 7 + n) % 3)}.25"
        for i, day in enumerate(pd.date_range("2023-01-02", periods=days))
        for n, name in enumerate(names)
    ]
    return "\n".join(["Día,Campaña,Código de moneda,Coste", *rows]).encode()


def test_google_campaigns_are_split_by_name() -> None:
    def split(*campaigns: str) -> list[tuple[str, str]]:
        return [(rule.contains, rule.name) for rule in suggest_rules(list(campaigns))]

    assert split("BRAND ES", "PMax SINMARCA", "Demand Gen verano") == [
        ("demand gen", "Demand Gen"), ("sinmarca", "Google genérico"), ("brand", "Google de marca"),
    ]  # fmt: skip
    assert split("Marca", "Shopping") == [("marca", "Google de marca")]
    assert split("Marca") == []  # nothing to compare it with
    assert split("Shopping") == []


def test_searches_stock_and_dates_reach_the_configuration(web: TestClient, tmp_path: Path) -> None:
    def config() -> ClientConfig:
        return load_config(tmp_path / "config" / "clients" / f"{client}.yaml")

    client = new(web)
    rows = sales().decode().splitlines()
    extra = ["Búsquedas de marca;Falta de stock"]
    extra += [f"{40 + i // 7 % 9};0,{i // 7 % 4}" for i in range(len(rows) - 1)]
    content = "\n".join(f"{row};{more}" for row, more in zip(rows, extra, strict=True))
    state = upload(web, client, "sales", content.encode()).json()
    path = f"/api/clients/{client}"
    assert "falta su gasto" in web.post(f"{path}/check").json()["error"]

    state = upload(web, client, "google_ads", google()).json()
    form = state["form"]
    assert [rule["name"] for rule in form["sources"]["google_ads"]["rules"]] == [
        "Demand Gen", "Google genérico", "Google de marca",
    ]  # fmt: skip
    assert form["channels"] == ["tiktok", "google_ads", "demand_gen"]
    form["commercial_dates"] = [{"name": "Navidad", "periods": [{"start": None, "end": None}]}]
    web.put(path, json=form)
    assert "ya se tiene en cuenta" in web.post(f"{path}/check").json()["error"]
    form["commercial_dates"][0]["name"] = "Día de la Madre"
    web.put(path, json=form)
    assert "primer y el último día" in web.post(f"{path}/check").json()["error"]

    form["commercial_dates"][0]["periods"] = [{"start": "2030-05-01", "end": "2030-05-07"}]
    web.put(path, json=form)
    found = web.post(f"{path}/check").json()
    assert found["ok"], found
    assert any("dentro del histórico" in issue["message"] for issue in found["issues"])
    form["commercial_dates"][0]["periods"] += [{"start": "2024-05-06", "end": "2024-05-12"}]
    web.put(path, json=form)
    found = web.post(f"{path}/check").json()
    assert not any("dentro del histórico" in issue["message"] for issue in found["issues"])

    made = config()
    assert made.sources[0].channel == "google_generica"
    assert made.brand_searches is not None
    assert made.brand_searches.channels == ["google_generica", "google_marca"]
    assert [(c.name, c.expected_sign) for c in made.controls] == [
        ("promocion", "positive"), ("sin_stock", "negative"),
    ]  # fmt: skip
    table = pd.read_csv(tmp_path / "data" / "processed" / client / "dataset.csv")
    assert table["dia_de_la_madre"].sum() == 1
    assert table["busquedas_marca"].nunique() > 1
    assert web.get(path).json()["checked"]


def test_spend_given_twice_is_used_once(web: TestClient) -> None:
    client = web.post("/api/demo").json()["form"]["client"]
    path = f"/api/clients/{client}"
    form = upload(web, client, "google_ads", google(1092, "EUR")).json()["form"]
    kinds = {role["column"]: role for role in form["sales"]["columns"]}
    # The report has more detail than the column, so it wins.
    assert kinds["google_ads_gasto"]["kind"] == "no"
    assert kinds["meta_ads_gasto"]["kind"] == "gasto"
    assert set(form["channels"]) == {"google_ads", "demand_gen", "meta_ads", "youtube", "tiktok"}
    assert web.post(f"{path}/check").json()["ok"]

    kinds["google_ads_gasto"]["kind"] = "gasto"
    web.put(path, json=form)
    error = web.post(f"{path}/check").json()["error"]
    assert "«google_ads_gasto»" in error
    assert "«meta_ads_gasto»" not in error
    assert "No usar" in error


def test_chosen_channels_need_their_spend(web: TestClient) -> None:
    body = {"name": "Tres", "country": "CO", "currency": "COP", "channels": ["tiktok", "pinterest"]}
    client = web.post("/api/clients", json=body).json()["form"]["client"]
    path = f"/api/clients/{client}"
    form = upload(web, client, "sales", sales()).json()["form"]
    assert form["channels"] == ["tiktok", "pinterest"]
    assert "Falta el gasto de Pinterest" in web.post(f"{path}/check").json()["error"]
    form["channels"] = ["tiktok"]
    web.put(path, json=form)
    assert web.post(f"{path}/check").json()["ok"]


def test_a_channel_can_have_a_file_with_its_spend(web: TestClient, tmp_path: Path) -> None:
    channels = ["tiktok", "pinterest"]
    body = {"name": "Tres", "country": "CO", "currency": "COP", "channels": channels}
    client = web.post("/api/clients", json=body).json()["form"]["client"]
    path = f"/api/clients/{client}"
    upload(web, client, "sales", sales())
    days = pd.date_range("2023-01-02", periods=800)

    def spend(header: str, part: pd.DatetimeIndex) -> bytes:
        rows = [f"{day:%Y-%m-%d},{10 + day.day}.25" for day in part]
        return "\n".join([header, *rows]).encode()

    # Its column of the sales file stops counting.
    form = upload(web, client, "spend-tiktok", spend("Date,Cost (USD)", days)).json()["form"]
    assert form["sources"]["tiktok"]["account_currency"] == "USD"
    assert all(role["kind"] != "gasto" for role in form["sales"]["columns"])
    assert "TikTok está en USD" in web.post(f"{path}/check").json()["error"]
    form["sources"]["tiktok"]["exchange_rate"] = 4000
    web.put(path, json=form)
    assert "Falta el gasto de Pinterest" in web.post(f"{path}/check").json()["error"]

    form = upload(web, client, "spend-pinterest", spend("Jour,Montant", days[:400])).json()["form"]
    assert form["sources"]["pinterest"]["titles"] == ["Jour", "Montant"]
    assert "qué columna del archivo de Pinterest" in web.post(f"{path}/check").json()["error"]
    form["sources"]["pinterest"]["columns"] = {"fecha": "Jour", "gasto": "Montant"}
    web.put(path, json=form)
    wrong = upload(web, client, "more-pinterest", spend("Day,Cost", days[400:]))
    assert "mismos títulos" in wrong.json()["error"]
    upload(web, client, "more-pinterest", spend("Jour,Montant", days[400:]))
    # A new version of the first file keeps the columns that were chosen.
    form = upload(web, client, "spend-pinterest", spend("Jour,Montant", days)).json()["form"]
    assert form["sources"]["pinterest"]["columns"] == {"fecha": "Jour", "gasto": "Montant"}
    checked = web.post(f"{path}/check").json()
    assert checked["ok"], checked

    table = pd.read_csv(tmp_path / "data" / "processed" / client / "dataset.csv")
    week = sum(10.25 + day.day for day in days[:7])
    assert table["pinterest_gasto"][0] == pytest.approx(week)
    assert table["tiktok_gasto"][0] == pytest.approx(week * 4000)


def test_only_chosen_channels_take_a_file_with_spend(web: TestClient) -> None:
    client = new(web)
    for kind in ("spend-tiktok", "spend-meta_ads", "spend-email", "more-tiktok", "regions-tiktok"):
        assert upload(web, client, kind, b"fecha,gasto\n2026-11-13,1\n").status_code == 400


def test_spend_of_youtube_cannot_come_from_two_files(web: TestClient) -> None:
    client = new(web)
    upload(web, client, "sales", sales())
    form = upload(web, client, "google_ads", google()).json()["form"]
    form["channels"] = [*{*form["channels"], "youtube"}]
    form["sources"]["google_ads"]["rules"] = [{"contains": "x", "name": "YouTube"}]
    web.put(f"/api/clients/{client}", json=form)
    upload(web, client, "spend-youtube", b"fecha,gasto\n2026-11-13,1\n2026-11-14,1\n")
    error = web.post(f"/api/clients/{client}/check").json()["error"]
    assert "YouTube está dos veces" in error


def test_email_and_free_searches_need_a_file_and_no_spend(web: TestClient) -> None:
    client = new(web)
    upload(web, client, "sales", sales())
    state = web.get(f"/api/clients/{client}").json()
    state["form"]["channels"].append("email")
    web.put(f"/api/clients/{client}", json=state["form"])
    refused = web.post(f"/api/clients/{client}/check").json()["error"]
    assert "Falta el archivo de Email" in refused

    days = pd.date_range("2023-01-02", periods=800, freq="D")
    sent = "\n".join(
        ["fecha,correos", *(f"{day:%Y-%m-%d},{500 + i % 7}" for i, day in enumerate(days))]
    )
    upload(web, client, "extra-emails", sent.encode())
    assert web.post(f"/api/clients/{client}/check").json()["ok"]

    found = "\n".join(["Fecha,Clics,Impresiones", *(f"{d:%Y-%m-%d},{9 + d.day},99" for d in days)])
    channels = upload(web, client, "extra-search", found.encode()).json()["form"]["channels"]
    assert "search_console" in channels
    assert web.post(f"/api/clients/{client}/check").json()["ok"]


def test_answers_warn_and_reach_the_calculation(web: TestClient, tmp_path: Path) -> None:
    client = new(web)
    path = f"/api/clients/{client}"
    form = upload(web, client, "sales", sales()).json()["form"]
    form["answers"] = {
        "iva": {"value": "si"},
        "paises": {"value": "nose"},
        "stock": {"value": "si", "periods": []},
    }
    web.put(path, json=form)
    assert "productos agotados" in web.post(f"{path}/check").json()["error"]
    form["answers"]["stock"]["periods"] = [{"start": "2024-03-04", "end": "2024-03-17"}]
    web.put(path, json=form)
    messages = [issue["message"] for issue in web.post(f"{path}/check").json()["issues"]]
    assert any("llevan IVA" in text for text in messages)
    assert any("Queda por saber" in text and "países" in text for text in messages)
    folder = tmp_path / "data" / "processed" / client
    assert pd.read_csv(folder / "dataset.csv")["semanas_sin_stock"].sum() == 2
    assert "llevan IVA" in (folder / "metadata.json").read_text(encoding="utf-8")


@pytest.mark.parametrize(("value", "shared"), [("si", True), ("no", False), ("nose", False)])
def test_budget_that_follows_sales_changes_the_calculation(
    web: TestClient, tmp_path: Path, value: str, shared: bool
) -> None:
    client = new(web)
    path = f"/api/clients/{client}"
    form = upload(web, client, "sales", sales()).json()["form"]
    form["answers"] = {"presupuesto": {"value": value}}
    web.put(path, json=form)
    issues = web.post(f"{path}/check").json()["issues"]
    config = load_config(tmp_path / "config" / "clients" / f"{client}.yaml")
    assert config.shared_demand is shared
    assert any("más demanda" in issue["message"] for issue in issues) is shared


def test_margin_and_experiments_reach_the_configuration(web: TestClient, tmp_path: Path) -> None:
    client = new(web)
    path = f"/api/clients/{client}"
    state = upload(web, client, "sales", sales()).json()
    form = state["form"]
    assert state["measured"]["tiktok"] == "TikTok"
    test = {
        "channel": "tiktok", "weeks": 4, "share": 50, "usual_spend": 4000, "test_spend": 0,
        "low": -9000, "high": -3000, "level": "90",
    }  # fmt: skip
    form |= {"margin": 0.4, "experiments": [test]}
    web.put(path, json=form)
    assert web.post(f"{path}/check").json()["ok"]
    config = load_config(tmp_path / "config" / "clients" / f"{client}.yaml")
    assert config.margin == 0.4
    (measured,) = config.experiments
    # The zones are half of the shop, so four weeks there are two of the whole shop.
    assert (measured.spend, measured.spend_change, measured.sales_change) == (2000, -2000, -3000)
    assert measured.sales_error == pytest.approx(3000 / 1.645 / 2)

    form["margin"] = 0.3  # it does not change the calculation, so there is nothing to check
    assert web.put(path, json=form).json()["checked"]
    for wrong, message in (
        ({"channel": ""}, "Elige el canal"),
        ({"weeks": None}, "Faltan datos"),
        ({"test_spend": 4000}, "el gasto no cambió"),
        ({"low": 3000, "high": 9000}, "signo menos"),
        ({"low": -3000, "high": -9000}, "debe ser menor"),
    ):
        form["experiments"] = [test | wrong]
        web.put(path, json=form)
        assert message in web.post(f"{path}/check").json()["error"]


def test_report_in_parts(web: TestClient) -> None:
    client = new(web)
    path = f"/api/clients/{client}"
    upload(web, client, "sales", sales())
    title, *rows = google(800).decode().replace("Coste", "Costo").splitlines()
    halves = ["\n".join([title, *part]).encode() for part in (rows[:1600], rows[1600:])]
    upload(web, client, "google_ads", halves[0])
    form = upload(web, client, "more-google_ads", halves[1]).json()["form"]
    assert len(form["sources"]["google_ads"]["more"]) == 1
    whole = web.post(f"{path}/check").json()
    assert whole["ok"]
    assert not any("no hay datos" in issue["message"] for issue in whole["issues"])
    upload(web, client, "more-google_ads", halves[1])
    assert "días repetidos" in web.post(f"{path}/check").json()["error"]


def test_net_sales_win_over_total_sales(web: TestClient) -> None:
    content = b"Day,Gross sales,Net sales,Total sales\n2024-01-01,10,8,9\n2024-01-02,10,8,9\n"
    form = upload(web, new(web), "sales", content).json()["form"]
    kinds = {role["column"]: role["kind"] for role in form["sales"]["columns"]}
    assert kinds == {
        "Day": "fecha",
        "Gross sales": "no",
        "Net sales": "ventas",
        "Total sales": "no",
    }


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

    data = web.get(f"{path}/results").json()
    assert len(data["dates"]) == len(data["sales"]) == len(data["channels"][0]["spend"])
    for month in data["months"]:
        parts = [month["base"], *month["channels"].values()]
        assert sum(part["mid"] for part in parts) == pytest.approx(month["sales"], rel=0.01)
    for channel in data["channels"]:
        assert channel["next"]["low"] <= channel["next"]["mid"] <= channel["next"]["high"]
        for card in channel["cards"].values():
            assert all(card[name] for name in ("title", "value", "says", "do", "read", "source"))
            assert len(card["dots"]) in (0, 20)
    first, last = data["dates"][0], data["dates"][-1]
    everything = web.get(f"{path}/period/{first}/{last}").json()
    assert everything["sales"] == pytest.approx(sum(m["sales"] for m in data["months"]), abs=50)
    book = load_workbook(BytesIO(web.get(f"{path}/tables").content))
    assert {"Léeme", "Canales", "Por mes", "Curvas", "Comprobaciones"} <= set(book.sheetnames)
    assert str(book["Léeme"]["A1"].value).startswith("PROVISIONAL")
    # Nor can a plan be decided with it.
    plans = f"/api/clients/{client}/plans"
    body = {"run": state["runs"][0]["id"], "name": "Mi plan", "plan": plan}
    assert "no permite" in web.post(plans, json=body).json()["error"]
    assert web.get(plans).json() == []
    overview = next(c for c in web.get("/api/clients").json() if c["client"] == client)
    assert overview["summary"] is None
