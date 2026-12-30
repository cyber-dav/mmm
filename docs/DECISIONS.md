# Registro de decisiones

## Pendientes de Gema

| Fecha | Decisión | Propuesta | Motivo |
|---|---|---|---|
| 2026-12-30 | Priors del modelo (antes de la fase 3) | No usar los de la librería; propuesta concreta tras comparar con varios casos sintéticos | En la prueba de la fase 1 inflaron las contribuciones entre un 85 % y un 177 % |

## Tomadas

| Fecha | Decisión | Motivo |
|---|---|---|
| 2026-12-30 | Descartar LightweightMMM | Google declara que ya no tiene soporte |
| 2026-12-30 | El proyecto vive en la raíz del repositorio `mmm`, sin subcarpeta `mmm-tool/` | El repositorio ya es exclusivo de la herramienta |
| 2026-12-30 | Librería base: envolver PyMC-Marketing 1.6.1 (aprobado por Gema) | [COMPARISON.md](research/COMPARISON.md) |
| 2026-12-30 | Commit y push solo de los documentos de la fase 0 (aprobado por Gema). Los siguientes se vuelven a preguntar | Regla del encargo |
| 2026-12-30 | Arrastre geométrico por defecto; Weibull solo por canal y con motivo | Weibull necesita más datos |
| 2026-12-30 | `config/clients/` tampoco se versiona | Los nombres y ajustes de clientes también son datos sensibles |
| 2026-12-30 | El examen con tiendas inventadas exige acertar contribución, ROAS y curva de saturación. El error de cada parámetro se informa, pero no suspende (decidido por Gema) | Jin et al. (2017): β, K y pendiente no siempre son identificables |
| 2026-12-30 | El orgánico se mide, pero no tiene ROAS ni entra en el reparto (decidido por Gema) | No tiene gasto |
| 2026-12-30 | Commit y push de la fase 1, solo esa vez (aprobado por Gema) | Regla del encargo |
| 2026-12-30 | Ante números o fechas ambiguos, parar y preguntar | Un error de miles y decimales pasaría desapercibido y falsearía el ROAS |
| 2026-12-30 | Añadir la dependencia `holidays` | Ligera, licencia MIT, instalada solo en el entorno del proyecto |
| 2026-12-30 | Commit y push a la rama al cerrar cada fase, sin preguntar y nunca con datos de clientes (aprobado por Gema) | Sustituye a las autorizaciones por fase |
