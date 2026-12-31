"""Prior sets: what the model assumes before seeing the data."""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np
import pandas as pd
import xarray as xr
from pymc_extras.prior import Prior

from mmm.config import ClientConfig
from mmm.features.transforms import adstock, geometric_weights, hill
from mmm.ingest.schema import SALES, SPEND, media_column

CHANNEL = ("channel",)
# Starting ROAS by channel: rounded medians of 225 geo tests published by Stella, a vendor
# whose customers are mostly US shops. Other channels keep the start of ``roas_wide``.
CENTRES = {
    "meta_ads": 3.0,
    "google_ads": 2.0,
    "google_generica": 1.5,
    "google_marca": 0.7,
    "youtube": 2.0,
    "tiktok": 1.0,
}
WIDE_CENTRE, WIDE_SIGMA = 3.0, 1.2
# Sales that a factor may move at its highest, in times those of the best period; and those
# that the weeks around a promotion may lose.
FACTOR_SIGMA, DIP_SIGMA = 0.5, 0.03


def _by_channel(values: np.ndarray) -> xr.DataArray:
    return xr.DataArray(values, dims=CHANNEL)


@dataclass(frozen=True)
class PriorSet:
    """Priors of the engine, by component.

    ``limit_media`` makes it unlikely that advertising explains most of the sales.
    """

    adstock: dict[str, Any] = field(default_factory=dict)
    saturation: dict[str, Any] = field(default_factory=dict)
    model: dict[str, Any] = field(default_factory=dict)
    limit_media: bool = False


def _baseline() -> dict[str, Any]:
    """Priors of everything that is not media, in units of the best period's sales."""
    return {
        "intercept": Prior("Normal", mu=0.5, sigma=0.5),
        "gamma_control": Prior("Normal", mu=0, sigma=FACTOR_SIGMA, dims="control"),
        "gamma_fourier": Prior("Laplace", mu=0, b=0.1, dims="fourier_mode"),
        "likelihood": Prior("Normal", sigma=Prior("HalfNormal", sigma=0.2), dims="date"),
    }


def _effect_per_roas(table: pd.DataFrame, config: ClientConfig) -> np.ndarray:
    """Saturated effect that gives each channel a ROAS of 1 at typical parameters."""
    out = []
    for channel in config.channel_names:
        spend = table[media_column(channel, SPEND)].to_numpy(dtype=float)
        scaled = spend / spend.max()
        typical = float(np.median(scaled[scaled > 0]))
        response = hill(adstock(scaled, geometric_weights(0.5, config.adstock_window)), typical, 1)
        out.append(spend.sum() / response.sum() / table[SALES].max())
    return np.array(out)


def _half_saturation(table: pd.DataFrame, config: ClientConfig) -> Prior:
    """Half-saturation around the median spend, as Meridian does."""
    medians = []
    for channel in config.channel_names:
        spend = table[media_column(channel, SPEND)].to_numpy(dtype=float)
        medians.append(float(np.median(spend[spend > 0]) / spend.max()))
    m = _by_channel(np.array(medians))
    return Prior(
        "TruncatedNormal", mu=0.8 * m, sigma=0.8 * m, lower=0.1 * m, upper=10 * m, dims=CHANNEL
    )


def library(table: pd.DataFrame, config: ClientConfig) -> PriorSet:
    """PyMC-Marketing defaults, kept only as a reference."""
    return PriorSet()


def generic(table: pd.DataFrame, config: ClientConfig) -> PriorSet:
    """Concave curve and an effect prior that ignores how much was spent."""
    return PriorSet(
        adstock={"alpha": Prior("Beta", alpha=3, beta=3, dims=CHANNEL)},
        saturation={
            "kappa": _half_saturation(table, config),
            "beta": Prior("HalfNormal", sigma=1.5, dims=CHANNEL),
        },
        model=_baseline(),
    )


def roas_lognormal(table: pd.DataFrame, config: ClientConfig) -> PriorSet:
    """Meridian's ROAS prior, LogNormal(0.2, 0.9): half below 1.2 and 90 % under 3.9."""
    return PriorSet(
        adstock={"alpha": Prior("Beta", alpha=3, beta=3, dims=CHANNEL)},
        saturation={
            "kappa": _half_saturation(table, config),
            "beta": Prior(
                "LogNormal",
                mu=_by_channel(0.2 + np.log(_effect_per_roas(table, config))),
                sigma=0.9,
                dims=CHANNEL,
            ),
        },
        model=_baseline(),
    )


def roas_halfnormal(table: pd.DataFrame, config: ClientConfig) -> PriorSet:
    """ROAS most likely low, able to be zero, with 90 % under 4.9."""
    return PriorSet(
        adstock={"alpha": Prior("Beta", alpha=3, beta=3, dims=CHANNEL)},
        saturation={
            "kappa": _half_saturation(table, config),
            "beta": Prior(
                "HalfNormal", sigma=_by_channel(3.0 * _effect_per_roas(table, config)), dims=CHANNEL
            ),
        },
        model=_baseline(),
    )


def roas_free_shape(table: pd.DataFrame, config: ClientConfig) -> PriorSet:
    """As ``roas_lognormal``, letting the curve be S-shaped.

    The slope prior puts 90 % between 0.6 and 2.6, close to the 0.5-3 range of Robyn.
    """
    chosen = roas_lognormal(table, config)
    slope = Prior("LogNormal", mu=0.2, sigma=0.45, dims=CHANNEL)
    return replace(chosen, saturation={**chosen.saturation, "slope": slope})


def roas_wide(table: pd.DataFrame, config: ClientConfig) -> PriorSet:
    """As ``roas_free_shape``, with ROAS centred at 3 and 90 % between 0.4 and 22.

    For shops whose ROAS may be far above the usual one, which the narrower prior drags down.
    """
    chosen = roas_free_shape(table, config)
    centre = _by_channel(np.log(WIDE_CENTRE) + np.log(_effect_per_roas(table, config)))
    beta = Prior("LogNormal", mu=centre, sigma=WIDE_SIGMA, dims=CHANNEL)
    return replace(chosen, saturation={**chosen.saturation, "beta": beta})


def roas_by_channel(table: pd.DataFrame, config: ClientConfig) -> PriorSet:
    """As ``roas_wide``, with a starting ROAS for each known channel and a limit on media.

    90 % is within a factor of 5 of the centre. It suits usual shops better, but drags down
    small channels that truly perform and shops whose ROAS is far above the usual one.
    """
    chosen = roas_wide(table, config)
    names = config.channel_names
    centres = np.array([CENTRES.get(name, WIDE_CENTRE) for name in names])
    sigma = np.array([1.0 if name in CENTRES else WIDE_SIGMA for name in names])
    centre = _by_channel(np.log(centres * _effect_per_roas(table, config)))
    beta = Prior("LogNormal", mu=centre, sigma=_by_channel(sigma), dims=CHANNEL)
    return replace(chosen, saturation={**chosen.saturation, "beta": beta}, limit_media=True)


PRIOR_SETS: dict[str, Callable[[pd.DataFrame, ClientConfig], PriorSet]] = {
    "library": library,
    "generic": generic,
    "roas_lognormal": roas_lognormal,
    "roas_halfnormal": roas_halfnormal,
    "roas_free_shape": roas_free_shape,
    "roas_wide": roas_wide,
    "roas_by_channel": roas_by_channel,
}
