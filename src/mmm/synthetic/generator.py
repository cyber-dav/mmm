"""Generator of synthetic shops used to examine the model."""

import json
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import numpy as np
import pandas as pd

from mmm.config import BrandConfig, ChannelConfig, ClientConfig, ControlConfig, save_config
from mmm.features.calendar import calendar_features
from mmm.features.design import CALENDAR
from mmm.features.transforms import Array, adstock, geometric_weights, hill, weibull_weights
from mmm.ingest.schema import (
    CLICKS,
    CONVERSIONS,
    DATE,
    IMPRESSIONS,
    ORGANIC_METRIC,
    SALES,
    SPEND,
    media_column,
)

L_MAX = 8
ORDER_VALUE = 60.0
COST_PER_CLICK = 0.5


@dataclass(frozen=True)
class ChannelTruth:
    """True behaviour of a channel.

    ``kappa`` is a share of the channel's maximum spend and ``effect`` the sales per
    period it would reach if fully saturated. ``claimed_roas`` is what the platform
    says about itself, which the model must not trust. If a channel pushes another one,
    its ``effect`` is the total, including the sales that arrive through the searches.
    """

    name: str
    mean_spend: float
    effect: float
    kappa: float
    slope: float = 1.0
    alpha: float | None = 0.4
    lam: float | None = None
    k: float | None = None
    claimed_roas: float = 4.0
    # How closely spend follows the demand that nobody writes down, from 0 to 1.
    hidden_weight: float = 0.0
    # Channel whose advertising makes people search, and so raises this one's spend.
    pushed_by: str | None = None

    @property
    def kind(self) -> str:
        """Adstock kind implied by the parameters."""
        return "geometric" if self.lam is None else "weibull"

    def weights(self) -> Array:
        """Carryover weights."""
        if self.lam is not None and self.k is not None:
            return weibull_weights(self.lam, self.k, L_MAX)
        if self.alpha is None:
            raise ValueError(f"{self.name}: alpha or lam and k are required")
        return geometric_weights(self.alpha, L_MAX)

    def contribution(self, spend: Array, reference: float) -> Array:
        """Sales caused by a spend series, given the maximum used as reference."""
        carried = adstock(spend / reference, self.weights())
        return self.effect * hill(carried, self.kappa, self.slope)


CHANNELS = (
    ChannelTruth("meta_ads", 6000, 45_000, 0.5, alpha=0.4, claimed_roas=5.0),
    ChannelTruth("google_ads", 5000, 30_000, 0.35, alpha=0.2, claimed_roas=6.0),
    ChannelTruth("youtube", 2500, 14_000, 0.6, alpha=None, lam=3.0, k=2.5, claimed_roas=0.8),
    ChannelTruth("tiktok", 1800, 6_000, 0.7, alpha=0.3, claimed_roas=2.5),
)

# Google split in two: people who search for the shop by name would mostly buy anyway.
WITH_BRAND = (
    CHANNELS[0],
    ChannelTruth("google_generica", 3500, 21_000, 0.35, alpha=0.2, claimed_roas=4.0),
    ChannelTruth(
        "google_marca", 1500, 2_600, 0.5, alpha=0.1, claimed_roas=15.0, hidden_weight=0.85
    ),
    *CHANNELS[2:],
)
PUSH = 0.6


@dataclass(frozen=True)
class Scenario:
    """How the synthetic shop behaves."""

    description: str
    periods: int = 156
    channels: tuple[ChannelTruth, ...] = CHANNELS
    baseline: float = 70_000
    spend_variation: float = 0.45
    shared_spend: float = 0.0
    demand_driven_spend: float = 0.0
    # Typical size of the unrecorded demand, as a share of the baseline.
    hidden_demand: float = 0.0
    noise: float = 0.04


SCENARIOS: dict[str, Scenario] = {
    "base": Scenario("Tres años de datos y gasto variado. El caso favorable"),
    "two_years": Scenario("Dos años, el mínimo recomendado", periods=104),
    "short": Scenario("Un solo año. La herramienta debe avisar", periods=52),
    "flat_spend": Scenario(
        "Gasto casi constante. La herramienta debe avisar", spend_variation=0.05
    ),
    "correlated": Scenario("Los canales suben y bajan a la vez", shared_spend=0.97),
    "demand_driven": Scenario(
        "Se gasta más cuando ya se iba a vender más, como en campañas de marca",
        demand_driven_spend=0.9,
    ),
    "useless_channel": Scenario(
        "TikTok no aporta ninguna venta y el modelo debería notarlo",
        channels=(*CHANNELS[:3], replace(CHANNELS[3], effect=0.0)),
    ),
    "s_curve": Scenario(
        "Gastar poco casi no se nota: hay que llegar a un mínimo para que funcione",
        channels=tuple(replace(channel, slope=2.0) for channel in CHANNELS),
    ),
    "hidden_demand": Scenario(
        "Se gasta más cuando se espera vender más, por motivos que no están en los datos",
        channels=tuple(replace(channel, hidden_weight=0.6) for channel in CHANNELS),
        hidden_demand=0.08,
    ),
    "brand_search": Scenario(
        "La búsqueda de marca recoge a gente que ya iba a comprar",
        channels=WITH_BRAND,
        hidden_demand=0.08,
    ),
    "meta_drives_search": Scenario(
        "Meta hace que más gente busque la marca, y Google Marca se lleva el mérito",
        channels=tuple(
            replace(channel, hidden_weight=0.6, pushed_by="meta_ads")
            if channel.name == "google_marca"
            else channel
            for channel in WITH_BRAND
        ),
        hidden_demand=0.08,
    ),
    "unusual_channels": Scenario(
        "Al revés de lo habitual: Meta rinde poco y TikTok mucho",
        channels=(
            replace(CHANNELS[0], effect=15_000),
            *CHANNELS[1:3],
            replace(CHANNELS[3], effect=22_000),
        ),
    ),
}


@dataclass(frozen=True)
class SyntheticData:
    """Canonical table of a synthetic shop together with its truth."""

    scenario: str
    seed: int
    table: pd.DataFrame
    contributions: pd.DataFrame
    channels: tuple[ChannelTruth, ...]
    max_spend: dict[str, float]
    config: ClientConfig
    roas: dict[str, float] = field(default_factory=dict)
    marginal_roas: dict[str, float] = field(default_factory=dict)

    def save(self, folder: Path) -> None:
        """Write the raw files of a client, its configuration and the truth to a folder."""
        raw = folder / "raw" / self.config.client
        raw.mkdir(parents=True, exist_ok=True)
        # The tool adds the calendar itself, as it does for a real client.
        columns = [column for column in self.table if column not in CALENDAR]
        self.table[columns].to_csv(raw / self.config.sales_file, index=False)
        save_config(self.config, folder / "config.yaml")
        self.contributions.to_csv(folder / "true_contributions.csv", index=False)
        truth = {
            "scenario": self.scenario,
            "seed": self.seed,
            "l_max": L_MAX,
            "channels": [
                asdict(channel)
                | {
                    "max_spend": self.max_spend[channel.name],
                    "roas": self.roas[channel.name],
                    "marginal_roas": self.marginal_roas[channel.name],
                }
                for channel in self.channels
            ],
        }
        (folder / "truth.json").write_text(json.dumps(truth, indent=2), encoding="utf-8")


def _persistent(n: int, seed: int) -> Array:
    """Standardized demand that nobody records and that lasts several weeks.

    It has its own random numbers, so the shops without it stay as they were.
    """
    shocks = np.random.default_rng([seed, 1]).normal(size=n)
    out = np.empty(n)
    out[0] = shocks[0]
    for t in range(1, n):
        out[t] = 0.8 * out[t - 1] + 0.6 * shocks[t]
    return np.asarray((out - out.mean()) / out.std(), dtype=float)


def generate(scenario: str = "base", seed: int = 42) -> SyntheticData:
    """Create a weekly synthetic shop.

    Spend before the first week is taken as zero, as the engine also assumes.
    """
    spec = SCENARIOS[scenario]
    rng = np.random.default_rng(seed)
    n = spec.periods
    dates = pd.Series(pd.date_range("2023-01-02", periods=n, freq="W-MON"), name=DATE)
    calendar = calendar_features(dates, "ES", weekly=True)
    angle = 2 * np.pi * dates.dt.day_of_year.to_numpy() / 365.25
    promotion = np.where(rng.random(n) < 0.12, rng.choice([0.1, 0.2, 0.3], n), 0.0)
    promotion = np.where(calendar["black_friday"] > 0, 0.3, promotion)
    organic = 9000 * (1 + 0.15 * np.sin(angle)) * rng.lognormal(0, 0.15, n)

    parts: dict[str, Array] = {
        "base": np.full(n, spec.baseline),
        "tendencia": np.linspace(0, 0.12, n) * spec.baseline,
        "estacionalidad": spec.baseline * (0.08 * np.sin(angle) + 0.05 * np.cos(2 * angle)),
        "festivos": -0.10 * spec.baseline * calendar["festivos"].to_numpy(),
        "black_friday": 0.45 * spec.baseline * calendar["black_friday"].to_numpy(),
        "navidad": 0.15 * spec.baseline * calendar["navidad"].to_numpy(),
        "promocion": 0.6 * spec.baseline * promotion,
        "organico": 1.2 * organic,
    }
    hidden = _persistent(n, seed)
    if spec.hidden_demand:
        parts["demanda_oculta"] = spec.hidden_demand * spec.baseline * hidden
    demand = np.sum(list(parts.values()), axis=0) / spec.baseline
    demand = (demand - demand.mean()) / demand.std()
    shared = rng.normal(size=n)

    table = pd.DataFrame({DATE: dates})
    max_spend, roas, marginal = {}, {}, {}
    contributions: dict[str, Array] = {}
    metrics: dict[str, Array] = {}
    for truth in spec.channels:
        own = rng.normal(size=n)
        signal = np.sqrt(1 - spec.shared_spend**2) * own + spec.shared_spend * shared
        weight = spec.demand_driven_spend
        signal = np.sqrt(1 - weight**2) * signal + weight * demand
        weight = truth.hidden_weight
        signal = np.sqrt(1 - weight**2) * signal + weight * hidden
        if truth.pushed_by:
            pusher = contributions[truth.pushed_by]
            pushed = (pusher - pusher.mean()) / pusher.std()
            signal = np.sqrt(1 - PUSH**2) * signal + PUSH * pushed
        sigma = spec.spend_variation
        spend = truth.mean_spend * np.exp(sigma * signal - sigma**2 / 2)
        reference = float(spend.max())
        sales = truth.contribution(spend, reference)
        extra = truth.contribution(spend * 1.01, reference)
        contributions[truth.name] = sales
        max_spend[truth.name] = reference
        roas[truth.name] = float(sales.sum() / spend.sum())
        marginal[truth.name] = float((extra - sales).sum() / (0.01 * spend.sum()))
        impressions = spend / 6 * 1000 * rng.lognormal(0, 0.08, n)
        clicks = impressions * 0.012 * rng.lognormal(0, 0.08, n)
        conversions = COST_PER_CLICK * clicks * truth.claimed_roas / ORDER_VALUE
        metrics |= {
            media_column(truth.name, SPEND): spend,
            media_column(truth.name, IMPRESSIONS): impressions.round(),
            media_column(truth.name, CLICKS): clicks.round(),
            media_column(truth.name, CONVERSIONS): (conversions * rng.lognormal(0, 0.1, n)).round(),
        }
    total = np.sum([*parts.values(), *contributions.values()], axis=0)
    noise = rng.normal(0, spec.noise * float(np.mean(total)), n)
    table[SALES] = total + noise
    table = table.assign(
        **metrics, **{media_column("organico", ORGANIC_METRIC): organic, "promocion": promotion}
    )
    table = pd.concat([table, calendar], axis=1)
    config = ClientConfig(
        client="sintetico",
        brand=BrandConfig(name="una tienda inventada"),
        adstock_window=L_MAX,
        seed=seed,
        channels=[ChannelConfig(name=c.name, adstock=c.kind) for c in spec.channels],  # type: ignore[arg-type]
        organic=["organico"],
        controls=[ControlConfig(name="promocion", expected_sign="positive")],
    )
    return SyntheticData(
        scenario=scenario,
        seed=seed,
        table=table,
        contributions=pd.DataFrame({DATE: dates, **parts, **contributions, "ruido": noise}),
        channels=spec.channels,
        max_spend=max_spend,
        config=config,
        roas=roas,
        marginal_roas=marginal,
    )
