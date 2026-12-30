# Meta Robyn

Revisado el 2026-12-30 sobre la rama `main` de [facebookexperimental/Robyn](https://github.com/facebookexperimental/Robyn).

| Aspecto | Dato |
|---|---|
| Licencia | MIT |
| Última actividad | Último commit en `main`: 2025-06-27. Cero commits en `main` en los últimos 12 meses; en otras ramas solo he visto actividad reciente de Dependabot sobre la web del proyecto. No está marcado como archivado ni obsoleto |
| Versión | R: 3.12.1 en `main` (última etiqueta de git: v3.12.0, 2024-12-19). Python (`robynpy`): 0.3.6, 2025-04-03 |
| Lenguaje | R, con dependencia de Python para Nevergrad. La versión Python es beta, traducida con LLM según su propio README, y sigue exigiendo R y `glmnet` |
| Dependencias | `glmnet`, `prophet`, `nloptr`, `reticulate`, `nevergrad`, `doParallel` |
| Hardware | CPU multinúcleo. Por defecto lanza 5 pruebas de 2.000 iteraciones |
| Documentación | Buena para R (web, `demo.R`, curso de Meta). Escasa para Python |
| Ejemplos | `demo/demo.R` con datos simulados |

## Cómo está hecho (código leído)

- **Adstock** (`R/R/transformation.R`): geométrico recursivo sin normalizar (`x_t + θ·adstock_{t-1}`) y Weibull CDF o PDF. La escala de la Weibull se expresa como cuantil de la ventana temporal.
- **Saturación** (`saturation_hill`): Hill con `alpha` (forma) y `gamma`. El punto de inflexión se interpola entre el mínimo y el máximo observados, así que depende del rango de los datos.
- **"Priors"**: no hay. Se fijan rangos de hiperparámetros y Nevergrad busca dentro de ellos (`R/R/model.R`).
- **Ajuste**: ridge con `glmnet`, coeficientes de medios forzados a no negativos. Objetivos: NRMSE, `DECOMP.RSSD` y, si hay experimentos, MAPE de calibración.
- **`DECOMP.RSSD`** penaliza que la cuota de efecto de un canal se aleje de su cuota de gasto. Es una preferencia incorporada por el reparto actual, y conviene tenerlo presente si el objetivo es justamente cuestionar ese reparto.
- **Contribuciones**: coeficiente por variable transformada. Los intervalos salen de un bootstrap sobre modelos candidatos de un mismo clúster (`R/R/clusters.R`), no de una distribución posterior.
- **Optimización**: `nloptr` (SLSQP o MMA con lagrangiano aumentado).

## Limitaciones para este proyecto

- No ofrece R-hat, ESS, divergencias ni comprobación predictiva posterior, que el encargo exige en la fase 4.
- No admite priors bayesianos ni priors de experimentos en sentido estricto.
- Es R. La versión Python no es una base fiable para producción.
- Sin desarrollo visible en `main` en 18 meses.
