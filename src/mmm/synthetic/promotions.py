"""Synthetic shops where people hold back purchases before a promotion and after it."""

from dataclasses import replace

import numpy as np

from mmm.ingest.schema import SALES
from mmm.synthetic.generator import SyntheticData

# Part of what a promotion adds that comes from the week before and from the two after it.
WAIT = 0.15
REST = (0.2, 0.1)
PROMOTIONS = ("promocion", "black_friday")


def with_dips(shop: SyntheticData) -> SyntheticData:
    """Take away from the weeks around each promotion part of what it sells."""
    contributions = shop.contributions.copy()
    taken = np.zeros(len(contributions))
    for name in PROMOTIONS:
        extra = contributions[name].to_numpy(dtype=float)
        taken[:-1] += WAIT * extra[1:]
        for weeks, part in enumerate(REST, start=1):
            taken[weeks:] += part * extra[:-weeks]
    contributions["huecos_promocion"] = -taken
    table = shop.table.assign(**{SALES: shop.table[SALES] - taken})
    return replace(shop, table=table, contributions=contributions)
