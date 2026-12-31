"""Sales of a Shopify shop, through the same query language as its reports."""

import datetime as dt
import hashlib
import hmac
import re
import secrets
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlencode

from mmm.connect.http import TRIES, ConnectError, LoginError, Web, halves, to_csv, windows

NAME = "Shopify"
VERSION = "2026-10"
# Shopify asks for the customer ones to run any query of its reports, even without names.
SCOPES = "read_reports,read_customers"
# What a query returns when the limit is not respected.
CAP = 1000
LIMIT = 10000
SHOP = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9\-]*\.myshopify\.com")
QUERY = """query Report($query: String!) {
  shopifyqlQuery(query: $query) {
    parseErrors
    tableData { columns { name } rows }
  }
}"""
# Kind of file, metrics, dimension, and days asked for at once.
REPORTS: dict[str, tuple[tuple[str, ...], str | None, int]] = {
    "sales": (("gross_sales", "discounts", "net_sales", "orders"), None, 365),
    "customers": (("net_sales", "new_customers"), "new_or_returning_customer", 180),
    "profit": (("cost_of_goods_sold", "net_sales_with_cost_recorded", "gross_profit"), None, 365),
    "regions": (("net_sales", "orders"), "shipping_region", 30),
    "sales_channels": (("net_sales",), "sales_channel", 90),
}


def shop_address(text: str) -> str:
    """Address of the shop, from whatever the user wrote."""
    plain = re.sub(r"^https?://", "", text.strip().lower()).split("/")[0]
    if plain and "." not in plain:
        plain += ".myshopify.com"
    if not SHOP.fullmatch(plain):
        raise ConnectError(
            "Escribe la dirección interna de la tienda, la que termina en .myshopify.com"
        )
    return plain


def login_address(keys: dict[str, Any], redirect: str) -> tuple[str, dict[str, Any]]:
    """Page where the shop gives permission, and what must be remembered until it returns."""
    state = secrets.token_urlsafe(24)
    query = {
        "client_id": keys["client_id"],
        "scope": SCOPES,
        "redirect_uri": redirect,
        "state": state,
    }
    address = f"https://{keys['shop']}/admin/oauth/authorize?{urlencode(query)}"
    return address, {"state": state}


def check_return(keys: Mapping[str, Any], answer: Mapping[str, str]) -> None:
    """Make sure that the answer comes from Shopify and from this shop."""
    rest = "&".join(f"{name}={answer[name]}" for name in sorted(answer) if name != "hmac")
    expected = hmac.new(str(keys["client_secret"]).encode(), rest.encode(), hashlib.sha256)
    if not hmac.compare_digest(expected.hexdigest().encode(), answer.get("hmac", "").encode()):
        raise LoginError("La respuesta no viene de Shopify. Empieza la conexión otra vez")
    if answer.get("shop") != keys["shop"]:
        raise LoginError("El permiso es de otra tienda. Empieza la conexión otra vez")


def exchange(web: Web, keys: dict[str, Any], code: str) -> dict[str, Any]:
    """Keys that let the tool in, from the code that Shopify gives once."""
    return _token(web, keys, {"code": code, "expiring": "1"})


def fresh(web: Web, keys: dict[str, Any]) -> dict[str, Any]:
    """The same keys, renewed if they are about to end. They must be saved before using them."""
    if keys.get("access_token") and web.now() < float(keys.get("expires", 0)) - 120:
        return keys
    if keys.get("own"):  # the shop and the application belong to the same organisation
        return _token(web, keys, {"grant_type": "client_credentials"})
    if not keys.get("refresh_token"):
        raise LoginError("Falta el permiso de la tienda. Conéctala otra vez")
    return _token(
        web, keys, {"grant_type": "refresh_token", "refresh_token": keys["refresh_token"]}
    )


def _token(web: Web, keys: dict[str, Any], form: dict[str, str]) -> dict[str, Any]:
    form = {"client_id": keys["client_id"], "client_secret": keys["client_secret"], **form}
    address = f"https://{keys['shop']}/admin/oauth/access_token"
    status, data = web.call(NAME, "POST", address, form=form)
    if status != 200 or not data.get("access_token"):
        raise LoginError(
            "Shopify no ha dado permiso: puede haber caducado, o la clave no es correcta. "
            "Conecta la tienda otra vez"
        )
    new = {**keys, "access_token": data["access_token"]}
    new["expires"] = web.now() + float(data.get("expires_in", 10**9))
    if data.get("refresh_token"):
        new["refresh_token"] = data["refresh_token"]
    return new


def run_query(web: Web, keys: Mapping[str, Any], query: str) -> list[dict[str, Any]] | None:
    """Rows of a query, or nothing if there are too many to be delivered."""
    address = f"https://{keys['shop']}/admin/api/{VERSION}/graphql.json"
    headers = {"X-Shopify-Access-Token": str(keys["access_token"])}
    body = {"query": QUERY, "variables": {"query": query}}
    for _ in range(TRIES):
        status, data = web.call(NAME, "POST", address, headers, body)
        if status == 401:
            raise LoginError("La tienda ha retirado el permiso. Conéctala otra vez")
        errors = data.get("errors") or []
        if isinstance(errors, str):  # Shopify does it when it rejects the whole request
            raise ConnectError(f"Shopify no ha aceptado la petición (código {status})")
        code, details = _problem(errors)
        if status == 429 or code == "THROTTLED":
            web.sleep(min(float(details.get("retryAfterSeconds") or 10), 120))
            continue
        if code == "RESPONSE_TOO_LARGE":
            return None
        if code == "ACCESS_DENIED":
            raise ConnectError(
                "La aplicación de Shopify no tiene permiso para leer informes. Revisa que "
                "tenga read_reports y el acceso a datos protegidos de clientes de nivel 2"
            )
        result = (data.get("data") or {}).get("shopifyqlQuery")
        if errors or status != 200 or result is None:
            raise ConnectError(f"Shopify no ha podido contestar (código {status})")
        if result.get("parseErrors"):
            raise ConnectError(f"Shopify no admite esta consulta: {result['parseErrors'][0]}")
        table = result.get("tableData") or {"columns": [], "rows": []}
        names = [column["name"] for column in table["columns"]]
        return [
            row if isinstance(row, dict) else dict(zip(names, row, strict=True))
            for row in table["rows"]
        ]
    raise ConnectError("Shopify pide esperar. Prueba de nuevo dentro de un rato")


def _problem(errors: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    details = [error.get("extensions") or {} for error in errors]
    return (str(details[0].get("code", "")), details[0]) if details else ("", {})


def download(
    web: Web, keys: Mapping[str, Any], report: str, start: dt.date, end: dt.date
) -> bytes | None:
    """One report by day as a CSV file, or nothing if the shop has no data for it."""
    metrics, dimension, days = REPORTS[report]
    pending = list(windows(start, end, days))
    rows: list[dict[str, Any]] = []
    while pending:
        first, last = pending.pop(0)
        by = f"GROUP BY day, {dimension}" if dimension else "TIMESERIES day"
        found = run_query(
            web,
            keys,
            f"FROM sales SHOW {', '.join(metrics)} {by} SINCE {first} UNTIL {last} "
            f"ORDER BY day ASC LIMIT {LIMIT}",
        )
        # Exactly the limit means that some rows were probably left out.
        if found is None or len(found) in (CAP, LIMIT):
            if first == last:
                raise ConnectError(f"Hay demasiadas filas en un solo día ({first:%d/%m/%Y})")
            pending[:0] = halves(first, last)
            continue
        rows += found
    columns = ["day", *([dimension] if dimension else []), *metrics]
    if rows and (missing := [name for name in columns if name not in rows[0]]):
        raise ConnectError(f"Shopify no ha enviado la columna {missing[0]}")
    lines = [[_text(row[name]) for name in columns] for row in rows if row.get("day")]
    for line in lines:
        line[0] = line[0][:10]
    # Before the shop opened there is nothing to learn.
    amounts = len(columns) - len(metrics)
    opened = min((line[0] for line in lines if any(map(_amount, line[amounts:]))), default=None)
    if opened is None:
        return None
    return to_csv(columns, [line for line in lines if line[0] >= opened])


def _text(value: Any) -> str:
    if isinstance(value, dict):  # amounts may come with their currency
        value = value.get("amount", "")
    return "" if value is None else str(value)


def _amount(text: str) -> bool:
    try:
        return float(text or 0) != 0
    except ValueError as error:
        raise ConnectError("Shopify ha enviado una cantidad que no se entiende") from error
