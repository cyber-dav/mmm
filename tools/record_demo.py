"""Records the answers of the application for the online demo, with an invented shop.

    python tools/record_demo.py prepare FOLDER   # files and calculations, about 15 minutes
    python tools/record_demo.py save FOLDER      # tools/demo/data.json

Only synthetic data may ever go in here: the result is published.
"""

import base64
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from starlette.testclient import TestClient

from mmm.evaluation.checks import weak_channels
from mmm.runs import Run
from mmm.synthetic import generate
from mmm.web.app import create_app
from mmm.web.forms import MARKS, NOTES, TOPICS

OUT = Path(__file__).parent / "demo" / "data.json"
NAME = "Tienda inventada"
FILES = {"sales": "ventas.csv", "meta_ads": "meta.csv", "google_ads": "google.csv"}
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


def files() -> dict[str, bytes]:
    """Sales file and exports of the invented shop."""
    table, random = generate("base", 42).table.copy(), np.random.default_rng(1)
    size = len(table)
    table["Búsquedas de marca"] = (
        50 + 10 * np.sin(np.arange(size) / 6) + random.normal(0, 4, size)
    ).round()
    table["Falta de stock"] = np.where(random.random(size) < 0.1, 0.3, 0)
    keep = ["ventas", "youtube_gasto", "tiktok_gasto", "organico_visitas", "promocion"]
    sales = table[["fecha", *keep, "Búsquedas de marca", "Falta de stock"]].copy()
    sales[keep] = sales[keep].round(2)

    def export(column: str, first: str, second: str, share: tuple[float, float]) -> pd.DataFrame:
        rows = []
        for week, spend in zip(table["fecha"], table[column], strict=True):
            part = random.uniform(*share)
            for day in pd.date_range(week, periods=7):
                rows.append((day.date(), first, "EUR", round(spend / 7 * part, 2)))
                rows.append((day.date(), second, "EUR", round(spend / 7 * (1 - part), 2)))
        return pd.DataFrame(rows, columns=["Día", "Campaña", "Código de moneda", "Coste"])

    google = export("google_ads_gasto", "BRAND ES", "PMax SINMARCA", (0.2, 0.5))
    meta = export("meta_ads_gasto", "Captación", "Retargeting", (0.6, 0.8))
    meta = meta.drop(columns="Código de moneda")
    meta.columns = pd.Index(["Día", "Nombre de la campaña", "Importe gastado (EUR)"])
    tables = {"sales": sales, "meta_ads": meta, "google_ads": google}
    return {kind: table.to_csv(index=False).encode() for kind, table in tables.items()}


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
    """Run a quick calculation and a full one."""
    page = Page(folder)
    client = new(page, NAME)
    fill(page, client, files(), split=True)
    assert page.ask("POST", f"/{client}/check")["ok"]
    for quick in (True, False):
        page.ask("POST", f"/{client}/job", json={"quick": quick})
        while (job := page.ask("GET", f"/{client}")["job"])["state"] == "running":
            time.sleep(3)
        assert job["state"] == "done", job
        print(job, flush=True)


def save(folder: Path) -> None:
    """Record every answer that the demo needs."""
    page = Page(folder)
    client = page.ask("GET")[0]["client"]
    state = page.ask("GET", f"/{client}")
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
        path = f"/{client}/runs/{item['id']}"
        report = page.web.get(f"/api/clients{path}/report").text
        runs["quick" if item["draft"] else "full"] = item | {
            "report": report,
            "budget": page.ask("GET", f"{path}/budget"),
        }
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
