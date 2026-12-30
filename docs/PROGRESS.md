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

## Fase 3: modelo (2026-12-30)

**Plan:** construir el modelo completo tras una interfaz común, comparar supuestos de partida en varias tiendas sintéticas y proponer uno a Gema antes de fijarlo.

**Hecho**
- `BaseMMM` y su versión con PyMC-Marketing: ajuste, predicción, contribuciones, ROAS medio y marginal, curvas, guardado y carga.
- Saturación Hill o logística, y experimentos de incrementalidad desde la configuración.
- Nueva tienda sintética `s_curve`, con arranque lento. Sin ella la comparación favorecía a las curvas sin forma de S, porque todas las tiendas anteriores usaban esa misma curva.
- Corregido un fallo propio: los pesos Weibull de NumPy daban valores no numéricos con parámetros extremos.
- [Metodología](methodology.md).

**Comparación de priors** (`notebooks/phase3_prior_comparison.py`, datos en `docs/research/data/`): seis tipos de tienda, tres semillas cada uno, cuatro conjuntos, 72 ajustes. Hay 69 casos de canal con ROAS real mayor que cero.

| Conjunto | Error típico del ROAS | Sesgo típico | Verdad dentro del rango del 90 % | Error típico del ROAS marginal |
|---|---|---|---|---|
| `generic`, sin contar con el gasto | 63 % | +63 % | 78 % | 26 % |
| `roas_halfnormal` | 46 % | +46 % | 90 % | 19 % |
| `roas_lognormal`, como Meridian | 37 % | +37 % | 91 % | 21 % |
| **`roas_free_shape`** (propuesto) | **29 %** | +8 % | 100 % | 18 % |

**Lectura honesta**
- **Un error típico del 29 % sigue siendo grande**, y los rangos son anchos: lo habitual es que midan el doble del valor real. Que la verdad caiga siempre dentro indica rangos más bien prudentes.
- **El canal pequeño (TikTok, 1 o 2 % de las ventas) sale mal con todos los conjuntos.** Con el propuesto, el error típico es del +126 %.
- **Un canal que no aporta nada no se detecta por su ROAS medio:** el modelo le da entre 1,3 y 1,7, con un mínimo de 0,2 a 0,3. Es el supuesto de partida, no los datos. Solo un experimento lo corrige.
- En la tienda con arranque lento, el ROAS se sobreestima un 47 % de forma típica, frente a más del 110 % de los otros conjuntos.
- La elección se ha hecho mirando estas tiendas, así que sus errores son algo optimistas. La fase 4 debe usar semillas nuevas.
- Los ajustes de la comparación fueron cortos, y 11 de los 18 del conjunto propuesto tuvieron divergencias. Con el ajuste definitivo, más lento, los dos peores casos bajan de 23 y 7 divergencias a 0, con R-hat por debajo de 1,004. Los otros no se han repetido.

**Sin comparar:** arrastre Weibull con otros priors, curva logística y número de armónicos.

**Prueba con descargas reales de Meta y Google (2026-12-30):** los archivos no se han subido al repositorio ni se usan en tests.
- Las dos se rechazan, como debe ser, porque traen el total del mes y no el gasto de cada día.
- En una copia temporal con una fecha ficticia, el lector obtiene exactamente las mismas sumas que los archivos.
- El informe de Google dejaba fuera alrededor del 6 % del gasto por tener campañas filtradas, y el lector no lo veía. Ahora lo detecta y lo rechaza.
- En una segunda descarga, ya por día, las sumas coinciden con las mensuales. El informe de Google seguía sin la campaña que falta y además sin la fila de total, así que ahora hay un aviso para ese caso.
- Las dos cuentas publicitarias usan monedas distintas. Añadida la conversión, con cambio fijo o con un archivo de cambios diarios.

**Pruebas:** 121 de 121 pasan (109 rápidas y de motor, 12 del modelo). `ruff` y `mypy` sin errores. Cobertura del 97 %, y del 96 % o más en cada archivo de `models`.

**Estado:** cerrada. Gema aprobó los priors el 2026-12-30. El rango de ROAS se amplió después, tras la comprobación siguiente.

**¿Sirven los priors aprobados con un ROAS alto?** (`notebooks/phase3_high_roas_check.py`): tiendas `base` y `two_years` con dos semillas nuevas, y las mismas con el gasto dividido entre seis, lo que multiplica por seis cada ROAS real. 16 ajustes cortos, 16 casos de canal por fila.

| ROAS real | Priors | Desviación típica | Error típico | Verdad dentro del rango del 90 % |
|---|---|---|---|---|
| Normal, de 1 a 3 | `roas_free_shape` | -3 % | 19 % | 100 % |
| Normal, de 1 a 3 | `roas_wide` | +13 % | 22 % | 100 % |
| Alto, de 6 a 18 | `roas_free_shape` | **-44 %** | 44 % | **62 %** |
| Alto, de 6 a 18 | `roas_wide` | -9 % | 33 % | 94 % |

- Con ROAS alto, los priors aprobados **recortan el resultado casi a la mitad**. YouTube quedó fuera del rango en los cuatro casos.
- El rango amplio lo corrige en gran parte, pero no del todo: el ROAS marginal de YouTube también queda fuera en los cuatro casos.
- Su coste: infla más el canal pequeño. En las tiendas normales, el error típico de TikTok pasa del 109 % al 190 %.

Gema aprobó `roas_wide` para todos los clientes el 2026-12-30. La comparación de cuatro conjuntos de más arriba no lo incluye. Con el ajuste definitivo, dos tiendas nuevas dieron 0 divergencias y R-hat por debajo de 1,01.
