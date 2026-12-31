"""Non-media variables of the model, scaled the same way in training and prediction."""

from dataclasses import asdict, dataclass
from typing import Any, Self

import pandas as pd

from mmm.config import ClientConfig
from mmm.ingest.schema import DATE, ORGANIC_METRIC, media_column

TREND = "tendencia"
CALENDAR = ("festivos", "black_friday", "navidad")


@dataclass(frozen=True)
class Design:
    """Recipe that turns a canonical table into model regressors.

    Attributes:
        start: First training date.
        span_days: Length of the training period, so that the trend goes from 0 to 1.
        scaling: Centre and scale of each regressor other than trend and weekdays.
        weekdays: Whether to add day-of-week effects.
    """

    start: str
    span_days: int
    scaling: dict[str, tuple[float, float]]
    weekdays: bool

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
        first, last = table[DATE].min(), table[DATE].max()
        return cls(
            start=str(first.date()),
            span_days=max(int((last - first).days), 1),
            scaling=scaling,
            weekdays=config.frequency == "daily",
        )

    @property
    def columns(self) -> list[str]:
        """Names of the regressors, in order."""
        days = [f"dia_{day}" for day in range(1, 7)] if self.weekdays else []
        return [TREND, *self.scaling, *days]

    def transform(self, table: pd.DataFrame) -> pd.DataFrame:
        """Build the regressors for any period."""
        elapsed = (table[DATE] - pd.Timestamp(self.start)).dt.days
        out = pd.DataFrame({TREND: elapsed / self.span_days})
        for column, (centre, scale) in self.scaling.items():
            out[column] = (table[column].astype(float) - centre) / scale
        if self.weekdays:
            for day in range(1, 7):
                out[f"dia_{day}"] = (table[DATE].dt.day_of_week == day).astype(float)
        return out[self.columns]

    def to_dict(self) -> dict[str, Any]:
        """Serialize to plain types."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        """Rebuild from ``to_dict``."""
        scaling = {name: (float(c), float(s)) for name, (c, s) in data["scaling"].items()}
        return cls(**{**data, "scaling": scaling})
