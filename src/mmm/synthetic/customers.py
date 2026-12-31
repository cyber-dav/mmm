"""New and returning customers, and gross profit, for the synthetic shops."""

from dataclasses import dataclass, replace

import numpy as np

from mmm.ingest.schema import COST, COSTED, DATE, GROSS_PROFIT, NEW_CUSTOMERS, NEW_SALES, SALES
from mmm.synthetic.generator import ORDER_VALUE, SyntheticData

# Part of what each channel sells that comes from people who had never bought.
NEW_BY_CHANNEL = {
    "meta_ads": 0.7,
    "google_ads": 0.35,
    "google_generica": 0.5,
    "google_marca": 0.15,
    "youtube": 0.75,
    "tiktok": 0.8,
}
NEW_IN_BASE = 0.35
MARGIN = 0.55


@dataclass(frozen=True)
class CustomerTruth:
    """Shop with those columns, and the ROAS of each channel counting only new customers."""

    shop: SyntheticData
    roas: dict[str, float]


def with_customers(shop: SyntheticData) -> CustomerTruth:
    """Add sales to new customers and gross profit, which falls when there are discounts."""
    rng = np.random.default_rng([shop.seed, 12])
    media = [c.name for c in shop.channels]
    rest = shop.contributions.drop(columns=[DATE, *media]).sum(axis=1).to_numpy(dtype=float)
    new = NEW_IN_BASE * rest * rng.lognormal(0, 0.04, len(rest))
    for name in media:
        new = new + NEW_BY_CHANNEL[name] * shop.contributions[name].to_numpy(dtype=float)
    sales = shop.table[SALES].to_numpy(dtype=float)
    profit = sales * (1 - (1 - MARGIN) / (1 - shop.table["promocion"].to_numpy(dtype=float)))
    table = shop.table.assign(
        **{
            NEW_SALES: new,
            NEW_CUSTOMERS: (new / ORDER_VALUE).round(),
            COST: sales - profit,
            COSTED: sales,
            GROSS_PROFIT: profit,
        }
    )
    roas = {name: NEW_BY_CHANNEL[name] * shop.roas[name] for name in media}
    return CustomerTruth(replace(shop, table=table), roas)
