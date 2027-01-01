"""Steps of an analysis, shared by the commands and the application."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from mmm.config import ClientConfig
from mmm.evaluation.backtest import backtest, backtest_check
from mmm.evaluation.checks import (
    Check,
    fit_check,
    plausibility_checks,
    sampling_checks,
    weak_channels,
)
from mmm.evaluation.customers import (
    customers_reading,
    enough_history,
)
from mmm.evaluation.email import email_reading
from mmm.evaluation.google import google_config, google_reading
from mmm.evaluation.promotions import promotion_effects
from mmm.evaluation.sensitivity import sensitivity, sensitivity_check
from mmm.evaluation.zone_panel import read_zones
from mmm.features.design import MIN_SHARED_CHANNELS
from mmm.ingest.build import Dataset
from mmm.ingest.join import ZONES
from mmm.ingest.schema import DataError
from mmm.models.pymc_marketing_model import PyMCMarketingMMM, SamplerSettings
from mmm.optimization.budget import Comparison, Limits, optimize, unproven
from mmm.optimization.total import TotalBudget, total_budget
from mmm.reporting.report import build_report
from mmm.runs import (
    BACKTEST,
    CUSTOMERS,
    EMAIL,
    FIT,
    GOOGLE,
    OTHER_WAY,
    SENSITIVITY,
    TOTAL,
    ZONE_PANEL,
    Run,
)

# Enough to try the tool; its results are marked as not valid.
QUICK = SamplerSettings(chains=2, cores=2, draws=100, tune=200, target_accept=0.8)
Step = Callable[[str], None]


def _silent(_: str) -> None:
    pass


def fit_run(config: ClientConfig, dataset: Dataset, runs_dir: Path, quick: bool) -> Run:
    """Fit the model, save it as a new run and check the calculation."""
    sampler = QUICK if quick else None
    model = PyMCMarketingMMM(config, sampler=sampler).fit(dataset.table)
    run = Run.create(runs_dir, config, dataset, model, draft=quick)
    checks = [
        *sampling_checks(model),
        fit_check(model, dataset.table),
        *plausibility_checks(model, config),
    ]
    run.save_checks(FIT, checks)
    model.contributions().to_csv(run.folder / "contributions.csv", index=False)
    model.roas().to_csv(run.folder / "roas.csv", index=False)
    model.response_curves().to_csv(run.folder / "response_curves.csv", index=False)
    if (zones := zone_panel(config, dataset)) is not None:
        run.write_json(ZONE_PANEL, zones)
    if enough_history(dataset.table, config):
        run.write_json(CUSTOMERS, customers_reading(model, dataset.table, config))
    if (email := email_reading(model, dataset.table)) is not None:
        run.write_json(EMAIL, email)
    if config.dips:
        effects = promotion_effects(model)
        effects.to_csv(run.folder / "promotions.csv", index=False)
    if needs_other_way(config):
        other = config.model_copy(update={"shared_demand": True})
        PyMCMarketingMMM(other, sampler=sampler).fit(dataset.table).save(run.folder / OTHER_WAY)
    if config.brand_searches is not None:
        second = PyMCMarketingMMM(google_config(config), sampler=sampler).fit(dataset.table)
        run.write_json(GOOGLE, google_reading(second, config))
    return run


def zone_panel(config: ClientConfig, dataset: Dataset) -> dict[str, Any] | None:
    """What the comparison between zones says. None if there are no sales by zone.

    Returns:
        ``channels``, with one entry per channel whose spend is known by zone, and ``error``
        with the reason if the zones could not be compared.
    """
    zones = dataset.extras.get(ZONES)
    if zones is None:
        return None
    try:
        found = read_zones(zones, config.channel_names)
    except DataError as error:
        return {"channels": [], "error": str(error)}
    rows = [
        {
            "canal": reading.channel,
            "roas_marginal": reading.roas_marginal[0],
            "roas_marginal_minimo": reading.roas_marginal[1],
            "roas_marginal_maximo": reading.roas_marginal[2],
            "movimiento": reading.movement,
            "util": reading.usable,
            "motivos": reading.notes,
        }
        for reading in found
    ]
    return {"channels": rows, "error": None}


def needs_other_way(config: ClientConfig) -> bool:
    """Whether to calculate twice, because nobody knows if budgets follow sales."""
    enough = len(config.channels) >= MIN_SHARED_CHANNELS
    return config.demand_unsure and not config.shared_demand and enough


def total_run(run: Run) -> TotalBudget | None:
    """Advice on the total budget. None if the margin of the client is not known."""
    config = run.config()
    if config.margin is None:
        return None
    ways = run.ways()
    tested = {experiment.channel for experiment in config.experiments}
    held = {*unproven(config), *(set(weak_channels(ways[0])) - tested)}
    result = total_budget(ways, config.margin, held=held, blockers=run.blockers())
    run.write_json(TOTAL, result.to_dict())
    return result


def check_run(run: Run, folds: int = 3, step: Step = _silent) -> list[Check]:
    """Predict unseen periods and refit with other assumptions.

    Args:
        run: Fitted run.
        folds: Dates to predict from.
        step: Told which part starts, once per fit.
    """
    config, table, fitted = run.config(), run.dataset().table, run.model()

    def factory(label: str) -> Callable[..., PyMCMarketingMMM]:
        def create(changed: ClientConfig = config) -> PyMCMarketingMMM:
            step(label)
            return PyMCMarketingMMM(changed, sampler=fitted.sampler)

        return create

    result = backtest(
        factory("Comprobando si predice bien"), table, config.review.holdout_periods, folds
    )
    result.to_csv(run.folder / "backtest.csv", index=False)
    prediction = backtest_check(result, config.review.max_wmape)
    run.save_checks(BACKTEST, [prediction])
    changes = sensitivity(factory("Probando con otros supuestos"), config, table, fitted)
    changes.to_csv(run.folder / "sensitivity.csv", index=False)
    order = sensitivity_check(changes)
    run.save_checks(SENSITIVITY, [order])
    return [prediction, order]


def optimize_run(
    run: Run,
    budget: float,
    periods: int,
    limits: dict[str, Limits],
    model: PyMCMarketingMMM | None = None,
) -> Comparison:
    """Find the best split of a budget and add it to the run."""
    model = model or run.model()
    result = optimize(
        model,
        budget / periods,
        limits,
        run.blockers(),
        held=[name for name in unproven(run.config()) if name not in limits],
        fixed=[name for name in weak_channels(model) if name not in limits],
    )
    result.reasons.extend(google_warning(run, result))
    run.write_json(
        "budget.json",
        {
            "budget": budget,
            "periods": periods,
            "limits": {name: [limit.minimum, limit.maximum] for name, limit in limits.items()},
            "verdict": result.verdict,
            "gain": result.gain,
            "probability": result.probability,
            "reasons": result.reasons,
            "channels": result.channels.to_dict("records"),
        },
    )
    return result


def google_warning(run: Run, result: Comparison) -> list[str]:
    """Warn when the plan gives Google more money, since the main fit tends to overrate it."""
    searches = run.config().brand_searches
    if searches is None or result.verdict == "bloqueado":
        return []
    rows = result.channels[result.channels["canal"].isin(searches.channels)]
    if rows["gasto_nuevo"].sum() <= rows["gasto_actual"].sum() * 1.01:
        return []
    return [
        "El plan sube Google, y este reparto usa el cálculo general, que suele darle ventas de "
        "más. Compáralo con el cálculo propio de Google antes de mover dinero"
    ]


def write_report(run: Run) -> Path:
    """Write the client report inside the run."""
    if run.total() is None and not run.blockers():
        total_run(run)
    path = run.folder / "report.html"
    path.write_text(build_report(run), encoding="utf-8")
    return path
