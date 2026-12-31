# Qué estrecha los rangos de ROAS sin perder el valor real (2026-12-31)

> **Corrección, 2026-12-31:** aquí se supone que una prueba mide con un 20 % de error. Al simularlas, en Meta sale un 36 % con unos 2.500 pedidos semanales y un 57 % con 1.000. El rango se estrecha menos: con un 20 % de error queda en el 36 % de su ancho, y con un 50 %, en el 64 %. [Detalle](total_budget_and_zones.md).

**Pregunta:** ¿cómo se consigue un rango de ROAS estrecho que siga conteniendo el valor real?

**Tiendas:** 21 inventadas, siete tipos y tres semillas nuevas (501 a 503). Las ideas se eligieron antes con otras ocho (401 y 402). La verdad se conoce. Cálculo con `roas_by_channel` y 2 cadenas de 1.000 muestras, sin divergencias. Código en `notebooks/narrow_ranges_trial.py`, resultados en `data/narrow_ranges/`.

**Experimentos simulados:** en los dos canales con más gasto, con un error de medida igual al 20 % de lo que vende el canal. «Apagar» los para. «Subir y bajar» compara gastar la mitad con gastar un 50 % más.

Canales Meta y Google, 42 casos. El rango es el típico si el ROAS real fuera 3:

| Cálculo | Rango del ROAS medio | Lo contiene | Error típico | Rango del siguiente euro | Lo contiene |
|---|---|---|---|---|---|
| Actual | 1,2 a 6,7 | 40 de 42 | 23 % | 1,8 a 4,5 | 35 de 42 |
| **Con la prueba de apagar** | **2,1 a 4,0** | 40 de 42 | 14 % | 1,8 a 4,3 | 35 de 42 |
| Con las dos pruebas | 2,1 a 3,9 | 38 de 42 | 13 % | 2,0 a 3,9 | 35 de 42 |
| Con demanda compartida, sin pruebas | 0,9 a 5,8 | 38 de 42 | 23 % | 1,2 a 3,9 | 38 de 42 |

**Lectura**
- **Un experimento reduce el rango del ROAS a cerca de un tercio y el valor real sigue dentro igual de a menudo.** Ningún cambio de fórmula lo consigue.
- Los canales sin probar siguen igual de anchos.
- Apagar un canal apenas aclara el siguiente euro. Para eso hace falta subir y bajar el gasto, y la mejora es menor.
- **El siguiente euro sigue siendo poco fiable si se gasta más cuando se espera vender más** (`hidden_demand`): el valor real cae dentro en 2 de 6 casos, y las pruebas no lo arreglan. Contar lo que suben y bajan a la vez todos los canales como demanda (`shared_demand`) lo lleva a 6 de 6, pero en el resto de tiendas empeora un poco. Por eso está apagado de serie.
- Más historia ayuda menos: en el [examen anterior](data/channel_prior_trial), el máximo del rango era 7,1 veces el mínimo con dos años y 5,4 con tres.

**Descartado:** una base de ventas que cambia con el tiempo. Mismo error y divergencias en las tres tiendas probadas.

## Google de marca en el reparto

En ocho tiendas con Google de marca separado, los ocho repartos recomendados le subían el gasto un 50 %, y siete vendían menos de verdad. Ahora no sube de lo habitual sin un experimento de ese canal: los ocho pasan a «no concluyente».

## Avisos de semanas raras

En 240 tiendas inventadas sin errores hubo una falsa alarma. Con un error añadido en cada una:

| Error | Detectado |
|---|---|
| Cinco semanas sin stock apuntar | 98 % de las semanas |
| Un pedido grande que dobla la semana | 100 % |
| Salto del 35 % en las ventas | Casi siempre con tres años; 45 % con dos y nunca con uno |
| Un cero de más en el gasto de un canal | Entre el 45 y el 85 % |

**Límites:** son tiendas inventadas por nosotros. El error del 20 % en los experimentos es un supuesto: en un cliente real depende de las zonas, las semanas y lo estables que sean sus ventas.
