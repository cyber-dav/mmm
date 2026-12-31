# MMM multicliente

Herramienta de Marketing Mix Model para una agencia con varias cuentas de ecommerce. Estima cuánto aporta cada canal a las ventas y ayuda a repartir el presupuesto.

> **Fiabilidad:** la herramienta funciona de principio a fin, pero **no aprueba el examen con tiendas inventadas**: el ROAS medio suele salir inflado, sobre todo en canales pequeños. Los rangos contienen el valor real casi siempre en las tiendas sencillas, pero **fallan a menudo en las más realistas**, también el del ROAS marginal, y Google de marca sale muy inflado. Por eso los resultados se dan como rangos y muchas veces la respuesta será «no concluyente». Detalles en [docs/PROGRESS.md](docs/PROGRESS.md).

## Usarla sin comandos, en Windows

1. Descarga esta carpeta y descomprímela en una ruta corta, por ejemplo `C:\MMM`.
2. Haz doble clic en **Abrir Marketing Mix.bat**. La primera vez descarga lo que necesita, dentro de la propia carpeta, y tarda unos minutos.
3. Se abre el navegador. Crea un cliente, sube sus archivos, calcula y mira los resultados.

Los datos se quedan en esa carpeta y nadie puede entrar desde otro ordenador. En Mac o Linux, tras la instalación de abajo: `uv run mmm app`.

## Instalación

Necesitas [uv](https://docs.astral.sh/uv/). Todo se instala en una carpeta aislada del proyecto (`.venv`).

```bash
uv sync
```

## Ejemplo completo con una tienda inventada

```bash
uv run mmm synth --scenario base --out-dir data/synthetic
uv run mmm ingest --config data/synthetic/base/config.yaml --raw-dir data/synthetic/base/raw
uv run mmm fit --config data/synthetic/base/config.yaml       # de 2 a 5 minutos
uv run mmm backtest                                           # de 5 a 15 minutos
uv run mmm optimize --budget 60000 --periods 4
uv run mmm report
```

El último comando indica dónde está el informe: un solo archivo HTML que se abre en el navegador y se puede enviar por correo. `mmm fit --quick` hace una prueba rápida, sin validez para decidir.

## Con un cliente real

1. Copia `config/default.yaml` a `config/clients/<cliente>.yaml` y adáptalo: canales, moneda, país, color y logo.
2. Deja sus archivos en `data/raw/<cliente>/`. Qué pedir: [docs/data_schema.md](docs/data_schema.md).
3. Ejecuta los mismos comandos con `--config config/clients/<cliente>.yaml`. Si hay análisis de varios clientes, `backtest`, `optimize` y `report` piden indicar cuál con `--run <cliente>`.

| Comando | Para qué sirve |
|---|---|
| `mmm check-config` | Revisar la configuración |
| `mmm ingest` | Leer y revisar los datos. Nunca modifica los originales |
| `mmm fit` | Calcular el modelo |
| `mmm backtest` | Comprobar si predice bien y si la conclusión depende de los supuestos. Sin esto no se recomienda ningún reparto |
| `mmm optimize --budget 100000 --constraints "meta_ads=20000:50000,tiktok=:10000"` | Repartir un presupuesto, con un mínimo y un máximo por canal |
| `mmm what-if --spend "tiktok=0"` | Simular un cambio de gasto |
| `mmm report` | Crear el informe |
| `mmm sync` | Descargar los datos de las plataformas conectadas. Solo probado con respuestas simuladas |
| `mmm serve`, `mmm users` | Versión en línea con usuarios. Cómo instalarla: [server/INSTALAR.md](server/INSTALAR.md) |

Cada análisis se guarda en `runs/<cliente>/` con su configuración, una huella de los datos y la versión del código, para poder repetirlo.

## Antes de fiarte de un resultado

- **Correlación no es causalidad.** Si una campaña coincide siempre con las rebajas, el modelo puede confundirlas.
- **Los resultados son rangos, no cifras exactas.**
- **Hay que contrastar con experimentos** de incrementalidad siempre que se pueda. Se añaden en `experiments`, dentro de la configuración.
- **Con menos de dos años de datos, o con un gasto que apenas cambia, la herramienta avisa y no recomienda repartos.**
- **Sin el margen de la tienda no se puede decir si un canal gana dinero.** Con él, los consejos miran el beneficio de la primera compra, sin contar las siguientes.
- **Los datos de clientes no se suben a GitHub.** `data/raw/`, `data/processed/`, `runs/` y `config/clients/` están excluidos.

Cómo se calcula: [docs/methodology.md](docs/methodology.md). Decisiones: [docs/DECISIONS.md](docs/DECISIONS.md).

## Desarrollo

```bash
uv run pytest -m "not slow"   # pruebas rápidas
uv run pytest                 # todas, unos minutos más
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run pre-commit install     # revisa el código antes de cada commit
```
