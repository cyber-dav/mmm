"""Records the answers of the application for the online demo, with an invented shop.

    python tools/record_demo.py prepare FOLDER   # files and calculations, about 15 minutes
    python tools/record_demo.py save FOLDER      # tools/demo/data.json

Only synthetic data may ever go in here: the result is published.
"""

import base64
import datetime as dt
import json
import sys
import time
from itertools import combinations
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from starlette.testclient import TestClient

from mmm.evaluation.checks import weak_channels
from mmm.runs import Run
from mmm.synthetic import generate
from mmm.synthetic.customers import with_customers
from mmm.web.app import create_app
from mmm.web.forms import MARKS, NOTES, TOPICS

sys.path.insert(0, str(Path(__file__).parent))
from demo_zones import TEST, zone_files

OUT = Path(__file__).parent / "demo" / "data.json"
NAME = "Tienda inventada"
FILES = {
    "sales": "ventas.csv",
    "meta_ads": "meta.csv",
    "google_ads": "google.csv",
    "extra-customers": "clientes.csv",
    "extra-profit": "costes.csv",
    "extra-sales_channels": "canales de venta.csv",
    "extra-regions": "ventas por provincia.csv",
    "extra-region_spend": "gasto por provincia.csv",
    "extra-emails": "campañas de email.csv",
    "extra-search": "search console.csv",
    "extra-search_brand": "search console marca.csv",
}
DATES = [
    {
        "name": "Aniversario",
        "periods": [
            {"start": "2024-05-06", "end": "2024-05-12"},
            {"start": "2025-05-05", "end": "2025-05-11"},
        ],
    }
]

# Nothing left to ask, so the recorded calculation has no extra factors.
ANSWERS = {
    question: {"value": "si" if question in ("devoluciones", "paises") else "no"}
    for question in TOPICS
}


# Weeks that arrive after the calculation, while a plan is being carried out.
LATER = 6
PLAN = "Menos TikTok"


# Sales that each email sent brings, and days that Search Console keeps.
PER_EMAIL = 0.2
SEARCH_DAYS = 480


def free_channels(table: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Campaigns by email, which add their sales to the table, and free searches in Google."""
    random = np.random.default_rng(7)
    weeks = pd.to_datetime(table["fecha"])
    sends = [
        (week + pd.Timedelta(days=int(day)), int(random.integers(14000, 21000)))
        for week in weeks
        for day in sorted(random.choice(7, random.integers(0, 4), replace=False))
    ]
    emails = pd.DataFrame(sends, columns=["fecha", "correos"])
    emails["ingresos"] = (emails["correos"] * random.uniform(0.25, 0.4, len(emails))).round(2)
    week = emails["fecha"] - pd.to_timedelta(emails["fecha"].dt.day_of_week, unit="D")
    sent = emails["correos"].groupby(week).sum().reindex(weeks).fillna(0).to_numpy()
    factor = 1 + PER_EMAIL * sent / table["ventas"]
    for column in ("ventas", "ventas_con_coste", "beneficio_bruto"):
        table[column] *= factor
    days = pd.date_range(end=weeks.iloc[-1] + pd.Timedelta(days=6), periods=SEARCH_DAYS)
    season = 1 + 0.2 * np.sin(np.arange(SEARCH_DAYS) / 58)
    brand = (120 * season * random.normal(1, 0.1, SEARCH_DAYS)).round().astype(int)
    rest = (190 * season**2 * random.normal(1, 0.12, SEARCH_DAYS)).round().astype(int)
    searches = {
        name: pd.DataFrame({"Fecha": days, "Clics": clicks, "Impresiones": clicks * shown})
        for name, clicks, shown in (("search", brand + rest, 24), ("search_brand", brand, 5))
    }
    return {"emails": emails, **searches}


def files(last: int | None = None, plan: dict[str, float] | None = None) -> dict[str, bytes]:
    """Files of the invented shop.

    Args:
        last: Weeks to include. All if None.
        plan: Weekly spend of some channels in the later weeks, with what sales would change.
    """
    shop = with_customers(generate("base", 42))
    table, random = shop.shop.table.copy(), np.random.default_rng(1)
    size = len(table)
    free = free_channels(table)
    if plan:
        after = table.index >= size - LATER
        truth = generate("base", 42).marginal_roas
        for name, amount in plan.items():
            new = amount * random.normal(1, 0.03, LATER)
            old = table.loc[after, f"{name}_gasto"]
            factor = 1 + truth[name] * (new - old) / table.loc[after, "ventas"]
            for column in ("ventas", "ventas_nuevos", "ventas_con_coste", "beneficio_bruto"):
                table.loc[after, column] *= factor
            table.loc[after, f"{name}_gasto"] = new
    table["Búsquedas de marca"] = (
        50 + 10 * np.sin(np.arange(size) / 6) + random.normal(0, 4, size)
    ).round()
    table["Falta de stock"] = np.where(random.random(size) < 0.1, 0.3, 0)
    keep = ["ventas", "youtube_gasto", "tiktok_gasto", "organico_visitas", "promocion"]

    def export(column: str, first: str, second: str, share: tuple[float, float]) -> pd.DataFrame:
        rows = []
        for week, spend in zip(table["fecha"], table[column], strict=True):
            part = random.uniform(*share)
            for day in pd.date_range(week, periods=7):
                rows.append((day.date(), first, "EUR", round(spend / 7 * part, 2)))
                rows.append((day.date(), second, "EUR", round(spend / 7 * (1 - part), 2)))
        return pd.DataFrame(rows, columns=["Día", "Campaña", "Código de moneda", "Coste"])

    sales = table[["fecha", *keep, "Búsquedas de marca", "Falta de stock"]].copy()
    sales[keep] = sales[keep].round(2)
    google = export("google_ads_gasto", "BRAND ES", "PMax SINMARCA", (0.2, 0.5))
    meta = export("meta_ads_gasto", "Captación", "Retargeting", (0.6, 0.8))
    meta = meta.drop(columns="Código de moneda")
    meta.columns = pd.Index(["Día", "Nombre de la campaña", "Importe gastado (EUR)"])
    new = table["ventas_nuevos"].round(2)
    customers = pd.DataFrame(
        {
            "fecha": table["fecha"],
            "ventas_nuevos": new,
            "ventas_recurrentes": (table["ventas"] - new).round(2),
            "clientes_nuevos": table["clientes_nuevos"].astype(int),
        }
    )
    profit = table[["fecha", "ventas_con_coste", "beneficio_bruto"]].round(2)
    places = pd.concat(
        pd.DataFrame(
            {"fecha": table["fecha"], "canal_venta": name, "ventas": (table["ventas"] * part)}
        ).round(2)
        for name, part in (("Tienda online", 0.82), ("Tienda física", 0.13), ("Marketplace", 0.05))
    )
    tables = {
        "sales": sales,
        "meta_ads": meta,
        "google_ads": google,
        "extra-customers": customers,
        "extra-profit": profit,
        "extra-sales_channels": places,
        **{f"extra-{kind}": content for kind, content in free.items()},
    }
    if last is not None:
        end = table["fecha"].iloc[last - 1] + pd.Timedelta(days=6)
        for kind, content in tables.items():
            dates = pd.to_datetime(content[content.columns[0]])
            tables[kind] = content[dates <= end]
    out = {kind: content.to_csv(index=False).encode() for kind, content in tables.items()}
    if last is None:
        out |= {f"extra-{kind}": content for kind, content in zone_files().items()}
    return out


class Page:
    """Requests that the page would make."""

    def __init__(self, folder: Path) -> None:
        """Open the application on a folder."""
        self.web = TestClient(
            create_app(folder), base_url="http://localhost", headers={"x-mmm": "1"}
        )

    def ask(self, method: str, path: str = "", **more: Any) -> Any:
        """Answer to a request, including the errors that the user would read."""
        return self.web.request(method, f"/api/clients{path}", **more).json()


def fill(page: Page, client: str, content: dict[str, bytes], split: bool) -> Any:
    """Upload some files, leave Google whole if asked, and add the commercial date."""
    path = f"/{client}"
    for kind, data in content.items():
        state = page.ask("POST", f"{path}/files/{kind}", files={"file": (FILES[kind], data)})
    form = state["form"]
    if not split and "google_ads" in form["sources"]:
        form["sources"]["google_ads"]["rules"] = []
    form["answers"] = ANSWERS
    form["margin"] = 0.4
    form["commercial_dates"] = DATES
    return page.ask("PUT", path, json=form)


def new(page: Page, name: str) -> str:
    """Create a client."""
    body = {"name": name, "country": "ES", "currency": "EUR"}
    return str(page.ask("POST", json=body)["form"]["client"])


def prepare(folder: Path) -> None:
    """Calculate with what was known, decide a plan and load the weeks that came later."""
    page = Page(folder)
    client = new(page, NAME)
    path = f"/{client}"
    size = len(generate("base", 42).table)
    fill(page, client, files(size - LATER), split=True)
    checked = page.ask("POST", f"{path}/check")
    assert checked.get("ok"), checked
    for quick in (True, False):
        page.ask("POST", f"{path}/job", json={"quick": quick})
        while (job := page.ask("GET", path)["job"])["state"] == "running":
            time.sleep(3)
        assert job["state"] == "done", job
        print(job, flush=True)
    follow(page, client)


def follow(page: Page, client: str) -> None:
    """Start the recommended plan, load the newest data and measure a test by zone."""
    path = f"/{client}"
    run = next(item["id"] for item in page.ask("GET", path)["runs"] if not item["draft"])
    data = page.ask("GET", f"{path}/runs/{run}/results")
    plan = {c["channel"]: c["advice"]["step"] for c in data["channels"]}
    start = pd.Timestamp(data["dates"][-1]) + pd.Timedelta(weeks=1)
    for old in page.ask("GET", f"{path}/plans"):
        page.ask("DELETE", f"{path}/plans/{old['id']}")
    kept = page.ask("POST", f"{path}/plans", json={"run": run, "name": PLAN, "plan": plan})
    page.ask("PUT", f"{path}/plans/{kept[0]['id']}", json={"start": str(start.date())})
    whole = plan | {"google_ads": plan["google_generica"] + plan["google_marca"]}
    names = ("youtube", "tiktok", "meta_ads", "google_ads")
    newest = files(plan={name: whole[name] for name in names})
    fill(page, client, newest, split=True)
    checked = page.ask("POST", f"{path}/check")
    assert checked.get("ok"), checked
    print([issue["message"] for issue in checked["issues"]])
    print(page.ask("GET", f"{path}/plans/{kept[0]['id']}/progress")["state"])
    for old in page.ask("GET", f"{path}/zones")["tests"]:
        page.ask("DELETE", f"{path}/zones/tests/{old['id']}")
    test = page.ask("POST", f"{path}/zones/tests", json=TEST)["tests"][0]["id"]
    print(page.ask("POST", f"{path}/zones/tests/{test}/measure")["tests"][0]["result"]["roas"])


def periods(page: Page, address: str) -> dict[str, list[int]]:
    """Sales by origin of every stretch of months, as plain numbers to take less room."""
    months = [item["month"] for item in page.ask("GET", f"{address}/results")["months"]]
    out = {}
    ends = ("mid", "low", "high")
    for i, first in enumerate(months):
        for last in months[i:]:
            end = (pd.Period(last) + 1).start_time - pd.Timedelta(days=1)
            found = page.ask("GET", f"{address}/period/{first}-01/{end:%Y-%m-%d}")
            out[f"{first} {last}"] = [
                found["sales"],
                *(int(found[key][x]) for key in ("base", "ads") for x in ends),
                *(int(c[x]) for c in found["channels"].values() for x in (*ends, "spend")),
            ]
    return out


def calendars(page: Page, path: str) -> dict[str, Any]:
    """Calendar of fortnights for every choice of channels, from the day after the data."""
    shown = page.ask("GET", f"{path}/calendar")
    first = str(dt.date.fromisoformat(shown["last"]) + dt.timedelta(days=1))
    names = list(shown["names"])
    plans = {}
    for size in range(len(names)):
        for away in combinations(names, size):
            body = {"excluded": list(away), "from": first}
            plans[" ".join(sorted(away))] = page.ask("POST", f"{path}/calendar/propose", json=body)
    return {"shown": shown | {"today": first}, "plans": plans}


def save(folder: Path) -> None:
    """Record every answer that the demo needs."""
    page = Page(folder)
    client = page.ask("GET")[0]["client"]
    path = f"/{client}"
    state = page.ask("GET", path)
    content = files()
    checks = {}
    for i, (meta, google) in enumerate(
        (meta, google) for meta in (False, True) for google in ("", "whole", "split")
    ):
        kinds = ["sales", *["meta_ads"] * meta, *["google_ads"] * bool(google)]
        other = Page(folder / "checks")
        trial = new(other, f"trial {time.time_ns()} {i}")
        fill(other, trial, {kind: content[kind] for kind in kinds}, google == "split")
        checks[f"{'meta' if meta else ''}-{google}"] = other.ask("POST", f"/{trial}/check")
    # Suggested rules come only while there are none.
    whole = new(other, f"trial {time.time_ns()}")
    suggested = fill(other, whole, content, split=False)["suggested"]

    runs = {}
    for item in state["runs"]:
        address = f"{path}/runs/{item['id']}"
        web = f"/api/clients{address}"
        runs["quick" if item["draft"] else "full"] = item | {
            "report": page.web.get(f"{web}/report").text,
            "budget": page.ask("GET", f"{address}/budget"),
            "results": page.ask("GET", f"{address}/results"),
            "tables": base64.b64encode(page.web.get(f"{web}/tables").content).decode(),
            "periods": periods(page, address),
        }
    zones = page.ask("GET", f"{path}/zones")
    proposals = {
        f"{channel} {design}": page.ask(
            "POST",
            f"{path}/zones/propose",
            json={"channel": channel, "design": design, "run": runs["full"]["id"]},
        )
        for channel in zones["names"]
        for design in ("apagar", "subir_y_bajar")
    }
    plans = page.ask("GET", f"{path}/plans")
    model = Run(folder / "runs" / client / runs["full"]["id"]).model()
    draws = model._parameters()
    curve = np.stack([draws[name] for name in ("kappa", "slope", "beta")]).astype("<f4")
    usual = model.training_spend().tail(13).mean()
    data = {
        "form": state["form"],
        "suggested": suggested,
        "notes": [[question, value, text] for (question, value), text in NOTES.items()],
        "topics": TOPICS,
        "marks": {question: label for question, (_, label) in MARKS.items()},
        "checks": checks,
        "runs": runs,
        "zones": zones,
        "proposals": proposals,
        "plans": plans,
        "calendar": calendars(page, path),
        "progress": page.ask("GET", f"{path}/plans/{plans[0]['id']}/progress"),
        "summary": page.ask("GET")[0]["summary"],
        "extra_kinds": state["extra_kinds"],
        "curve": {
            "channels": model.channels,
            "usual": usual.tolist(),
            "highest": model.training_spend().max().tolist(),
            "weak": weak_channels(model),
            "scale": model._sales_scale(),
            "draws": base64.b64encode(curve.tobytes()).decode(),
        },
    }
    OUT.parent.mkdir(exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    OUT.write_text(text, encoding="utf-8")
    print(f"{OUT}: {len(text) // 1000} KB")


if __name__ == "__main__":
    {"prepare": prepare, "save": save}[sys.argv[1]](Path(sys.argv[2]))
