"""Client configuration: one YAML file per client."""

import datetime as dt
from pathlib import Path
from typing import Any, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

NAME_PATTERN = r"^[a-z][a-z0-9_]*$"


class StrictModel(BaseModel):
    """Base model that rejects unknown keys, so typos in the YAML surface."""

    model_config = ConfigDict(extra="forbid")


class ChannelConfig(StrictModel):
    """Settings of one paid channel."""

    name: str = Field(pattern=NAME_PATTERN)
    adstock: Literal["geometric", "weibull"] = "geometric"


class ControlConfig(StrictModel):
    """A non-media column that also explains sales."""

    name: str = Field(pattern=NAME_PATTERN)
    aggregate: Literal["mean", "sum", "max"] = "mean"
    expected_sign: Literal["positive", "negative"] | None = None


class DateRange(StrictModel):
    """First and last day, both included."""

    start: dt.date
    end: dt.date

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.end < self.start:
            raise ValueError(f"Un periodo acaba ({self.end}) antes de empezar ({self.start})")
        return self


class CommercialDateConfig(StrictModel):
    """A strong sales date that is not a public holiday, with its days in every year."""

    name: str = Field(pattern=NAME_PATTERN)
    periods: list[DateRange] = Field(min_length=1)


class BrandSearchConfig(StrictModel):
    """How many people search for the shop by its name, for the separate Google reading.

    ``column`` is in the sales file. Only its ups and downs matter, so an index is enough.
    """

    column: str = Field(default="busquedas_marca", pattern=NAME_PATTERN)
    channels: list[str] = Field(min_length=1)


class CampaignRule(StrictModel):
    """Sends campaigns whose name contains a text to a given channel."""

    contains: str = Field(min_length=1)
    channel: str


class SourceConfig(StrictModel):
    """One CSV exported from an advertising platform, or with the spend of any other channel."""

    platform: Literal["meta_ads", "google_ads", "other"]
    file: str
    channel: str
    # The rest of the same report, when the platform only gives it in parts.
    more_files: list[str] = []
    # The same spend split by region, for the geographic tables. Never added to the total.
    region_files: list[str] = []
    rules: list[CampaignRule] = []
    columns: dict[str, str] = {}
    decimal: Literal[",", "."] | None = None
    date_format: str | None = None
    # Only when the ad account is not in the client's currency.
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    exchange_rate: float | None = Field(default=None, gt=0)
    exchange_rate_file: str | None = None
    # True when campaigns are left out on purpose, so the totals are not compared.
    partial: bool = False

    @model_validator(mode="after")
    def _one_exchange_rate(self) -> Self:
        given = (self.exchange_rate is not None) + (self.exchange_rate_file is not None)
        if given != (self.currency is not None):
            raise ValueError(
                f"{self.file}: para convertir moneda indica «currency» y, además, "
                "«exchange_rate» o «exchange_rate_file», solo uno de los dos"
            )
        return self


ExtraKind = Literal[
    "customers",
    "profit",
    "regions",
    "region_spend",
    "sales_channels",
    "emails",
    "trends",
    "email_flows",
    "search",
    "search_brand",
]


class ExtraConfig(StrictModel):
    """A file with more facts about the shop, besides sales and advertising.

    ``columns`` goes from the original header to its meaning. Without it, the meaning is
    recognised from the usual headers of Shopify, Klaviyo and Google Trends.
    """

    kind: ExtraKind
    file: str
    more_files: list[str] = []
    columns: dict[str, str] = {}
    decimal: Literal[",", "."] | None = None
    date_format: str | None = None


# Name given, in an experiment, to all the paid channels changed at once.
ALL_CHANNELS = "todos"


class ExperimentConfig(StrictModel):
    """Result of an incrementality experiment (lift test) on one channel, or on all of them.

    With ``ALL_CHANNELS`` as the channel, ``spend`` is the sum of what all of them spend.

    Amounts are per period of the model: weekly money if the model is weekly.
    """

    channel: str
    spend: float = Field(ge=0)
    spend_change: float
    sales_change: float
    sales_error: float = Field(gt=0)

    @model_validator(mode="after")
    def _possible_change(self) -> Self:
        if self.spend_change == 0 or self.spend + self.spend_change < 0:
            raise ValueError("spend_change no puede ser cero ni dejar el gasto por debajo de cero")
        return self


class ReviewConfig(StrictModel):
    """Limits that make a result suspicious. They warn; they never change the model."""

    max_channel_share: float = Field(default=0.4, gt=0, le=1)
    min_roas: float = Field(default=0.2, ge=0)
    max_roas: float = Field(default=20, gt=0)
    holdout_periods: int = Field(default=13, gt=0)
    max_wmape: float = Field(default=0.15, gt=0)


class BrandConfig(StrictModel):
    """Look of the client report."""

    name: str = ""
    color: str = Field(default="#257de0", pattern=r"^#[0-9a-fA-F]{6}$")
    logo: str | None = None


# Options of earlier versions, which every saved analysis carries.
RETIRED = ("zones_by_hand", "zone_evidence")


class ClientConfig(StrictModel):
    """Everything that changes from one client to another."""

    client: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]*$")
    frequency: Literal["weekly", "daily"] = "weekly"
    country: str = Field(default="ES", pattern=r"^[A-Z]{2}$")
    currency: str = Field(default="EUR", pattern=r"^[A-Z]{3}$")
    # Whether the ups and downs that all the channels share count as demand, not as their merit.
    shared_demand: bool = False
    # Nobody knows whether budgets follow sales: calculate it both ways and trust what agrees.
    demand_unsure: bool = False
    # Share of each sale left before advertising: 0.4 if 40 of every 100 remain.
    margin: float | None = Field(default=None, gt=0, le=1)
    adstock_window: int = Field(default=8, gt=0)
    saturation: Literal["hill", "logistic"] = "hill"
    priors: Literal[
        "roas_by_channel",
        "roas_wide",
        "roas_free_shape",
        "roas_lognormal",
        "roas_halfnormal",
        "generic",
    ] = "roas_by_channel"
    seed: int = 42
    channels: list[ChannelConfig] = Field(min_length=1)
    organic: list[str] = []
    controls: list[ControlConfig] = []
    commercial_dates: list[CommercialDateConfig] = []
    # Promotions and dates (columns of the table) around which people hold back purchases.
    dips: list[str] = []
    brand_searches: BrandSearchConfig | None = None
    sales_file: str = "ventas.csv"
    # Original header to canonical name. If given, the rest of the columns are ignored.
    sales_columns: dict[str, str] = {}
    sales_decimal: Literal[",", "."] | None = None
    sales_date_format: str | None = None
    sources: list[SourceConfig] = []
    extras: list[ExtraConfig] = []
    experiments: list[ExperimentConfig] = []
    review: ReviewConfig = ReviewConfig()
    brand: BrandConfig = BrandConfig()

    @model_validator(mode="before")
    @classmethod
    def _drop_retired(cls, data: Any) -> Any:
        """Open analyses saved with options that no longer exist and were always off."""
        if not isinstance(data, dict):
            return data
        off = {name for name in RETIRED if name in data and not data[name]}
        return {key: value for key, value in data.items() if key not in off}

    @model_validator(mode="after")
    def _consistent_names(self) -> Self:
        controls = [control.name for control in self.controls]
        for names, label in (
            (self.channel_names, "canales"),
            (self.organic, "medios orgánicos"),
            ([*controls, *self.commercial_date_names], "variables de control o fechas comerciales"),
        ):
            if len(names) != len(set(names)):
                raise ValueError(f"Hay {label} repetidos en la configuración")
        if shared := set(self.channel_names) & set(self.organic):
            raise ValueError(f"Figuran a la vez como canal de pago y orgánico: {sorted(shared)}")
        if self.brand_searches is not None:
            if self.brand_searches.column in controls:
                raise ValueError(
                    f"«{self.brand_searches.column}» no puede estar también en «controls»: "
                    "quitaría mérito a Meta y YouTube"
                )
            if unknown := set(self.brand_searches.channels) - set(self.channel_names):
                raise ValueError(f"«brand_searches» usa canales sin definir: {sorted(unknown)}")
        for source in self.sources:
            for channel in [source.channel, *(rule.channel for rule in source.rules)]:
                if channel not in self.channel_names:
                    raise ValueError(
                        f"El archivo {source.file} usa un canal sin definir: {channel}"
                    )
        if ALL_CHANNELS in self.channel_names:
            raise ValueError(f"Un canal no se puede llamar «{ALL_CHANNELS}»")
        kinds = [extra.kind for extra in self.extras]
        if len(kinds) != len(set(kinds)):
            raise ValueError("Hay varios archivos del mismo tipo en «extras». Usa «more_files»")
        for experiment in self.experiments:
            if experiment.channel not in {*self.channel_names, ALL_CHANNELS}:
                raise ValueError(
                    f"Hay un experimento de un canal sin definir: {experiment.channel}"
                )
        return self

    @property
    def channel_names(self) -> list[str]:
        """Names of the paid channels, in configuration order."""
        return [channel.name for channel in self.channels]

    @property
    def commercial_date_names(self) -> list[str]:
        """Names of the commercial dates, in configuration order."""
        return [date.name for date in self.commercial_dates]


def load_config(path: Path) -> ClientConfig:
    """Read and validate a client configuration file.

    A relative logo path is taken from the folder of the file.
    """
    config = ClientConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    if config.brand.logo is None:
        return config
    logo = (path.parent / config.brand.logo).resolve()
    if not logo.is_file():
        raise ValueError(f"No encuentro el logo {logo}")
    brand = config.brand.model_copy(update={"logo": str(logo)})
    return config.model_copy(update={"brand": brand})


def save_config(config: ClientConfig, path: Path) -> None:
    """Write a configuration that ``load_config`` reads back."""
    text = yaml.safe_dump(config.model_dump(), allow_unicode=True, sort_keys=False)
    path.write_text(text, encoding="utf-8")
