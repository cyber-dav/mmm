# Progreso

## Fase 0: investigación (2026-12-30)

**Plan:** revisar estado, licencia y dependencias de las cuatro librerías; leer su código de adstock, saturación, priors y contribuciones; contrastar con los papers; recomendar y parar.

**Hecho**
- Fichas de las cuatro librerías y comparativa en `docs/research/`.
- Código fuente leído en clones locales, fuera de este repositorio.
- Tamaño de las dependencias calculado sin instalar nada.

**Sin hacer o sin comprobar**
- No se ha ejecutado ninguna librería, así que no hay tiempos de ajuste propios.
- No hay pruebas que ejecutar: esta fase no tiene código.
- De los papers se han consultado resúmenes automáticos de los PDF, no el texto completo línea a línea.

**Estado:** cerrada. Gema aprobó PyMC-Marketing el 2026-12-30.

## Fase 1: entorno y estructura (2026-12-30)

**Plan:** crear la estructura, instalar PyMC-Marketing 1.6.1 en un entorno aislado, configurar las revisiones de calidad y comprobar antes que nada que se puede mezclar arrastre geométrico y Weibull.

**Hecho**
- Entorno `.venv` con versiones fijadas en `uv.lock` (692 MB instalado).
- `PerChannelAdstock`: geométrico o Weibull por canal. Es la extensión que faltaba en PyMC-Marketing.
- Configuración por cliente validada (`mmm check-config`) y carpetas de datos excluidas de git.
- `ruff`, `mypy` estricto, `pytest` y `pre-commit`.

**Pruebas:** 13 de 13 pasan (12 rápidas y 1 de ajuste corto). `ruff` y `mypy` sin errores.

**Prueba del motor con datos inventados** (`notebooks/phase1_engine_check.py`): 130 semanas, tres canales, un solo conjunto de datos.

Funciona: ajuste, contribuciones, curvas, guardado y carga con predicciones idénticas, y optimizador con límites. Tarda entre 45 y 120 segundos en 4 núcleos.

Error en la contribución total de cada canal según los priors usados:

| Priors | Meta | YouTube | Google | Verdad dentro del rango del 90 % | Diagnósticos |
|---|---|---|---|---|---|
| Por defecto de la librería | +177 % | +107 % | +85 % | 3 de 3, con rangos enormes | 4 divergencias, R-hat por encima de 1,01 |
| Jin et al. (2017) | +28 % | -8 % | -23 % | 3 de 3 | 6 divergencias, R-hat 1,015 |
| Curva cóncava, como Meridian | +5 % | -18 % | -30 % | **2 de 3** (Google queda fuera) | 0 divergencias, R-hat 1,005 |

**Lectura honesta**
- Los priors por defecto **no sirven** para dar cifras de contribución o ROAS.
- **Ninguna de las tres opciones pasa todavía** los criterios de la fase 4: dos fallan los diagnósticos y la tercera deja un canal fuera de su rango.
- La forma del arrastre sí se recupera bien en los tres canales con los dos juegos de priors publicados. Con los de la librería no se comparó.
- El reparto de presupuesto fue mucho más estable que las cifras: las tres opciones logran más del 99 % de las ventas máximas posibles, frente al 95 % de repartir a partes iguales. Es un solo caso con el canal débil en su mínimo, y no permite generalizar.
- Es un solo conjunto de datos. La validación seria, con varios, corresponde a las fases 2 a 4.

**Estado:** cerrada.

## Fase 2: datos (2026-12-30)

**Plan:** definir los datos de entrada, crear tiendas sintéticas con verdad conocida, revisar la calidad de los datos y leer descargas CSV de Meta y Google Ads.

**Hecho**
- [Esquema de datos](data_schema.md) con la lista de lo que hay que pedir a cada cliente.
- `mmm synth`: siete tiendas sintéticas. Una favorable, una con dos años de datos, y cinco difíciles: un solo año, gasto casi constante, canales que se mueven a la vez, gasto que sigue a la demanda y un canal que no aporta nada.
- `mmm ingest`: lee, une y revisa los archivos de un cliente, sin modificar los originales, y guarda una huella de los datos.
- Festivos nacionales, Black Friday y Navidad automáticos. Añadida la dependencia ligera `holidays` (MIT).
- Transformaciones de referencia en NumPy, comprobadas contra las del motor.

**Pruebas:** 99 de 99 pasan. `ruff` y `mypy` sin errores. La tienda favorable no produce avisos falsos en 20 semillas distintas.

**Sin comprobar o limitado**
- Los lectores de Meta y Google **no se han probado con descargas reales**, solo con ejemplos escritos a mano a partir de documentación pública. Es el riesgo principal de esta fase.
- Si se gasta más justo cuando ya se iba a vender más, ninguna revisión lo detecta. Es la tienda `demand_driven`, y medirá cuánto se equivoca el modelo.
- Las tiendas sintéticas usan la misma familia de fórmulas que el modelo, así que son un examen necesario pero favorable. Acertar en ellas no garantiza acertar con un cliente real.
- Los umbrales de los avisos son criterio propio.
- No hay festivos autonómicos, y `geo` no se combina con informes de plataforma.

**Estado:** cerrada.
