"""Whether the next euro of each channel earns or loses money, given the client's margin."""

from collections.abc import Sequence

import numpy as np
import pandas as pd

from mmm.features.transforms import Array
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


def next_euro(model: BaseMMM | Sequence[BaseMMM], margin: float) -> pd.DataFrame:
    """Compare what the next euro sells in each channel with what it must sell.

    Args:
        model: Fitted model, or several ways of calculating the same shop. With several, the
            range covers them all and nothing is clear unless every one of them says it.
        margin: Share of each sale left before advertising.

    Returns:
        One row per channel with the marginal ROAS and its range, the lowest one that pays,
        the probability of reaching it and the result: ``gana``, ``pierde`` or ``dudoso``.
        A wide range can still give a clear answer if all of it is on the same side.
    """
    needed = break_even(margin)
    models = [model] if not isinstance(model, Sequence) else list(model)
    ways = [way.roas_draws()[1] for way in models]
    rows = []
    for j, name in enumerate(models[0].training_spend().columns):
        mean, low, high = interval(pooled([way[:, j] for way in ways]))
        chances = [float((way[:, j] > needed).mean()) for way in ways]
        rows.append(
            {
                "canal": name,
                "roas_marginal": mean,
                "roas_marginal_minimo": low,
                "roas_marginal_maximo": high,
                "minimo_rentable": needed,
                "probabilidad": float(np.mean(chances)),
                "resultado": EARNS
                if min(chances) >= CONFIDENT
                else LOSES
                if max(chances) <= 1 - CONFIDENT
                else UNCLEAR,
            }
        )
    return pd.DataFrame(rows)


def pooled(parts: Sequence[Array]) -> Array:
    """Draws of several calculations together, each with the same weight."""
    count = min(len(part) for part in parts)
    return np.concatenate([part[:count] for part in parts])
