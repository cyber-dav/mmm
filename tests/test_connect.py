"""Connections with the platforms, with invented answers. Nothing here uses the internet."""

import datetime as dt
import hashlib
import hmac
import json
import re
import stat
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, parse_qsl, urlparse

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from mmm.connect import http, meta_ads, shopify
from mmm.connect.http import ConnectError, LoginError, Web
from mmm.connect.secrets import SecretStore
from mmm.connect.service import Connector
from mmm.web.connections import connection_routes
from mmm.web.workspace import Workspace

TODAY = dt.date(2026, 3, 1)
START = dt.date(2025, 1, 1)
SHOP = "tienda-inventada.myshopify.com"
SECRET = "clave-secreta-inventada"


def days(first: str, last: str) -> list[dt.date]:
    start, end = dt.date.fromisoformat(first), dt.date.fromisoformat(last)
    return [start + dt.timedelta(days=i) for i in range((end - start).days + 1)]


class Platforms:
    """Answers like the documentation of each platform says."""

    def __init__(self) -> None:
        self.time = 1_000_000.0
        self.calls: list[tuple[str, str, dict[str, str], str]] = []
        self.slept: list[float] = []
        self.shop_token = "sh-0"
        self.refresh_token = "re-0"
        self.fail: dict[str, list[http.Answer]] = {}
        self.opened = START
        self.lost_campaign = False
        self.jobs: dict[str, dict[str, list[str]]] = {}
        self.polls = 0

    def web(self) -> Web:
        return Web(self, self.slept.append, lambda: self.time)

    def __call__(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> http.Answer:
        text = (body or b"").decode()
        self.calls.append((method, url, dict(headers), text))
        for part, answers in self.fail.items():
            if part in url and answers:
                return answers.pop(0)
        host = urlparse(url).netloc
        if host == SHOP:
            status, data = self.shopify(url, headers, text)
        elif host == "graph.facebook.com":
            status, data = self.meta(method, url, headers, text)
        else:
            status, data = self.google(url, headers, text)
        return status, {}, json.dumps(data).encode()

    def shopify(self, url: str, headers: Mapping[str, str], text: str) -> tuple[int, Any]:
        if url.endswith("/access_token"):
            form = dict(parse_qsl(text))
            if form["client_secret"] != SECRET:
                return 401, {"error": "invalid_client"}
            if form.get("grant_type") == "refresh_token":
                if form["refresh_token"] != self.refresh_token:
                    return 401, {"error": "invalid_grant"}
            elif form.get("grant_type") != "client_credentials":
                assert form["code"] == "codigo"
                assert form["expiring"] == "1"
            number = len(self.calls)
            self.shop_token, self.refresh_token = f"sh-{number}", f"re-{number}"
            answer = {"access_token": self.shop_token, "expires_in": 3600}
            return 200, answer | {"refresh_token": self.refresh_token}
        if headers["X-Shopify-Access-Token"] != self.shop_token:
            return 401, {"errors": "Invalid API key or access token"}
        query = json.loads(text)["variables"]["query"]
        found = re.search(r"SHOW (.+?) (?:GROUP|TIMES).*SINCE (\S+) UNTIL (\S+)", query)
        assert found
        metrics, dates = found[1].split(", "), days(found[2], found[3])
        grouped = re.search(r"GROUP BY day, (\S+)", query)
        places = (
            {
                "new_or_returning_customer": ["New", "Returning"],
                "shipping_region": ["Antioquia", "Bogotá, D.C.", None],
                "sales_channel": ["Online Store", "Point of Sale"],
            }[grouped[1]]
            if grouped
            else [""]
        )
        if "shipping_region" in query and len(dates) > 20:
            error = {"message": "x", "extensions": {"code": "RESPONSE_TOO_LARGE"}}
            return 200, {"data": {"shopifyqlQuery": None}, "errors": [error]}
        amounts = {
            "gross_sales": "120.50", "discounts": "-20.50", "net_sales": "100.00", "orders": "4",
            "new_customers": "3", "cost_of_goods_sold": "40", "gross_profit": "60",
            "net_sales_with_cost_recorded": "100",
        }  # fmt: skip
        rows = [
            {"day": str(day)}
            | ({grouped[1]: place} if grouped else {})
            | {name: amounts[name] if day >= self.opened else "0" for name in metrics}
            for day in dates
            for place in places
        ]
        table = {"columns": [{"name": name} for name in rows[0]], "rows": rows}
        return 200, {"data": {"shopifyqlQuery": {"parseErrors": [], "tableData": table}}}

    def google(self, url: str, headers: Mapping[str, str], text: str) -> tuple[int, Any]:
        if url == "https://oauth2.googleapis.com/token":
            form = dict(parse_qsl(text))
            if form["grant_type"] == "authorization_code":
                assert form["code_verifier"]
                return 200, {"access_token": "g-1", "expires_in": 3600, "refresh_token": "gr"}
            assert form["refresh_token"] == "gr"
            return 200, {"access_token": "g-2", "expires_in": 3600}
        assert headers["Authorization"] in ("Bearer g-1", "Bearer g-2")
        if url.endswith("listAccessibleCustomers"):
            return 200, {"resourceNames": ["customers/900", "customers/901"]}
        assert headers["login-customer-id"] in ("900", "901")
        if "/900/" in url:  # closed
            return 403, {"error": {"status": "PERMISSION_DENIED"}}
        query = json.loads(text)["query"]
        if "FROM customer_client" in query:
            manager = {"id": "901", "descriptiveName": "Agencia", "manager": True}
            own = {"id": "77", "descriptiveName": "Cuenta inventada", "currencyCode": "EUR"}
            return 200, {"results": [{"customerClient": manager}, {"customerClient": own}]}
        if "FROM geo_target_constant" in query:
            place = {"resourceName": "geoTargetConstants/20", "name": "Antioquia"}
            return 200, {"results": [{"geoTargetConstant": place}]}
        first, last = re.findall(r"\d{4}-\d{2}-\d{2}", query)
        dates = days(first, last)
        if "FROM customer " in query:
            cost = str((3 if self.lost_campaign else 2) * 5_250_000 * len(dates))
            return 200, {"results": [{"metrics": {"costMicros": cost}}]}
        page = json.loads(text).get("pageToken")
        names = ["ES | SINMARCA | Search"] if page else ["ES | MARCA | Search"]
        results = [
            {
                "segments": {"date": str(day), "geoTargetRegion": "geoTargetConstants/20"},
                "campaign": {"name": name},
                "metrics": {
                    "costMicros": "5250000",
                    "impressions": "10",
                    "conversionsValue": 9.5,
                },
            }
            for day in dates
            for name in names
        ]
        return 200, {"results": results} | ({} if page else {"nextPageToken": "dos"})

    def meta(self, method: str, url: str, headers: Mapping[str, str], text: str) -> tuple[int, Any]:
        if headers["Authorization"] != "Bearer meta-1":
            return 400, {"error": {"code": 190}}
        path, query = urlparse(url).path.removeprefix("/v27.0/"), parse_qs(urlparse(url).query)
        if path == "me/adaccounts":
            account = {"account_id": "55", "name": "Cuenta de Meta", "currency": "EUR"}
            return 200, {"data": [account]}
        if method == "POST":
            job = str(100 + len(self.jobs))
            self.jobs[job] = parse_qs(text)
            return 200, {"report_run_id": job}
        if path == "act_55/insights":
            between = json.loads(query["time_range"][0])
            total = len(days(between["since"], between["until"])) * 7.5
            return 200, {"data": [{"spend": str(total * (2 if self.lost_campaign else 1))}]}
        if "/insights" not in path:
            self.polls += 1
            if self.polls % 2:
                return 200, {"async_status": "Job Running", "async_percent_completion": 40}
            return 200, {"async_status": "Job Completed", "async_percent_completion": 100}
        form = self.jobs[path.split("/")[0]]
        between = json.loads(form["time_range"][0])
        dates = days(between["since"], between["until"])
        half = len(dates) // 2
        rows = [
            {
                "date_start": str(day), "campaign_name": "Ventas, otoño", "spend": "7.50",
                "account_currency": "EUR", "impressions": "100",
                **({"region": "Antioquia"} if "breakdowns" in form else {
                    "actions": [
                        {"action_type": "purchase", "value": "2"},
                        {"action_type": "omni_purchase", "value": "3"},
                    ],
                    "action_values": [{"action_type": "omni_purchase", "value": "90.5"}],
                }),
            }
            for day in dates
        ]  # fmt: skip
        if "after" in query:
            return 200, {"data": rows[half:], "paging": {"cursors": {"after": "z"}}}
        paging = {"cursors": {"after": "b"}, "next": "https://graph.facebook.com/?secreto"}
        return 200, {"data": rows[:half], "paging": paging}


@pytest.fixture
def platforms() -> Platforms:
    return Platforms()


@pytest.fixture
def connector(tmp_path: Path, platforms: Platforms) -> Connector:
    space = Workspace(tmp_path)
    space.create("Tienda inventada", "CO", "EUR")
    return Connector(space, platforms.web(), lambda: TODAY)


CLIENT = "tienda-inventada"
RETURN = "http://localhost:8420/connect/return"


def signed(address: str, **changes: str) -> dict[str, str]:
    query = dict(parse_qsl(urlparse(address).query))
    answer = {"code": "codigo", "shop": SHOP, "state": query["state"], "timestamp": "1"} | changes
    text = "&".join(f"{name}={answer[name]}" for name in sorted(answer))
    return answer | {"hmac": hmac.new(SECRET.encode(), text.encode(), hashlib.sha256).hexdigest()}


def connect_shop(connector: Connector, **options: Any) -> None:
    body = {"shop": "https://Tienda-Inventada.myshopify.com/admin", "client_id": "id"}
    connector.save_keys(CLIENT, "shopify", body | {"client_secret": SECRET})
    address = connector.login(CLIENT, "shopify", RETURN)
    assert address.startswith(f"https://{SHOP}/admin/oauth/authorize?")
    assert connector.finish(signed(address)) == (CLIENT, "shopify")
    connector.choose(CLIENT, "shopify", start=START, **options)


def connect_google(connector: Connector, **options: Any) -> None:
    keys = {"client_id": "id", "client_secret": "s"}
    connector.save_keys(CLIENT, "google_ads", keys)
    query = dict(parse_qsl(urlparse(connector.login(CLIENT, "google_ads", RETURN)).query))
    connector.finish({"code": "c", "state": query["state"]})
    assert [item["id"] for item in connector.accounts(CLIENT, "google_ads")] == ["77"]
    connector.choose(CLIENT, "google_ads", "77", START, **options)


def connect_meta(connector: Connector, **options: Any) -> None:
    connector.save_keys(CLIENT, "meta_ads", {"token": "meta-1"})
    connector.choose(CLIENT, "meta_ads", "55", START, **options)


def test_everything_from_the_permission_to_the_table(connector: Connector) -> None:
    connect_shop(connector, regions=True)
    connect_google(connector, regions=True)
    connect_meta(connector, regions=True)
    status = connector.refresh(CLIENT)
    for service in status["services"].values():
        assert service["ok"], service["messages"]
        assert service["messages"] == []

    form = connector.space.load(CLIENT)
    form.answers = {}
    dataset = connector.space.prepare(form)
    assert not dataset.has_errors, [issue.message for issue in dataset.issues]
    week = dataset.table.iloc[3]
    assert week["ventas"] == pytest.approx(700)
    assert week["ventas_nuevos"] == pytest.approx(700)
    assert week["clientes_nuevos"] == pytest.approx(21)
    assert week["beneficio_bruto"] == pytest.approx(420)
    assert week["promocion"] == pytest.approx(20.5 / 120.5)
    assert week["meta_ads_gasto"] == pytest.approx(52.5)
    assert week["meta_ads_valor"] == pytest.approx(90.5 * 7)
    # The brand campaigns were told apart from their names.
    assert week["google_marca_gasto"] == pytest.approx(36.75)
    assert week["google_generica_gasto"] == pytest.approx(36.75)
    zones = dataset.extras["zonas"].set_index(["fecha", "zona"])
    day = zones.loc[(zones.index[0][0], "antioquia")]
    assert day["meta_ads_gasto"] == pytest.approx(7.5)
    assert {"antioquia", "bogota", "sin_zona"} <= set(zones.index.get_level_values(1))
    # Up to yesterday: today is not over.
    assert zones.index.get_level_values(0).max().date() == TODAY - dt.timedelta(days=1)


def test_a_second_refresh_changes_nothing_if_the_platform_says_the_same(
    connector: Connector, platforms: Platforms
) -> None:
    connect_shop(connector)
    connector.refresh(CLIENT)
    before = connector.space.load(CLIENT)
    files = sorted((connector.space.raw / CLIENT).iterdir())
    platforms.time += 4000  # the key has ended, and Shopify gives another pair
    assert connector.refresh(CLIENT)["services"]["shopify"]["ok"]
    assert connector.space.load(CLIENT) == before
    assert sorted((connector.space.raw / CLIENT).iterdir()) == files
    platforms.time += 4000
    assert connector.refresh(CLIENT)["services"]["shopify"]["ok"]


def test_files_uploaded_by_hand_stay_unless_the_user_says_otherwise(connector: Connector) -> None:
    form = connector.space.load(CLIENT)
    own = b"fecha,ventas,tiktok_gasto\n2025-01-01,10.5,1\n2025-01-02,11.5,1\n"
    form.sales = connector.space.add_sales(CLIENT, "mis ventas.csv", own)
    connector.space.save(form)
    connect_shop(connector)
    messages = connector.refresh(CLIENT)["services"]["shopify"]["messages"]
    assert messages == ["Los datos de ventas que subiste a mano se han quedado como estaban"]
    kept = connector.space.load(CLIENT)
    assert kept.sales == form.sales
    assert "customers" in kept.extras
    connector.choose(CLIENT, "shopify", replace=True)
    connector.refresh(CLIENT)
    changed = connector.space.load(CLIENT).sales
    assert changed and changed.file != form.sales.file
    assert (connector.space.raw / CLIENT / form.sales.file).read_bytes() == own


def test_what_the_user_decided_about_the_columns_survives(
    connector: Connector, platforms: Platforms
) -> None:
    connect_shop(connector)
    connector.refresh(CLIENT)
    form = connector.space.load(CLIENT)
    assert form.sales
    for role in form.sales.columns:
        if role.kind in ("bruto", "descuento"):
            role.kind = "no"
    connector.space.save(form)
    connector.today = lambda: TODAY + dt.timedelta(days=1)
    connector.refresh(CLIENT)
    after = connector.space.load(CLIENT).sales
    assert after and after.file != form.sales.file
    assert after.columns == form.sales.columns


def test_only_an_answer_of_this_shop_and_only_once(connector: Connector) -> None:
    keys = {"shop": SHOP, "client_id": "id", "client_secret": SECRET}
    connector.save_keys(CLIENT, "shopify", keys)
    address = connector.login(CLIENT, "shopify", RETURN)
    with pytest.raises(LoginError, match="no viene de Shopify"):
        connector.finish(signed(address) | {"code": "otro"})
    with pytest.raises(LoginError, match="ya se usó"):
        connector.finish(signed(address))
    address = connector.login(CLIENT, "shopify", RETURN)
    with pytest.raises(LoginError, match="otra tienda"):
        connector.finish(signed(address, shop="otra.myshopify.com"))
    assert not connector.status(CLIENT)["services"]["shopify"]["allowed"]


def test_an_old_permission_request_is_forgotten(connector: Connector, platforms: Platforms) -> None:
    keys = {"shop": SHOP, "client_id": "id", "client_secret": SECRET}
    connector.save_keys(CLIENT, "shopify", keys)
    address = connector.login(CLIENT, "shopify", RETURN)
    platforms.time += 16 * 60
    with pytest.raises(LoginError, match="caducado"):
        connector.finish(signed(address))


def test_a_shop_of_the_same_organisation_needs_no_page(connector: Connector) -> None:
    keys = {"shop": SHOP, "client_id": "id", "client_secret": SECRET, "own": True}
    connector.save_keys(CLIENT, "shopify", keys)
    assert connector.status(CLIENT)["services"]["shopify"]["connected"]


@pytest.mark.parametrize("shop", ["", "tienda.com", "x.myshopify.com.malo.com", "a b", "@malo.com"])
def test_only_addresses_of_shopify(shop: str) -> None:
    with pytest.raises(ConnectError):
        shopify.shop_address(shop)


def test_withdrawn_permission_is_told_and_the_data_stay(
    connector: Connector, platforms: Platforms
) -> None:
    connect_shop(connector)
    connector.refresh(CLIENT)
    before = connector.space.load(CLIENT)
    platforms.time += 4000
    platforms.refresh_token = "otra"
    shop = connector.refresh(CLIENT)["services"]["shopify"]
    assert shop["ok"] is False
    assert "Conecta la tienda otra vez" in shop["messages"][0]
    assert connector.space.load(CLIENT) == before


def test_waits_when_the_platforms_ask_for_it(connector: Connector, platforms: Platforms) -> None:
    connect_shop(connector)
    connect_meta(connector)
    wait = {"extensions": {"code": "THROTTLED", "retryAfterSeconds": 7}}
    throttled = json.dumps({"data": {"shopifyqlQuery": None}, "errors": [wait]}).encode()
    platforms.fail["graphql.json"] = [(200, {}, throttled), (503, {}, b"no es json")]
    busy = json.dumps({"error": {"code": 4, "error_subcode": 1504022}}).encode()
    platforms.fail["act_55/insights"] = [(400, {}, busy)]
    status = connector.refresh(CLIENT)["services"]
    assert status["shopify"]["ok"] and status["meta_ads"]["ok"]
    assert {7, 1, 60} <= set(platforms.slept)


def test_one_report_that_fails_does_not_stop_the_rest(
    connector: Connector, platforms: Platforms
) -> None:
    connect_shop(connector)
    bad = {"data": {"shopifyqlQuery": {"parseErrors": ["no existe"], "tableData": None}}}
    normal = [platforms.shopify] * 1
    original = normal[0]

    def picky(url: str, headers: Mapping[str, str], text: str) -> tuple[int, Any]:
        return (200, bad) if "cost_of_goods" in text else original(url, headers, text)

    platforms.shopify = picky  # type: ignore[method-assign]
    shop = connector.refresh(CLIENT)["services"]["shopify"]
    assert shop["ok"] is False
    assert len(shop["messages"]) == 1 and "coste y beneficio" in shop["messages"][0]
    form = connector.space.load(CLIENT)
    assert form.sales and "customers" in form.extras and "profit" not in form.extras


def test_missing_campaigns_are_noticed(connector: Connector, platforms: Platforms) -> None:
    platforms.lost_campaign = True
    connect_google(connector)
    connect_meta(connector)
    services = connector.refresh(CLIENT)["services"]
    assert "campañas eliminadas" in services["meta_ads"]["messages"][0]
    form = connector.space.load(CLIENT)
    sales = "fecha,ventas\n" + "\n".join(f"{d},9.5" for d in days("2025-01-01", "2026-02-28"))
    form.sales = connector.space.add_sales(CLIENT, "v.csv", sales.encode())
    with pytest.raises(ValueError, match="el total de la cuenta es"):
        connector.space.prepare(form)


def test_days_before_the_shop_opened_are_not_zero_sales(
    connector: Connector, platforms: Platforms
) -> None:
    platforms.opened = dt.date(2025, 6, 1)
    connect_shop(connector)
    connector.refresh(CLIENT)
    form = connector.space.load(CLIENT)
    assert form.sales and form.sales.samples["day"] == "2025-06-01"


def test_keys_are_nowhere_but_in_their_place(
    connector: Connector, platforms: Platforms, tmp_path: Path
) -> None:
    connect_shop(connector)
    connect_meta(connector)
    status = json.dumps(connector.refresh(CLIENT))
    secrets = [SECRET, "meta-1", platforms.shop_token, platforms.refresh_token]
    for path in tmp_path.rglob("*"):
        if path.is_file() and path.parent.name != "claves":
            text = path.read_text(encoding="utf-8")
            assert not any(secret in text for secret in secrets), path
    assert not any(secret in status for secret in secrets)
    assert not any(secret in url for _, url, _, _ in platforms.calls for secret in secrets)
    folder = connector.space.configs / "_conexiones" / "claves"
    connector.disconnect(CLIENT, "shopify")
    connector.disconnect(CLIENT, "meta_ads", forget=True)
    assert [path.name for path in folder.iterdir()] == ["_agencia.pendiente"]


def test_keys_are_only_for_their_owner(tmp_path: Path) -> None:
    store = SecretStore(tmp_path / "claves")
    store.save("tienda", "shopify", {"a": "ñ"})
    assert store.load("tienda", "shopify") == {"a": "ñ"}
    assert store.load("otra", "shopify") == {}
    path = tmp_path / "claves" / "tienda.shopify"
    if sys.platform == "win32":
        assert b"\\u00f1" not in path.read_bytes()
    else:
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    path.write_bytes(b"roto")
    with pytest.raises(LoginError):
        store.load("tienda", "shopify")
    with pytest.raises(ValueError):
        store.load("../fuera", "shopify")


def test_only_encrypted_addresses() -> None:
    with pytest.raises(ConnectError):
        http.internet("GET", "http://example.com", {}, None)


@pytest.mark.parametrize(
    ("today", "first"),
    [(dt.date(2026, 12, 31), dt.date(2023, 11, 29)), (dt.date(2026, 1, 5), dt.date(2022, 12, 6))],
)
def test_meta_keeps_37_months(today: dt.date, first: dt.date) -> None:
    assert meta_ads.earliest(today) == first


def test_from_the_page(connector: Connector) -> None:
    from starlette.requests import Request
    from starlette.responses import JSONResponse

    async def known(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"error": str(error)}, 400)

    app = Starlette(routes=connection_routes(connector), exception_handlers={ValueError: known})
    web = TestClient(app, base_url="http://localhost", follow_redirects=False)
    base = f"/api/clients/{CLIENT}/connections"
    assert not web.get(base).json()["services"]["shopify"]["has_keys"]
    keys = {"shop": SHOP, "client_id": "id", "client_secret": SECRET}
    assert web.post(f"{base}/shopify/keys", json=keys).json()["services"]["shopify"]["has_keys"]
    address = web.post(f"{base}/shopify/login").json()["address"]
    sent = parse_qs(urlparse(address).query)["redirect_uri"]
    assert sent == ["http://localhost/connect/return"]
    assert web.get("/connect/return", params={"state": "<b>"}).status_code == 400
    answer = web.get("/connect/return", params=signed(address))
    assert (answer.status_code, answer.headers["location"]) == (303, f"/?conectado={CLIENT}")
    web.post(f"{base}/meta_ads/keys", json={"token": "meta-1"})
    assert web.get(f"{base}/meta_ads/accounts").json()["accounts"][0]["id"] == "55"
    chosen = web.put(f"{base}/meta_ads", json={"account": "55", "start": "2025-01-01"})
    assert chosen.json()["services"]["meta_ads"]["connected"]
    assert web.put(f"{base}/meta_ads", json={"start": "ayer"}).status_code == 400
    assert web.put(f"{base}/tiktok", json={}).status_code == 400
    assert web.post(f"{base}/refresh").status_code == 200
    for _ in range(400):
        if not (state := web.get(base).json())["running"]:
            break
        import time

        time.sleep(0.02)
    assert state["services"]["meta_ads"]["ok"]
    gone = web.request("DELETE", f"{base}/shopify").json()["services"]["shopify"]
    assert not gone["connected"]


def test_from_the_command_line(
    connector: Connector, platforms: Platforms, monkeypatch: pytest.MonkeyPatch
) -> None:
    from typer.testing import CliRunner

    from mmm.cli import app
    from mmm.connect import service

    connect_meta(connector)
    monkeypatch.setattr(service, "Web", platforms.web)
    result = CliRunner().invoke(app, ["sync", "--root", str(connector.space.root)])
    assert result.exit_code == 0, result.output
    assert f"{CLIENT}, Meta: actualizado" in result.output
