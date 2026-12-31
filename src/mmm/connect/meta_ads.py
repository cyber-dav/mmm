"""Spend and results of Meta Ads (Facebook and Instagram)."""

import datetime as dt
import json
import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlencode

from mmm.connect.http import TRIES, ConnectError, LoginError, Web, halves, to_csv, windows

NAME = "Meta"
API = "https://graph.facebook.com/v27.0"
# Meta keeps 37 months. One day less, so as not to depend on the hour.
MONTHS = 37
FIELDS = "campaign_name,account_currency,spend,impressions,inline_link_clicks"
# The same purchase appears under several names: only the first one found counts.
PURCHASES = ("omni_purchase", "purchase", "offsite_conversion.fb_pixel_purchase")
WAIT = 10
PATIENCE = 180
BUSY = {4, 17, 32, 613, 80000, 80003, 80004}
TOO_MUCH = 1487534


class _TooMuch(Exception):
    """The range has to be shorter."""


def _get(web: Web, token: str, path: str, query: Mapping[str, Any]) -> Any:
    return _send(web, token, "GET", f"{API}/{path}?{urlencode(query)}")


def _send(web: Web, token: str, method: str, url: str, form: Any = None) -> Any:
    headers = {"Authorization": f"Bearer {token}"}
    for attempt in range(TRIES):
        status, data = web.call(NAME, method, url, headers, form=form)
        error = data.get("error") if isinstance(data, dict) else None
        if status == 200 and not error:
            return data
        code, subcode = (error or {}).get("code"), (error or {}).get("error_subcode")
        if code == 190 or status == 401:
            raise LoginError("La clave de Meta ha caducado o se ha retirado. Pon una nueva")
        if subcode == TOO_MUCH:
            raise _TooMuch
        if code in BUSY or status == 429:
            web.sleep(60.0 * 2**attempt)
            continue
        if code in (10, 200, 294) or status == 403:
            raise ConnectError("Meta no deja leer esta cuenta. Revisa que la clave tenga ads_read")
        raise ConnectError(f"Meta no ha contestado (código {code or status})")
    raise ConnectError("Meta pide esperar. Prueba de nuevo dentro de una hora")


def _pages(web: Web, token: str, path: str, query: dict[str, Any]) -> list[Any]:
    rows: list[Any] = []
    while True:
        data = _get(web, token, path, query)
        rows += data.get("data", [])
        paging = data.get("paging") or {}
        after = (paging.get("cursors") or {}).get("after")
        # The address of the next page is not used because it carries the key.
        if not paging.get("next") or not after:
            return rows
        query = {**query, "after": after}


def accounts(web: Web, keys: Mapping[str, Any]) -> list[dict[str, str]]:
    """Advertising accounts that the key can read."""
    query = {"fields": "account_id,name,currency", "limit": 200}
    rows = _pages(web, keys["token"], "me/adaccounts", query)
    found = [
        {
            "id": str(row["account_id"]),
            "name": row.get("name") or str(row["account_id"]),
            "currency": row.get("currency", ""),
        }
        for row in rows
    ]
    return sorted(found, key=lambda item: item["name"].lower())


def earliest(today: dt.date) -> dt.date:
    """First day that Meta still keeps."""
    months = today.year * 12 + today.month - 1 - MONTHS
    return dt.date(months // 12, months % 12 + 1, min(today.day, 28)) + dt.timedelta(days=1)


def download(
    web: Web,
    keys: Mapping[str, Any],
    account: Mapping[str, str],
    start: dt.date,
    end: dt.date,
    by_region: bool = False,
    notes: list[str] | None = None,
) -> bytes | None:
    """Report by day and campaign as a CSV file, or nothing if there was no activity.

    What the user should know about the report is added to ``notes``.
    """
    if not re.fullmatch(r"\d+", account["id"]):
        raise ConnectError("El número de cuenta de Meta no es válido")
    pending = list(windows(start, end, 30 if by_region else 90))
    rows: list[Any] = []
    while pending:
        first, last = pending.pop(0)
        try:
            rows += _report(web, keys["token"], account["id"], first, last, by_region)
        except _TooMuch:
            if first == last:
                raise ConnectError("Meta no puede dar tantos datos de un solo día") from None
            pending[:0] = halves(first, last)
    if not by_region and notes is not None:
        notes += _missing(web, keys["token"], account["id"], start, end, rows)
    if not rows:
        return None
    lines = []
    for row in rows:
        place = [_region(row.get("region", ""))] if by_region else []
        # By region Meta does not give purchases, so an empty column would read as none.
        results = (
            [] if by_region else [_purchases(row, "actions"), _purchases(row, "action_values")]
        )
        lines.append(
            [
                row["date_start"],
                row["campaign_name"],
                *place,
                row.get("account_currency", account["currency"]),
                row.get("spend", 0),
                row.get("impressions", 0),
                row.get("inline_link_clicks", 0),
                *results,
            ]
        )
    lines.sort(key=lambda line: line[:3])
    header = ["Day", "Campaign name", *(["Region"] if by_region else []), "Currency"]
    header += ["Amount spent", "Impressions", "Link clicks"]
    return to_csv(
        header + ([] if by_region else ["Purchases", "Purchases conversion value"]), lines
    )


def _missing(
    web: Web, token: str, account: str, start: dt.date, end: dt.date, rows: list[Any]
) -> list[str]:
    """Compare with the total of the account, in case Meta leaves deleted campaigns out."""
    query = {
        "level": "account",
        "fields": "spend",
        "time_range": json.dumps({"since": str(start), "until": str(end)}),
    }
    total = sum(float(row["spend"]) for row in _pages(web, token, f"act_{account}/insights", query))
    found = sum(float(row.get("spend", 0)) for row in rows)
    if total <= 0 or abs(total - found) / total <= 0.005:
        return []
    return [
        f"Las campañas de Meta suman {found:.2f} y el total de la cuenta es {total:.2f}. "
        "Puede que falten campañas eliminadas"
    ]


def _report(
    web: Web, token: str, account: str, start: dt.date, end: dt.date, by_region: bool
) -> list[Any]:
    """Ask for a report, wait until Meta has made it and read it."""
    form = {
        "level": "campaign",
        "time_increment": "1",
        "time_range": json.dumps({"since": str(start), "until": str(end)}),
        "fields": FIELDS if by_region else f"{FIELDS},actions,action_values",
    }
    if by_region:
        form["breakdowns"] = "region"
    job = _send(web, token, "POST", f"{API}/act_{account}/insights", form).get("report_run_id")
    if not job:
        raise ConnectError("Meta no ha empezado a preparar el informe")
    for _ in range(PATIENCE):
        state = _get(web, token, str(job), {"fields": "async_status,async_percent_completion"})
        status = state.get("async_status")
        if status == "Job Completed" and int(state.get("async_percent_completion", 0)) == 100:
            return _pages(web, token, f"{job}/insights", {"limit": 500})
        if status in ("Job Failed", "Job Skipped"):
            raise _TooMuch  # Meta does not say why; a shorter range is what usually works
        web.sleep(WAIT)
    raise ConnectError("Meta tarda demasiado en preparar el informe. Prueba más tarde")


def _region(name: str) -> str:
    return "" if name.lower() == "unknown" else name


def _purchases(row: Mapping[str, Any], field: str) -> str:
    values = {item["action_type"]: item.get("value", "0") for item in row.get(field) or []}
    return next((str(values[name]) for name in PURCHASES if name in values), "0")
