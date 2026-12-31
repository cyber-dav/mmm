"""Command line interface."""

import logging
import warnings
from pathlib import Path
from typing import Annotated

import typer
from yaml import YAMLError

from mmm.config import ClientConfig, load_config
from mmm.evaluation.checks import Check
from mmm.ingest.build import build_dataset, load_dataset
from mmm.ingest.schema import DataError
from mmm.ingest.validation import allows_recommendations
from mmm.optimization.budget import Comparison, Limits, compare, usual_plan
from mmm.pipeline import check_run, fit_run, optimize_run, write_report
from mmm.reporting.formats import channel_name, money, number
from mmm.runs import FIT, Run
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
        run = fit_run(loaded, dataset, runs_dir, quick)
    except ValueError as error:
        raise _fail(error) from error
    _show([Check(**check) for check in run.read_json(f"checks_{FIT}.json")])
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
    typer.echo("Repitiendo el cálculo varias veces. Puede tardar más de diez minutos.")
    try:
        _show(check_run(found, folds))
    except ValueError as error:
        raise _fail(error) from error


@app.command()
def report(run: RunOption = None, runs_dir: RunsOption = RUNS) -> None:
    """Crea el informe para el cliente en un solo archivo HTML."""
    found = _find(runs_dir, run)
    path = write_report(found)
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
        result = optimize_run(found, budget, periods, limits)
    except ValueError as error:
        raise _fail(error) from error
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


@app.command("app")
def open_app(
    root: Annotated[Path, typer.Option(help="Carpeta donde se guardan los datos")] = Path("."),
    port: Annotated[int, typer.Option(min=1024, max=65535, help="Puerto")] = 8420,
    browser: Annotated[bool, typer.Option(help="Abrir el navegador")] = True,
) -> None:
    """Abre la aplicación en el navegador. Solo se puede usar desde este ordenador."""
    import socket
    import threading
    import webbrowser

    import uvicorn

    from mmm.web.app import create_app

    address = f"http://localhost:{port}"
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            typer.echo(f"La aplicación ya está abierta en {address}")
            if browser:
                webbrowser.open(address)
            return
    typer.echo(f"Aplicación abierta en {address}")
    typer.echo("No cierres esta ventana mientras la uses. Para salir, ciérrala.")
    if browser:
        threading.Timer(1.5, webbrowser.open, [address]).start()
    uvicorn.run(create_app(root), host="127.0.0.1", port=port, log_level="warning")


@app.command("sync")
def sync(
    root: Annotated[Path, typer.Option(help="Carpeta donde se guardan los datos")] = Path("."),
    client: Annotated[str | None, typer.Option(help="Solo este cliente")] = None,
    every: Annotated[
        int, typer.Option(min=0, help="Repetir cada tantas horas. Con 0, solo una vez")
    ] = 0,
) -> None:
    """Descarga los datos nuevos de las plataformas conectadas. No calcula nada."""
    import time

    from mmm.connect.service import Connector
    from mmm.web.workspace import Workspace

    connector = Connector(Workspace(root))
    while True:
        failed = False
        for name in [client] if client else [form.client for form in connector.space.clients()]:
            try:
                if not connector.load(name).services:
                    continue
                status = connector.refresh(name)
            except ValueError as error:
                typer.echo(f"{name}: {error}", err=True)
                failed = True
                continue
            for service in status["services"].values():
                if service["connected"] or service["problem"]:
                    done = "actualizado" if service.get("ok") else "con problemas"
                    typer.echo(f"{name}, {service['name']}: {done}")
                    failed |= not service.get("ok")
                    for message in service.get("messages", []):
                        typer.echo(f"  - {message}")
        if not every:
            raise typer.Exit(code=int(failed))
        time.sleep(every * 3600)


@app.command("serve")
def serve(
    domain: Annotated[str, typer.Option(help="Nombre del servidor: mmm.miagencia.com")],
    root: Annotated[Path, typer.Option(help="Carpeta donde se guardan los datos")] = Path("."),
    host: Annotated[str, typer.Option(help="Dirección en la que escucha")] = "127.0.0.1",
    port: Annotated[int, typer.Option(min=1024, max=65535, help="Puerto")] = 8420,
) -> None:
    """Abre la aplicación en un servidor, con usuarios. Necesita HTTPS delante."""
    import uvicorn

    from mmm.web.online import create_online_app

    try:
        online = create_online_app(root, domain)
    except ValueError as error:
        raise _fail(error) from error
    # The addresses of visitors are only believed from the proxy of FORWARDED_ALLOW_IPS.
    # Requests are not listed, since some carry a code of Shopify or Google.
    uvicorn.run(
        online, host=host, port=port, log_level="info", access_log=False, server_header=False
    )


users_app = typer.Typer(help="Personas que pueden entrar en la versión en línea.")
app.add_typer(users_app, name="users")
RootOption = Annotated[Path, typer.Option(help="Carpeta donde se guardan los datos")]


@users_app.command("add")
def add_user(
    name: str,
    reader: Annotated[bool, typer.Option("--reader", help="Solo puede mirar")] = False,
    client: Annotated[
        list[str] | None, typer.Option(help="Con --reader, clientes que ve. Repetible")
    ] = None,
    root: RootOption = Path("."),
) -> None:
    """Crea un usuario y enseña su contraseña una sola vez."""
    from mmm.web.users import UserStore
    from mmm.web.workspace import Workspace

    try:
        for item in client or []:
            Workspace(root).load(item)
        password = UserStore(root).add(name, "lector" if reader else "editor", client or None)
    except ValueError as error:
        raise _fail(error) from error
    typer.echo(
        f"Contraseña de {name}: {password}\nNo se vuelve a enseñar. Puede cambiarla en /clave"
    )


@users_app.command("list")
def list_users(root: RootOption = Path(".")) -> None:
    """Enseña quién puede entrar."""
    from mmm.web.users import UserStore

    for name, user in UserStore(root).load().items():
        seen = "todos los clientes" if user.clients is None else ", ".join(user.clients)
        typer.echo(f"{name}: {'puede cambiar' if user.role == 'editor' else 'solo mira'}, {seen}")


@users_app.command("password")
def reset_password(name: str, root: RootOption = Path(".")) -> None:
    """Pone una contraseña nueva a quien la ha perdido."""
    from mmm.web.users import UserStore

    try:
        password = UserStore(root).change_password(name)
    except ValueError as error:
        raise _fail(error) from error
    typer.echo(f"Contraseña nueva de {name}: {password}")


@users_app.command("remove")
def remove_user(name: str, root: RootOption = Path(".")) -> None:
    """Quita el acceso al momento."""
    from mmm.web.users import UserStore

    try:
        UserStore(root).remove(name)
    except ValueError as error:
        raise _fail(error) from error
    typer.echo(f"{name} ya no puede entrar")
