# Google Meridian

Revisado el 2026-12-30 sobre [google/meridian](https://github.com/google/meridian), commit `c87a5da`.

| Aspecto | Dato |
|---|---|
| Licencia | Apache 2.0 |
| Última actividad | 2026-12-30. 501 commits en 12 meses, 30 autores |
| Versión | 2.3.0 (PyPI, 2026-12-16). 39 versiones publicadas desde enero de 2025 |
| Lenguaje | Python. El README pide 3.11 a 3.13; los metadatos de PyPI, 3.10 o superior |
| Dependencias | TensorFlow 2.21, JAX y una versión nocturna fijada de TensorFlow Probability (`tfp-nightly`). JAX es el motor por defecto, pero TensorFlow se instala igualmente |
| Tamaño | 73 paquetes, unos 831 MB de descarga (Linux, Python 3.12, sin GPU) |
| Hardware | El README recomienda al menos una GPU (probado en T4 con 16 GB de RAM). Funciona en CPU. Sin soporte oficial de GPU en macOS |
| Documentación | Muy buena: guía de modelado, matemáticas y API en [developers.google.com/meridian](https://developers.google.com/meridian) |
| Ejemplos | Nueve notebooks en `demo/`: inicio, alcance y frecuencia, calibración, embudo completo, escenarios |

## Cómo está hecho (código leído)

- **Adstock** (`meridian/model/adstock_hill.py`): geométrico `α^l` o binomial `(1 - l/W)^(1/α - 1)`, normalizado y configurable por canal (`adstock_decay_spec`). **No hay Weibull** (`ADSTOCK_DECAY_FUNCTIONS` solo contiene esos dos).
- **Saturación**: Hill, `x^s / (x^s + ec^s)`. Por defecto la pendiente está fijada en 1 para medios de pago, es decir, curva cóncava.
- **Priors por defecto** (`prior_distribution.py`): `alpha ~ Uniform(0,1)`, `ec ~ TruncatedNormal(0.8, 0.8, 0.1, 10)`, `slope = 1`, `sigma ~ HalfNormal(5)` y, sobre todo, **prior directo sobre el ROI**: `LogNormal(0.2, 0.9)`. También admite prior sobre ROI marginal o sobre contribución.
- **Tendencia y estacionalidad**: por nudos (*knots*). En un modelo nacional el valor por defecto es un solo nudo, o sea, línea base constante si no se configura.
- **Contribuciones** (`analyzer.py`, `incremental_outcome`): diferencia contrafactual entre el gasto real y gasto cero, por cada muestra de la posterior.
- **Calibración**: módulo propio que convierte experimentos en priors de ROI.
- **Optimización** (`optimizer.py`): búsqueda por ascenso sobre una rejilla de gasto, con límites por canal.

## Limitaciones para este proyecto

- No cumple el requisito de Weibull por canal, y añadirlo implica modificar código interno. El propio README avisa de que integrar *pull requests* externos les resulta muy difícil.
- Está orientado a datos por zona geográfica. Funciona a nivel nacional, pero el propio código advierte de problemas de identificabilidad y convergencia en ese caso para algunas configuraciones.
- Su resumen de R-hat usa por defecto un umbral de 1,2, frente al 1,01 que pide el encargo. Es configurable.
- Es la opción más pesada, y depende de una versión nocturna de TFP.

## Lo que merece la pena copiar

El prior sobre ROI es más fácil de explicar y de justificar ante un cliente que un prior sobre un coeficiente β abstracto.
