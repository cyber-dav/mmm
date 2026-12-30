# Comparativa de librerías MMM y recomendación

Fecha: 2026-12-30. Fichas: [Robyn](robyn.md) · [Meridian](meridian.md) · [PyMC-Marketing](pymc-marketing.md) · [LightweightMMM](lightweight-mmm.md)

## Recomendación

**Envolver PyMC-Marketing (versión fijada) detrás de nuestra interfaz `BaseMMM`**, con un adstock propio que permita elegir geométrico o Weibull por canal.

## Tabla comparativa

| | Robyn | Meridian | PyMC-Marketing | LightweightMMM |
|---|---|---|---|---|
| Licencia | MIT | Apache 2.0 | Apache 2.0 | Apache 2.0 |
| Commits en 12 meses | 0 en `main` | 501 | 696 | 0 |
| Última versión | R 3.12.1 / Python 0.3.6 beta | 2.3.0 (dic. 2026) | 1.6.1 (dic. 2026) | 0.1.9 (may. 2023) |
| Lenguaje | R | Python | Python | Python |
| Método | Ridge + Nevergrad | Bayesiano, NUTS | Bayesiano, NUTS | Bayesiano, NUTS |
| Adstock geométrico | Sí | Sí | Sí | Sí |
| Adstock Weibull | Sí | **No** | Sí | No |
| Tipo de adstock por canal | No (uno por modelo) | Sí (geométrico o binomial) | Con una subclase propia | No |
| Saturación | Hill | Hill | Hill, logística y otras | Hill, potencia |
| Priors configurables | No (rangos) | Sí, incluso sobre ROI | Sí, por canal | Sí |
| Calibración con experimentos | Sí, como objetivo | Sí, como prior de ROI | Sí, como verosimilitud | Manual |
| R-hat, ESS, divergencias | No aplica | Sí | Sí (ArviZ) | Sí (NumPyro) |
| Validación temporal | Partición train/val/test | Holdout | Ventanas temporales incluidas | Manual |
| Optimización con límites | Sí | Sí | Sí, con medidas de riesgo | Sí |
| Descarga | No medida (R) | 831 MB, 73 paquetes | 185 MB, 54 paquetes | No medida |
| GPU | No | Recomendada | Opcional | Opcional |

Tamaños: suma de *wheels* para Linux y Python 3.12 calculada con `uv pip compile`, sin instalar nada. Ya instalados ocupan más.

## ¿Construir desde cero o envolver?

| Opción | A favor | En contra |
|---|---|---|
| **A. Envolver PyMC-Marketing** (recomendada) | Cubre casi todo el encargo: Weibull, Hill, calibración, contribuciones, optimización y validación temporal. Código usado y probado por mucha gente. Es PyMC por debajo, así que se puede bajar de nivel | API cambiante; el adstock por canal hay que escribirlo |
| B. Modelo propio sobre PyMC | Control total, unos 137 MB, adstock por canal natural | Hay que escribir y validar calibración, contribuciones, optimización y curvas. Más riesgo de errores estadísticos propios |
| C. Modelo propio sobre NumPyro | Ligero (156 MB, 21 paquetes) y rápido en teoría | Los mismos costes que B, con menos piezas reutilizables para MMM |
| D. Envolver Meridian | Mejor documentación y priors sobre ROI | No tiene Weibull, es la más pesada, está pensada para datos por zona |

**Por qué A y no D.** El encargo pide Weibull por canal, y el caso principal es una agencia con ecommerce normalmente a nivel nacional y en CPU. Meridian falla en lo primero y rinde mejor en el escenario contrario. Si algún día Weibull deja de ser importante y hay datos por provincia, Meridian vuelve a ser candidata.

**Por qué A y no B.** Lo que se ahorra es justo lo más fácil de hacer mal. `BaseMMM` deja abierta la salida: si PyMC-Marketing da problemas, B se implementa detrás de la misma interfaz sin tocar ingesta, informe ni CLI.

## Condiciones de la recomendación

1. Versión exacta en el *lockfile*. Actualizar es una tarea deliberada, con la prueba de recuperación en verde.
2. Ningún módulo fuera de `src/mmm/models/` importa PyMC-Marketing.
3. En la fase 1 se comprueba antes que nada el adstock mixto por canal: contribuciones, curvas, guardado y optimizador. Si algo no funciona, paro y propongo pasar a B.

## Lo que aún no está comprobado

- **Tiempos de ajuste.** No he ejecutado ninguna librería. La [charla de PyData Boston 2025](https://pretalx.com/pydata-boston-2025/talk/XRQFLN) que compara Meridian y PyMC-Marketing la firma PyMC Labs, parte interesada, y su resumen no publica cifras. Se medirá en la fase 1.
- **Que el adstock mixto funcione de extremo a extremo.** Deducido del código, no ejecutado.

## Lo que dicen los papers y afecta al encargo

**[Jin et al. (2017)](https://research.google/pubs/bayesian-methods-for-media-mix-modeling-with-carryover-and-shape-effects/)** ([PDF](https://storage.googleapis.com/gweb-research2023-media/pubtools/3806.pdf)) define el modelo que siguen Meridian, LightweightMMM y PyMC-Marketing: adstock, Hill y efectos aditivos.

- Los parámetros de β·Hill son "essentially unidentifiable in some scenarios": combinaciones distintas dan casi la misma curva dentro del gasto observado.
- Con dos años de datos semanales los priors dominan. En su simulación, el efecto de un canal a gasto medio salió con un sesgo de -39,7 % con dos años, frente a -0,2 % con sesenta.

**[Chan y Perry (2017)](https://research.google/pubs/challenges-and-opportunities-in-media-mix-modeling/)** ([PDF](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/2d0395bc7d4d13ddedef54d744ba7748e8ba8dd1.pdf)) repasa los límites del MMM.

- Regla práctica: entre 7 y 10 datos por parámetro.
- Varios modelos con R² de 0,98 o 0,99 discrepaban en el reparto de presupuesto. Un buen ajuste no valida el ROAS.
- El sesgo de selección es el mayor obstáculo, sobre todo en búsqueda de pago y remarketing.

### Consecuencias

1. **Pocos datos por parámetro.** Siete canales con cuatro parámetros cada uno son 28, más unos 12 de base y controles. Con 104 semanas salen unos 2,6 datos por parámetro, muy por debajo de la regla. Habrá que usar priors informativos y agrupar canales pequeños. Usar datos diarios suma filas, pero no tanta información nueva.
2. **La prueba de recuperación debe distinguir.** Con dos años es previsible que `K`, la pendiente y β no se recuperen por separado aunque la curva, la contribución y el ROAS sí. Propongo exigir tolerancia estricta sobre contribución, ROAS y curva dentro del gasto observado, e informar siempre del error de cada parámetro sin ocultarlo. Lo decides tú antes de la fase 2.
3. **Google Ads de marca y remarketing** saldrán sobrevalorados sin un control de demanda, como el volumen de búsquedas de marca. Conviene separarlos en el esquema de datos.
4. **"Orgánico" no tiene gasto**, así que no tiene ROAS ni entra en la reasignación. Se tratará como variable de control o como medio sin coste, a decidir en la fase 2.
