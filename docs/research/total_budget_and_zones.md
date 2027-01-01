# Presupuesto total, pruebas por zonas, clientes nuevos y promociones

Prueba del 31 de diciembre de 2026 con tiendas inventadas, en las que se sabe la verdad. Ninguna cifra viene de un cliente real.

## Resumen

| Cálculo | Resultado | Estado |
|---|---|---|
| Presupuesto total | «Gasta menos» acierta en 54 de 56 casos | Activo si se conoce el margen |
| Calcular de las dos formas si no se sabe si el presupuesto sigue a las ventas | «Gana dinero» acierta 12 de 12; con un solo cálculo, 17 de 20 | Activo con la respuesta «No lo sé» |
| Elegir y medir una prueba por zonas | El rango contiene la verdad en el 88 % de 1.944 casos; promete el 90 % | Activo |
| Clientes nuevos | Cuando dice «trae más clientes nuevos», acierta 21 de 21; en 66 de 87 casos no se atreve | Activo si hay datos |
| Comparar zonas para medir canales | No estrecha el ROAS. Evita consejos equivocados | Solo para ser más prudente |
| Efecto de las promociones antes y después | Ve baches donde no los hay en 4 de 9 tiendas, y falla con Black Friday | Apagado |

## Presupuesto total

21 tiendas nuevas (semillas 601 a 603, siete situaciones), con cuatro márgenes cada una: 84 casos. Los cuatro márgenes de una tienda no son independientes.

| Lo que dice | Un cálculo | Dos cálculos | Solo con demanda compartida |
|---|---|---|---|
| Gasta menos | 56 de 58 | 54 de 56 | 58 de 62 |
| Gasta más | 6 de 11 | 3 de 4 | 4 de 4 |
| No concluyente | 15 | 24 | 18 |

- En 64 de los 84 casos lo mejor era gastar menos. Decirlo siempre habría acertado un 76 %; el cálculo acierta un 96 % cuando lo dice.
- Un primer paso del 20 % como máximo acierta en 54 de 56.
- Los dos fallos de «gasta menos» están en tiendas donde Meta provoca búsquedas de marca. Los cinco de «gasta más» con un solo cálculo, en tiendas con demanda que nadie apunta.
- **Solo cuenta la primera compra.** Si los clientes repiten, conviene gastar más de lo que dice.

Siguiente euro de cada canal, sin Google de marca:

| Lo que dice | Un cálculo | Dos cálculos |
|---|---|---|
| Gana dinero | 17 de 20 | 12 de 12 |
| Pierde dinero | 200 de 207 | 190 de 194 |
| Dudoso | 109 | 130 |

Código: `notebooks/advice_trial.py`. Datos: `data/total_budget/`.

## Pruebas por zonas

Tiendas repartidas en 20 zonas, con una capital que vende el 35 % y queda fuera. La herramienta elige las zonas con dos años de datos, se simula la prueba y se compara lo medido con la verdad.

Error típico de lo medido, respecto a lo que vende el canal, al apagarlo en zonas con cerca del 20 % de las ventas:

| Pedidos por semana de toda la tienda | Meta | Google | TikTok |
|---|---|---|---|
| Unos 2.500 | 36 % | 43 % | No se puede medir |
| Unos 1.000 | 57 % | 59 % | No se puede medir |
| Unos 300 | 100 % | 113 % | No se puede medir |

- **Las pruebas fallan más de lo que se suponía.** El [estudio anterior](narrow_ranges.md) daba por hecho un error del 20 %. Con el 20 %, el rango del ROAS queda en el 36 % de su ancho; con el 35 %, en el 53 %; con el 50 %, en el 64 %.
- Los canales pequeños no se pueden medir así: vende más el azar que el canal.
- Subir y bajar da un error mayor que apagar (64 % frente a 36 % en Meta), porque cambia menos las ventas.
- El ruido de cada zona en estas tiendas es inventado. Con un cliente, el error sale de su propio histórico.

Código: `notebooks/zone_tests_trial.py`. Datos: `data/zone_tests/results.csv`.

## Clientes nuevos

- **Primera forma, descartada:** repetir todo el cálculo con las ventas a clientes nuevos. En las 12 tiendas que dio tiempo a probar, nunca aclaró nada: la duda de los dos cálculos se sumaba.
- **Segunda forma, la que queda:** repartir lo que cada canal ya vendió entre nuevos y recurrentes. En 21 tiendas, la parte real está dentro del rango en el 95 % de los casos o más, salvo en Google de marca, que falla siempre y cuyas cifras no se muestran.
- Solo suele aclararse en Meta (16 de 21).

Código: `notebooks/customers_trial.py`. Datos: `data/customers/`.

## Comparar zonas para medir canales

Cada semana se comparan las zonas donde un canal gastó más de lo habitual con las que gastaron menos. Lo que pasa en todo el país a la vez se anula.

- **Dentro del cálculo general** (9 tiendas, con dos repartos por zona): en Meta y Google, el rango del ROAS pasa de 2,2 a 2,1 veces la verdad si el gasto varía bastante entre zonas, y no cambia si varía poco. El del siguiente euro sí baja, de 1,11 a 0,76, pero con demanda oculta sigue fallando igual y los canales pequeños empeoran algo. No compensa: queda fuera.
- **Por separado**, contiene la verdad en el 90 % de los casos, siempre que alguien fije el gasto de cada zona.
- **Si la plataforma reparte sola**, sigue a quien iba a comprar y la cifra sale alta: acierta solo en el 64 %. Nada en los datos lo delata.
- Aun así, «pierde dinero» acierta en 804 de 811 casos, porque el error va siempre en el otro sentido. «Gana dinero», en 52 de 251.
- **Uso:** si las zonas no confirman un «gana», pasa a «dudoso»; si un canal dudoso pierde dinero según las zonas, se dice. Junto al cálculo general, los «gana» falsos bajan de 7 a 2 y los «pierde» suben de 147 a 163, todos correctos. A cambio, los 9 «gana» correctos quedan en «dudoso».

Código: `notebooks/zone_panel_trial.py` y `notebooks/zone_advice_trial.py`. Datos: `data/zone_model/` y `data/zone_tests/panel.csv`.

## Promociones antes y después

Tiendas en las que cada promoción quita ventas a la semana anterior (15 % de lo que añade) y a las dos siguientes (20 y 10 %), y las mismas tiendas sin ese bache. Se comparan tres formas: sin medirlo, midiéndolo en las promociones y midiéndolo también en Black Friday.

**Primera versión** (semillas 601 a 603): encontraba el bache, pero lo exageraba. En varias tiendas la promoción parecía no aportar nada. Se corrigió partiendo de que esas semanas pierden poco salvo que los datos insistan, y se repitió con tiendas nuevas.

**Versión corregida** (semillas 621 a 623, 9 tiendas con bache y las mismas 9 sin él):

| Forma de medir | Error medio del efecto neto, con bache | Sin bache | Verdad dentro del rango, con bache |
|---|---|---|---|
| Sin medirlo | 93 % | 13 % | No da rango |
| Solo promociones | 60 % | 30 % | 6 de 9 |
| Promociones y Black Friday | 57 % | 31 % | 8 de 9 |

- **Da falsas alarmas:** en 4 de las 9 tiendas sin bache decía que lo había con más del 90 % de probabilidad.
- **Black Friday no se puede medir así:** solo hay dos o tres en el histórico y coincide con el arranque de Navidad. El rango contiene la verdad en 3 de 9.
- El ROAS de los canales y la predicción quedan igual. El problema afecta a juzgar la promoción, no a los anuncios.

Queda apagado (`dips` en la configuración). Mientras tanto, el efecto de una promoción cuenta solo lo que vende mientras dura, y puede parecer mejor de lo que es.

Código: `notebooks/promotions_trial.py`. Datos: `data/promotion_dips/`.
