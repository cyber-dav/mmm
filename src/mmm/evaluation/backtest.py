"""Prediction of periods that the model did not see."""

from collections.abc import Callable

import pandas as pd

from mmm.evaluation.checks import Check, covered
from mmm.evaluation.metrics import mape, r2, wmape
from mmm.ingest.schema import DATE, SALES
from mmm.models.base import BaseMMM

ModelFactory = Callable[[], BaseMMM]


def backtest(
    factory: ModelFactory, table: pd.DataFrame, horizon: int = 13, folds: int = 1
) -> pd.DataFrame:
    """Train up to a date, predict the next periods and move the date forward.

    Args:
        factory: Creates an unfitted model.
        table: Canonical table.
        horizon: Periods predicted each time.
        folds: Number of dates. One is a plain holdout of the last periods.

    Returns:
        One row per date. ``wmape_repetir`` is the error of repeating the sales of the
        same period one year earlier, the minimum that the model has to improve.
    """
    if folds < 1 or horizon * folds >= len(table) / 2:
        raise ValueError("Con tan poco histórico no se pueden reservar tantos periodos")
    year = 52 if (table[DATE].diff().dropna().dt.days == 7).all() else 364
    rows = []
    for fold in range(folds, 0, -1):
        cut = len(table) - horizon * fold
        train, test = table.iloc[:cut], table.iloc[cut : cut + horizon]
        predicted = factory().fit(train).predict(test)
        actual = test[SALES].to_numpy(dtype=float)
        expected = predicted["media"].to_numpy(dtype=float)
        before = table[SALES].shift(year).iloc[cut : cut + horizon].to_numpy(dtype=float)
        rows.append(
            {
                "desde": test[DATE].iloc[0],
                "hasta": test[DATE].iloc[-1],
                "mape": mape(actual, expected),
                "wmape": wmape(actual, expected),
                "r2": r2(actual, expected),
                "cobertura_90": covered(actual, predicted),
                "wmape_repetir": wmape(actual, before),
            }
        )
    return pd.DataFrame(rows)


def backtest_check(result: pd.DataFrame, max_wmape: float) -> Check:
    """Judge the average error, on its own and against repeating last year."""
    error, simple = float(result["wmape"].mean()), float(result["wmape_repetir"].mean())
    text = f"Error medio del {100 * error:.1f} % al predecir semanas que el modelo no había visto"
    text = text.replace(".", ",")
    if error > max_wmape:
        return Check("backtest", "fallo", f"{text}, por encima del límite del {max_wmape:.0%}")
    if error > simple:
        return Check(
            "backtest",
            "aviso",
            f"{text}. Repetir las ventas del año anterior falla menos: {100 * simple:.1f} %",
        )
    return Check("backtest", "ok", text)
