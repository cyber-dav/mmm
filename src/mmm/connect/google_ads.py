"""Spend and results of Google Ads."""

import base64
import datetime as dt
import hashlib
import re
import secrets
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlencode

from mmm.connect.http import ConnectError, LoginError, Web, to_csv

NAME = "Google Ads"
API = "https://googleads.googleapis.com/v26"
LOGIN = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/adwords"
METRICS = (
    "metrics.cost_micros, metrics.impressions, metrics.clicks, metrics.conversions, "
    "metrics.conversions_value"
)
HEADER = ("Cost", "Impr.", "Clicks", "Conversions", "Conv. value")


def login_address(keys: Mapping[str, Any], redirect: str) -> tuple[str, dict[str, Any]]:
    """Page where the user gives permission, and what must be remembered until it returns."""
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    query = {
        "client_id": keys["client_id"],
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": SCOPE,
        "state": state,
        "code_challenge": base64.urlsafe_b64encode(digest).decode().rstrip("="),
        "code_challenge_method": "S256",
        "access_type": "offline",
        "prompt": "consent",
    }
    return f"{LOGIN}?{urlencode(query)}", {"state": state, "verifier": verifier}


def exchange(
    web: Web, keys: dict[str, Any], code: str, pending: Mapping[str, Any]
) -> dict[str, Any]:
    """Keys that let the tool in, from the code that Google gives once."""
    new = _token(
        web,
        keys,
        {
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": pending["verifier"],
            "redirect_uri": pending["redirect"],
        },
    )
    if not new.get("refresh_token"):
        raise LoginError("Google no ha dado un permiso duradero. Empieza la conexión otra vez")
    return new


def fresh(web: Web, keys: dict[str, Any]) -> dict[str, Any]:
    """The same keys, renewed if they are about to end."""
    if keys.get("access_token") and web.now() < float(keys.get("expires", 0)) - 120:
        return keys
    if not keys.get("refresh_token"):
        raise LoginError("Falta el permiso de Google. Conéctalo otra vez")
    return _token(
        web, keys, {"grant_type": "refresh_token", "refresh_token": keys["refresh_token"]}
    )


def _token(web: Web, keys: dict[str, Any], form: dict[str, str]) -> dict[str, Any]:
    form = {"client_id": keys["client_id"], "client_secret": keys["client_secret"], **form}
    status, data = web.call(NAME, "POST", TOKEN, form=form)
    if status != 200 or not data.get("access_token"):
        raise LoginError(
            "El permiso de Google ha caducado o se ha retirado. Conéctalo otra vez. Si pasa "
            "cada 7 días, la aplicación de Google está en modo de prueba"
        )
    new = {**keys, "access_token": data["access_token"]}
    new["expires"] = web.now() + float(data.get("expires_in", 3600))
    if data.get("refresh_token"):
        new["refresh_token"] = data["refresh_token"]
    return new


def _search(web: Web, keys: Mapping[str, Any], account: str, login: str, query: str) -> list[Any]:
    if not re.fullmatch(r"\d+", account) or not re.fullmatch(r"\d+", login):
        raise ConnectError("El número de cuenta de Google Ads no es válido")
    headers = {"Authorization": f"Bearer {keys['access_token']}", "login-customer-id": login}
    rows: list[Any] = []
    page: str | None = None
    while True:
        body = {"query": query, **({"pageToken": page} if page else {})}
        status, data = web.call(
            NAME, "POST", f"{API}/customers/{account}/googleAds:search", headers, body
        )
        _check(status, data)
        rows += data.get("results", [])
        page = data.get("nextPageToken")
        if not page:
            return rows


def _check(status: int, data: Any) -> None:
    if status == 200:
        return
    if status == 401:
        raise LoginError("El permiso de Google ya no vale. Conéctalo otra vez")
    if status == 403:
        raise ConnectError(
            "Google no deja leer esta cuenta. Revisa que el usuario tenga acceso y que la API "
            "de Google Ads esté activada en el proyecto"
        )
    if status == 429:
        raise ConnectError("Se ha llegado al límite de consultas de Google Ads. Prueba mañana")
    error = data.get("error", {}) if isinstance(data, dict) else {}
    raise ConnectError(f"Google Ads no ha contestado: {error.get('status', status)}")


def accounts(web: Web, keys: Mapping[str, Any]) -> list[dict[str, str]]:
    """Accounts with campaigns that the user can read, also through manager accounts."""
    headers = {"Authorization": f"Bearer {keys['access_token']}"}
    status, data = web.call(NAME, "GET", f"{API}/customers:listAccessibleCustomers", headers)
    _check(status, data)
    found: dict[str, dict[str, str]] = {}
    refused = None
    for name in data.get("resourceNames", []):
        login = name.split("/")[-1]
        query = (
            "SELECT customer_client.id, customer_client.descriptive_name, "
            "customer_client.currency_code, customer_client.manager FROM customer_client "
            "WHERE customer_client.status = 'ENABLED'"
        )
        try:
            rows = _search(web, keys, login, login, query)
        except LoginError:
            raise
        except ConnectError as error:  # closed accounts are listed too
            refused = error
            continue
        for item in (row["customerClient"] for row in rows):
            if not item.get("manager"):
                number = str(item["id"])
                found.setdefault(
                    number,
                    {
                        "id": number,
                        "name": item.get("descriptiveName") or number,
                        "currency": item.get("currencyCode", ""),
                        "login": login,
                    },
                )
    if not found and refused:
        raise refused
    return sorted(found.values(), key=lambda item: item["name"].lower())


def download(
    web: Web,
    keys: Mapping[str, Any],
    account: Mapping[str, str],
    start: dt.date,
    end: dt.date,
    by_region: bool = False,
) -> bytes | None:
    """Report by day and campaign as a CSV file, or nothing if there was no activity."""
    reach = (keys, account["id"], account["login"])
    dates = f"segments.date BETWEEN '{start}' AND '{end}'"
    region = ", segments.geo_target_region" if by_region else ""
    rows = _search(
        web,
        *reach,
        f"SELECT segments.date, campaign.name{region}, {METRICS} "
        f"FROM {'user_location_view' if by_region else 'campaign'} WHERE {dates}",
    )
    if not rows:
        return None
    names = _regions(web, reach, rows) if by_region else {}
    lines = []
    for row in rows:
        segments = row["segments"]
        place = [names.get(segments.get("geoTargetRegion", ""), "")] if by_region else []
        line = [segments["date"], row["campaign"]["name"], *place, account["currency"]]
        lines.append([*line, *_amounts(row.get("metrics", {}))])
    lines.sort(key=lambda line: line[:3])
    if not by_region:
        # The same total that the reports of Google carry, to notice missing campaigns.
        total = _search(web, *reach, f"SELECT metrics.cost_micros FROM customer WHERE {dates}")
        cost = sum(_micros(row.get("metrics", {})) for row in total)
        lines.append(["Total: Account", "", account["currency"], cost, "", "", "", ""])
    place = ["Region"] if by_region else []
    return to_csv(["Day", "Campaign", *place, "Currency code", *HEADER], lines)


def _micros(metrics: Mapping[str, Any]) -> float:
    return int(metrics.get("costMicros", 0)) / 1e6


def _amounts(metrics: Mapping[str, Any]) -> list[Any]:
    rest = ("impressions", "clicks", "conversions", "conversionsValue")
    return [_micros(metrics), *(metrics.get(name, 0) for name in rest)]


def _regions(web: Web, reach: tuple[Any, str, str], rows: list[Any]) -> dict[str, str]:
    """Names of the regions, which the report gives as numbers."""
    codes = sorted({row["segments"].get("geoTargetRegion", "") for row in rows} - {""})
    names = {}
    for i in range(0, len(codes), 500):
        numbers = ", ".join(code.split("/")[-1] for code in codes[i : i + 500])
        query = (
            "SELECT geo_target_constant.resource_name, geo_target_constant.name "
            f"FROM geo_target_constant WHERE geo_target_constant.id IN ({numbers})"
        )
        for row in _search(web, *reach, query):
            place = row["geoTargetConstant"]
            names[place["resourceName"]] = place["name"]
    if lost := set(codes) - set(names):
        raise ConnectError(f"Google no ha dicho cómo se llaman {len(lost)} zonas")
    return names
