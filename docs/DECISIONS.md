# Registro de decisiones

## Pendientes de Gema

| Fecha | Decisión | Propuesta | Motivo |
|---|---|---|---|
| - | Ninguna | - | - |

## Tomadas

| Fecha | Decisión | Motivo |
|---|---|---|
| 2026-12-30 | Descartar LightweightMMM | Google declara que ya no tiene soporte |
| 2026-12-30 | El proyecto vive en la raíz del repositorio `mmm`, sin subcarpeta `mmm-tool/` | El repositorio ya es exclusivo de la herramienta |
| 2026-12-30 | Librería base: envolver PyMC-Marketing 1.6.1 (aprobado por Gema) | [COMPARISON.md](research/COMPARISON.md) |
| 2026-12-30 | Commit y push solo de los documentos de la fase 0 (aprobado por Gema). Los siguientes se vuelven a preguntar | Regla del encargo |
| 2026-12-30 | Arrastre geométrico por defecto; Weibull solo por canal y con motivo | Weibull necesita más datos |
| 2026-12-30 | `config/clients/` tampoco se versiona | Los nombres y ajustes de clientes también son datos sensibles |
| 2026-12-30 | El examen con tiendas inventadas exige acertar contribución, ROAS y curva de saturación. El error de cada parámetro se informa, pero no suspende (decidido por Gema) | Jin et al. (2017): β, K y pendiente no siempre son identificables |
| 2026-12-30 | El orgánico se mide, pero no tiene ROAS ni entra en el reparto (decidido por Gema) | No tiene gasto |
| 2026-12-30 | Commit y push de la fase 1, solo esa vez (aprobado por Gema) | Regla del encargo |
| 2026-12-30 | Ante números o fechas ambiguos, parar y preguntar | Un error de miles y decimales pasaría desapercibido y falsearía el ROAS |
| 2026-12-30 | Añadir la dependencia `holidays` | Ligera, licencia MIT, instalada solo en el entorno del proyecto |
| 2026-12-30 | Commit y push a la rama al cerrar cada fase, sin preguntar y nunca con datos de clientes (aprobado por Gema) | Sustituye a las autorizaciones por fase |
| 2026-12-30 | Tendencia lineal, sin cambios de rumbo | Con dos o tres años de datos, los cambios de rumbo compiten con los canales por explicar las ventas. Es criterio propio, sin comparar |
| 2026-12-30 | Priors `roas_free_shape`: ROAS de Meridian y curva de forma libre (aprobado por Gema) | Menor error típico y mejor cobertura en 18 tiendas sintéticas. Cifras en PROGRESS.md, fase 3 |
| 2026-12-30 | Rango de ROAS ampliado a 0,4-22 para todos los clientes, `roas_wide` (aprobado por Gema). Sustituye a `roas_free_shape` | El anterior recortaba un 44 % los ROAS altos. A cambio, infla más los canales muy pequeños |
| 2026-12-30 | Cambio de moneda por fecha, con un archivo del cliente | El cambio varía mucho en dos años |
| 2026-12-31 | Seguir pese al examen suspendido, dando siempre rangos y sin recomendar cuando no haya conclusión (aprobado por Gema) | Los rangos y el ROAS marginal son fiables en las pruebas; el ROAS medio, no |
| 2026-12-31 | Recomendar un reparto solo si todo el rango del 90 % de la mejora es positivo | En 18 tiendas sintéticas, las seis recomendaciones que habrían empeorado quedaron como «no concluyente» |
| 2026-12-31 | Una comprobación sin hacer cuenta como fallo: el informe se marca como «No entregar al cliente» y el reparto se bloquea | Evita entregar un análisis a medias |
| 2026-12-31 | El informe usa una plantilla propia, sin dependencias nuevas | Un solo archivo que se abre sin conexión |
| 2026-12-31 | El informe avisa de que superar las comprobaciones no demuestra que el reparto sea exacto | En el recorrido completo, el rango de Meta no contenía el valor real y ninguna comprobación lo detectó |
| 2026-12-31 | Aplicación solo en el ordenador de Gema, sin internet ni contraseña (decidido por Gema) | Los datos de clientes no salen de su equipo. Para compartirla con el equipo harán falta usuarios y un servidor |
| 2026-12-31 | Interfaz propia con `starlette`, `uvicorn` y `python-multipart` | Dependencias ligeras, licencias BSD y Apache, instaladas solo en el proyecto. Reutiliza los gráficos del informe |
| 2026-12-31 | En la aplicación, el arrastre dura hasta 8 semanas, o 28 días si se analiza por días | Una ventana de 56 días haría el cálculo mucho más lento. Es criterio propio, sin comparar |
| 2026-12-31 | Diseño de la aplicación según la guía «Dimension» (pedido por Gema), con CSS propio y sin librería de interfaz | Las librerías más completas exigen rehacer la aplicación en React. Las tipografías DM Sans y Geist (licencia OFL) y los iconos Lucide (licencia ISC) van incluidos, así que funciona sin conexión |
| 2026-12-31 | Cada canal tiene su color en los gráficos, aunque la guía casi no use color | Sin color no se distinguen los canales. Los cuatro primeros colores pasan la comprobación de daltonismo sobre fondo oscuro |
| 2026-12-31 | El informe se ve oscuro en la aplicación y se descarga claro, con el color y el logo del cliente | Se imprime y se envía mejor. Es criterio propio |
| 2026-12-31 | Separar Google de marca, Google genérico y Demand Gen, y añadir stock y fechas comerciales (aprobado por Gema) | Evita apuntar a un canal ventas que tienen otra causa. Separar la marca no corrige por sí solo el exceso de Google |
| 2026-12-31 | Cálculo aparte para Google con las búsquedas de marca; el de Meta queda en espera (aprobado por Gema) | [Prueba](research/dag_two_readings.md): reduce el error de Google genérico en los tres tipos de tienda. El de Meta empeora si su presupuesto sigue a la demanda |
| 2026-12-31 | Probar la interfaz en una página privada de Claude (pedido por Gema), con datos inventados | Una página así no puede ejecutar el modelo en Python. La aplicación del ordenador sigue siendo la que calcula |
| 2026-12-31 | Incorporar el examen más realista y el punto de partida por canal, `roas_by_channel` (aprobado por Gema). Sustituye a `roas_wide` | TikTok sale menos inflado y las tiendas habituales aprueban algo más. A cambio, se hunde si de verdad rinde y empeoran los clientes con ROAS alto. Cifras en PROGRESS.md |
| 2026-12-31 | Los canales sin dato publicado conservan el punto de partida anterior | Inventar un centro sería peor que uno neutro. Es criterio propio |
| 2026-12-31 | La prueba de sensibilidad compara con el mismo ROAS de partida en todos los canales, en lugar de con uno más bajo | Avisa si la conclusión depende del punto de partida elegido por canal. Es criterio propio |
| 2026-12-31 | El consejo mueve como mucho un 20 % por canal, y solo dice «seguridad alta» si hay un experimento | El modelo suele dar cifras altas de ROAS. Un paso pequeño limita el daño si se equivoca. Los límites (5 %, 20 %, 90 %) son criterio propio, sin comparar |
| 2026-12-31 | Con ventas netas y totales en el mismo archivo se usan las netas | Descuentan las devoluciones. Se puede cambiar en la pantalla |
| 2026-12-31 | Google de marca no sube en el reparto sin un experimento de ese canal | Subirlo vendía menos en 7 de 8 tiendas inventadas. Es criterio propio |
| 2026-12-31 | `shared_demand` solo en clientes cuyo presupuesto sube con las ventas (decidido por Gema). En la aplicación lo activa esa respuesta | El siguiente euro real entra en el rango en 6 de 6 casos en lugar de 2 de 6; en las demás tiendas empeora un poco. [Prueba](research/narrow_ranges.md) |
| 2026-12-31 | Los consejos separan quitar de poner dinero. Quitar se recomienda cuando ni el extremo favorable paga lo que cuesta con el margen del cliente; poner es siempre una prueba de cuatro semanas, salvo con un experimento | «Pierde dinero» acertó 41 de 43 veces en las tiendas inventadas y «gana dinero», 5 de 9. Es criterio propio |
| 2026-12-31 | Un canal que los datos no pueden medir nunca sube y no se mueve en el reparto. Solo baja si se sabe el margen y casi seguro que pierde | Antes el informe decía «Bajar» y a la vez que no se podía medir. El informe de mejoras pedía «Probar» siempre; se aparta en ese caso porque no saber cuánto vende no impide saber que no llega a pagar lo que cuesta |
| 2026-12-31 | `openpyxl` como dependencia, para exportar tablas a Excel y leer archivos de Excel | Es ligera, y Gema pidió poder exportar |
| 2026-12-31 | Las conexiones guardan lo descargado como si fuera un archivo subido a mano | El resto de la herramienta no cambia, queda copia de cada descarga y se puede volver a los archivos en cualquier momento |
| 2026-12-31 | En cada actualización se descarga otra vez toda la historia, y nunca se sustituye un archivo subido a mano sin pedirlo | Las plataformas corrigen días pasados. Lo segundo evita perder columnas que solo estaban en ese archivo |
| 2026-12-31 | Las claves se guardan cifradas para el usuario de Windows y, en un servidor, en un archivo que solo lee la aplicación | Cifrarlas también en el servidor pediría otra dependencia, y la clave de cifrado estaría en la misma máquina |
| 2026-12-31 | Acceso en línea propio, con dos tipos de usuario y sin dependencias nuevas. Los lectores solo pueden hacer lo que está en una lista | Una pantalla nueva queda cerrada para los clientes hasta que alguien la abra. No hay segundo paso al entrar |
| 2026-12-31 | Instalación con Docker y Caddy, en `server/` | Sirve en casi cualquier proveedor y el certificado se renueva solo. Contratar el servidor queda pendiente de Gema |
| 2026-12-31 | Con el margen indicado, un reparto se juzga por lo que gana y no por lo que vende | Bajar un canal que pierde dinero vende menos y gana más. Antes la pantalla lo llamaba «desaconsejado» |
| 2026-12-31 | A la respuesta «No lo sé» sobre el presupuesto, el análisis se calcula de las dos formas y solo aconseja lo que sale en ambas | En 21 tiendas inventadas, «gana» acertó 12 de 12 con los dos cálculos y 17 de 20 con uno. Tarda más |
| 2026-12-31 | El consejo sobre el gasto total mueve como mucho un 20 % de una vez, y subirlo se presenta siempre como prueba | «Gastar menos» acertó 54 de 56 veces; «gastar más», 6 de 11. Solo cuenta la primera compra |
| 2026-12-31 | Las pantallas se dividen en Preparar, Decidir y Entender, y cada cifra abre una ficha con qué significa, qué hacer y de dónde sale | Lo pedía Gema: que cualquiera entienda los datos. La estructura se puede cambiar |
| 2026-12-31 | Las ventas por zona solo pueden volver un consejo más prudente, nunca mejorarlo | En tiendas inventadas evitan 5 de 7 «gana dinero» falsos y añaden 16 «pierde dinero» correctos. A cambio se pierden los 9 «gana» correctos |
| 2026-12-31 | Recomendar un presupuesto total solo si gana más que el actual con un 90 % de probabilidad, y calcular de las dos formas si no se sabe si el presupuesto sigue a las ventas (pedido por Gema con «Hazlo todo»; los límites son criterio propio) | «Gasta menos» acierta 54 de 56. [Prueba](research/total_budget_and_zones.md) |
| 2026-12-31 | El error de una prueba por zonas sale del histórico del cliente, no de un 20 % supuesto | En tiendas inventadas de unos 1.000 pedidos semanales está más cerca del 60 % |
| 2026-12-31 | Los clientes nuevos se leen repartiendo lo que ya vendió cada canal, no con un segundo cálculo | El segundo cálculo nunca aclaraba nada en 12 tiendas |
| 2026-12-31 | La comparación entre zonas no entra en el modelo: solo sirve para ser más prudente con el siguiente euro | Dentro del modelo no estrechaba el ROAS. Fuera, evita 5 de 7 «gana dinero» falsos |
| 2026-12-31 | El bache alrededor de las promociones queda apagado | Lo veía en 4 de 9 tiendas que no lo tenían, y no mejora el ROAS |
| 2027-01-01 | Todos los datos entran con archivos CSV y las conexiones automáticas quedan ocultas (decidido por Gema). El código sigue, con `CONNECTIONS = false` en `app.js` | Gema pospone las conexiones |
| 2027-01-01 | La explicación de cada archivo va dentro de la pantalla de carga: columnas, periodo, detalle, desglose, pasos, ejemplo y comprobaciones (pedido por Gema) | Antes solo había unos pasos cortos y un enlace a la guía |
| 2027-01-01 | Cada cifra muestra primero la mejor estimación, que es la media, y después su rango del 90 %. Lo que no se puede medir lleva «No concluyente» | Gema no entiende una cifra que solo es «de 22 a 46 %». El rango no se ha estrechado: cambia cómo se lee |
| 2027-01-01 | Email y Google Search Console se eligen como canales sin gasto: sin ROAS ni presupuesto (pedido por Gema que entren en el modelo) | No se paga por anuncio. Hoy solo cuentan las campañas de email; los automáticos y Search Console se guardan hasta saber cómo entran en el cálculo |
| 2027-01-01 | El gasto de TikTok y de los demás canales sin informe conocido entra en un archivo propio por canal. La columna en el archivo de ventas sigue valiendo | Nadie tiene que sumar ni copiar columnas en Excel. Como no conocemos los títulos reales de esos archivos, la persona puede elegir cuál es la fecha y cuál el gasto |
| 2027-01-01 | Las campañas de email salen con su propia cifra en Ventas, en el informe y en Excel, dentro de lo que se vende sin publicidad de pago. Search Console se enseña mes a mes y no entra en el cálculo | En las tiendas inventadas, meter las búsquedas de marca quita a la publicidad ventas que sí trajo. El rango del email contiene la verdad en 5 de 6 pruebas, pero el centro se queda corto un 20 % |
| 2027-01-01 | El email entra como un factor con su propia cifra de ventas, sin ROAS ni presupuesto (Gema pidió añadirlo; la forma es criterio propio). Los correos automáticos, fuera | Se mide bien si no todos los envíos coinciden con promociones. Los automáticos siguen a las ventas. [Prueba](research/total_precision.md) |
| 2027-01-01 | Search Console se enseña, pero no entra en el cálculo | Las búsquedas de marca bajaban el total de la publicidad del 28 al 18 %, con una verdad del 29 %. Las genéricas no estrechan el rango |
| 2027-01-01 | El modelo admite pruebas con todos los canales a la vez. Sin una prueba así, nada cambia | Apagar todo se mide mejor que apagar un canal: el efecto es mayor y el ruido, el mismo |
| 2027-01-01 | La pantalla Pruebas prepara un calendario de 12 semanas con cada canal apagado o al doble por quincenas. Solo es un plan y la aplicación no toca campañas. Hacerlo con un cliente lo decide Gema | Es lo que más estrecha el total de la publicidad en las tiendas inventadas, de 28 a 17 puntos. La pantalla dice lo que cuesta (3,8 % de las ventas) y lo que no se ha probado |
