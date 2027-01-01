"""How much the campaigns by email sell, read from the usual fit.

They are one more factor of the model and have no ROAS, since their cost is not known.
Automatic emails are left out: they follow visits and sales instead of causing them.
"""

from typing import Any

import numpy as np
import pandas as pd

from mmm.ingest.schema import EMAIL_VALUE, EMAILS, SALES
from mmm.models.base import LEVEL, BaseMMM, interval

# Part of the ups and downs of the emails that the promotions and the calendar already
# explain. Above it, nobody can tell which of them sold.
MAX_EXPLAINED = 0.7


def email_reading(
    model: BaseMMM, table: pd.DataFrame, level: float = LEVEL
) -> dict[str, Any] | None:
    """Sales of the campaigns in the whole period. None if the model does not know them.

    Returns:
        ``ventas`` and ``porcentaje`` of all the sales with their ranges, ``atribuidas``
        (what the email tool claims, None if unknown), and ``fiable``, false if nearly all the
        emails coincide with promotions or campaigns.
    """
    draws = model.control_draws().get(EMAILS)
    if draws is None:
        return None
    sent = table[EMAILS].to_numpy(dtype=float)
    mean, low, high = interval(draws * float(sent.sum() / sent.max()), level)
    sales = float(table[SALES].sum())
    claimed = table.get(EMAIL_VALUE)
    return {
        "ventas": mean,
        "ventas_minimo": low,
        "ventas_maximo": high,
        "porcentaje": mean / sales,
        "porcentaje_minimo": low / sales,
        "porcentaje_maximo": high / sales,
        "atribuidas": None if claimed is None or claimed.isna().any() else float(claimed.sum()),
        "fiable": _explained(table, sent) < MAX_EXPLAINED,
    }


def _explained(table: pd.DataFrame, sent: np.ndarray) -> float:
    """Part of the variation of the emails shared with promotions and special dates."""
    names = [n for n in ("promocion", "black_friday", "navidad", "festivos") if n in table]
    others = np.column_stack([np.ones(len(sent)), table[names].to_numpy(dtype=float)])
    left = sent - others @ np.linalg.lstsq(others, sent, rcond=None)[0]
    return float(1 - left.var() / sent.var())
