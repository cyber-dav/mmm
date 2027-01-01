# Qué datos necesita la herramienta

## Qué pedir a cada cliente

| Qué | Detalle | ¿Obligatorio? |
|---|---|---|
| Ventas por día | Ingresos totales de la tienda, no los que dice cada plataforma. Mínimo dos años; mejor tres | Sí |
| Informe de Meta Ads | Desglosado por día y campaña, en CSV | Si usa Meta |
| Informe de Google Ads | Segmentado por día y campaña, en CSV | Si usa Google |
| Gasto diario del resto de canales | TikTok, Amazon DSP, email... | Si los usa |
| Promociones | Descuento de cada día: 0,2 es un 20 % | Muy recomendable |
| Precio medio | Por día | Recomendable |
| Falta de stock | Parte del catálogo agotada cada día: 0,2 es un 20 %. Mejor pesada por lo que vende cada producto | Muy recomendable si se pausan anuncios al agotarse |
| Búsquedas de la marca | Cuánta gente busca la tienda por su nombre en Google, por semana. Sirve el índice de Google Trends, aunque en marcas pequeñas puede salir 0 | Recomendable si usa Google de marca |
| Fechas comerciales | Días de cada año en que el cliente vende más y que no son festivo, con los previos de compra | Recomendable |
| Visitas orgánicas | Por día, de Google Analytics | Recomendable |
| Qué pasó | Roturas de stock, cambios de web, caídas del píxel, aperturas | Muy recomendable |

Los festivos nacionales, Black Friday y la campaña de Navidad los añade la herramienta. Los festivos autonómicos no.

Las fechas comerciales propias, como el Día de la Madre, se escriben en `commercial_dates`, en la configuración, con sus días de cada año del histórico. Si falta un año, el modelo creerá que ese año no existió la fecha.

## Dónde van los archivos

Cada cliente tiene su carpeta, `data/raw/<cliente>/`. La herramienta solo lee de ahí, nunca escribe, y rechaza archivos de fuera de la carpeta del cliente. Nada de esto se sube a GitHub.

## Archivo de ventas (`ventas.csv`)

Una fila por día, o por semana empezando en lunes.

| Columna | Significado |
|---|---|
| `fecha` | AAAA-MM-DD recomendado |
| `ventas` | Ingresos en la moneda del cliente |
| `geo` | Opcional: zona. Todavía no se puede combinar con informes de plataforma |
| `<canal>_gasto` | Gasto de un canal sin informe propio, por ejemplo `tiktok_gasto` |
| `<canal>_impresiones`, `<canal>_clics`, `<canal>_conversiones_plataforma` | Opcionales. Sirven para detectar fallos de medición, no para calcular el ROAS |
| `<orgánico>_visitas` | Por ejemplo `organico_visitas` |
| Controles | Con el nombre dado en la configuración: `promocion`, `precio_medio`... |

Las búsquedas de marca van en su propia columna, `busquedas_marca`, y se activan con `brand_searches`, en la configuración. No deben ponerse en `controls`: quitarían mérito a Meta y YouTube.

Al pasar de días a semanas todo se suma, salvo las búsquedas de marca, que se promedian, y los controles, que usan lo indicado en `aggregate` (por defecto, la media). Las semanas incompletas del principio y del final se descartan con un aviso.

Columnas que calcula la herramienta: `festivos`, `black_friday` (del lunes anterior al Cyber Monday) y `navidad` (del 1 de diciembre al 5 de enero). Son la proporción de días del periodo que caen en esas fechas.

## Informes de Meta y Google

- Se reconocen cabeceras en español e inglés. Si una no se reconoce, se indica en `columns`.
- Se ignoran el título inicial y las filas de total.
- `rules` reparte campañas entre canales según su nombre; gana la primera regla que coincide. La plantilla separa Google de marca, Google genérico y Demand Gen. Como «sinmarca» contiene «marca», su regla va antes. Que una campaña de Performance Max se llame «sin marca» no garantiza que la marca esté excluida: hay que mirarlo en Google Ads.
- Si la cuenta publicitaria usa otra moneda, se indica en `currency` y se convierte el gasto con `exchange_rate`, un cambio fijo, o con `exchange_rate_file`, un CSV con columnas `fecha` y `cambio` (cuánto vale una unidad en la moneda del cliente). Mejor el segundo: el cambio varía mucho en dos años. Sin esas opciones, otra moneda se rechaza.
- En Google, si las campañas suman menos que el total de la cuenta, se rechaza, salvo que se indique `partial: true` porque se han dejado fuera a propósito: el informe tiene un filtro y faltan campañas pausadas o eliminadas. Meta no incluye ese total, así que no se puede comprobar.
- Cómo exportar por día: en Meta, Desglose > Por tiempo > Día; en Google, Segmentar > Tiempo > Día.
- En Meta solo se leen compras como conversiones, no la columna «Resultados», que cambia de significado según la campaña.

> **Verificado (2026-12-30)** con una descarga real en español de cada plataforma, de un mes y por día: las sumas coinciden con el total mensual descargado aparte. No se ha probado con informes en inglés ni con exportaciones de dos años.

## Archivos adicionales

Opcionales. Cada uno se indica en `extras`, en la configuración, con su tipo (`kind`), o se sube desde la aplicación. Las columnas se reconocen por su título; si no, se indican en `columns`, del título original a su significado. Los días que caen entre el primero y el último sin filas cuentan como cero. Las semanas que el archivo no cubre quedan vacías, que significa «no se sabe», y nunca en cero.

| Tipo | Columnas | Resultado |
|---|---|---|
| `customers` | Fecha, cliente nuevo o recurrente, ventas netas | `ventas_nuevos`, `ventas_recurrentes` y, si viene, `clientes_nuevos` |
| `profit` | Fecha y dos de estas tres: coste de los productos, ventas con coste apuntado, beneficio bruto | `coste_producto`, `ventas_con_coste`, `beneficio_bruto`. El margen es beneficio entre ventas con coste |
| `emails` | Campañas: fecha de envío, destinatarios y, si viene, ventas atribuidas | `correos_enviados`. Una semana sin envíos es un cero |
| `email_flows` | Correos automáticos, por día: fecha, entregados y, si viene, ventas atribuidas | `correos_automaticos`. Si los archivos de correos subidos traen ventas, su suma es `email_valor` |
| `search` | Informe Rendimiento de Search Console sin filtros, por día. Sirve el ZIP, el Excel o el CSV de fechas | `seo_clics` y `seo_impresiones` si falta el de la marca |
| `search_brand` | El mismo informe con el filtro de marca | `seo_marca_*`. Lo que queda al restarlo del anterior es `seo_generico_*` |
| `trends` | El archivo de Google Trends tal cual | `busquedas_marca`. Cada semana de Trends se reparte en sus siete días |
| `regions` | Fecha, zona, ventas netas y, si viene, pedidos | Tabla aparte `zonas`, por día |
| `region_spend` | Fecha, zona, canal, gasto en la moneda del cliente | Se suma a `zonas` |
| `sales_channels` | Fecha, canal de venta, ventas netas | Tabla aparte `canales_venta`, por periodo |

El gasto por zona de Meta y Google va mejor en `region_files`, dentro de su `source`: es el mismo informe con la columna de región, y usa la misma moneda y las mismas reglas. Nunca se suma al gasto total. En `zonas`, una columna de gasto vacía significa que la plataforma no lo da por zona; un cero, que no se gastó. Los nombres de zona se unifican («Bogotá, D.C.» y «Bogota, Colombia» son `bogota`) y lo que no tiene zona va a `sin_zona`.

Search Console guarda 16 meses. En un histórico más largo, las primeras semanas quedan vacías. Los correos automáticos, las ventas que se atribuye la herramienta de envíos y las columnas de Search Console no entran en el modelo: los dos primeros son consecuencia de las visitas y las ventas, y las búsquedas de marca pueden serlo de los anuncios.

Ninguno de estos datos entra en el modelo por sí solo, salvo las búsquedas de marca y, desde la aplicación, los correos, que se añaden como control.

Si el archivo de ventas trae ventas brutas y descuentos de Shopify, la herramienta calcula con ellos `promocion`. Shopify solo cuenta códigos y descuentos automáticos: una rebaja hecha cambiando el precio del producto no aparece y hay que apuntarla aparte.

`<canal>_valor` es el valor de las compras que declara cada plataforma. Sirve para comparar, no para calcular.

> **Sin verificar con archivos reales:** los títulos de Shopify, Klaviyo, Google Trends y los informes por región salen de la documentación o son la traducción más probable.

## Números y fechas

Se aceptan `1.234,56` y `1,234.56`. Si no se puede distinguir (`1.234` puede ser mil doscientos treinta y cuatro o uno coma dos), la herramienta se detiene y pide que se indique, en lugar de adivinar. Lo mismo con `03/04/2024`.

## Aspecto del informe

En la configuración, `brand` indica el nombre que verá el cliente, el color principal y un logo opcional (PNG, JPG o SVG). La ruta del logo parte de la carpeta de la configuración. El informe lo lleva dentro, así que se puede enviar un solo archivo.

## Revisiones automáticas

**Errores, que impiden seguir:** columnas que faltan, fechas repetidas o con huecos, semanas que no empiezan en lunes, valores vacíos y valores negativos.

**Avisos:**

| Aviso | Cuándo salta | ¿Impide recomendar presupuesto con confianza alta? |
|---|---|---|
| Poco histórico | Menos de 2 años | Sí |
| Gasto casi constante | Variación inferior al 15 % de la media | Sí |
| Canal sin gasto | Cero en todo el periodo | Sí |
| Canales que se mueven a la vez | Correlación superior a 0,9 | No |
| Cambio brusco de medición | Las conversiones por clic o las impresiones por euro se doblan o caen a la mitad de forma duradera | No |
| Periodos sin gasto o sin ventas | Algún cero | No |
| Campañas fuera a propósito | `partial: true` | No |
| Total sin comprobar | El informe de Google no trae la fila «Total: Cuenta» y podrían faltar campañas | No |
| Informe incompleto | Empieza después o acaba antes que las ventas | No |

Los umbrales son criterio nuestro, no un estándar, y se revisarán con datos reales.
