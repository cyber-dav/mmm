"""What the optional files add to an analysis: customers, profit, promotions and total budget."""

import json
from typing import Any

import pandas as pd

from mmm.ingest.join import SALES_CHANNELS
from mmm.ingest.schema import (
    CLICKS,
    DATE,
    GROSS_PROFIT,
    NEW_SALES,
    RETURNING_SALES,
    SALES,
    SEO,
    SEO_BRAND,
    SEO_GENERIC,
)
from mmm.models.pymc_marketing_model import PyMCMarketingMMM
from mmm.optimization.margins import channel_profit, observed_margin
from mmm.pipeline import total_run
from mmm.reporting.email import email_facts
from mmm.reporting.formats import channel_name
from mmm.runs import CUSTOMERS, ZONE_PANEL, Run

# Places of sale shown by themselves; the rest go together.
MOST = 5


def shop_facts(run: Run, model: PyMCMarketingMMM) -> dict[str, Any]:
    """Everything that is only there when the client gave the data for it, or None."""
    dataset, config = run.dataset(), run.config()
    table = dataset.table
    found = observed_margin(table)
    # A margin that the client gave already leaves out shipping and payment fees.
    margin = config.margin or (found.by_period if found and found.reliable else None)
    total = total_run(run)
    return {
        "mix": _monthly(
            table, {"nuevos": NEW_SALES, "recurrentes": RETURNING_SALES, "beneficio": GROSS_PROFIT}
        ),
        "places": _places(dataset.extras.get(SALES_CHANNELS)),
        "observed": {"margin": found.margin, "covered": found.covered, "reliable": found.reliable}
        if found
        else None,
        "profit": channel_profit(model, margin).to_dict("records") if margin is not None else None,
        "customers": _customers(run),
        "promotions": _promotions(run),
        "email": email_facts(run, model),
        "searches": _monthly(
            table,
            {
                name: f"{column}_{CLICKS}"
                for name, column in (("todo", SEO), ("marca", SEO_BRAND), ("resto", SEO_GENERIC))
            },
        ),
        "zones": run.read_json(ZONE_PANEL) if (run.folder / ZONE_PANEL).is_file() else None,
        "budget": total.to_dict() if total else None,
    }


def _monthly(table: pd.DataFrame, wanted: dict[str, str]) -> list[dict[str, Any]]:
    """Known amounts of each month. A month counts only if all its periods are known."""
    present = {name: column for name, column in wanted.items() if column in table}
    if not any(bool(table[column].notna().any()) for column in present.values()):
        return []
    months = pd.to_datetime(table[DATE]).dt.strftime("%Y-%m")
    out = []
    for month, rows in table.groupby(months):
        amounts = {
            name: round(float(rows[column].sum())) if rows[column].notna().all() else None
            for name, column in present.items()
        }
        # Whatever is not new is from people who had already bought.
        new = amounts.get("nuevos")
        if new is not None and amounts.get("recurrentes") is None:
            amounts["recurrentes"] = round(float(rows[SALES].sum())) - new
        out.append({"month": str(month), "sales": round(float(rows[SALES].sum()))} | amounts)
    return out


def _places(sales: pd.DataFrame | None) -> list[dict[str, Any]]:
    """Sales of each place of sale, from the largest to the smallest."""
    if sales is None or sales.empty:
        return []
    totals = sales.groupby("canal_venta")[SALES].sum().sort_values(ascending=False)
    rows: list[dict[str, Any]] = [
        {"name": str(name), "sales": round(float(value))} for name, value in totals.items()
    ]
    rest = sum(row["sales"] for row in rows[MOST:])
    return [*rows[:MOST], *([{"name": "Otros", "sales": rest}] if rest else [])]


def _customers(run: Run) -> dict[str, Any] | None:
    """Second calculation, counting only new customers."""
    if not (run.folder / CUSTOMERS).is_file():
        return None
    return dict(run.read_json(CUSTOMERS))


def _promotions(run: Run) -> list[dict[str, Any]]:
    found = run.read_table("promotions.csv")
    if found is None:
        return []
    names = [channel_name(str(name)) for name in found["promocion"]]
    rows: list[dict[str, Any]] = json.loads(found.to_json(orient="records"))
    return [row | {"name": name} for row, name in zip(rows, names, strict=True)]
