"""Carryover (adstock) that can differ by channel within one model.

PyMC-Marketing accepts a single adstock class for all channels. This subclass
evaluates the geometric and the Weibull kernels and keeps, for each channel, the
one chosen in the configuration.
"""

from collections.abc import Sequence
from enum import StrEnum
from typing import Any

import numpy as np
import pytensor.xtensor as ptx
from pymc_extras.prior import Prior
from pymc_marketing.mmm import AdstockTransformation
from pymc_marketing.mmm.transformers import (
    ConvMode,
    WeibullType,
    geometric_adstock,
    weibull_adstock,
)
from pymc_marketing.serialization import serialization


class AdstockKind(StrEnum):
    """Supported carryover shapes."""

    GEOMETRIC = "geometric"
    WEIBULL = "weibull"


@serialization.register
class PerChannelAdstock(AdstockTransformation):  # type: ignore[misc]
    """Geometric or Weibull (PDF) adstock, selected channel by channel.

    Every channel gets all three parameters. Those its kernel does not use never
    reach the likelihood, so their posterior equals their prior; reports must
    hide them (see ``unused_parameters``).

    Args:
        kinds: Adstock kind of each channel, in the order of ``channel_columns``.
        l_max: Number of periods the effect can last, counting the current one.
        normalize: Whether kernel weights sum to one.
        mode: Convolution mode of PyMC-Marketing.
        priors: Priors by parameter name (``alpha``, ``lam``, ``k``).
        prefix: Prefix of the model variables.
    """

    default_priors = {  # noqa: RUF012 - attribute required by the parent class
        "alpha": Prior("Beta", alpha=1, beta=3),
        "lam": Prior("Gamma", mu=2, sigma=1),
        "k": Prior("Gamma", mu=3, sigma=1),
    }

    def __init__(  # noqa: D107 - arguments documented in the class
        self,
        kinds: Sequence[AdstockKind | str],
        l_max: int,
        normalize: bool = True,
        mode: ConvMode | str = ConvMode.After,
        priors: dict[str, Any] | None = None,
        prefix: str | None = None,
    ) -> None:
        self.kinds = [AdstockKind(kind) for kind in kinds]
        if not self.kinds:
            raise ValueError("kinds must name the adstock of at least one channel")
        super().__init__(
            l_max=l_max, normalize=normalize, mode=ConvMode(mode), priors=priors, prefix=prefix
        )

    def function(self, x: Any, alpha: Any, lam: Any, k: Any, *, dim: str) -> Any:
        """Apply to each channel the kernel configured for it."""
        shared = {
            "l_max": self.l_max,
            "normalize": self.normalize,
            "mode": self.mode,
            "dim": dim,
        }
        is_weibull = ptx.as_xtensor(
            np.array([kind is AdstockKind.WEIBULL for kind in self.kinds]), dims=("channel",)
        )
        return ptx.where(
            is_weibull,
            weibull_adstock(x, lam=lam, k=k, type=WeibullType.PDF, **shared),
            geometric_adstock(x, alpha=alpha, **shared),
        )

    def unused_parameters(self, channels: Sequence[str]) -> dict[str, list[str]]:
        """Return, by channel, the parameters that its kernel ignores."""
        ignored = {
            AdstockKind.GEOMETRIC: ["lam", "k"],
            AdstockKind.WEIBULL: ["alpha"],
        }
        return {channel: ignored[kind] for channel, kind in zip(channels, self.kinds, strict=True)}

    def to_dict(self) -> dict[str, Any]:
        """Serialize, including the kind of each channel."""
        data: dict[str, Any] = super().to_dict()
        data["kinds"] = [kind.value for kind in self.kinds]
        return data
