"""Command line interface."""

from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError
from yaml import YAMLError

from mmm.config import ClientConfig, load_config
from mmm.ingest.build import build_dataset
from mmm.ingest.schema import DataError
from mmm.ingest.validation import allows_recommendations
from mmm.synthetic import SCENARIOS, generate

app = typer.Typer(help="Herramienta de Marketing Mix Model multicliente.", no_args_is_help=True)
ConfigOption = Annotated[Path, typer.Option(exists=True, dir_okay=False, help="Archivo YAML")]


def _load(path: Path) -> ClientConfig:
    try:
        return load_config(path)
    except (ValidationError, YAMLError) as error:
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
    out_dir: Annotated[Path, typer.Option(help="Carpeta de salida")] = Path("data/processed"),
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
