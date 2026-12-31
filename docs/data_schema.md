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
