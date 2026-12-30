# Google LightweightMMM

Revisado el 2026-12-30 sobre [google/lightweight_mmm](https://github.com/google/lightweight_mmm), commit `dd83700`.

**Estado: sin soporte. Descartada.** El README dice: "LMMM is not supported anymore, so we **highly** recommend you switch to Meridian". Google mantiene una [guía de migración](https://developers.google.com/meridian/docs/migrate).

| Aspecto | Dato |
|---|---|
| Licencia | Apache 2.0 |
| Última actividad | 2025-06-17, solo mantenimiento menor. Cero commits en 12 meses |
| Versión | 0.1.9 (2023-05-23) |
| Lenguaje | Python |
| Dependencias | NumPyro, JAX, TensorFlow. Fija `matplotlib==3.6.1` y `seaborn==0.11.1`, de 2022 o antes, lo que complica instalarla en un Python actual |
| Hardware | CPU o GPU a través de JAX |
| Documentación | Correcta, pero congelada |
| Ejemplos | Notebooks en `examples/` |

## Cómo está hecho (código leído)

- **Tres variantes** (`models.py`): `adstock`, `hill_adstock` y `carryover` (retardado de Jin et al., 13 periodos). Se elige una para todos los canales. Sin Weibull.
- **Priors**: `lag_weight ~ Beta(2,1)`, que favorece efectos largos; `ec50` y `slope ~ Gamma(1,1)`; coeficiente de medios `HalfNormal` con escala igual a la cuota de gasto que el usuario pasa como `media_prior`.
- **Estructura**: intercepto, tendencia potencial, Fourier, día de la semana y controles.
- **Optimización**: SLSQP de SciPy.

## Lo útil

Es un código corto y legible, buena referencia de cómo cabe un MMM completo en unos cientos de líneas de NumPyro.
