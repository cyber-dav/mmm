"""Whether the main conclusion survives other reasonable assumptions."""

from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd

from mmm.config import ClientConfig
from mmm.evaluation.checks import Check
from mmm.features.transforms import Array
from mmm.models.base import BaseMMM
from mmm.reporting.formats import channel_name

CONFIDENT = 0.9


def alternatives(config: ClientConfig) -> dict[str, ClientConfig]:
    """Versions of the configuration with other priors and carryover windows."""
    window = config.adstock_window
    other = (
        {"ROAS de partida más bajo": {"priors": "roas_free_shape"}}
        if config.priors == "roas_wide"
        else {"el mismo ROAS de partida en todos los canales": {"priors": "roas_wide"}}
    )
    changes: dict[str, dict[str, Any]] = {
        **other,
        "curva sin arranque lento": {"priors": "roas_halfnormal"},
        "arrastre más corto": {"adstock_window": max(window // 2, 1)},
        "arrastre más largo": {"adstock_window": window + window // 2},
    }
    return {name: config.model_copy(update=change) for name, change in changes.items()}


def order_probability(marginal: Array) -> Array:
    """Probability that the next euro returns more in the row channel than in the column."""
    return np.asarray((marginal[:, :, None] > marginal[:, None, :]).mean(axis=0), dtype=float)


def sensitivity(
    factory: Callable[[ClientConfig], BaseMMM],
    config: ClientConfig,
    table: pd.DataFrame,
    reference: BaseMMM,
) -> pd.DataFrame:
    """Refit with each alternative and compare every pair of channels.

    Returns:
        One row per alternative and pair that the reference model orders with confidence,
        with the probability of that same order under the alternative.
    """
    base = order_probability(reference.roas_draws()[1])
    names = config.channel_names
    pairs = [(i, j) for i in range(len(names)) for j in range(len(names)) if base[i, j] > CONFIDENT]
    rows = []
    # Without a confident order there is no conclusion to turn around, nor need to refit.
    for name, changed in alternatives(config).items() if pairs else []:
        other = order_probability(factory(changed).fit(table).roas_draws()[1])
        rows += [(name, names[i], names[j], base[i, j], other[i, j]) for i, j in pairs]
    columns = ["cambio", "mejor", "peor", "probabilidad", "probabilidad_con_cambio"]
    return pd.DataFrame(rows, columns=columns)


def sensitivity_check(result: pd.DataFrame) -> Check:
    """Fail if any alternative turns a confident conclusion around."""
    if result.empty:
        return Check(
            "sensitivity",
            "aviso",
            "No concluyente: los datos no permiten decir qué canal rinde más",
        )
    inverted = result[result["probabilidad_con_cambio"] < 0.5]
    if len(inverted):
        first = inverted.iloc[0]
        better, worse = channel_name(first["mejor"]), channel_name(first["peor"])
        return Check(
            "sensitivity",
            "fallo",
            f"Con {first['cambio']}, {better} deja de rendir más que {worse}. "
            "La conclusión depende de los supuestos, no de los datos",
        )
    return Check("sensitivity", "ok", "El orden de los canales se mantiene con otros supuestos")
