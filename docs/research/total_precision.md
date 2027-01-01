# Cómo estrechar las ventas que trae la publicidad (2027-01-01)

**Pregunta:** el total de la publicidad salía entre el 22 y el 46 % de las ventas. ¿Faltan datos o falla el modelo?

## De dónde sale la anchura

En 21 tiendas inventadas (semillas 601 a 603), el rango del 90 % mide 28 puntos. Si el modelo conociera la forma exacta de cada canal y solo tuviera que calcular su tamaño, mediría 11. El resto viene de no saber cuánto se vendería sin anuncios, porque la tienda siempre los tiene.

Con esas formas conocidas, el rango mide 16 puntos con dos años de datos, 12 con tres, 10 con cuatro y 9 con cinco.

## Primera ronda

Ocho tiendas: cuatro tipos y las semillas 801 y 802. Código en `notebooks/total_precision_trial.py`, resultados en `data/total_precision/`.

DEV_TABLA

- **Cinco años de datos** apenas ayudan con el cálculo actual, y el rango falla más.
- **Suponer que la curva no tiene forma de S** estrecha el rango a base de fallar más. Descartado.
- **Datos diarios:** sin probar. Las ventas de cada día también tienen siempre anuncios detrás, así que no resuelven lo que más pesa.

## Quincenas bajas y altas, en tiendas nuevas

Cada canal gasta poco en unas quincenas y mucho en otras, durante 12 semanas y en un orden sorteado. El gasto total no cambia. 21 tiendas: siete tipos y las semillas 811 a 813.

FINAL_TABLA

FINAL_TEXTO

Coste en las 12 semanas: un 3,8 % menos de ventas si los canales se apagan y un 2,1 % si bajan a una cuarta parte. En 70 tiendas, el gasto queda casi igual.

**Sin probar:** que Meta o Google tarden en volver a rendir después de una pausa. En las tiendas inventadas vuelven enseguida.

`optimization/pulses.py` prepara el calendario, lejos de Black Friday y de Navidad.

## Email

Seis tiendas que mandan más correos en las promociones. Las campañas entran como un factor más, sin ROAS. El rango contiene la verdad en 5 de 6 y el centro se queda corto un 20 %. El total de la publicidad no cambia por contarlas.

EMAIL_PROMO

Los correos automáticos quedan fuera: los provocan las visitas y las compras.

## Search Console

- **Búsquedas de la marca como factor:** en tiendas donde Meta las provoca, el total de la publicidad baja del 28 al 18 %, cuando la verdad es el 29 %. Quedan fuera.
- **Búsquedas de la categoría:** acercan el centro si hay demanda que nadie apunta, pero no estrechan el rango. Si los anuncios también las mueven, el total se queda corto. Quedan fuera.
