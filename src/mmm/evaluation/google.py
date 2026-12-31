"""Separate reading for Google, where brand searches are taken into account.

People who search for the brand were already interested. Without that figure the model
credits Google with sales that were coming anyway. With it, Meta and YouTube come out short
instead, because part of what they sell arrives through those searches. So the figure is
used in a second fit, and only the Google channels are read from it.
See docs/research/dag_two_readings.md.
"""

from typing import Any

from mmm.config import ClientConfig, ControlConfig
from mmm.evaluation.checks import MIN_MEASURABLE, plausibility_checks, sampling_checks
from mmm.models.base import BaseMMM


def google_config(config: ClientConfig) -> ClientConfig:
    """Configuration of the second fit.

    Experiments on other channels are left out: they measure everything the channel sells,
    and here what arrives through searches is counted apart.
    """
    searches = config.brand_searches
    if searches is None:
        raise ValueError("La configuración no indica las búsquedas de marca («brand_searches»)")
    factor = ControlConfig(name=searches.column, expected_sign="positive")
    return config.model_copy(
        update={
            "brand_searches": None,
            "controls": [*config.controls, factor],
            "experiments": [e for e in config.experiments if e.channel in searches.channels],
        }
    )


def google_reading(model: BaseMMM, config: ClientConfig) -> dict[str, Any]:
    """Results of the Google channels in the second fit, with the checks it went through.

    Args:
        model: Second fit, made with ``google_config``.
        config: Configuration of the client, with ``brand_searches``.
    """
    assert config.brand_searches is not None
    second = google_config(config)
    names = config.brand_searches.channels
    # The rest of the channels are not read from this fit, so neither are their warnings.
    checks = [
        *sampling_checks(model),
        *(c for c in plausibility_checks(model, second) if c.status == "fallo"),
    ]
    rows = model.roas().merge(model.contributions(), on="canal")
    rows = rows[rows["canal"].isin(names)].assign(
        # The low end, since small channels tend to come out larger than they are.
        medible=lambda r: r["porcentaje"] * r["minimo"] / r["media"] >= MIN_MEASURABLE
    )
    return {"channels": rows.to_dict("records"), "checks": [check.to_dict() for check in checks]}
