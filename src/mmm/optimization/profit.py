"""Whether the next euro of each channel earns or loses money, given the client's margin."""

import pandas as pd

from mmm.models.base import BaseMMM, interval

CONFIDENT = 0.9
EARNS, LOSES, UNCLEAR = "gana", "pierde", "dudoso"


def break_even(margin: float) -> float:
    """ROAS from which an ad pays for itself.

    Args:
        margin: Share of each sale left before advertising, from 0 to 1.
    """
    if not 0 < margin <= 1:
        raise ValueError("El margen debe estar entre 0 y 1: 0,4 si de cada 100 quedan 40")
    return 1 / margin


def next_euro(model: BaseMMM, margin: float) -> pd.DataFrame:
    """Compare what the next euro sells in each channel with what it must sell.

    Returns:
        One row per channel with the marginal ROAS and its range, the lowest one that pays,
        the probability of reaching it and the result: ``gana``, ``pierde`` or ``dudoso``.
        A wide range can still give a clear answer if all of it is on the same side.
    """
    needed = break_even(margin)
    _, marginal = model.roas_draws()
    rows = []
    for name, draws in zip(model.training_spend().columns, marginal.T, strict=True):
        mean, low, high = interval(draws)
        probability = float((draws > needed).mean())
        rows.append(
            {
                "canal": name,
                "roas_marginal": mean,
                "roas_marginal_minimo": low,
                "roas_marginal_maximo": high,
                "minimo_rentable": needed,
                "probabilidad": probability,
                "resultado": EARNS
                if probability >= CONFIDENT
                else LOSES
                if probability <= 1 - CONFIDENT
                else UNCLEAR,
            }
        )
    return pd.DataFrame(rows)
