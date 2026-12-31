# Prueba de las dos lecturas (2026-12-31)

**Pregunta:** ¿se miden mejor Meta y Google con dos cálculos distintos que con uno solo?

**Tiendas:** 9 inventadas de 156 semanas (`src/mmm/synthetic/brand_search.py`), semillas 301 a 303. En `halo`, los anuncios de Meta, YouTube y TikTok generan búsquedas de marca que añaden la mitad de sus ventas directas. En `halo_chasing`, además, el presupuesto de Meta sigue a una demanda que no está en los datos. En `no_halo` los anuncios no generan búsquedas. En las tres, esa demanda oculta mueve ventas, búsquedas y Google genérico.

**Cálculo:** 36 ajustes con la configuración definitiva y `roas_wide`. Una divergencia en uno de ellos; R-hat por debajo de 1,01 en todos. Las lecturas se fijaron antes de ver resultados. La verdad es el efecto total: lo que se perdería sin el canal. Datos en `data/dag_two_readings/`, código en `notebooks/dag_two_readings.py`.

Error medio de la contribución, sin signo (con signo entre paréntesis). Tres tiendas por casilla:

| Canal | Lectura | Meta genera búsquedas | Y su presupuesto sigue a la demanda | No genera búsquedas |
|---|---|---|---|---|
| Meta | actual | 30 % (-30) | 29 % (+29) | 11 % (+11) |
| Meta | solo separar marca | 29 % (-29) | 26 % (+26) | 12 % (+12) |
| Meta | para Meta | **10 % (-6)** | **71 % (+71)** | 19 % (+1) |
| Google junto | actual | 99 % (+99) | 52 % (+52) | 107 % (+107) |
| Google genérico | solo separar marca | 118 % (+118) | 58 % (+58) | 104 % (+104) |
| Google genérico | para Google | **56 % (+56)** | **22 % (+22)** | **32 % (+32)** |
| Google de marca | solo separar marca | 130 % (+109) | 145 % (+115) | 182 % (+181) |
| Google de marca | para Google | 85 % (+66) | 100 % (+74) | 103 % (+89) |

**Lectura**
- La lectura para Google reduce el exceso del genérico en los tres casos, pero sigue alto.
- La lectura para Meta acierta si su presupuesto no sigue a la demanda. Si la sigue, es peor que la actual.
- Separar marca y genérico, por sí solo, no corrige nada: hace falta para la lectura de Google.
- Google de marca, un 3 % de las ventas, no se mide bien con ninguna.
- En `halo`, el siguiente euro rinde más en Meta (2,2) que en Google genérico (1,7 a 1,9). La lectura actual pone por delante a Google en las tres tiendas. Con las dos lecturas la distancia se reduce, pero Google sigue por delante en las tres. Las dos lecturas no bastan para mover presupuesto.

**Límites:** son nueve tiendas con efectos elegidos por nosotros y una serie de búsquedas con poco ruido. Los errores no se comparan con los del examen de la fase 4, porque la demanda oculta es otra. No se ha probado con datos de clientes ni combinado con experimentos.
