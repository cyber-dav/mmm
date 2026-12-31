# MMM multicliente

Herramienta de Marketing Mix Model para una agencia con varias cuentas de ecommerce. Estima cuánto aporta cada canal a las ventas y ayuda a repartir el presupuesto.

> **Estado: en construcción (fase 4).** Ya revisa datos, calcula el modelo y lo comprueba desde Python. **No aprueba el examen de fiabilidad**: los ROAS medios suelen salir inflados. Todavía no hay informe. Consulta [docs/PROGRESS.md](docs/PROGRESS.md).

## Instalación

Necesitas [uv](https://docs.astral.sh/uv/). Todo se instala en una carpeta aislada del proyecto (`.venv`).

```bash
uv sync
uv run mmm synth --scenario base        # crea una tienda inventada
uv run mmm ingest --config config/clients/<cliente>.yaml
```

Qué datos hacen falta y dónde ponerlos: [docs/data_schema.md](docs/data_schema.md). Cómo se calcula: [docs/methodology.md](docs/methodology.md).

## Desarrollo

```bash
uv run pytest -m "not slow"   # pruebas rápidas
uv run pytest                 # todas; test_recovery falla, ver docs/PROGRESS.md
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run pre-commit install     # revisa el código antes de cada commit
```

## Antes de fiarte de un resultado

- **Correlación no es causalidad.** Si una campaña coincide siempre con las rebajas, el modelo puede confundirlas.
- **Los resultados son rangos, no cifras exactas.**
- **Hay que contrastar con experimentos** de incrementalidad siempre que se pueda.
- **Los datos de clientes no se suben a GitHub.** `data/raw/`, `data/processed/` y `config/clients/` están excluidos.
