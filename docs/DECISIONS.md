# Registro de decisiones

## Pendientes de Gema

| Fecha | Decisión | Propuesta | Motivo |
|---|---|---|---|
| 2026-12-30 | Criterio de recuperación en datos sintéticos (antes de la fase 2) | Tolerancia estricta en contribución, ROAS y curva; error de cada parámetro siempre informado | Jin et al. (2017): β, K y pendiente no siempre son identificables |
| 2026-12-30 | Tratamiento de "orgánico" (fase 2) | Control o medio sin coste, fuera de la reasignación | No tiene gasto |
| 2026-12-30 | Priors del modelo (antes de la fase 3) | No usar los de la librería; propuesta concreta tras comparar con varios casos sintéticos | En la prueba de la fase 1 inflaron las contribuciones entre un 85 % y un 177 % |
| 2026-12-30 | Commit de la fase 1 | Autorizarlo | Regla del encargo |

## Tomadas

| Fecha | Decisión | Motivo |
|---|---|---|
| 2026-12-30 | Descartar LightweightMMM | Google declara que ya no tiene soporte |
| 2026-12-30 | El proyecto vive en la raíz del repositorio `mmm`, sin subcarpeta `mmm-tool/` | El repositorio ya es exclusivo de la herramienta |
| 2026-12-30 | Librería base: envolver PyMC-Marketing 1.6.1 (aprobado por Gema) | [COMPARISON.md](research/COMPARISON.md) |
| 2026-12-30 | Commit y push solo de los documentos de la fase 0 (aprobado por Gema). Los siguientes se vuelven a preguntar | Regla del encargo |
| 2026-12-30 | Arrastre geométrico por defecto; Weibull solo por canal y con motivo | Weibull necesita más datos |
| 2026-12-30 | `config/clients/` tampoco se versiona | Los nombres y ajustes de clientes también son datos sensibles |
