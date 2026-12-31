"""Checks that a fitted model must go through before anybody sees its results."""

from collections.abc import Iterable
from dataclasses import asdict, dataclass
from typing import Literal

import pandas as pd

from mmm.config import ClientConfig
from mmm.features.transforms import Array
from mmm.ingest.schema import SALES
from mmm.models.base import BaseMMM
from mmm.models.pymc_marketing_model import BASELINE
from mmm.reporting.formats import channel_name

Status = Literal["ok", "aviso", "fallo"]
MAX_RHAT = 1.01
MIN_ESS = 400
# Share of sales from which a channel can be expected to be measured.
MIN_MEASURABLE = 0.05
# If a channel may sell less than this, its next euro is missed by 44 % on average in the
# synthetic exam, against 19 % for the rest.
MIN_PROVEN = 0.01
# With 90 % intervals, how many periods may fall inside without raising suspicion.
COVERAGE = (0.8, 0.98)


@dataclass(frozen=True)
class Check:
    """Result of one check, explained for somebody without statistics."""

    name: str
    status: Status
    message: str

    def to_dict(self) -> dict[str, str]:
        """Return the check as a plain dictionary."""
        return asdict(self)


def passes(checks: Iterable[Check]) -> bool:
    """Whether nothing failed. Warnings do not block, but the report must show them."""
    return all(check.status != "fallo" for check in checks)


def _comma(value: float, decimals: int) -> str:
    return f"{value:.{decimals}f}".replace(".", ",")


def sampling_checks(model: BaseMMM) -> list[Check]:
    """Whether the calculation itself finished well."""
    quality = model.sampling_quality()
    rhat, ess, divergences = quality["rhat"], quality["ess"], int(quality["divergences"])
    return [
        Check(
            "rhat",
            "ok" if rhat < MAX_RHAT else "fallo",
            f"R-hat máximo {_comma(rhat, 3)}; debe ser menor que {_comma(MAX_RHAT, 2)}. "
            "Mide si varios cálculos independientes llegan al mismo resultado",
        ),
        Check(
            "ess",
            "ok" if ess >= MIN_ESS else "fallo",
            f"Muestras efectivas mínimas {ess:.0f}; hacen falta {MIN_ESS} para que los rangos "
            "sean estables",
        ),
        Check(
            "divergences",
            "ok" if divergences == 0 else "fallo",
            f"Divergencias: {divergences}; debe haber 0. Son zonas que el cálculo no pudo explorar",
        ),
    ]


def fit_check(model: BaseMMM, table: pd.DataFrame) -> Check:
    """Posterior predictive check: whether simulated sales look like the real ones."""
    inside = covered(table[SALES].to_numpy(dtype=float), model.fitted_values(0.9))
    good = COVERAGE[0] <= inside <= COVERAGE[1]
    return Check(
        "posterior_predictive",
        "ok" if good else "aviso",
        f"El {inside:.0%} de los periodos cae dentro del rango del 90 % que el modelo esperaba",
    )


def covered(actual: Array, predicted: pd.DataFrame) -> float:
    """Share of periods inside the predicted interval."""
    low, high = predicted["minimo"].to_numpy(), predicted["maximo"].to_numpy()
    return float(((low <= actual) & (actual <= high)).mean())


def weak_channels(model: BaseMMM) -> list[str]:
    """Channels that may sell so little that the data cannot tell how much."""
    parts = model.contributions()
    share = parts["minimo"] * parts["porcentaje"] / parts["media"]
    weak = (parts["canal"] != BASELINE) & ~(share >= MIN_PROVEN)
    return [str(name) for name in parts.loc[weak, "canal"]]


def plausibility_checks(model: BaseMMM, config: ClientConfig) -> list[Check]:
    """Whether results make business sense."""
    limits = config.review
    found: list[Check] = []
    parts = model.contributions()
    shares = dict(zip(parts["canal"], parts["porcentaje"], strict=True))
    weak = weak_channels(model)
    for row in model.roas().to_dict("records"):
        share = float(shares[row["canal"]])
        if share > limits.max_channel_share:
            found.append(
                Check(
                    "channel_share",
                    "aviso",
                    f"{row['canal']} explica el {share:.0%} de las ventas, más del "
                    f"{limits.max_channel_share:.0%} fijado como límite",
                )
            )
        if not limits.min_roas <= row["roas"] <= limits.max_roas:
            found.append(
                Check(
                    "roas_range",
                    "aviso",
                    f"El ROAS de {row['canal']} es {_comma(row['roas'], 1)}, fuera de lo habitual "
                    f"({limits.min_roas:g} a {limits.max_roas:g})",
                )
            )
        if row["canal"] in weak:
            found.append(
                Check(
                    "weak_evidence",
                    "aviso",
                    f"{channel_name(row['canal'])}: los datos no bastan para medirlo. Podría "
                    f"aportar menos del {MIN_PROVEN:.0%} de las ventas, y su cifra depende sobre "
                    "todo del supuesto de partida. Solo un experimento lo aclara",
                )
            )
    effects = {row["variable"]: row for row in model.control_effects().to_dict("records")}
    for control in config.controls:
        if control.expected_sign is None or control.name not in effects:
            continue
        effect = effects[control.name]
        positive = control.expected_sign == "positive"
        wrong = effect["maximo"] < 0 if positive else effect["minimo"] > 0
        if wrong:
            found.append(
                Check(
                    "sign",
                    "fallo",
                    f"{control.name} mueve las ventas en sentido contrario al esperado",
                )
            )
    return found or [Check("plausibility", "ok", "Ningún resultado fuera de lo razonable")]
