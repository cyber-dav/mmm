# PyMC-Marketing

Revisado el 2026-12-30 sobre [pymc-labs/pymc-marketing](https://github.com/pymc-labs/pymc-marketing), commit `98d59dcd`.

| Aspecto | Dato |
|---|---|
| Licencia | Apache 2.0 |
| Última actividad | 2026-12-30. 696 commits en 12 meses, 65 autores |
| Versión | 1.6.1 (2026-12-22). La 1.0.0 salió el 2026-08-07 |
| Lenguaje | Python 3.12 o superior |
| Dependencias | PyMC 6.5, PyTensor, ArviZ 1.x, xarray, scikit-learn. Muestreadores alternativos opcionales: nutpie, NumPyro, BlackJAX |
| Tamaño | 54 paquetes, unos 185 MB de descarga (268 MB con nutpie) |
| Hardware | CPU. GPU opcional a través de JAX |
| Documentación | Muy amplia, con decenas de notebooks de MMM. Artículo revisado en [JOSS](https://doi.org/10.21105/joss.10805) |
| Ejemplos | Calibración con *lift tests*, ROAS, validación temporal, presupuesto, sensibilidad a priors, embudo |

## Cómo está hecho (código leído)

- **Adstock** (`mmm/transformers.py`, `mmm/components/adstock.py`): geométrico, retardado, binomial, **Weibull PDF y Weibull CDF**, por convolución y normalizados por defecto.
- **Saturación** (`mmm/components/saturation.py`): logística, Hill, Michaelis-Menten, tanh, raíz y logarítmica, entre otras. Hill se calcula en escala logarítmica para evitar desbordamientos con gasto cero.
- **Priors por defecto**: `alpha ~ Beta(1,3)`; Weibull PDF `lam ~ Gamma(μ=2, σ=1)`, `k ~ Gamma(μ=3, σ=1)`; Hill `slope`, `kappa` y `beta ~ HalfNormal(1.5)`; controles `Normal(0,2)`; Fourier `Laplace(0,1)`. Todos se cambian por configuración y admiten valores por canal.
- **Escalado**: gasto y ventas se dividen por su máximo. Los priors se interpretan en esa escala.
- **Estructura** (`mmm/mmm.py`, `build_model`): `intercepto + Σ canales + controles + Fourier anual + efectos adicionales`, donde encajan tendencia y festivos. Coincide con el modelo base del encargo.
- **Contribuciones**: con enlace identidad, cada término en su escala original, por muestra de la posterior.
- **Calibración**: `add_lift_test_measurements` añade el experimento como verosimilitud sobre la curva de saturación. `add_cost_per_target_calibration` permite calibrar por coste.
- **Optimización**: SLSQP con límites por canal y funciones de utilidad que tienen en cuenta el riesgo (VaR, CVaR, entre otras).
- **Validación temporal**: `TimeSliceCrossValidator` incluido.

## Limitaciones para este proyecto

- **Una sola clase de adstock por modelo.** `MMM(adstock=...)` acepta un único objeto para todos los canales. Mezclar geométrico y Weibull por canal exige escribir una subclase propia de `AdstockTransformation`, que es un punto de extensión documentado. La alternativa, `MediaMuEffect`, suma los canales y pierde el desglose. Las transformaciones propias reciben comprobaciones y avisos adicionales en algunas funciones de incrementalidad.
- **La API se mueve rápido**: ocho versiones entre agosto y diciembre de 2026, con módulos renombrados y avisos de obsolescencia. Hay que fijar versión y aislarla detrás de una interfaz propia.
- **Es joven en 1.x y corrige errores de fondo**: el código documenta que hasta la 1.2.0 la Weibull CDF aplicaba un peso de más. Refuerza la necesidad de pruebas propias por transformación.
- Los priors por defecto son genéricos. No deben usarse sin revisar.
