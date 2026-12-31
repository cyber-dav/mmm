"""Non-media variables of the model, scaled the same way in training and prediction."""

from dataclasses import asdict, dataclass, field
from typing import Any, Self

import numpy as np
import pandas as pd

from mmm.config import ClientConfig
from mmm.ingest.schema import DATE, ORGANIC_METRIC, SPEND, DataError, media_column

TREND = "tendencia"
SHARED = "demanda_compartida"
# With fewer channels, what they share cannot be told from what each one does.
MIN_SHARED_CHANNELS = 3
CALENDAR = ("festivos", "black_friday", "navidad")
# Weeks in which people wait for a promotion, and weeks in which they have already bought.
WAIT_WEEKS, REST_WEEKS = 1, 2
BEFORE, AFTER = "antes", "despues"


@dataclass(frozen=True)
class Design:
    """Recipe that turns a canonical table into model regressors.

    Attributes:
        start: First training date.
        span_days: Length of the training period, so that the trend goes from 0 to 1.
        scaling: Centre and scale of each regressor other than trend and weekdays.
        weekdays: Whether to add day-of-week effects.
        shared: Mean and deviation of the logarithm of each channel's spend, if what they
            have in common is used as a factor. Empty if not.
        dips: Last training values of each promotion whose previous and following weeks are
            also measured.
    """

    start: str
    span_days: int
    scaling: dict[str, tuple[float, float]]
    weekdays: bool
    shared: dict[str, tuple[float, float]] = field(default_factory=dict)
    dips: dict[str, list[float]] = field(default_factory=dict)

    @classmethod
    def from_table(cls, table: pd.DataFrame, config: ClientConfig) -> Self:
        """Learn the recipe from training data, dropping regressors that never vary."""
        scaling: dict[str, tuple[float, float]] = {}
        organic = [media_column(name, ORGANIC_METRIC) for name in config.organic]
        calendar = (*CALENDAR, *config.commercial_date_names)
        for column in [*calendar, *organic, *(control.name for control in config.controls)]:
            values = table[column].astype(float)
            if values.nunique() < 2:
                continue
            # Zero stays zero where it means absence; a price, for example, is centred.
            absent_at_zero = column in calendar or column in organic or (values == 0).any()
            centre = 0.0 if absent_at_zero else float(values.mean())
            scaling[column] = (centre, float((values - centre).abs().max()))
        if unknown := set(config.dips) - set(table.columns):
            raise DataError(f"No hay datos de estas promociones: {', '.join(sorted(unknown))}")
        kept = REST_WEEKS * (7 if config.frequency == "daily" else 1)
        first, last = table[DATE].min(), table[DATE].max()
        return cls(
            start=str(first.date()),
            span_days=max(int((last - first).days), 1),
            scaling=scaling,
            weekdays=config.frequency == "daily",
            shared=_spend_levels(table, config) if config.shared_demand else {},
            dips={
                column: [float(value) for value in table[column].tail(kept)]
                for column in config.dips
                if column in scaling
            },
        )

    @property
    def columns(self) -> list[str]:
        """Names of the regressors, in order."""
        days = [f"dia_{day}" for day in range(1, 7)] if self.weekdays else []
        shared = [SHARED] if self.shared else []
        around = [f"{name}_{side}" for name in self.dips for side in (BEFORE, AFTER)]
        return [TREND, *self.scaling, *around, *shared, *days]

    def transform(self, table: pd.DataFrame) -> pd.DataFrame:
        """Build the regressors for any period."""
        elapsed = (table[DATE] - pd.Timestamp(self.start)).dt.days
        out = pd.DataFrame({TREND: elapsed / self.span_days})
        for column, (centre, scale) in self.scaling.items():
            out[column] = (table[column].astype(float) - centre) / scale
        for column, last in self.dips.items():
            # A period that starts later than the training one comes right after it.
            past = last if table[DATE].min() > pd.Timestamp(self.start) else []
            before, after = self._around(table[column].to_numpy(dtype=float), past)
            scale = self.scaling[column][1]
            out[f"{column}_{BEFORE}"], out[f"{column}_{AFTER}"] = before / scale, after / scale
        if self.shared:
            out[SHARED] = self._shared_demand(table)
        if self.weekdays:
            for day in range(1, 7):
                out[f"dia_{day}"] = (table[DATE].dt.day_of_week == day).astype(float)
        return out[self.columns]

    def _around(self, values: np.ndarray, past: list[float]) -> tuple[np.ndarray, np.ndarray]:
        """Average of the promotion in the next weeks and in the previous ones.

        What is not known, beyond both ends, counts as no promotion.
        """
        length = 7 if self.weekdays else 1
        wait, rest = WAIT_WEEKS * length, REST_WEEKS * length
        known = np.concatenate([np.zeros(rest), past, values, np.zeros(wait)])
        total = np.concatenate([[0.0], known.cumsum()])
        now = rest + len(past) + np.arange(len(values))
        before = (total[now + 1 + wait] - total[now + 1]) / wait
        after = (total[now] - total[now - rest]) / rest
        return before, after

    def _shared_demand(self, table: pd.DataFrame) -> np.ndarray:
        """Average of how high each channel's spend is, among those not paused."""
        scores = []
        for column, (mean, deviation) in self.shared.items():
            spend = table[column].to_numpy(dtype=float)
            active = spend > 0
            logs = np.log(np.where(active, spend, 1.0))
            scores.append(np.where(active, (logs - mean) / deviation, np.nan))
        values = np.array(scores)
        count = (~np.isnan(values)).sum(axis=0)
        total = np.nansum(values, axis=0) / np.maximum(count, 1)
        # Three deviations are already an extreme week: beyond that, nobody has seen it.
        return np.asarray(np.clip(total, -3, 3) / 3, dtype=float)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to plain types."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        """Rebuild from ``to_dict``."""
        scaling = {name: (float(c), float(s)) for name, (c, s) in data["scaling"].items()}
        shared = {name: (float(m), float(d)) for name, (m, d) in data.get("shared", {}).items()}
        dips = {name: [float(v) for v in last] for name, last in data.get("dips", {}).items()}
        return cls(**{**data, "scaling": scaling, "shared": shared, "dips": dips})


def _spend_levels(table: pd.DataFrame, config: ClientConfig) -> dict[str, tuple[float, float]]:
    out = {}
    for channel in config.channel_names:
        spend = table[media_column(channel, SPEND)].to_numpy(dtype=float)
        logs = np.log(spend[spend > 0])
        if len(logs) >= len(spend) / 2 and logs.std() > 0:
            out[media_column(channel, SPEND)] = (float(logs.mean()), float(logs.std()))
    return out if len(out) >= MIN_SHARED_CHANNELS else {}
