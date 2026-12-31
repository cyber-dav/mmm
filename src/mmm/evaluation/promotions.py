"""What each promotion really adds, once the weeks around it are counted."""

import pandas as pd

from mmm.features.design import AFTER, BEFORE
from mmm.models.base import LEVEL, BaseMMM, interval


def promotion_effects(model: BaseMMM, level: float = LEVEL) -> pd.DataFrame:
    """Sales of a one-period promotion at its deepest discount.

    Returns:
        One row per promotion with dips measured: ``durante``, ``antes``, ``despues`` and
        ``neto`` (the three together), with ranges, and ``probabilidad`` that the weeks
        around it lose sales. Empty if none is measured.
    """
    draws = model.control_draws()
    names = [name.removesuffix(f"_{BEFORE}") for name in draws if name.endswith(f"_{BEFORE}")]
    rows = []
    for name in names:
        during, before, after = (draws[n] for n in (name, f"{name}_{BEFORE}", f"{name}_{AFTER}"))
        row: dict[str, object] = {"promocion": name}
        for label, values in (
            ("durante", during),
            ("antes", before),
            ("despues", after),
            ("neto", during + before + after),
        ):
            mean, low, high = interval(values, level)
            row |= {label: mean, f"{label}_minimo": low, f"{label}_maximo": high}
        row["probabilidad"] = float((before + after < 0).mean())
        rows.append(row)
    return pd.DataFrame(rows)
