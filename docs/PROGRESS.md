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

## Fase 4: evaluación (2026-12-30)

**Plan:** programar las comprobaciones obligatorias, fijar los límites del examen antes de hacerlo y examinar el modelo definitivo con tiendas nuevas.

**Hecho**
- Comprobaciones de cálculo, ajuste, plausibilidad, predicción y sensibilidad en `src/mmm/evaluation/`. Todavía no están conectadas a ningún comando: corresponde a la fase 6.
- Examen con 18 tiendas de semillas nuevas (`notebooks/phase4_exam.py`, resultados en `docs/research/data/phase4_exam/`).

### El modelo NO aprueba el examen

Límites fijados de antemano: error máximo del 30 % en contribución, ROAS y curva de los canales con al menos un 5 % de las ventas; 20 % en el total de la publicidad; y la verdad dentro del rango en todos los canales.

| Tienda | Aprueba |
|---|---|
| Favorable, tres años | 2 de 3 |
| Dos años | 2 de 3 |
| Canales que se mueven a la vez | 2 de 3 |
| Gasto que sigue a la demanda | 0 de 3 |
| Un canal que no aporta nada | 0 de 3 |
| Arranque lento | 0 de 3 |
| **Total** | **6 de 18** |

La prueba automática `tests/test_recovery.py`, con la tienda favorable y semilla 42, **también falla**: +36 % en Google. Se deja en rojo, sin cambiar la semilla ni los límites.

**Qué falla y qué no**

| Medida | Resultado |
|---|---|
| ROAS medio, canales con al menos un 5 % de las ventas | Error típico del 17 %, más a menudo por exceso. 24 de 36 dentro del 30 % |
| ROAS medio, todos los canales | Error típico del 32 % |
| ROAS medio de TikTok, 1 o 2 % de las ventas | Más del triple del real de media |
| Verdad dentro del rango del 90 % | ROAS: 69 de 69. ROAS marginal: 68 de 69 |
| ROAS marginal, todos los canales | Error típico del 15 %, sin inflar de forma sistemática |
| Cálculo (R-hat, muestras, divergencias) | 17 de 18 bien; una tienda tuvo 1 divergencia |

- El error está sobre todo en cuánto habría vendido la tienda sin publicidad, una situación que nunca aparece en los datos. El efecto de gastar algo más o menos se mide mejor.

**Predicción de 13 semanas no vistas**, tres fechas por tienda, una semilla: WMAPE entre 3,5 y 5,5 %, frente a entre 5,9 y 13,8 % de repetir el año anterior. R² entre 0,72 y 0,89, salvo en primavera: -0,27 y 0,32, con ventas muy estables. Predecir bien no demuestra que el reparto entre canales sea correcto.

**Sensibilidad:** en las dos tiendas probadas el modelo no llega a ordenar ningún par de canales con un 90 % de confianza. No hay conclusión que se pueda invertir: el resultado es «no concluyente». Con clientes reales será frecuente.

**Con experimentos:** se simuló apagar Meta y Google, con un 15 % de error de medida, en las seis tiendas de «gasto que sigue a la demanda» y «arranque lento». El error medio de esos dos canales baja del 50 % al 18 %. A cambio, en 3 de 12 casos la verdad quedó fuera del rango, y solo una de las seis tiendas aprueba el examen completo, porque los canales pequeños siguen sin medirse. Tres de los seis cálculos tuvieron entre 2 y 4 divergencias.

**Probado y no adoptado:** resumir con la mediana en lugar de la media, en 20 tiendas nuevas. El exceso típico baja del 40 al 13 %, pero el error típico apenas cambia, del 41 al 37 %, y no aprueban más tiendas en el total.

**Limitado:** la predicción y la sensibilidad se han probado con una sola semilla. No se han contrastado los ROAS con referencias del sector: las que publican las plataformas no miden incrementalidad.

**Pruebas:** 133 de 134 pasan. Falla la del examen. `ruff` y `mypy` sin errores. Cobertura del 98 %, y del 96 % o más en cada archivo de `features`, `models` y `evaluation`.

**Estado:** cerrada con el examen suspendido. Gema decidió seguir, dando siempre rangos.

## Fase 5: optimización (2026-12-31)

**Plan:** repartir un presupuesto con límites por canal, simular cambios con su rango y comprobar con la verdad de las tiendas sintéticas si las recomendaciones aciertan.

**Hecho**
- `optimize` y `compare` en `src/mmm/optimization/budget.py`. Todavía sin comando: corresponde a la fase 6.
- Comprobación en 18 tiendas nuevas (`notebooks/phase5_allocation_check.py`, resultados en `docs/research/data/phase5_allocation_check.json`), con ajustes cortos y el presupuesto habitual de cada una.

| Veredicto | Tiendas | De verdad venderían más |
|---|---|---|
| Recomendado | 5 | 5 |
| No concluyente | 13 | 7 |

- **Las seis tiendas que habrían vendido menos estaban marcadas como «no concluyente».** Son pocas tiendas: 5 de 5 no garantiza que acierte siempre.
- La mejora real cayó dentro del rango en las 18.
- Aplicar todos los repartos, sin mirar el veredicto, habría conseguido el 47 % de la mejora posible. En las cinco recomendadas, la mejora real fue de entre el 1,4 y el 13,5 % de las ventas que aporta la publicidad, no de las ventas totales.

**Pruebas:** 147 de 148 pasan. La que falla es la del examen de la fase 4, que no se ha repetido porque el cálculo del modelo no ha cambiado. `ruff` y `mypy` sin errores.

**Estado:** cerrada.

## Fase 6: informe y comandos (2026-12-31)

**Plan:** guardar cada análisis, añadir los comandos que faltaban, crear el informe para el cliente y ejecutar todo el recorrido con una tienda sintética.

**Hecho**
- `src/mmm/runs.py`: cada análisis se guarda con su configuración, sus datos, su huella, la versión del código y el modelo calculado.
- Comandos `fit`, `backtest`, `optimize`, `what-if` y `report`. `backtest` incluye el análisis de sensibilidad.
- `src/mmm/reporting/`: informe en un solo archivo HTML, con apartado técnico separado y nombre, color y logo configurables. Revisado en pantalla de ordenador y de móvil.

**Recorrido completo** con la tienda favorable, semilla 42 y cálculo normal, no rápido: unos 10 minutos con 4 núcleos. Todas las comprobaciones automáticas salen correctas, y aun así el resultado no es exacto:

| Canal | ROAS real | ROAS estimado | Siguiente euro real | Siguiente euro estimado |
|---|---|---|---|---|
| Meta | 3,1 | 1,5 a 5,2 | 1,8 | **2,3 a 3,4, no lo contiene** |
| Google | 3,0 | 1,7 a 8,0 | 1,5 | 1,5 a 2,3 |
| YouTube | 2,6 | 0,4 a 6,5 | 1,5 | 0,2 a 2,4 |
| TikTok | 1,1 | 0,4 a 6,3 | 0,7 | 0,2 a 2,1 |

- El rendimiento del siguiente euro en Meta sale un 55 % por encima del real. Es el segundo fallo de rango entre 73 canales comprobados: 69 de la fase 4 y estos cuatro.
- Meta es de verdad el mejor canal, así que la conclusión acierta, pero con más seguridad de la debida.
- El reparto recomendado vendería más de verdad: 656 € por semana. Está dentro del rango, de 442 a 5.820 €, pero la mejora media prevista era de 3.248 €, unas cinco veces la real.
- **Superar las comprobaciones no demuestra que el reparto entre canales sea correcto.** El informe lo dice en su primer recuadro. Solo un experimento puede detectar un error así con un cliente real.

**Pruebas:** 166 de 167 pasan. Falla la del examen de la fase 4: Google sale un 34 % por encima en ROAS y en la curva. `ruff` y `mypy` sin errores. Cobertura en `features` y `models`: 88 % o más en cada archivo con las pruebas rápidas.

**Limitado:** el recorrido completo se ha hecho con una sola tienda semanal. No se ha calculado el modelo con ningún cliente real, porque faltan sus ventas diarias.

**Estado:** cerrada.

## Fase 7: aplicación (2026-12-31)

**Plan:** una aplicación en el navegador, solo para el ordenador de Gema (Windows), con la que subir los archivos de cada cliente, calcular y ver los resultados sin usar comandos.

**Hecho**
- `src/mmm/web/`: clientes, datos, cálculo, resultados y presupuesto. Se abre con `Abrir Marketing Mix.bat` o con `mmm app`.
- El archivo de ventas puede tener los títulos que quiera: la aplicación propone qué es cada columna y se puede corregir. Se guarda en la configuración (`sales_columns`), así que los comandos leen lo mismo.
- Cada archivo subido se guarda con un nombre nuevo. Ninguno se sustituye ni se borra.
- El cálculo va en un proceso aparte, uno cada vez, con avance y botón de parar.
- Solo responde a este ordenador, y rechaza cambios pedidos desde otras páginas web.
- `src/mmm/pipeline.py`: los comandos y la aplicación usan los mismos pasos.
- Corregido al probarla: un plan cuyo rango era todo negativo salía como «no concluyente». Ahora sale como «desaconsejado».

**Pruebas:** 186 de 187 pasan. Falla la del examen de la fase 4, igual que antes. `ruff` y `mypy` sin errores.
- Recorrido completo en el navegador con una tienda sintética, con el cálculo completo: 10 minutos en Linux con 4 núcleos.
- En un Windows Server de GitHub: el archivo de doble clic instala, abre y completa una prueba rápida, y pasan las 179 pruebas rápidas. **No se ha probado en un Windows 10 u 11 de casa ni con el cálculo completo en Windows.**
- Lectura en la aplicación de las exportaciones reales de Meta y Google, en local y sin guardarlas en el repositorio.

**Pendiente:** archivos de Excel (hay que guardarlos como CSV), experimentos desde la aplicación (solo por configuración) y acceso para el equipo.

**Estado:** entregada, a falta de que Gema la pruebe.

## Fase 8: rediseño de la aplicación (2026-12-31)

**Plan:** aplicar a la aplicación la guía de estilo «Dimension» que pasó Gema.

**Hecho**
- Pantallas nuevas de inicio, datos, cálculo, resultados y presupuesto, con fondo oscuro, barra flotante y paneles redondeados.
- Un color fijo por canal en todos los gráficos, y barras de antes y después en el presupuesto.
- La pantalla de cálculo muestra en qué paso va.
- El cálculo y sus cifras no cambian.

**Diferencias con la guía:** colores de canal, líneas más suaves que las suyas y degradado oscurecido para que el texto blanco se lea.

**Pruebas:** 179 rápidas y las dos lentas que cubren la aplicación y los comandos pasan. No se han repetido las otras lentas porque el modelo no ha cambiado; la del examen de la fase 4 sigue en rojo. `ruff` y `mypy` sin errores. Pantallas revisadas en ordenador y a 390 píxeles de ancho. **No se ha vuelto a probar en Windows.**

**Estado:** entregada, a falta de la revisión de Gema.

## Mapa de influencias (2026-12-31)

**Plan:** dibujar qué influye en qué, preparar los cambios que aconseja y probar con tiendas inventadas si conviene calcular Meta y Google por separado.

**Hecho**
- Fechas comerciales por cliente (`commercial_dates`), falta de stock como factor y plantilla con Google de marca, Google genérico y Demand Gen separados.
- Tiendas inventadas donde Meta genera búsquedas de marca y hay una demanda que no está en los datos (`src/mmm/synthetic/brand_search.py`).
- [Prueba de las dos lecturas](research/dag_two_readings.md), 36 cálculos.
- Cálculo aparte para Google (`brand_searches`), con su apartado en el informe y un aviso si un reparto sube Google.

**Sin hacer**
- El reparto de presupuesto sigue usando el cálculo general. En las tiendas donde Meta generaba búsquedas, puso por delante a Google cuando rendía más Meta.
- No se ha probado con datos de clientes.

**Pruebas:** pasan las 192 rápidas y las 3 lentas que cubren los comandos, la aplicación y el cálculo de Google. No se han repetido las otras lentas porque el modelo no ha cambiado; la del examen de la fase 4 sigue en rojo. `ruff` y `mypy` sin errores.

**Estado:** cerrada y llevada a la aplicación en el apartado siguiente.

## Mapa de influencias en la aplicación (2026-12-31)

**Hecho**
- Dos tipos de columna nuevos en el archivo de ventas: «Búsquedas de la marca» y «Falta de stock».
- Cuadro para las fechas fuertes de la tienda, con sus días de cada año. Avisa si ninguna cae en el histórico.
- Botón que propone cómo separar las campañas de Google por su nombre. Al separar la marca, el resto cuenta como Google genérico.
- El cálculo aparte de Google sale en los resultados, y el aviso de que un plan sube Google, también al probar un plan propio.
- Si el gasto está en el archivo de ventas y en un informe, el mensaje dice cómo arreglarlo. Le ocurrió a Gema.

**Criterio propio, sin comparar:** con búsquedas de marca, el cálculo aparte incluye todos los canales del informe de Google salvo los que se llamen YouTube, Demand Gen, vídeo o display.

**Pruebas:** 197 rápidas y las 3 lentas de la aplicación, los comandos y el cálculo de Google pasan. La del examen de la fase 4 sigue en rojo; no se ha repetido porque el modelo no ha cambiado. `ruff` y `mypy` sin errores. Recorrido completo en el navegador con una tienda sintética: 13 minutos en Linux. **No se ha vuelto a probar en Windows.**

## Versión de prueba en un enlace (2026-12-31)

**Plan:** que Gema vea y pruebe la interfaz en una página privada de Claude, sin descargar la aplicación con cada cambio.

**Hecho**
- `tools/build_demo.py` junta las pantallas de la aplicación en un solo archivo. Son las mismas (`src/mmm/web/static`), así que un cambio de diseño se ve en las dos.
- `tools/record_demo.py` graba los resultados de una tienda sintética, y `tools/demo/server.js` responde con ellos.
- El reparto de presupuesto sí se calcula en la página, con el modelo guardado. Da las mismas cifras que Python en los dos casos comparados.
- No abre archivos: al elegir uno, carga otro inventado.

**Límites:** no ejecuta el modelo ni guarda nada. La revisión y el cálculo son una grabación.

## Examen más realista y punto de partida por canal (2026-12-31)

**Plan:** examinar el modelo con tiendas inventadas más parecidas a las reales, a partir de lo que cuentan otros equipos en foros y repositorios, y probar si ayuda que cada canal parta de un ROAS distinto. La variante se eligió con las semillas 201 y 202 y se juzgó con las 301 a 303.

**Tiendas nuevas** (`src/mmm/synthetic/generator.py`)

| Tienda | Qué le pasa |
|---|---|
| `hidden_demand` | Una demanda que no está en los datos mueve ventas y gasto |
| `brand_search` | Google de marca crece cuando ya hay más demanda |
| `meta_drives_search` | Meta genera búsquedas de marca, que se lleva Google |
| `unusual_channels` | Al revés de lo habitual: Meta rinde poco y TikTok mucho |

**Resultado en 33 tiendas**, 66 cálculos. `roas_wide` es el conjunto anterior y `roas_by_channel`, el que se incorpora:

| Medida | `roas_wide` | `roas_by_channel` |
|---|---|---|
| Aprueban, seis tipos de tienda anteriores | 6 de 18 | 8 de 18 |
| Aprueban, cuatro tipos nuevos | **0 de 12** | **1 de 12** |
| Aprueban, ROAS alto | 1 de 3 | 0 de 3 |
| ROAS de TikTok entre el real, tiendas anteriores | 2,7 | 1,5 |
| ROAS de TikTok entre el real, si rinde mucho | 0,8 | 0,45 |
| ROAS de Google de marca entre el real | **23** | **17** |
| Error típico de los canales grandes | 22 % | 26 % |
| ROAS marginal real dentro del rango, tiendas anteriores | 63 de 69 | 62 de 69 |
| ROAS marginal real dentro del rango, tiendas nuevas | **34 de 54** | **32 de 54** |

- **El modelo sigue sin aprobar.** El punto de partida por canal ayuda en unos casos y estropea otros. Gema lo aprobó conociendo ese intercambio.
- **El ROAS marginal no es fiable cuando hay demanda oculta:** el valor real cae dentro del rango en 3 de 12 casos. Corrige lo que se concluyó en la fase 4 con tiendas más sencillas.
- El valor real de Google de marca queda fuera del rango en las seis tiendas donde está separado.
- Cuando Meta genera búsquedas de marca, el modelo le reconoce cerca de la mitad de lo que aporta.

**Cálculo aparte para Google**, repetido con `roas_by_channel` en las nueve tiendas de su prueba: el error medio de Google genérico baja del 37 % al 23 %, y el de Google de marca, del 96 % al 61 %. A cambio, el valor real de Google de marca queda fuera del rango en 2 de 9 tiendas; antes, en ninguna.

**Sin comprobar:** cuántas recomendaciones de presupuesto saldrían mal en las tiendas nuevas, y el efecto en clientes reales.

Datos en `docs/research/data/channel_prior_trial/` y `docs/research/data/google_reading_by_channel/`. Código en `notebooks/channel_prior_trial.py`, donde `by_channel_capped` es `roas_by_channel`.

**Pruebas:** 214 de 214 pasan, lentas incluidas. `tests/test_recovery.py`, en rojo desde la fase 4, **ahora pasa** sin haber tocado sus límites ni su semilla. Es una sola tienda y de las sencillas: no significa que el modelo apruebe el examen. `ruff` y `mypy` sin errores. No se ha probado en Windows. Después se unió con «Aplicación más fácil de usar»; con las dos juntas se repitieron las rápidas y las lentas de la aplicación y los comandos.

**Estado:** incorporado en la rama `claude/project-thread-cg0ukv`. Falta llevarlo a la aplicación y repetir los resultados grabados de la versión de prueba.

## Aplicación más fácil de usar (2026-12-31)

**Plan:** elegir los canales al crear el cliente, cargar los datos por pasos, preguntar lo que los archivos no cuentan y decir en los resultados qué hacer y con cuánta seguridad.

**Hecho**
- Los datos se cargan en cuatro pasos: Canales, Archivos, Preguntas y Revisar. Cada archivo explica cómo sacarlo de Shopify, Meta o Google, y cada aviso lleva al paso donde se corrige.
- Se elige con qué canales trabaja el cliente. Si falta el gasto de uno, la aplicación no calcula y dice cuál.
- Un gasto que viene en las ventas y en un informe ya no da error: se usa el informe. Google se separa solo en marca y genérico.
- Siete preguntas: stock, promociones, pedidos fuera de lo normal, presupuesto, IVA, devoluciones y países. Las tres primeras piden fechas y entran en el cálculo. Las otras y los «No lo sé» salen como aviso.
- Un informe puede llegar en varias partes. Rechaza días repetidos y avisa de huecos de más de una semana.
- Si el archivo trae ventas netas y totales, usa las netas. Reconoce «Costo» en Google.
- El informe empieza con «Qué hacer ahora» (`src/mmm/optimization/advice.py`): subir, bajar, mantener o probar cada canal, con un primer paso de un 20 % como máximo. La seguridad solo es alta si hay un experimento.

**Límites**
- El consejo sale del mismo modelo, que no supera el examen de la fase 4. No es más exacto que antes: solo se entiende mejor y propone cambios más pequeños.
- La consulta de Shopify no se ha ejecutado en una tienda real, y «Costo» está sin confirmar con un archivo.
- Los descuentos de Shopify aún no se convierten en promoción, y Google Trends no tiene su propia subida.
- No se ha vuelto a probar en Windows.

**En la aplicación:** la versión de prueba usa ya este cálculo, repetido con la misma tienda sintética. «Qué hacer ahora» dice que su dato quedó fuera del rango en unos 4 de cada 10 casos de las tiendas más realistas, y pasa de «Seguridad media» a «Seguridad limitada».

## Rangos más estrechos y recomendaciones más seguras (2026-12-31)

**Plan:** medir qué estrecha los rangos sin perder el valor real, avisar de datos raros y dejar de recomendar lo que sale mal en las tiendas inventadas.

**Hecho**
- [Prueba con 21 tiendas nuevas](research/narrow_ranges.md): solo los experimentos estrechan el rango del ROAS, a cerca de un tercio.
- `optimization/experiments.py`: qué canal probar, cómo, y cuánto se estrecharía su rango.
- `margin` en la configuración: dice si el siguiente euro gana o pierde dinero.
- Avisos de ventas raras, saltos y gasto con un cero de más (`ingest/oddities.py`), y de canales sin pruebas suficientes.
- El reparto no sube Google de marca sin un experimento. Antes lo recomendaba, y en 7 de 8 tiendas vendía menos.
- `shared_demand`: cuenta como demanda lo que todos los canales suben y bajan a la vez. Gema decidió usarlo solo en clientes cuyo presupuesto sube con las ventas: en la aplicación lo activa esa respuesta.

**Límites**
- El siguiente euro sigue sin ser fiable cuando el presupuesto sigue a las ventas: 2 de 6 casos dentro del rango.
- Si Meta genera búsquedas de marca, el modelo le sigue dando menos mérito del que tiene.
- Nada de esto se ha probado con un cliente real.

**Pruebas:** 242 de 242 pasan, lentas incluidas. `ruff` y `mypy` sin errores. No se ha probado en Windows.

## Margen y experimentos en la aplicación (2026-12-31)

**Hecho**
- El paso Preguntas pide el margen de la tienda. Con él, el informe dice cuánto debe vender cada euro para no perder dinero y si cada canal llega. Es opcional y no obliga a repetir la revisión.
- También admite pruebas hechas con un canal, con los totales de la prueba: semanas, parte de la tienda, gasto que habría tocado, gasto real y rango del cambio en ventas. La aplicación los pasa a cantidades por semana y de toda la tienda, que es lo que pide `ExperimentConfig`.
- Rechaza una prueba en la que gasto y ventas van en sentido contrario, porque el modelo no puede usarla.
- El reparto de la versión de prueba tampoco sube Google de marca sin un experimento, igual que `optimize_run`.

**Límites**
- El paso de unas zonas a toda la tienda supone que el resto responde igual que ellas.
- Un experimento con Meta mide también las búsquedas de marca que provoca, y el modelo lo asigna todo a su efecto directo.
- En la versión de prueba, apuntar una prueba no cambia el resultado, porque está grabado.

**En Windows (2026-12-31):** la aplicación se abre, calcula la tienda de ejemplo y pasa las 237 pruebas rápidas en un servidor de GitHub con Windows, con el commit a492f21. Al descomprimir la versión nueva sobre la anterior, un cliente ya creado conserva sus archivos y su análisis (comprobado en Linux). No se ha probado en un ordenador doméstico.

## Datos nuevos, conexiones y versión en línea (2026-12-31)

**Hecho**
- Entrada por archivo de clientes nuevos, coste y beneficio, ventas y gasto por zona, ventas por canal de venta, correos, búsquedas de Google Trends y descuentos de Shopify. También Excel. Formatos en [data_schema.md](data_schema.md).
- `connect/`: descarga desde Shopify, Google Ads y Meta, con permiso, elección de cuenta y actualización. `mmm sync` lo hace sin abrir la aplicación.
- `web/online.py` y `web/users.py`: usuarios, contraseñas, límite de intentos y clientes que cada lector puede ver.
- `server/`: instalación con Docker. Probada de principio a fin en una máquina de pruebas: usuario nuevo, entrada por HTTPS con un certificado de prueba, tienda inventada y cálculo rápido.

**Límites**
- Las conexiones solo se han probado con respuestas inventadas a partir de la documentación. No se ha conectado ninguna cuenta real. Lo menos seguro: el formato exacto de las filas de Shopify, si admite una dirección de vuelta en `http://localhost`, y el acceso de Meta a cuentas de otras empresas.
- Con las ventas conectadas a Shopify no entra el gasto que hoy va como columna del archivo de ventas, como el de TikTok.
- Los títulos en español de los informes nuevos de Shopify, Klaviyo y los informes por región no se han comprobado con archivos reales.
- No hay segundo paso al entrar. La versión en línea no ha pasado una revisión de seguridad externa.

**Pruebas:** 322 de 322 pasan, lentas incluidas. `ruff` y `mypy` sin errores. Las rápidas pasan también en un servidor de GitHub con Windows, incluido el cifrado de las claves (commit 5b12f11).

## Plataforma completa: pantallas, planes, pruebas y Excel (2026-12-31)

**Plan:** aplicar las nueve mejoras del informe de carencias, aprobadas por Gema («Hazlo todo»). Esta sección cubre las pantallas y su unión con los datos y los cálculos nuevos.

**Hecho**
- Consejos: bajar solo donde casi seguro se pierde dinero; subir, siempre como prueba. Un canal que no se puede medir nunca sube.
- `reporting/cards.py`: cada cifra abre una ficha con qué significa, qué hacer, qué seguridad tiene, de dónde sale y qué la aclararía. Los 20 puntos son resultados igual de posibles.
- Pantallas: Resumen, Presupuesto con barras y gasto total, Pruebas por zonas, Seguimiento, Ventas por mes y origen, Canales con la curva, e Informe.
- Planes: se guardan, se comparan y se empiezan. El Seguimiento dice si el gasto fue el del plan y si las ventas van como se esperaba.
- Pruebas por zonas: propone zonas y fechas, avisa si no mediría nada, mide el resultado y lo pasa al siguiente cálculo.
- Tablas en Excel (`reporting/excel.py`), comparación entre análisis y lista de clientes con su decisión y sus dudas.
- Archivos nuevos y conexiones, dentro del paso Archivos.

**Límites**
- El Seguimiento dice si las ventas entran en lo esperado, no que el plan sea la causa. Avisa cuando el cambio es demasiado pequeño para verse.
- El rango del gasto real y el del plan suponen que todo lo demás sigue igual.
- `notebooks/tracking_trial.py`: 12 tiendas inventadas y dos fechas cada una, 24 casos sin cambios de plan. En 23 las ventas entran en el rango total (el rango promete 90 %) y en 1 avisa sin motivo. No mide cuántas veces detectaría un plan que de verdad funciona mal.
- Las conexiones y los archivos nuevos siguen sin probarse con cuentas y archivos reales.

**Sin activar:** el efecto de las promociones antes y después. No sale fiable: en 18 tiendas inventadas nuevas, lo ve en 4 de 9 que no tienen ese bache; en las que sí, el efecto neto se desvía un 57 % de media. La opción `dips` queda apagada, solo para investigar.

**Zonas:** dentro del cálculo general no estrechaban el rango del ROAS, así que quedan fuera. Se usan aparte para los consejos: en 18 combinaciones de tienda y reparto, los «gana dinero» falsos bajan de 7 a 2 y los «pierde dinero», todos correctos, suben de 147 a 163. A cambio, los 9 «gana» correctos pasan a «dudoso».

**Pruebas:** 368 de 368 pasan (357 rápidas y 11 lentas). `ruff` y `mypy` sin errores. Las rápidas pasan también en Windows. La carpeta nueva abre los clientes y análisis de dos versiones anteriores sin tocar sus datos.

## Cálculo de las mejoras de la plataforma (2026-12-31)

**Plan:** presupuesto total, pruebas por zonas, clientes nuevos y beneficio, promociones antes y después, y cálculo por zonas. Cada uno, probado antes en tiendas inventadas. Lo que saliera mal, apagado.

**Hecho** ([cifras completas](research/total_budget_and_zones.md))
- `optimization/total.py`: qué presupuesto total conviene según el margen. «Gasta menos» acierta 54 de 56.
- `demand_unsure`: calcula de las dos formas y solo afirma lo que coincide.
- `optimization/zone_tests.py`: elige zonas, fechas y duración, y mide el resultado. El rango contiene la verdad en el 88 % de 1.944 casos.
- `evaluation/customers.py` y `optimization/margins.py`: clientes nuevos, margen real y beneficio por canal.
- `evaluation/zone_panel.py`: compara zonas para no decir «gana dinero» sin motivo.

**No salió bien**
- El bache de las promociones da falsas alarmas y falla con Black Friday. Queda apagado.
- El cálculo por zonas no estrecha el rango del ROAS. Solo se usa para ser más prudente.
- Las pruebas por zonas fallan más de lo que se suponía: el error típico es del 36 % en Meta con unos 2.500 pedidos semanales y del 57 % con 1.000, no del 20 %. Con canales pequeños no sirven.
- Los clientes nuevos casi solo se aclaran en Meta.

**Límites**
- El presupuesto total cuenta solo la primera compra.
- Todas las cifras son de tiendas inventadas. Ningún cálculo se ha probado con un cliente real.

## Explicación de los CSV y lectura de las cifras (2027-01-01)

**Hecho**
- `static/guides.js`: guía de cada archivo dentro del paso Archivos, plantilla de ventas para tiendas sin Shopify y cómo sacar el gasto de los demás canales. Las fechas se calculan solas: desde el primer día del mes de hace 36 meses, porque Meta guarda 37.
- Las pruebas leen los archivos de ejemplo de la pantalla con los lectores de la aplicación.
- La consulta de clientes nuevos pedía `customers` en lugar de `new_customers`. Corregido.
- Pantallas, informe y Excel dan primero la mejor estimación y después el rango. Los informes ya guardados conservan el texto anterior hasta repetir el cálculo.

**Sin comprobar**
- Ningún texto de Shopify se ha ejecutado en una tienda real. Tampoco los pasos de Klaviyo, TikTok, Pinterest, LinkedIn, Microsoft, Amazon ni los informes por región. La pantalla lo dice donde toca.

## Email, Search Console y gasto por canal (2027-01-01)

**Hecho**
- Email y Google Search Console se eligen como canales y tienen sus archivos en el paso Archivos. Solo las campañas de email cuentan en el cálculo; lo demás se guarda.
- Cada canal sin informe conocido tiene su propio cuadro, con guía, plantilla cuando se rellena a mano, moneda, cambio y varias partes (`SourceConfig.platform = "other"`).
- El lector suma las campañas de cada día y rechaza totales por semana o por mes, gasto sin fecha, días repetidos entre partes y un canal que llega por dos sitios.

**Sin comprobar**
- Los títulos de TikTok, Pinterest, LinkedIn, Microsoft y Amazon no salen de archivos reales. Si no se reconocen, la pantalla pide elegirlos.

**Pruebas:** 426 de 426 pasan. `ruff` y `mypy` sin errores.

**Resultados de email y Search Console**
- `reporting/email.py` lee `email.json`, o lo calcula si el análisis es anterior. Si casi todos los envíos coinciden con promociones, dice «No concluyente» y no da cifra.
- La tienda inventada de la demo lleva ahora envíos con efecto real y visitas de Search Console. Ningún dato es de un cliente.

## Precisión del total de la publicidad, email y Search Console (2027-01-01)

**Plan:** saber por qué el total sale tan ancho, probar ideas nuevas y decidir cómo entran el email y Search Console. [Cifras completas](research/total_precision.md)

**Hecho**
- De los 28 puntos del rango, unos 11 son por los datos. El resto, por no haber visto nunca la tienda sin anuncios.
- `optimization/pulses.py`: calendario de quincenas con cada canal apagado o al doble. Se prepara, guarda y descarga en la pantalla Pruebas (`web/calendars.py`).
- El modelo y `zone_tests.py` admiten una prueba con todos los canales apagados a la vez en unas zonas (canal `todos`). Sin pantalla.
- Solo con las quincenas, el rango pasa de 28 a 17 puntos y contiene la verdad en 27 de 29 tiendas. Hoy, en 32 de 43.
- **Pruebas:** pasan las 420 (408 rápidas y 12 lentas), con ruff y mypy sin avisos.
- `evaluation/email.py`: ventas de las campañas de email, sin ROAS.

**No salió bien**
- Más años de datos, otra curva y las búsquedas de la categoría no estrechan el rango sin fallar más.
- Al añadir la prueba por zonas el rango baja a 13 puntos, pero contiene la verdad en 28 de 33. En las tiendas más difíciles, en 8 de 12: sale demasiado estrecho.
- Las quincenas suaves (una cuarta parte del gasto) apenas ayudan.
- Las búsquedas de marca le quitan ventas a Meta. Search Console se enseña, pero no entra en el cálculo.
- El siguiente euro sigue fallando si hay demanda oculta.

**Límites:** en las tiendas inventadas, los anuncios vuelven a rendir en cuanto se encienden. En Meta puede tardar más.

**Espera la decisión de Gema:** hacer alguna de las dos pruebas con un cliente.
