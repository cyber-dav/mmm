"""Command line interface."""

from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError
from yaml import YAMLError

from mmm.config import load_config

app = typer.Typer(help="Herramienta de Marketing Mix Model multicliente.", no_args_is_help=True)


@app.callback()
def main() -> None:
    """Herramienta de Marketing Mix Model multicliente."""


@app.command("check-config")
def check_config(
    config: Annotated[Path, typer.Option(exists=True, dir_okay=False, help="Archivo YAML")],
) -> None:
    """Comprueba que la configuración de un cliente es válida."""
    try:
        loaded = load_config(config)
    except (ValidationError, YAMLError) as error:
        typer.echo(f"Configuración no válida:\n{error}", err=True)
        raise typer.Exit(code=1) from error
    typer.echo(f"Configuración correcta: {loaded.client}, {len(loaded.channels)} canales.")
