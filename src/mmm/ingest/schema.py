"""Column names of the canonical input table (documented in docs/data_schema.md)."""

from mmm.config import ClientConfig

DATE = "fecha"
GEO = "geo"
SALES = "ventas"
SPEND = "gasto"
IMPRESSIONS = "impresiones"
CLICKS = "clics"
CONVERSIONS = "conversiones_plataforma"
OPTIONAL_METRICS = (IMPRESSIONS, CLICKS, CONVERSIONS)
ORGANIC_METRIC = "visitas"


class DataError(ValueError):
    """The input data cannot be used. The message is meant for the end user."""


def media_column(channel: str, metric: str) -> str:
    """Name of a channel metric column, such as ``meta_ads_gasto``."""
    return f"{channel}_{metric}"


def required_columns(config: ClientConfig) -> list[str]:
    """Columns that the canonical table must have for this client."""
    return [
        DATE,
        SALES,
        *(media_column(name, SPEND) for name in config.channel_names),
        *(media_column(name, ORGANIC_METRIC) for name in config.organic),
        *(control.name for control in config.controls),
        *([config.brand_searches.column] if config.brand_searches else []),
    ]


def aggregation(config: ClientConfig, columns: list[str]) -> dict[str, str]:
    """How each column is combined when going from days to weeks."""
    controls: dict[str, str] = {c.name: c.aggregate for c in config.controls}
    if config.brand_searches:
        controls[config.brand_searches.column] = "mean"
    return {column: controls.get(column, "sum") for column in columns}
