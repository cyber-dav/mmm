"""Exam with synthetic shops, where the truth is known.

The limits were written down before the first exam. If they are not met, the result is
reported as it is: they must not be relaxed to pass.
"""

import numpy as np
import pandas as pd

from mmm.models.base import BaseMMM, interval
from mmm.synthetic.generator import SyntheticData

# Share of sales from which a channel can be expected to be measured.
MEASURABLE = 0.05
MAX_CHANNEL_ERROR = 0.30
MAX_CURVE_ERROR = 0.30
MAX_TOTAL_ERROR = 0.20
CURVE_POINTS = np.array([0.5, 1.0, 1.5])


def recovery(model: BaseMMM, shop: SyntheticData) -> pd.DataFrame:
    """Compare every channel with the truth.

    The relative error of the contribution is also that of ROAS, since spend is known.
    ``error_curva`` averages the error at 50 %, 100 % and 150 % of the usual spend.
    """
    sales = float(shop.table["ventas"].sum())
    contribution = model.media_draws().sum(axis=1)
    curves = model.response_curves(CURVE_POINTS)
    _, marginal = model.roas_draws()
    rows = []
    for j, truth in enumerate(shop.channels):
        real = float(shop.contributions[truth.name].sum())
        mean, low, high = interval(contribution[:, j])
        curve = curves[curves["canal"] == truth.name]
        scaled = curve["gasto"].to_numpy() / shop.max_spend[truth.name]
        expected = (
            truth.effect * scaled**truth.slope / (scaled**truth.slope + truth.kappa**truth.slope)
        )
        slope, slope_low, slope_high = interval(marginal[:, j])
        real_slope = shop.marginal_roas[truth.name]
        exists = real > 0
        rows.append(
            {
                "canal": truth.name,
                "peso_real": real / sales,
                "contribucion_real": real,
                "contribucion": mean,
                "error": mean / real - 1 if exists else np.nan,
                "dentro": low <= real <= high,
                "error_curva": float(np.mean(np.abs(curve["ventas"].to_numpy() / expected - 1)))
                if exists
                else np.nan,
                "error_marginal": slope / real_slope - 1 if exists else np.nan,
                "marginal_dentro": slope_low <= real_slope <= slope_high,
            }
        )
    return pd.DataFrame(rows)


def recovery_failures(result: pd.DataFrame) -> list[str]:
    """Reasons why the exam is failed; empty if it is passed."""
    failures = []
    total = float(result["contribucion"].sum() / result["contribucion_real"].sum()) - 1
    if abs(total) > MAX_TOTAL_ERROR:
        failures.append(f"publicidad total: error del {total:+.0%}")
    for row in result[result["peso_real"] >= MEASURABLE].to_dict("records"):
        if abs(row["error"]) > MAX_CHANNEL_ERROR:
            failures.append(f"{row['canal']}: error del {row['error']:+.0%} en contribución y ROAS")
        if row["error_curva"] > MAX_CURVE_ERROR:
            failures.append(f"{row['canal']}: error del {row['error_curva']:.0%} en la curva")
    failures += [
        f"{row['canal']}: la verdad queda fuera del rango"
        for row in result[result["peso_real"] > 0].to_dict("records")
        if not row["dentro"]
    ]
    return failures
