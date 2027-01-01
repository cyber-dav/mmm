"""What makes the sales brought by all the advertising more precise, without losing the truth.

Usage: python notebooks/total_precision_trial.py dev|final OUTPUT_FOLDER
Every variant starts from the current model. Variants are chosen with the ``dev`` shops; the
``final`` ones are only used to judge. Adds one file per finished job, so it can be resumed.
"""

import json
import sys
import time
import warnings
import zlib
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pymc.dims as pmd
from pymc_extras.prior import Prior

from mmm.config import ALL_CHANNELS, ControlConfig, ExperimentConfig
from mmm.features.transforms import Array, hill
from mmm.ingest.schema import DATE, SALES, SPEND, ZONE, media_column
from mmm.models import priors as priors_module
from mmm.models import pymc_marketing_model as engine_module
from mmm.models.media_cap import CappedMMM
from mmm.models.pymc_marketing_model import PyMCMarketingMMM, SamplerSettings
from mmm.optimization.zone_tests import measure_test, propose_tests
from mmm.synthetic import SyntheticData, generate
from mmm.synthetic.generator import SCENARIOS, _persistent
from mmm.synthetic.zones import SpendChange, generate_zones

# Parts joined with "+":
# - concave: a curve that is almost surely not S-shaped.
# - category: an index of searches of the category, that follows demand with its own noise.
# - long: five years of data.
# - blackout: two fortnights of the last year without any advertising in the whole country.
# - pulses: twelve weeks in which each channel is off or doubled, drawn in advance.
# - category16: the same index, known only for the last 70 weeks, as Search Console keeps.
# - categoryled: the same, when the advertising also moves those searches.
# - brandcontrol: searches of the brand, which Meta also causes, as one more factor.
# - mail: the shop also sends emails, more in promotions, and the model knows how many.
# - mailpromo: the same, when it only sends them in promotions.
# - mailunseen: it sends them and the model does not know.
# - soft: as pulses, with a quarter of the usual spend or 1.75 times as much.
# - common: what all the channels share counts as demand (``shared_demand``).
# - zonesNN: all the channels off in some zones, with an error of NN % of what they sell.
# - allzones: a shop of 1,000 orders a week switches everything off in some zones, and the
#   tool chooses them, measures the result and gives it to the model. Nothing is assumed.
# - metaNN: the same with Meta alone.
STAGES: dict[str, tuple[tuple[int, ...], tuple[str, ...], tuple[str, ...]]] = {
    "dev": (
        (801, 802),
        ("base", "hidden_demand", "demand_driven", "s_curve"),
        ("now", "concave", "category", "long", "blackout", "pulses", "zones18", "zones25"),
    ),
    "final": (
        (811, 812, 813),
        (
            "base",
            "hidden_demand",
            "demand_driven",
            "s_curve",
            "correlated",
            "meta_drives_search",
            "unusual_channels",
        ),
        ("now", "pulses", "soft", "zones25", "pulses+zones25"),
    ),
    "zones": (
        (821, 822, 823),
        ("base", "hidden_demand", "demand_driven", "s_curve"),
        (
            "plainzones",
            "allzones",
            "allzones+pulses",
            "plainzones+common",
            "allzones+pulses+common",
        ),
    ),
    "mailpromo": ((801, 802), ("base", "hidden_demand"), ("mailpromo",)),
    "mail": ((801, 802), ("base", "hidden_demand", "demand_driven"), ("mail", "mailunseen")),
    "seo": (
        (801, 802),
        ("hidden_demand", "meta_drives_search", "base"),
        ("now", "category", "category16", "categoryled", "brandcontrol"),
    ),
}
SAMPLER = SamplerSettings(chains=2, cores=1, tune=1000)
LEVEL = (0.05, 0.5, 0.95)


def with_plan(shop: SyntheticData, factors: dict[str, Array]) -> SyntheticData:
    """The same shop if the spend of each channel had been multiplied by these factors."""
    table, contributions = shop.table.copy(), shop.contributions.copy()
    roas, marginal = dict(shop.roas), dict(shop.marginal_roas)
    for truth in shop.channels:
        column, top = media_column(truth.name, SPEND), shop.max_spend[truth.name]
        spend = table[column].to_numpy(dtype=float) * factors[truth.name]
        sales, extra = truth.contribution(spend, top), truth.contribution(spend * 1.01, top)
        table[SALES] += sales - contributions[truth.name]
        contributions[truth.name], table[column] = sales, spend
        roas[truth.name] = float(sales.sum() / spend.sum())
        marginal[truth.name] = float((extra - sales).sum() / (0.01 * spend.sum()))
    return replace(
        shop, table=table, contributions=contributions, roas=roas, marginal_roas=marginal
    )


def blackout(shop: SyntheticData) -> SyntheticData:
    """No advertising during two fortnights, far from the big dates."""
    factor = np.ones(len(shop.table))
    for first in (len(factor) - 42, len(factor) - 18):
        factor[first : first + 2] = 0.0
    return with_plan(shop, {c.name: factor for c in shop.channels})


def pulses(shop: SyntheticData, low: float = 0.0, weeks: int = 12, block: int = 2) -> SyntheticData:
    """Each channel lowered or raised by fortnights, half of the time each, in a drawn order."""
    rng = np.random.default_rng([shop.seed, 21])
    factors = {}
    for channel in shop.channels:
        levels = rng.permutation(np.repeat([low, 2 - low], weeks // block // 2))
        factor = np.ones(len(shop.table))
        factor[-weeks - 14 : -14] = np.repeat(levels, block)
        factors[channel.name] = factor
    return with_plan(shop, factors)


def with_factor(shop: SyntheticData, name: str, values: Array) -> SyntheticData:
    """Add a column that the model uses as one more factor."""
    controls = [*shop.config.controls, ControlConfig(name=name)]
    return replace(
        shop,
        table=shop.table.assign(**{name: values}),
        config=shop.config.model_copy(update={"controls": controls}),
    )


def tested_by_zone(
    scenario: str, seed: int, off: bool, moved: bool, size: float = 0.4, week: int = 110
) -> tuple[SyntheticData, list[ExperimentConfig]]:
    """A shop by zones, with its real test of six weeks and its fortnights after it."""
    plain = generate_zones(scenario, seed, size)
    first = pd.Timestamp(plain.weekly[DATE].min()) + pd.Timedelta(weeks=week)
    past = plain.daily[plain.daily[DATE] < first]
    zones, changes = sorted(plain.weekly[ZONE].unique()), []
    test = propose_tests(past, ALL_CHANNELS, excluded=["zona_00"], durations=(6,))[0]
    if off:
        changes += [SpendChange(c, test.changed, 0.0, week, 7) for c in plain.sold]
    if moved:
        rng = np.random.default_rng([seed, 21])
        for channel in plain.sold:
            for i, level in enumerate(rng.permutation(np.repeat([0.0, 2.0], 3))):
                changes.append(SpendChange(channel, zones, level, week + 12 + 2 * i, 2))
    found = generate_zones(scenario, seed, size, changes=changes)
    sold = {channel: values.sum(axis=0) for channel, values in found.sold.items()}
    shop = replace(
        found.shop,
        contributions=found.shop.contributions.assign(**sold),
        roas=dict(found.roas),
        marginal_roas=dict(found.marginal_roas),
    )
    if not off:
        return shop, []
    last = first + pd.Timedelta(weeks=7, days=-1)
    result = measure_test(
        found.daily, ALL_CHANNELS, test.changed, first.date(), last.date(), excluded=["zona_00"]
    )
    return shop, [result.experiment()]


def standard(values: Array) -> Array:
    """Centred and with deviation one."""
    return np.asarray((values - values.mean()) / values.std(), dtype=float)


def with_category(shop: SyntheticData, led: float = 0.0, known: int | None = None) -> SyntheticData:
    """Add an index that follows the demand nobody records, with a correlation near 0.8.

    ``led`` is how much the advertising moves it, and ``known`` the last weeks with data.
    """
    noise = np.random.default_rng([shop.seed, 22]).normal(size=len(shop.table))
    sold = shop.contributions[[c.name for c in shop.channels]].sum(axis=1).to_numpy(dtype=float)
    values = _persistent(len(shop.table), shop.seed) + 0.7 * noise + led * standard(sold)
    if known is not None:
        # Before, the average: neither more nor less demand than usual.
        values = np.where(np.arange(len(values)) < len(values) - known, 0.0, standard(values))
        values += 1e-9  # so that zero is not read as absence
    return with_factor(shop, "categoria", values)


def with_brand_searches(shop: SyntheticData) -> SyntheticData:
    """Searches of the shop's name, half by people who came anyway and half thanks to Meta."""
    meta = standard(shop.contributions["meta_ads"].to_numpy(dtype=float))
    noise = np.random.default_rng([shop.seed, 25]).normal(size=len(shop.table))
    values = _persistent(len(shop.table), shop.seed) + meta + 0.3 * noise
    return with_factor(shop, "marca", values)


def with_mail(shop: SyntheticData, seen: bool, always: bool = True) -> SyntheticData:
    """Add campaigns by email: most weeks one or two, and two more in each promotion."""
    rng = np.random.default_rng([shop.seed, 26])
    weeks = len(shop.table)
    usual = rng.choice([0, 1, 2], weeks, p=[0.2, 0.5, 0.3])
    sends = usual + 2 * (shop.table["promocion"].to_numpy(dtype=float) > 0)
    if not always:
        sends = sends * (sends >= 2) * (shop.table["promocion"].to_numpy(dtype=float) > 0)
    people = 40_000 * np.linspace(0.7, 1.0, weeks) * sends * rng.lognormal(0, 0.05, weeks)
    sold = 16_000 * people / (people + 90_000)
    sold[1:] += 0.15 * sold[:-1]
    table = shop.table.assign(**{SALES: shop.table[SALES] + sold})
    contributions = shop.contributions.assign(correo=sold)
    shop = replace(shop, table=table, contributions=contributions)
    return with_factor(shop, "correos_enviados", people) if seen else shop


def total_share(shop: SyntheticData) -> float:
    """Real part of the sales that the advertising brought."""
    sold = shop.contributions[[c.name for c in shop.channels]].sum().sum()
    return float(sold / shop.table[SALES].sum())


def meta_test(shop: SyntheticData, error: float) -> ExperimentConfig:
    """Meta off in some zones, as the model already accepts it."""
    truth = shop.channels[0]
    spend = float(shop.table[media_column(truth.name, SPEND)].mean())
    scaled = np.array([spend / shop.max_spend[truth.name]])
    sold = float(truth.effect * hill(scaled, truth.kappa, truth.slope)[0])
    measured = sold * max(1 + error * np.random.default_rng([shop.seed, 23]).normal(), 0.05)
    return ExperimentConfig(
        channel=truth.name,
        spend=spend,
        spend_change=-spend,
        sales_change=-measured,
        sales_error=sold * error,
    )


class TotalMMM(CappedMMM):  # type: ignore[misc]
    """The usual engine with a measure of what all the channels sell together."""

    measure: tuple[float, float] | None = None

    def build_model(self, X: Any, y: pd.Series | None = None, **kwargs: Any) -> None:
        """Add the measure: part of the sales, and its error."""
        super().build_model(X, y, **kwargs)
        if self.measure is None:
            return
        sales = self.model["target_data"].get_value()
        with self.model:
            share = self.model["channel_contribution"].sum() / float(sales.sum() / sales.max())
            pmd.Normal("media_total", mu=share, sigma=self.measure[1], observed=self.measure[0])


def concave(table: pd.DataFrame, config: Any) -> priors_module.PriorSet:
    """As the current start, with an exponent between 0.8 and 1.25 in nine of ten cases."""
    chosen = priors_module.roas_by_channel(table, config)
    slope = Prior("LogNormal", mu=0.0, sigma=0.135, dims=priors_module.CHANNEL)
    return replace(chosen, saturation={**chosen.saturation, "slope": slope})


def run(job: tuple[str, str, int], out: Path) -> None:
    """Fit one shop and write what happened."""
    warnings.filterwarnings("ignore")
    name, scenario, seed = job
    path = out / f"{scenario}-{seed}-{name}.json"
    if path.exists():
        return
    parts, start = name.split("+"), time.time()
    if "long" in parts:
        SCENARIOS[scenario] = replace(SCENARIOS[scenario], periods=260)
    shop, tests = generate(scenario, seed), []
    by_zone = bool({"allzones", "plainzones"} & set(parts))
    if by_zone:
        shop, tests = tested_by_zone(scenario, seed, "allzones" in parts, "pulses" in parts)
    if "long" in parts:
        SCENARIOS[scenario] = replace(SCENARIOS[scenario], periods=156)
    changes: dict[str, Callable[[SyntheticData], SyntheticData]] = {
        "blackout": blackout,
        "pulses": pulses,
        "soft": partial(pulses, low=0.25),
        "category": with_category,
        "category16": partial(with_category, known=70),
        "categoryled": partial(with_category, led=0.5),
        "brandcontrol": with_brand_searches,
        "mail": partial(with_mail, seen=True),
        "mailpromo": partial(with_mail, seen=True, always=False),
        "mailunseen": partial(with_mail, seen=False),
    }
    for part, change in changes.items():
        if part in parts and not by_zone:
            shop = change(shop)
    real, config = total_share(shop), shop.config
    config = config.model_copy(update={"experiments": tests})
    TotalMMM.measure = None
    for part in parts:
        if part.startswith("zones"):
            error = int(part[5:]) / 100
            draw = np.random.default_rng([seed, 24, zlib.crc32(scenario.encode())]).normal()
            TotalMMM.measure = (real * (1 + error * draw), real * error)
        if part.startswith("meta"):
            config = config.model_copy(
                update={"experiments": [meta_test(shop, int(part[4:]) / 100)]}
            )
    config = config.model_copy(update={"shared_demand": "common" in parts})
    engine_module.CappedMMM = TotalMMM  # type: ignore[misc]
    priors_module.PRIOR_SETS["roas_by_channel"] = (
        concave if "concave" in parts else priors_module.roas_by_channel
    )
    model = PyMCMarketingMMM(config, sampler=SAMPLER).fit(shop.table)
    total = model.media_draws().sum(axis=(1, 2)) / shop.table[SALES].sum()
    average, marginal = model.roas_draws()
    result: dict[str, Any] = {
        "variant": name,
        "scenario": scenario,
        "seed": seed,
        "seconds": round(time.time() - start),
        "quality": model.sampling_quality(),
        "total": {"real": real, "range": np.quantile(total, LEVEL).tolist()},
        "channels": [
            {
                "canal": channel,
                "roas": [shop.roas[channel], *np.quantile(average[:, j], LEVEL)],
                "marginal": [shop.marginal_roas[channel], *np.quantile(marginal[:, j], LEVEL)],
            }
            for j, channel in enumerate(model.channels)
        ],
    }
    if {"mail", "mailpromo"} & set(parts):
        people = shop.table["correos_enviados"]
        sold = model.control_draws()["correos_enviados"] * float((people / people.max()).sum())
        result["mail"] = [float(shop.contributions["correo"].sum()), *np.quantile(sold, LEVEL)]
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1), "utf-8")


def read(folder: Path) -> pd.DataFrame:
    """One row per shop and variant."""
    rows = []
    for path in sorted(folder.glob("*.json")):
        r = json.loads(path.read_text("utf-8"))
        (low, mid, high), real = r["total"]["range"], r["total"]["real"]
        row = {k: r[k] for k in ("variant", "scenario", "seed", "seconds")}
        row |= {"real": real, "low": low, "mid": mid, "high": high, "width": high - low}
        row |= {"inside": low <= real <= high, "error": abs(mid / real - 1)}
        row["divergences"] = r["quality"]["divergences"]
        big = r["channels"][:2]
        for key in ("roas", "marginal"):
            row[f"{key}_ratio"] = np.mean([np.log(c[key][3] / c[key][1]) for c in big])
            row[f"{key}_inside"] = np.mean([c[key][1] <= c[key][0] <= c[key][3] for c in big])
        rows.append(row)
    return pd.DataFrame(rows)


if __name__ == "__main__":
    stage, folder = sys.argv[1], Path(sys.argv[2])
    if stage == "read":
        table = read(folder)
        keys = ["variant"] if len(sys.argv) < 4 else ["variant", "scenario"]
        numbers = table.drop(columns=["scenario", "seed"] if len(keys) == 1 else ["seed"])
        out = numbers.groupby(keys).mean().round(2)
        out["shops"] = table.groupby(keys).size()
        print(out.to_string())
        sys.exit()
    seeds, scenarios, names = STAGES[stage]
    folder.mkdir(parents=True, exist_ok=True)
    jobs = [(name, scenario, seed) for seed in seeds for scenario in scenarios for name in names]
    with ProcessPoolExecutor(4) as pool:
        list(pool.map(partial(run, out=folder), jobs))
