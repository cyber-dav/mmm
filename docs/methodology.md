# Cómo calcula la herramienta

Primero va la explicación sin fórmulas y después el detalle técnico.

## La idea

Las ventas de cada semana son una suma de piezas:

| Pieza | Ejemplo |
|---|---|
| Ventas de base | Lo que se vendería sin publicidad ni promociones |
| Tendencia | La marca crece o cae poco a poco |
| Temporada | En enero se compra distinto que en junio |
| Festivos, Black Friday y Navidad | Picos y bajones de calendario |
| Otros factores | Promociones, precio, visitas orgánicas |
| Cada canal de pago | Lo que añade Meta, Google, etc. |
| Azar | Lo que ninguna de las anteriores explica |

El modelo busca qué combinaciones de piezas encajan con el histórico. Como suele haber muchas que encajan, no da una cifra sino un rango: «el ROAS de Meta está entre 2,2 y 4,1».

**Arrastre.** Parte del efecto de un anuncio llega en semanas posteriores.

**Saturación.** Cada euro adicional rinde menos que el anterior.

**Supuestos de partida (priors).** Lo que el modelo considera razonable antes de ver los datos. Pesan más cuantos menos datos haya o cuanto más se parezcan los canales entre sí.

## Qué significa cada resultado

- **Contribución:** ventas que no habrían ocurrido con gasto cero en ese canal, según el modelo.
- **ROAS:** contribución dividida entre gasto. Dice cómo ha ido hasta ahora.
- **ROAS marginal:** lo que devuelve cada euro si se gasta un 1 % más. Es el que sirve para decidir dónde poner el siguiente euro.
- **Curva de respuesta:** ventas por periodo según el gasto. Más allá del gasto máximo visto se marca como no observada.

La fila `base` de las contribuciones es todo lo que no explican los canales, azar incluido, para que las partes sumen las ventas reales.

## Detalle técnico

    ventas_t = intercepto + tendencia_t + Fourier_t + Σ γ_j · control_j,t + Σ β_c · S(A(gasto_c,t)) + ε_t

- Motor: PyMC-Marketing 1.6.1, muestreo NUTS. Cuatro cadenas, 1500 pasos de calentamiento, 1000 muestras y `target_accept` 0,99.
- Escalas: ventas y gastos se dividen entre su máximo en el entrenamiento. Los controles se llevan a ±1 con los datos de entrenamiento, y esa escala se reutiliza al predecir.
- Arrastre `A`: geométrico, o densidad Weibull, por canal. Ventana `adstock_window`, y pesos que suman uno. El gasto anterior al primer periodo cuenta como cero.
- Saturación `S`: `hill`, x^s/(x^s+κ^s), o `logistic`, tanh(ln 3/2 · x/κ). En ambas κ es el gasto con la mitad del efecto máximo. Con s mayor que 1 la curva tiene forma de S: gastar muy poco apenas se nota. La logística no admite esa forma.
- Estacionalidad: dos armónicos de Fourier anuales. En datos diarios se añade el día de la semana.
- Tendencia: lineal. Un cambio brusco de rumbo del negocio no queda recogido.
- El orgánico entra como control lineal: se mide pero no tiene ROAS.
- Los intervalos son del 90 %, salvo que se indique otro nivel.

### Supuestos de partida (priors)

> Conjunto `roas_by_channel`, aprobado por Gema el 2026-12-31. Sustituye a `roas_wide`, que partía de un ROAS de 3 en todos los canales y sigue disponible en `priors`, en la configuración del cliente. **Conviene usar `roas_wide` si el ROAS del cliente es muy alto, de 6 o más:** `roas_by_channel` lo recorta.

| Parámetro | Prior | Justificación |
|---|---|---|
| ROAS de los canales con dato publicado | LogNormal(ln centro; 1,0): 90 % entre el centro dividido y multiplicado por 5. Centros: Meta 3; Google sin separar 2; Google genérico 1,5; Google de marca 0,7; YouTube 2; TikTok 1 | Medianas redondeadas de 225 pruebas geográficas publicadas por Stella, un proveedor con clientes sobre todo de EE. UU. Orientan, no son una referencia del mercado español |
| ROAS del resto de canales | LogNormal(ln 3; 1,2): centro en 3 y 90 % entre 0,4 y 22 | El de `roas_wide` |
| Peso total de la publicidad | Penalización suave si explica más del 50 % de las ventas | Criterio propio. Evita que se lleve ventas que habrían llegado igual |
| κ, gasto con la mitad del efecto | Normal truncada en torno a 0,8 veces el gasto mediano, entre 0,1 y 10 veces | El de Meridian |
| s, forma de la curva | LogNormal(0,2; 0,45): 90 % entre 0,6 y 2,6 | Cerca del rango 0,5 a 3 de Robyn. Admite curvas con y sin arranque lento |
| Arrastre geométrico | Beta(3; 3), centrada en 0,5 | Jin et al. (2017) |
| Arrastre Weibull | λ ~ Gamma(media 2, desv. 1), k ~ Gamma(media 3, desv. 1) | Criterio propio: máximo en las primeras semanas. Sin comparar con alternativas |
| Base, controles, temporada | Normal(0,5; 0,5), Normal(0; 0,5), Laplace(0; 0,1), sobre ventas divididas entre su máximo | Criterio propio: amplios, pero sin admitir una promoción que multiplique las ventas por varias veces |

El prior de ROAS es exacto solo con los valores típicos de arrastre y curva. Para otros valores es aproximado.

El nombre del canal en la configuración decide su centro: `tiktok` lo tiene, `tiktok_ads` no.

Comparaciones: [PROGRESS.md](PROGRESS.md), fase 3 y «Examen más realista».

### Experimentos de incrementalidad

Se cargan en `experiments`, en la configuración del cliente. Cada uno añade al modelo una observación: el cambio de ventas medido al pasar de un gasto a otro, con su error. El modelo compara ese dato con su curva en régimen estable, así que el experimento debe durar lo bastante para recoger el arrastre. Las cantidades son por periodo, semana o día.

### Comprobaciones antes de enseñar un resultado

| Comprobación | Límite | Si no se cumple |
|---|---|---|
| R-hat, muestras efectivas y divergencias | Menos de 1,01; 400 o más; 0 | Fallo |
| Ventas simuladas frente a reales | Entre el 80 y el 98 % de los periodos dentro del rango del 90 % | Aviso |
| Predicción de periodos no vistos (WMAPE) | 15 %, y mejor que repetir el año anterior | Fallo; o aviso si solo falla lo segundo |
| Signo de promociones y precio | El indicado en `expected_sign` | Fallo |
| Peso de un canal y ROAS | Los de `review` | Aviso |
| Otros supuestos, entre ellos el mismo ROAS de partida en todos los canales, y ventanas de arrastre | Ningún par de canales ordenado con un 90 % de confianza debe invertirse | Fallo |

Un fallo impide dar el resultado por bueno. Los canales nunca pueden salir con efecto negativo: el modelo lo excluye de partida. Los límites de ROAS y de peso son criterio propio y no proceden de una referencia del sector.

### Cálculo aparte para Google

Quien busca la tienda por su nombre ya venía con intención de comprar. Si el modelo no lo sabe, apunta a Google ventas que habrían llegado igual. Si lo sabe, Meta y YouTube salen por debajo, porque parte de lo que venden llega a través de esas búsquedas. Una sola cuenta no puede acertar con los dos.

- Con `brand_searches` en la configuración, se hace un segundo cálculo con las búsquedas de marca como factor. De él solo se leen los canales de Google, y sus cifras no se suman a las del cálculo general.
- Los experimentos de otros canales no entran en ese cálculo.
- Si no supera sus comprobaciones, el informe no muestra sus cifras.
- El reparto de presupuesto sigue usando el cálculo general. Si el plan sube Google, se avisa.
- En nueve tiendas inventadas, el error medio de Google genérico bajó del 93 % al 37 %, siempre por exceso ([la prueba](research/dag_two_readings.md), con `roas_wide`). Con `roas_by_channel` queda en el 23 %. Google de marca sigue sin medirse bien: su error medio es del 61 %.
- El cálculo aparte para Meta no está incluido: acierta más si su presupuesto es fijo, pero bastante menos si sube cuando hay más demanda.

### Reparto de presupuesto

- Cada plan se juzga por las ventas por periodo que alcanza cuando se mantiene el tiempo suficiente para que actúe el arrastre. El reparto de una cantidad fija busca vender más. Cuánto gastar en total se calcula aparte.
- Se busca el máximo de la venta media esperada entre todos los repartos de una rejilla de 400 partes. Así no se queda atascado en un máximo local con curvas en forma de S.
- El plan se compara con repartir el mismo dinero como en las últimas 13 semanas.
- Sin límites indicados, cada canal puede moverse entre el 50 % y el 150 % de lo habitual, y nunca por encima del mayor gasto visto. Es criterio propio.
- **Veredicto:** «recomendado» solo si todo el rango del 90 % de la mejora está por encima de cero; «no concluyente» si incluye el cero; «bloqueado» si hay un motivo previo, como poco histórico.

- Google de marca no puede subir de lo habitual sin un experimento de ese canal.
- **Margen:** con `margin`, el siguiente euro compensa si vende más de 1/margen. Se dice «gana» o «pierde» solo con un 90 % de probabilidad.
- **Lectura por zonas:** si hay ventas y gasto por zona, se comparan unas con otras (`evaluation/zone_panel.py`). Solo puede volver el consejo más prudente: quita un «gana» que las zonas no confirman y aclara como «pierde» un caso dudoso. Su rango no se enseña como ROAS, porque sale alto cuando la plataforma reparte el gasto sola.
- **Consejo por canal:** bajar solo si casi seguro que pierde dinero, o si el reparto lo aconseja con claridad. Subir es siempre una prueba de cuatro semanas, salvo con un experimento. Cada paso mueve como mucho un 20 %. Un canal que no se puede medir nunca sube.
- **Experimento recomendado:** se simula cada prueba con cada resultado posible y se elige la que más estrecha el rango del siguiente euro, multiplicado por el gasto del canal. Supone un error de medida del 20 % de lo que vende el canal.

- **Demanda compartida (`shared_demand`):** en clientes cuyo presupuesto sube con las ventas, la media de lo alto que está el gasto de cada canal entra como un factor más. Necesita tres canales. Si no, el modelo daría a los anuncios ventas que vienen de esa demanda.

### Presupuesto total

- Con `margin`, se comparan presupuestos desde la mitad hasta una vez y media el habitual. En cada uno se busca el mejor reparto, para comparar la cantidad y no el reparto (`optimization/total.py`).
- Se maximiza el beneficio: margen por las ventas que causa la publicidad, menos el gasto. **Solo cuenta la primera compra:** una tienda cuyos clientes repiten puede permitirse gastar más.
- Un presupuesto se recomienda si gana más que el actual con un 90 % de probabilidad. Los canales que no se pueden medir, y Google de marca sin experimento, no suben. En 84 casos inventados, «gastar menos» acertó 54 de 56 veces; «gastar más», 6 de 11 con un solo cálculo.
- **Dos formas de calcular (`demand_unsure`):** si nadie sabe si el presupuesto sigue a las ventas, se calcula con y sin `shared_demand`. «Gana», «pierde» y el presupuesto total solo se afirman si las dos coinciden.

### Pruebas por zonas

`optimization/zone_tests.py` elige las zonas y las fechas y mide el resultado.

- Las zonas que cambian se comparan con las demás. En las ocho semanas anteriores ambos grupos guardan una proporción; durante la prueba, las demás dicen cuánto habrían vendido las que cambian.
- **El error sale del pasado del cliente:** se repite la misma comparación en fechas en las que no se probó nada, donde la respuesta correcta es cero. El grupo se elige con la mitad antigua del histórico y su error se mide con la reciente, porque el mejor de muchos siempre parece mejor de lo que es.
- La primera semana no cuenta, porque todavía llegan ventas de los anuncios anteriores. Las fechas evitan Black Friday, Navidad y las fechas comerciales del cliente.
- Un error por encima del 35 % de lo que vende el canal se marca como prueba poco útil. Es criterio propio.
- En 1.944 casos inventados, el rango contuvo la verdad en el 88 %; promete el 90 %.
- El resultado pasa al modelo como un experimento más. Si la prueba sale plana o al revés de lo esperado, el motor no admite ese signo: se le da el cambio mínimo con su error, que equivale a decir que el canal vende poco.

### Email y Search Console

Las campañas de email son un factor más del modelo. `evaluation/email.py` da sus ventas con rango, sin ROAS. Si los envíos casi siempre coinciden con promociones, la cifra se marca como no fiable. Los correos automáticos y Search Console no entran: siguen a las ventas o a los anuncios.

### Pruebas de toda la publicidad

Para saber cuánto se vendería sin anuncios hay que verlo. Hay dos formas, y [se suman](research/total_precision.md):
- **Quincenas** (`optimization/pulses.py`): 12 semanas con cada canal apagado o al doble, en orden sorteado. El modelo lo aprovecha sin cambiar nada.
- **Todo apagado en unas zonas:** un experimento con el canal `todos`. El modelo ajusta la suma de los canales a lo que midió la prueba, con su error.

### Comparación entre zonas

Si hay ventas y gasto por zona, `evaluation/zone_panel.py` compara cada semana las zonas donde un canal gastó más de lo habitual con las que gastaron menos, y así estima el siguiente euro. No entra en el modelo. Si no confirma un «gana dinero», este pasa a «dudoso»; si dice que un canal dudoso pierde, se da por perdido. No se enseña como ROAS: si la plataforma reparte sola el gasto entre zonas, sale demasiado alto.

### Clientes nuevos y beneficio

- `evaluation/customers.py` explica las ventas a clientes nuevos con lo que cada canal vendió cada semana según el cálculo general, además de temporada, fechas y promociones. Así estima qué parte de lo que vende cada canal viene de clientes nuevos. Parte de que todos traen tantos como la tienda. Hereda los errores del cálculo general, y por eso no da cifras fiables de Google de marca.
- `optimization/margins.py` calcula el margen con los costes de la tienda, sin envíos ni comisiones, y el beneficio de cada canal con el margen de cada semana.
- En 21 tiendas inventadas acertó las 21 veces que dijo «más clientes nuevos», pero en 66 de 87 canales no lo aclara.

### Seguimiento de un plan

- Se calcula con el gasto real cuánto se debería haber vendido, y se compara con lo vendido. En 24 casos inventados sin problemas, las ventas entraron en el rango en 23.
- Que las ventas vayan como se esperaba no demuestra que el plan funcione. Para eso hace falta una prueba.

### Del cálculo al informe

- Cada análisis guarda la configuración, los datos, su huella (SHA-256), la versión del código y el modelo calculado. El resto de comandos trabaja sobre esa copia: cambiar después los datos o la configuración no altera un análisis hecho.
- **Una comprobación sin hacer cuenta como fallo.** Sin `mmm backtest`, o con `--quick`, el informe se marca como «No entregar al cliente» y el reparto queda bloqueado.
- El informe vuelve a revisar las comprobaciones al crearse. Si un reparto se calculó antes de un fallo, deja de mostrarse como recomendación.
- Un canal solo se declara mejor que otro si lo es en el 90 % de las simulaciones. El valor central nunca aparece sin su rango.

### Limitaciones conocidas

- Si el gasto sube cuando ya se iba a vender más, el modelo se lo atribuye al canal.
- Canales que suben y bajan siempre juntos no se pueden separar sin experimentos.
- El cálculo general no recoge que un canal ayude a otro, por ejemplo que YouTube aumente las búsquedas en Google.
- Un canal con muy pocas ventas atribuibles, alrededor del 1 o 2 % del total, no se puede medir bien: el resultado depende sobre todo del supuesto de partida.
- El modelo no se calcula por zonas. Las ventas por zona sirven para preparar y medir pruebas, y para hacer más prudentes los consejos.
