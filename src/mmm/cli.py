"""Command line interface."""

import logging
import warnings
from pathlib import Path
from typing import Annotated

import typer
from yaml import YAMLError

from mmm.config import ClientConfig, load_config
from mmm.evaluation.backtest import backtest, backtest_check
from mmm.evaluation.checks import Check, fit_check, plausibility_checks, sampling_checks
from mmm.evaluation.sensitivity import sensitivity, sensitivity_check
from mmm.ingest.build import build_dataset, load_dataset
from mmm.ingest.schema import DataError
from mmm.ingest.validation import allows_recommendations
from mmm.models.pymc_marketing_model import PyMCMarketingMMM, SamplerSettings
from mmm.optimization.budget import Comparison, Limits, compare, optimize, usual_plan
from mmm.reporting.formats import channel_name, money, number
from mmm.reporting.report import build_report
from mmm.runs import BACKTEST, FIT, SENSITIVITY, Run
from mmm.synthetic import SCENARIOS, generate

# Noise from the sampler. Real problems reach the user through the checks.
logging.getLogger("pymc.sampling.forward").setLevel(logging.ERROR)
warnings.filterwarnings("ignore", message="overflow encountered in dot", category=RuntimeWarning)

app = typer.Typer(help="Herramienta de Marketing Mix Model multicliente.", no_args_is_help=True)
ConfigOption = Annotated[Path, typer.Option(exists=True, dir_okay=False, help="Archivo YAML")]
ProcessedOption = Annotated[Path, typer.Option(help="Carpeta de datos preparados")]
RunOption = Annotated[
    str | None, typer.Option("--run", help="Análisis. Sin indicarlo, el último si hay un cliente")
]
RunsOption = Annotated[Path, typer.Option(help="Carpeta de análisis")]
PeriodsOption = Annotated[int, typer.Option(min=1, help="Periodos que dura el presupuesto")]
PROCESSED, RUNS = Path("data/processed"), Path("runs")
MARKS = {"ok": "CORRECTO", "aviso": "AVISO", "fallo": "FALLO"}
# Enough to try the commands; its results are marked as not valid.
QUICK = SamplerSettings(chains=2, cores=2, draws=100, tune=200, target_accept=0.8)


def _load(path: Path) -> ClientConfig:
    try:
        return load_config(path)
    except (ValueError, YAMLError) as error:
        typer.echo(f"Configuración no válida:\n{error}", err=True)
        raise typer.Exit(code=1) from error


@app.command("check-config")
def check_config(config: ConfigOption) -> None:
    """Comprueba que la configuración de un cliente es válida."""
    loaded = _load(config)
    typer.echo(f"Configuración correcta: {loaded.client}, {len(loaded.channels)} canales.")


@app.command()
def ingest(
    config: ConfigOption,
    raw_dir: Annotated[Path, typer.Option(help="Carpeta de datos originales")] = Path("data/raw"),
    out_dir: Annotated[Path, typer.Option(help="Carpeta de salida")] = PROCESSED,
) -> None:
    """Lee los archivos de un cliente, los revisa y prepara la tabla del modelo."""
    loaded = _load(config)
    try:
        dataset = build_dataset(loaded, raw_dir)
    except DataError as error:
        typer.echo(f"No se han podido leer los datos: {error}", err=True)
        raise typer.Exit(code=1) from error
    for issue in dataset.issues:
        typer.echo(f"{'ERROR' if issue.level == 'error' else 'AVISO'}: {issue.message}")
    if dataset.has_errors:
        typer.echo("Hay errores que corregir. No se ha guardado nada.", err=True)
        raise typer.Exit(code=1)
    folder = out_dir / loaded.client
    dataset.save(folder)
    typer.echo(f"Datos preparados: {len(dataset.table)} periodos en {folder}")
    if not allows_recommendations(dataset.issues):
        typer.echo("Con estos datos no se darán recomendaciones de presupuesto con confianza alta.")


@app.command()
def synth(
    scenario: Annotated[str, typer.Option(help=f"Uno de: {', '.join(SCENARIOS)}")] = "base",
    seed: Annotated[int, typer.Option(help="Semilla")] = 42,
    out_dir: Annotated[Path, typer.Option(help="Carpeta de salida")] = Path("data/synthetic"),
) -> None:
    """Crea una tienda inventada cuyo resultado real se conoce."""
    if scenario not in SCENARIOS:
        typer.echo(f"No existe «{scenario}». Opciones: {', '.join(SCENARIOS)}", err=True)
        raise typer.Exit(code=1)
    data = generate(scenario, seed)
    folder = out_dir / scenario
    data.save(folder)
    typer.echo(f"{SCENARIOS[scenario].description}. Guardado en {folder}")
    for name, value in data.roas.items():
        typer.echo(
            f"  {name}: ROAS real {value:.2f}, del siguiente euro {data.marginal_roas[name]:.2f}"
        )


def _fail(error: Exception) -> typer.Exit:
    typer.echo(str(error), err=True)
    return typer.Exit(code=1)


def _find(runs_dir: Path, run_id: str | None) -> Run:
    try:
        return Run.find(runs_dir, run_id)
    except ValueError as error:
        raise _fail(error) from error


def _show(checks: list[Check]) -> None:
    for check in checks:
        typer.echo(f"  {MARKS[check.status]}: {check.message}")


@app.command()
def fit(
    config: ConfigOption,
    processed_dir: ProcessedOption = PROCESSED,
    runs_dir: RunsOption = RUNS,
    quick: Annotated[bool, typer.Option("--quick", help="Prueba rápida, sin validez")] = False,
) -> None:
    """Calcula el modelo de un cliente con los datos ya preparados."""
    loaded = _load(config)
    try:
        dataset = load_dataset(processed_dir / loaded.client)
        typer.echo("Calculando. Suele tardar unos minutos.")
        model = PyMCMarketingMMM(loaded, sampler=QUICK if quick else None).fit(dataset.table)
    except ValueError as error:
        raise _fail(error) from error
    run = Run.create(runs_dir, loaded, dataset, model, draft=quick)
    checks = [
        *sampling_checks(model),
        fit_check(model, dataset.table),
        *plausibility_checks(model, loaded),
    ]
    run.save_checks(FIT, checks)
    model.contributions().to_csv(run.folder / "contributions.csv", index=False)
    model.roas().to_csv(run.folder / "roas.csv", index=False)
    model.response_curves().to_csv(run.folder / "response_curves.csv", index=False)
    _show(checks)
    typer.echo(f"Análisis guardado: {run.id}")
    typer.echo(f"Falta comprobarlo: mmm backtest --run {run.id}")


@app.command("backtest")
def backtest_command(
    run: RunOption = None,
    runs_dir: RunsOption = RUNS,
    folds: Annotated[int, typer.Option(min=1, help="Fechas desde las que predecir")] = 3,
) -> None:
    """Comprueba si el modelo predice bien y si la conclusión depende de los supuestos."""
    found = _find(runs_dir, run)
    config, table, fitted = found.config(), found.dataset().table, found.model()

    def factory(changed: ClientConfig = config) -> PyMCMarketingMMM:
        return PyMCMarketingMMM(changed, sampler=fitted.sampler)

    typer.echo("Repitiendo el cálculo varias veces. Puede tardar más de diez minutos.")
    try:
        result = backtest(factory, table, config.review.holdout_periods, folds)
    except ValueError as error:
        raise _fail(error) from error
    result.to_csv(found.folder / "backtest.csv", index=False)
    checks = [backtest_check(result, config.review.max_wmape)]
    found.save_checks(BACKTEST, checks)
    changes = sensitivity(factory, config, table, fitted)
    changes.to_csv(found.folder / "sensitivity.csv", index=False)
    found.save_checks(SENSITIVITY, [sensitivity_check(changes)])
    _show([*checks, sensitivity_check(changes)])


@app.command()
def report(run: RunOption = None, runs_dir: RunsOption = RUNS) -> None:
    """Crea el informe para el cliente en un solo archivo HTML."""
    found = _find(runs_dir, run)
    path = found.folder / "report.html"
    path.write_text(build_report(found), encoding="utf-8")
    typer.echo(f"Informe creado: {path}")
    if any(check.status == "fallo" for check in found.checks()):
        typer.echo("AVISO: hay comprobaciones sin superar. No lo entregues al cliente.")


def _parse_limits(text: str) -> dict[str, Limits]:
    """Read limits such as ``meta_ads=1000:3000,tiktok=500,google_ads=:2000``."""
    limits: dict[str, Limits] = {}
    for part in filter(None, (piece.strip() for piece in text.split(","))):
        name, equals, amounts = part.partition("=")
        low, colon, high = amounts.partition(":")
        try:
            if not equals or name.strip() in limits:
                raise ValueError
            values = [float(value) if value.strip() else None for value in (low, high)]
            if values == [None, None]:
                raise ValueError
        except ValueError:
            raise ValueError(
                f"No entiendo «{part}». Escribe canal=mínimo:máximo, canal=:máximo o "
                "canal=cantidad fija, sin puntos de miles y sin repetir canal"
            ) from None
        limits[name.strip()] = Limits(*values) if colon else Limits(values[0], values[0])
    return limits


def _show_comparison(result: Comparison, currency: str) -> None:
    typer.echo(f"Resultado: {result.verdict.upper()}")
    for reason in result.reasons:
        typer.echo(f"  - {reason}")
    if result.verdict == "bloqueado":
        return
    for row in result.channels.to_dict("records"):
        before, after = money(row["gasto_actual"], currency), money(row["gasto_nuevo"], currency)
        typer.echo(f"  {channel_name(row['canal'])}: de {before} a {after}")
    _, low, high = result.gain
    typer.echo(
        f"Cambio en ventas por periodo: entre {money(low, currency)} y {money(high, currency)}. "
        f"Probabilidad de vender más: {number(100 * result.probability)} %"
    )


@app.command("optimize")
def optimize_command(
    budget: Annotated[float, typer.Option(help="Presupuesto total")],
    constraints: Annotated[
        str, typer.Option(help="Límites por periodo: meta_ads=1000:3000,tiktok=500")
    ] = "",
    periods: PeriodsOption = 1,
    run: RunOption = None,
    runs_dir: RunsOption = RUNS,
) -> None:
    """Busca el reparto del presupuesto con más ventas y lo añade al informe."""
    found = _find(runs_dir, run)
    try:
        limits = _parse_limits(constraints)
        result = optimize(found.model(), budget / periods, limits, found.blockers())
    except ValueError as error:
        raise _fail(error) from error
    found.write_json(
        "budget.json",
        {
            "budget": budget,
            "periods": periods,
            "constraints": constraints,
            "verdict": result.verdict,
            "gain": result.gain,
            "probability": result.probability,
            "reasons": result.reasons,
            "channels": result.channels.to_dict("records"),
        },
    )
    _show_comparison(result, found.config().currency)


@app.command("what-if")
def what_if(
    spend: Annotated[str, typer.Option(help="Gasto por periodo: meta_ads=3000,google_ads=0")],
    run: RunOption = None,
    runs_dir: RunsOption = RUNS,
) -> None:
    """Simula un cambio de gasto. Los canales que no se indican siguen igual."""
    found = _find(runs_dir, run)
    model = found.model()
    try:
        usual = usual_plan(model)
        plan = usual.copy()
        for name, limits in _parse_limits(spend).items():
            if name not in plan.index or limits.minimum is None or limits.minimum != limits.maximum:
                raise ValueError(f"Indica una cantidad para un canal que exista, no «{name}»")
            plan[name] = limits.minimum
        result = compare(model, plan, usual, found.blockers())
    except ValueError as error:
        raise _fail(error) from error
    _show_comparison(result, found.config().currency)
