# Cómo estrechar las ventas que trae la publicidad (2027-01-01)

**Pregunta:** el total de la publicidad salía entre el 22 y el 46 % de las ventas. ¿Faltan datos o falla el modelo?

## De dónde sale la anchura

En 21 tiendas inventadas (semillas 601 a 603), el rango del 90 % mide 28 puntos. Si el modelo conociera la forma exacta de cada canal y solo tuviera que calcular su tamaño, mediría 11. El resto viene de no saber cuánto se vendería sin anuncios, porque la tienda siempre los tiene.

Con esas formas conocidas, el rango mide 16 puntos con dos años de datos, 12 con tres, 10 con cuatro y 9 con cinco.

## Primera ronda

Ocho tiendas: cuatro tipos y las semillas 801 y 802. Código en `notebooks/total_precision_trial.py`, resultados en `data/total_precision/`.

| Cálculo | Anchura del rango | Contiene la verdad | Error del centro |
|---|---|---|---|
| Como ahora | 28 puntos | 5 de 8 | 34 % |
| Cinco años de datos | 27 puntos | 5 de 8 | 36 % |
| Búsquedas de la categoría | 29 puntos | 6 de 8 | 29 % |
| Curva sin forma de S | 22 puntos | 4 de 8 | 54 % |
| Dos quincenas sin ningún anuncio | 18 puntos | 7 de 8 | 11 % |
| Quincenas a cero y al doble | 14 puntos | 7 de 8 | 12 % |
| Todo apagado en unas zonas, 25 % de error | 16 puntos | 6 de 8 | 19 % |
| Todo apagado en unas zonas, 18 % de error | 13 puntos | 6 de 8 | 16 % |

- **Cinco años de datos** apenas ayudan con el cálculo actual.
- **Suponer que la curva no tiene forma de S** estrecha el rango a base de fallar más. Descartado.
- **Datos diarios:** sin probar. Las ventas de cada día también tienen siempre anuncios detrás, así que no resuelven lo que más pesa.

## Quincenas bajas y altas, en tiendas nuevas

Cada canal gasta poco en unas quincenas y mucho en otras, durante 12 semanas y en un orden sorteado. El gasto total no cambia. 21 tiendas: siete tipos y las semillas 811 a 813.

| Cálculo | Anchura del rango | Contiene la verdad | Error del centro |
|---|---|---|---|
| Como ahora | 29 puntos | 18 de 21 | 25 % |
| Quincenas a una cuarta parte y casi al doble | 25 puntos | 20 de 21 | 12 % |
| Quincenas a cero y al doble | 18 puntos | 20 de 21 | 11 % |
| Todo apagado en unas zonas, 25 % de error | 16 puntos | 19 de 21 | 15 % |
| **Quincenas a cero y al doble, y zonas** | 12 puntos | 20 de 21 | 11 % |

- **Las dos pruebas juntas** dejan el rango en menos de la mitad y fallan menos que hoy. No se repitió con pruebas medidas de verdad (siguiente apartado). Una tienda típica pasa de «entre el 21 y el 50 %» a «entre el 20 y el 33 %», con la verdad en el 26 %.
- **Las quincenas suaves ayudan poco.** Hace falta apagar.
- El rango del ROAS de Meta y Google también se estrecha: el máximo pasa de 6,6 a 3,3 veces el mínimo.
- El siguiente euro sigue fallando si hay demanda oculta: contiene la verdad en el 79 % de los casos, frente al 71 % de hoy.

Coste en las 12 semanas: un 3,8 % menos de ventas si los canales se apagan y un 2,1 % si bajan a una cuarta parte. En 70 tiendas, el gasto queda casi igual.

La prueba por zonas cuesta un 4,8 % de las ventas durante sus siete semanas y ahorra un 21 % del gasto.

**Sin probar:** que Meta o Google tarden en volver a rendir después de una pausa. En las tiendas inventadas vuelven enseguida.

`optimization/pulses.py` prepara el calendario, lejos de Black Friday y de Navidad.

## Prueba por zonas de principio a fin

Doce tiendas de unos 1.000 pedidos semanales, de los cuatro tipos más difíciles (semillas 821 a 823). La herramienta elige las zonas, mide el resultado y se lo pasa al modelo.

| Cálculo | Anchura del rango | Contiene la verdad | Error del centro |
|---|---|---|---|
| Como ahora | 28 puntos | 7 de 12 | 43 % |
| Como ahora, con demanda compartida | 32 puntos | 10 de 12 | 26 % |
| Prueba por zonas | 16 puntos | 9 de 12 | 23 % |
| Prueba por zonas y quincenas | 13 puntos | 8 de 12 | 18 % |
| Las dos, con demanda compartida | 14 puntos | 7 de 12 | 19 % |

El centro acierta más, pero el rango sale demasiado estrecho. Sumando todas las rondas:

| Cálculo | Contiene la verdad | Anchura |
|---|---|---|
| Como ahora | 32 de 43 | 28 puntos |
| **Solo quincenas** | **27 de 29** | **17 puntos** |
| Solo zonas | 40 de 49 | 16 puntos |
| Quincenas y zonas | 28 de 33 | 13 puntos |

**Conclusión:** las quincenas son la opción más fiable. La prueba por zonas las complementa, pero su rango habría que ensancharlo antes de fiarse de él.

## Email

Seis tiendas que mandan más correos en las promociones. Las campañas entran como un factor más, sin ROAS. El rango contiene la verdad en 5 de 6 y el centro se queda corto un 20 %. El total de la publicidad no cambia por contarlas.

Si solo se mandan correos en las promociones, el rango del email se ensancha mucho (en cuatro tiendas, el centro fue del 48 al 98 % de la verdad, y una quedó fuera). La lectura se marca como no fiable.

Los correos automáticos quedan fuera: los provocan las visitas y las compras.

## Search Console

- **Búsquedas de la marca como factor:** en tiendas donde Meta las provoca, el total de la publicidad baja del 28 al 18 %, cuando la verdad es el 29 %. Quedan fuera.
- **Búsquedas de la categoría:** acercan el centro si hay demanda que nadie apunta, pero no estrechan el rango. Si los anuncios también las mueven, el total se queda corto. Quedan fuera.
