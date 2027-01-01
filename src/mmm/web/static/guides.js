// How to get each file: period, detail, breakdown, columns, steps and what to check.
import { h, icon, list, label, FREE_FILES } from "./core.js";

// Meta only keeps 37 months, so every file starts on the first day of the month 36 months ago.
const today = new Date();
const iso = (date) => [date.getFullYear(), date.getMonth() + 1, date.getDate()].map((part) => String(part).padStart(2, "0")).join("-");
const spoken = (date) => date.toLocaleDateString("es", { day: "numeric", month: "long", year: "numeric" });
const firstDay = new Date(today.getFullYear() - 3, today.getMonth(), 1);
const lastDay = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
const range = `SINCE ${iso(firstDay)} UNTIL yesterday\n  ORDER BY day ASC`;
const PERIOD = `Del ${spoken(firstDay)} al ${spoken(lastDay)}. Dos años es lo mínimo recomendable.`;

const YES = "Sí";
const GOOD = "Recomendable";
const NO = "No";
const UNTRIED = "Estos pasos salen de la ayuda oficial y no los hemos probado en una tienda real. Si algún nombre no coincide, avísanos y lo corregimos.";
const IN_SHOPIFY = ["En el panel de Shopify, entra en Analytics > Informes (en algunas cuentas, Informes y estadísticas).",
  "Pulsa Nueva exploración y abre el editor de consultas.", "Borra lo que haya, pega el texto de abajo y ejecútalo.",
  "Mira la primera y la última fecha de la tabla. Si la tienda abrió más tarde, empezará ese día.",
  "Abre el menú de los tres puntos, pulsa Exportar y elige CSV. Súbelo tal cual."];
const CUT = "La última fecha es la de ayer. Si termina antes, Shopify ha cortado el archivo: pídelo año a año, cambiando las fechas del texto, y sube cada parte.";

// Samples are checked in the tests: the application must recognise their titles.
export const GUIDES = {
  sales: {
    detail: "Una fila por día, también los días sin ventas.", breakdown: "Ninguno: el total de toda la tienda.", brief: "Ventas netas, pedidos, ventas brutas y descuentos",
    columns: [["Día", "Sitúa cada venta en su fecha.", YES], ["Ventas netas", "Es lo que el análisis intenta explicar: ventas menos descuentos y devoluciones, sin impuestos ni envío.", YES],
      ["Ventas brutas y Descuentos", "Con las dos se calcula cuánto se rebajó cada día, para no dar a los anuncios el mérito de una promoción.", GOOD],
      ["Pedidos", "Sirve para comprobar las cifras.", NO], ["Devoluciones y Ventas totales", "Sirven para comprobar las cifras. La aplicación las deja en «No usar».", NO]],
    steps: IN_SHOPIFY,
    query: `FROM sales\n  SHOW orders, gross_sales, discounts, sales_reversals, net_sales, total_sales\n  TIMESERIES day\n  ${range}\n  LIMIT 1500`,
    sample: "Día,Pedidos,Ventas brutas,Descuentos,Devoluciones,Ventas netas,Ventas totales\n2026-11-01,42,3150.00,-210.00,-95.50,2844.50,3441.85\n2026-11-02,38,2890.00,0.00,-40.00,2850.00,3448.50",
    check: ["Las ventas de un mes coinciden con las que ves en Shopify.", "No falta ningún día en medio.", "La última fecha es la de ayer.",
      "No aparecen nombres, correos ni direcciones de clientes. No hacen falta."],
    trouble: ["Si el texto da error, abre el informe «Ventas totales a lo largo del tiempo», agrúpalo por día, elige las mismas fechas y expórtalo.",
      "Shopify solo cuenta como descuento los códigos y los descuentos automáticos. Si bajasteis precios a mano, apunta esas fechas en el paso Preguntas."],
    note: UNTRIED,
  },
  meta_ads: {
    detail: "Una fila por día y campaña.", breakdown: "Por tiempo > Día.", brief: "Importe gastado, impresiones, clics en el enlace, compras y su valor",
    columns: [["Día", "Sitúa el gasto en su fecha. Aparece al elegir el desglose.", YES], ["Nombre de la campaña", "Permite separar tipos de campaña.", YES], ["Importe gastado", "Es la inversión del canal. Lleva la moneda de la cuenta entre paréntesis.", YES],
      ["Impresiones y Clics en el enlace", "Ayudan a ver si el gasto tuvo actividad normal.", GOOD],
      ["Compras y Valor de conversión de compras", "Sirven para comparar lo que dice Meta con lo que calcula el análisis.", GOOD]],
    steps: ["Abre el Administrador de anuncios y quédate en la pestaña Campañas.", "Quita todos los filtros, para que salgan también las campañas pausadas y las eliminadas.",
      `Arriba a la derecha, elige las fechas: del ${spoken(firstDay)} a ayer. Meta solo guarda 37 meses.`,
      "En Columnas > Personalizar columnas, marca las de la tabla de arriba. Usa «Compras» y no «Resultados», que cambia según la campaña.",
      "En Desglose, elige Por tiempo > Día.", "Pulsa Exportar, elige CSV y súbelo tal cual."],
    sample: "Día,Nombre de la campaña,Importe gastado (EUR),Impresiones,Clics en el enlace,Compras,Valor de conversión de compras\n2026-11-01,Captación,120.50,18400,310,6,402.00\n2026-11-01,Recuperar carritos,35.20,4100,95,4,268.50",
    check: ["La suma del importe gastado coincide con el total que muestra Meta para esas fechas.", "Cada fila es de un solo día, no de un mes entero.", "Están todas las cuentas publicitarias del cliente. Si hay varias, descarga un archivo de cada una."],
    trouble: ["Si Meta tarda demasiado o falla, descárgalo año a año. Después de subir el primero, podrás añadir los demás. No repitas días.",
      "Si ves un solo importe por campaña, falta el desglose por día."],
    note: "Los nombres de los botones y de las columnas están comprobados con una descarga real en español.",
  },
  google_ads: {
    detail: "Una fila por día y campaña.", breakdown: "Segmentar > Tiempo > Día.", brief: "Coste, moneda, impresiones, clics, conversiones y su valor",
    columns: [["Día", "Sitúa el gasto en su fecha. Aparece al segmentar.", YES], ["Campaña", "Permite separar marca, genérico, YouTube y Demand Gen por el nombre.", YES], ["Coste", "Es la inversión del canal.", YES],
      ["Código de moneda", "Evita mezclar monedas si la cuenta no usa la de la tienda.", GOOD], ["Impresiones y Clics", "Ayudan a ver si el gasto tuvo actividad normal.", GOOD],
      ["Conversiones y Valor de conv.", "Sirven para comparar lo que dice Google con lo que calcula el análisis.", GOOD]],
    steps: ["Abre Google Ads y entra en Campañas.", "Quita los filtros y muestra todas las campañas, también las pausadas y las quitadas.", `Elige las fechas: del ${spoken(firstDay)} a ayer.`,
      "En Columnas > Modificar columnas, añade las de la tabla de arriba.", "Pulsa Segmentar > Tiempo > Día.", "Pulsa Descargar, elige CSV y súbelo tal cual, con las líneas de título que pone Google."],
    sample: "Día,Campaña,Código de moneda,Coste,Impr.,Clics,Conversiones,Valor de conv.\n2026-11-01,Marca,EUR,22.10,640,88,7.00,455.00\n2026-11-01,YouTube otoño,EUR,48.75,15200,60,1.00,62.00",
    check: ["La suma del coste coincide con el total que muestra Google para esas fechas.", "Cada fila es de un solo día.", "Se reconoce por el nombre qué campañas son de marca y cuáles de YouTube o Demand Gen."],
    trouble: ["Si Google no deja ver tantos días, ve a Campañas > Estadísticas e informes > Editor de informes y crea una tabla personalizada. Pon Día y Campaña en las filas, las demás columnas como métricas, y descárgala en CSV. Este camino no lo hemos probado.",
      "También puedes descargarlo por partes y añadirlas una a una. No repitas días."],
    note: "Los nombres están comprobados con una descarga real de un mes en español. La de tres años no la hemos probado.",
  },
  regions: {
    detail: "Una fila por día y zona.", breakdown: "Región de envío: provincia, departamento o estado.", brief: "Ventas netas y pedidos",
    columns: [["Día", "Sitúa cada venta en su fecha.", YES], ["Región de envío", "Dice a qué zona se envió.", YES], ["Ventas netas", "Son las ventas de esa zona.", YES], ["Pedidos", "Ayuda a saber si una zona vende bastante para hacer una prueba.", GOOD]],
    steps: IN_SHOPIFY, query: `FROM sales\n  SHOW net_sales, orders\n  GROUP BY day, shipping_region\n  ${range}\n  LIMIT 50000`,
    sample: "Día,Región de envío,Ventas netas,Pedidos\n2026-11-01,Madrid,820.00,12\n2026-11-01,Valencia,310.50,5",
    check: [CUT, "La suma de todas las zonas se acerca a las ventas del archivo principal."], note: UNTRIED,
  },
  region_spend: {
    detail: "Una fila por día, zona y canal.", breakdown: "Zona y canal.", brief: "Gasto",
    columns: [["fecha", "Día del gasto.", YES], ["zona", "Escrita igual que en las ventas por zona.", YES], ["canal", "El nombre del canal, como TikTok.", YES], ["gasto", "Lo gastado, en la moneda de la tienda.", YES]],
    steps: ["En la plataforma del canal, crea un informe por día y por región con el gasto.", "Copia los datos en una hoja con las cuatro columnas de arriba.", "Guárdala como CSV o Excel, con una sola hoja, y súbela."],
    sample: "fecha,zona,canal,gasto\n2026-11-01,Madrid,TikTok,18.40\n2026-11-01,Valencia,TikTok,7.10",
    check: ["Las zonas se llaman igual que en el archivo de ventas por zona.", "La suma de las zonas coincide con el gasto total del canal."],
  },
  customers: {
    detail: "Dos filas por día: clientes nuevos y clientes que repiten.", breakdown: "Cliente nuevo o recurrente.", brief: "Ventas netas y número de clientes nuevos",
    columns: [["Día", "Sitúa cada venta en su fecha.", YES], ["Cliente nuevo o recurrente", "Separa la primera compra de las siguientes.", YES], ["Ventas netas", "Son las ventas de cada grupo.", YES], ["Clientes nuevos", "Permite saber cuánto cuesta conseguir uno.", GOOD]],
    steps: IN_SHOPIFY, query: `FROM sales\n  SHOW net_sales, new_customers\n  GROUP BY day, new_or_returning_customer\n  ${range}\n  LIMIT 5000`,
    sample: "Día,Cliente nuevo o recurrente,Ventas netas,Clientes nuevos\n2026-11-01,Nuevo,1710.00,25\n2026-11-01,Recurrente,1134.50,0",
    check: [CUT, "La suma de los dos grupos se acerca a las ventas del archivo principal.", "Solo hay totales, sin nombres ni correos de clientes."], note: UNTRIED,
  },
  profit: {
    detail: "Una fila por día.", breakdown: "Ninguno.", brief: "Coste de los productos, ventas con coste apuntado y beneficio bruto",
    columns: [["Día", "Sitúa cada cifra en su fecha.", YES], ["Coste de los bienes vendidos", "Es lo que costaron los productos vendidos.", YES], ["Ventas netas con coste registrado", "Dice de qué parte de las ventas se conoce el coste.", "Esta o la siguiente"], ["Beneficio bruto", "Es lo que queda después de pagar el producto.", "Esta o la anterior"]],
    steps: ["Comprueba antes que los productos tienen relleno el campo «Coste por artículo». Si no, este archivo no sirve y basta con poner el margen en el paso Preguntas.", ...IN_SHOPIFY],
    query: `FROM sales\n  SHOW cost_of_goods_sold, net_sales_with_cost_recorded, gross_profit\n  TIMESERIES day\n  ${range}\n  LIMIT 1500`,
    sample: "Día,Coste de los bienes vendidos,Ventas netas con coste registrado,Beneficio bruto\n2026-11-01,1140.00,2800.00,1660.00\n2026-11-02,1085.00,2790.00,1705.00",
    check: [CUT, "El coste no es cero en la mayoría de los días."], note: UNTRIED,
  },
  sales_channels: {
    detail: "Una fila por día y canal de venta.", breakdown: "Canal de ventas: tienda online, tienda física y otros.", brief: "Ventas netas",
    columns: [["Día", "Sitúa cada venta en su fecha.", YES], ["Canal de ventas", "Dice dónde se vendió.", YES], ["Ventas netas", "Son las ventas de ese sitio.", YES]],
    steps: IN_SHOPIFY, query: `FROM sales\n  SHOW net_sales\n  GROUP BY day, sales_channel\n  ${range}\n  LIMIT 20000`,
    sample: "Día,Canal de ventas,Ventas netas\n2026-11-01,Online Store,2510.00\n2026-11-01,Point of Sale,334.50",
    check: [CUT, "La suma de los canales de venta se acerca a las ventas del archivo principal."], note: UNTRIED,
  },
  emails: {
    detail: "Una fila por envío.", breakdown: "Por campaña, con la fecha de envío.", brief: "Fecha de envío, destinatarios y ventas atribuidas",
    columns: [["Fecha de envío", "Sitúa el envío en su día.", YES], ["Total de destinatarios", "Mide el tamaño del envío.", YES], ["Valor de conversión", "Son las ventas que se atribuye la herramienta. Solo sirven para comparar.", NO]],
    steps: ["En Klaviyo, entra en Campañas (Campaigns).", "Abre el menú de los tres puntos, Opciones, y pulsa Exportar análisis. Si salen dos, no uses la que dice «heredadas» o «legacy».", "Pon las mismas fechas que en las ventas y elige solo el canal Email. Los SMS se descargan aparte.",
      "No marques las variantes A/B, para no contar dos veces el mismo envío. Como métrica de conversión, elige Placed Order.", "Pulsa Exportar y sube el archivo tal cual."],
    sample: "Fecha y hora de envío de mensaje,Total de destinatarios,Valor de conversión\n2026-11-03 10:00:00,18250,2140.00\n2026-11-10 10:00:00,18410,1985.50",
    check: ["Aparecen los envíos grandes que recuerdas, como los de Black Friday.", "No hay direcciones de correo. Solo hacen falta los totales."],
    trouble: ["Con Brevo: entra en Marketing > Statistics, elige el periodo y pulsa Export junto a Email campaigns. No trae las ventas.", "Con otra herramienta: prepara un archivo con las columnas «fecha» y «correos», una fila por envío. Si tienes las ventas que se atribuye, añádelas como «ingresos»."],
    note: "Pasos según la ayuda oficial de Klaviyo y Brevo. No los hemos probado con una cuenta real.",
  },
  email_flows: {
    detail: "Una fila por día.", breakdown: "Por día (Daily). Es obligatorio.", brief: "Correos entregados y ventas atribuidas",
    columns: [["Día", "Sitúa los envíos en su fecha.", YES], ["Entregados", "Mide cuántos correos automáticos salieron.", YES], ["Valor de conversión", "Son las ventas que se atribuye la herramienta. Solo sirven para comparar.", NO]],
    steps: ["En Klaviyo, entra en Flujos (Flows).", "Abre Opciones y pulsa Exportar análisis. Hace falta ser propietario, administrador o analista de la cuenta.", "Pon las mismas fechas que en las ventas.",
      "Marca la opción de agrupar por día, semana o mes, y elige por día (Daily).", "No marques las variantes A/B. Como métrica de conversión, elige Placed Order.", "Pulsa Exportar y sube el archivo tal cual."],
    sample: "Día,Entregados,Valor de conversión\n2026-11-01,412,610.00\n2026-11-02,398,575.25",
    check: ["Hay filas de todos los días, no una por semana o por mes."], trouble: ["Con Brevo no hemos encontrado una descarga por día. Deja este archivo sin subir."],
    note: "Pasos según la ayuda oficial de Klaviyo. No los hemos probado con una cuenta real.",
  },
  search: {
    period: "Los últimos 16 meses, que es todo lo que guarda Google. Descárgalo cada pocos meses y conserva los archivos viejos: lo anterior no se puede recuperar.",
    format: "El ZIP que descarga Search Console, sin abrirlo. También se lee el CSV de fechas.",
    detail: "Una fila por día.", breakdown: "Por día, sin filtros.", brief: "Clics e impresiones",
    columns: [["Fecha", "Sitúa las búsquedas en su día.", YES], ["Clics", "Son las visitas que llegaron gratis desde Google.", YES], ["Impresiones", "Son las veces que la tienda salió en los resultados.", YES]],
    steps: ["Entra en search.google.com/search-console y elige la web de la tienda. Si hay una propiedad de dominio, mejor esa, porque incluye todas las direcciones.", "Abre Rendimiento > Resultados de búsqueda.", "En el filtro de fechas, elige 16 meses.",
      "Marca Clics totales e Impresiones totales, y deja el gráfico por días.", "Si la tienda vende en un solo país, añade el filtro País. Úsalo también en el archivo de la marca.", "Pulsa Exportar > CSV. Se descarga un ZIP: súbelo tal cual."],
    sample: "Fecha,Clics,Impresiones\n2026-11-01,312,9450\n2026-11-02,298,9120",
    check: ["El gráfico va por días, no por semanas ni por meses.", "No hay ningún filtro puesto, salvo el del país."],
    note: "Pasos según la ayuda oficial de Google. No los hemos probado con un archivo real.",
  },
  search_brand: {
    period: "Las mismas fechas que el archivo anterior: los últimos 16 meses.",
    format: "El ZIP que descarga Search Console, sin abrirlo. También se lee el CSV de fechas.",
    detail: "Una fila por día.", breakdown: "Por día, solo con las búsquedas de la marca.", brief: "Clics e impresiones de la marca",
    columns: [["Fecha", "Sitúa las búsquedas en su día.", YES], ["Clics", "Son las visitas de quien buscó la tienda por su nombre.", YES], ["Impresiones", "Son las veces que la tienda salió en esas búsquedas.", YES]],
    steps: ["Sin salir del informe anterior, pulsa Agregar filtro > Consulta.", "Elige Consultas de marca y pulsa Aplicar.", "Comprueba que el gráfico empieza en la misma fecha que antes.",
      "Si esa opción no sale o empieza más tarde, usa «Consultas que contienen» y escribe el nombre de la tienda.", "Exporta igual que antes y súbelo aquí."],
    sample: "Fecha,Clics,Impresiones\n2026-11-01,120,610\n2026-11-02,115,588",
    check: ["Los clics son menos que en el archivo sin filtro.", "Los dos archivos tienen el mismo país y las mismas fechas."],
    trouble: ["Si la gente escribe el nombre de varias formas, usa «Personalizado (expresión regular)» y sepáralas con una barra: mitienda|mi tienda.", "No hace falta descargar las búsquedas sin marca: la aplicación las calcula restando."],
    note: "Pasos según la ayuda oficial de Google. El filtro de marca es nuevo y no sale en todas las webs. No los hemos probado con un archivo real.",
  },
  trends: {
    detail: "Una fila por semana. Es la única excepción: Google Trends no da días para periodos largos.", breakdown: "País donde vende la tienda.", brief: "Interés de búsqueda, de 0 a 100",
    columns: [["Semana", "Sitúa las búsquedas en su fecha.", YES], ["Nombre de la marca", "Es el interés de 0 a 100. No es el número de búsquedas.", YES]],
    steps: ["Entra en trends.google.com y busca el nombre de la tienda, como lo escribiría un cliente.", "Elige el país donde vende.", "Elige un periodo personalizado con las mismas fechas que las ventas. Pídelo entero de una vez: dos descargas distintas no se pueden comparar.",
      "En el gráfico de interés a lo largo del tiempo, pulsa Descargar y súbelo tal cual."],
    sample: "Semana,mi tienda: (España)\n2026-11-01,62\n2026-11-08,71",
    check: ["No hay muchos ceros. Si los hay, la marca se busca poco y es mejor no subir este archivo.", "El nombre no significa otra cosa. Una marca que se llame «Luna» recogería búsquedas que no son de la tienda."],
    note: "Estos pasos no los hemos probado con una descarga real reciente.",
  },
};

// For the channels whose spend goes in a column of the sales file.
const BY_DAY = "El gasto de cada día, sumando todas las campañas. Los días sin gasto llevan un 0.";
const ELSEWHERE = {
  tiktok: ["En TikTok Ads Manager, entra en Analytics > Informes personalizados y pulsa Crear informe.", "Elige las dimensiones campaña y día, y la métrica coste.", "Pon las mismas fechas que en las ventas. Si no admite tantos días, hazlo por partes.", "Exporta en CSV o Excel y suma el coste de cada día."],
  pinterest: ["En Pinterest Ads, entra en Informes y crea uno con el gasto por día.", "Pon las mismas fechas que en las ventas y expórtalo en CSV.", "Suma el gasto de cada día."],
  linkedin: ["En Campaign Manager, abre la cuenta y pulsa Exportar.", "Elige el rendimiento de las campañas, con desglose diario y las mismas fechas que en las ventas.", "Suma el gasto de cada día."],
  microsoft_ads: ["En Microsoft Advertising, entra en Informes y crea uno de rendimiento de campañas.", "Elige el día como unidad de tiempo, la columna de gasto y las mismas fechas que en las ventas.", "Descárgalo en CSV y suma el gasto de cada día."],
  amazon_dsp: ["En Amazon Ads, entra en Informes y crea uno diario con el coste.", "Cada descarga suele llegar a unos 120 días y solo guarda unos 24 meses, así que harán falta varias.", "Suma el coste de cada día."],
  influencers: ["Reúne las facturas y los acuerdos con cada persona.", "Apunta el coste el día en que se publicó el contenido, no el día en que se pagó.", "Si fueron varias publicaciones, reparte el coste entre sus días. Incluye el valor del producto regalado."],
};
const OTHER_WAY = ["En la plataforma del canal, busca los informes y pide el gasto por día, con las mismas fechas que en las ventas.", "Si no hay plataforma, usa las facturas y apunta el coste el día en que se vio el anuncio.", "Suma el gasto de cada día."];

const copy = (text) => {
  const button = h("button", { type: "button", onclick: async () => {
    try { await navigator.clipboard.writeText(text); button.textContent = "Copiado"; } catch {
      getSelection().selectAllChildren(button.parentElement.querySelector(".query"));
      button.textContent = "Seleccionado: pulsa Ctrl y C";
    }
    setTimeout(() => { button.textContent = "Copiar el texto"; }, 4000);
  } }, "Copiar el texto");
  return button;
};
const sheet = (head, rows, className) => h("div", { className: "scroll" }, h("table", { className }, h("thead", {}, h("tr", {}, head.map((text) => h("th", {}, text)))), h("tbody", {}, rows.map((row) => h("tr", {}, row.map((cell, i) => h("td", { "data-name": head[i] }, cell)))))));
const part = (title, ...rest) => h("div", {}, h("h4", {}, title), rest);

/** Whole explanation of one file. */
export function guide(kind) {
  const about = GUIDES[kind];
  const [head, ...rows] = about.sample.split("\n").map((line) => line.split(","));
  return h("div", { className: "guide stack" },
    h("dl", {}, [["Periodo", about.period ?? PERIOD], ["Detalle", about.detail], ["Desglose", about.breakdown], ["Formato", about.format ?? "CSV. También se lee un Excel con una sola hoja."]].map(([name, text]) => h("div", {}, h("dt", {}, name), h("dd", {}, text)))),
    part("Columnas que tiene que traer", sheet(["Columna", "Para qué sirve", "¿Hace falta?"], about.columns, "words")),
    part("Cómo sacarlo, paso a paso", h("ol", { className: "help" }, about.steps.map((step) => h("li", {}, step)))),
    about.query ? part("Texto para pegar en Shopify", h("pre", { className: "query" }, about.query), copy(about.query)) : null,
    part("Así queda el archivo", sheet(head, rows, "sample"), h("p", { className: "soft small" }, "Cifras inventadas. Los títulos también se reconocen en inglés.")),
    part("Comprueba antes de subirlo", h("div", { className: "help" }, list(about.check))),
    about.trouble ? part("Si algo falla", h("div", { className: "help" }, list(about.trouble))) : null,
    about.note ? h("p", { className: "soft small" }, about.note) : null);
}

export const guideBox = (kind, open, title = "Cómo sacar este archivo") => h("details", { open }, h("summary", {}, title), guide(kind));

/** How to get the spend of a channel without a report of its own. */
export const spendGuide = (name) => h("details", {}, h("summary", {}, `Cómo sacar el gasto de ${label(name)}`),
  h("div", { className: "guide" }, h("ol", { className: "help" }, (ELSEWHERE[name] ?? OTHER_WAY).map((step) => h("li", {}, step)), h("li", {}, `Pon el resultado en la columna «${name}_gasto» del archivo de ventas. ${BY_DAY}`)),
    h("p", { className: "soft small" }, "Pasos sin probar con una cuenta real. Los nombres de los menús pueden cambiar.")));

/** Empty file with every date, to fill in by hand. */
export function template(channels) {
  const head = ["fecha", "ventas", "promocion", ...channels.map((name) => `${name}_gasto`)];
  const rows = [head.join(";")];
  for (const day = new Date(firstDay); day <= lastDay; day.setDate(day.getDate() + 1)) rows.push(iso(day) + ";".repeat(head.length - 1));
  return h("a", { className: "button", download: "plantilla-ventas.csv", href: `data:text/csv;charset=utf-8,${encodeURIComponent(`\ufeff${rows.join("\r\n")}\r\n`)}` }, icon("download"), "Descargar plantilla");
}

export const ownFile = (channels) => h("details", {}, h("summary", {}, "Si la tienda no usa Shopify"), h("div", { className: "guide stack" },
  h("p", {}, "Descarga esta plantilla, que ya trae todas las fechas, y rellénala con los datos de tu tienda o de tu programa de facturación. Se abre con Excel."),
  sheet(["Columna", "Qué poner", "¿Hace falta?"], [["fecha", "Ya viene puesta. Borra los días anteriores a la apertura de la tienda.", YES], ["ventas", "Las ventas de toda la tienda ese día, sin IVA y con las devoluciones restadas. No las que se atribuye cada plataforma.", YES],
    ["promocion", "El descuento de ese día: 0,2 si fue del 20 %, y 0 si no hubo. Si no lo sabes, borra la columna.", GOOD], ...channels.map((name) => [`${name}_gasto`, BY_DAY, YES])], "words"),
  h("p", { className: "soft small" }, "No dejes celdas vacías: la aplicación no sabría si es un 0 o un dato que falta."), h("div", {}, template(channels))));

export const addColumns = (channels) => h("details", {}, h("summary", {}, "Cómo añadir columnas al archivo de ventas"), h("div", { className: "guide stack" },
  h("ol", { className: "help" }, ["Abre Excel con una hoja nueva y pulsa Datos > Desde texto/CSV. Así cada dato queda en su columna.", "Elige el archivo de ventas y pulsa Cargar.", "Escribe el título de la columna nueva a la derecha de la última, y debajo el dato de cada día.", "Guárdalo como libro de Excel y súbelo aquí en lugar del anterior."].map((step) => h("li", {}, step))),
  sheet(["Columna", "Qué poner", "¿Hace falta?"], [...channels.map((name) => [`${name}_gasto`, BY_DAY, YES]),
    ["sin_stock", "Qué parte del catálogo estaba agotada: 0,2 si faltaba el 20 %. Sale del historial de inventario. Si solo sabes las fechas, dilo en el paso Preguntas.", NO],
    ["precio_medio", "Precio medio de venta, si habéis subido o bajado precios. Al subirlo, elige «Otro dato que influye».", NO],
    ["web_visitas", "Visitas que llegan sin pagar, desde buscadores. Sale de Google Analytics, con fecha y sesiones del canal Organic Search. Solo si tienes todo el periodo y no usas Search Console.", NO]], "words")));

const CHECKS = ["Usa las mismas fechas de inicio y de fin en todos los archivos.", "Pide siempre los datos por día. Un total por mes no sirve.", "No dejes fuera campañas pausadas, eliminadas ni cuentas antiguas: su gasto también vendió.",
  "El gasto de un canal va en un solo sitio, en su informe o en el archivo de ventas, para no contarlo dos veces.", "No hace falta ningún dato personal. No subas nombres, correos ni direcciones."];
const NAMES_OF_FILES = { sales: "Ventas de la tienda", meta_ads: "Meta Ads", google_ads: "Google Ads", regions: "Ventas por zona", customers: "Clientes nuevos y los que repiten", profit: "Coste y beneficio", sales_channels: "Ventas por canal de venta", emails: "Email: campañas", email_flows: "Email: automáticos", search: "Search Console: todo", search_brand: "Search Console: solo la marca", trends: "Búsquedas de la marca" };

/** What this client needs, at a glance. */
export function overview(form, columns) {
  const row = (kind, ready, needed) => [h("strong", {}, NAMES_OF_FILES[kind]), GUIDES[kind].brief, GUIDES[kind].detail.split(/[.:,] ?/)[0], GUIDES[kind].breakdown.replace(/\.$/, "").split(":")[0], ready ? "Subido" : needed ? "Falta" : "Opcional"];
  const required = ["sales", ...["meta_ads", "google_ads"].filter((name) => form.channels.includes(name) || form.sources[name])];
  const rows = required.map((kind) => row(kind, kind === "sales" ? form.sales : form.sources[kind], true));
  // One of the two files of each of these channels is enough.
  const free = Object.entries(FREE_FILES).filter(([name]) => form.channels.includes(name));
  for (const [, kinds] of free) rows.push(...kinds.map((kind, i) => { const line = row(kind, form.extras[kind], true); return !form.extras[kind] && (i || kinds.some((other) => form.extras[other])) ? [...line.slice(0, -1), GOOD] : line; }));
  if (columns.length) rows.push([h("strong", {}, columns.map(label).join(", ")), "Gasto", "Una fila por día", "Una columna por canal, dentro del archivo de ventas", columns.every((name) => form.sales?.columns.some((role) => role.kind === "gasto" && role.column.toLowerCase().includes(name))) ? "Subido" : "Falta"]);
  const extra = Object.keys(NAMES_OF_FILES).filter((kind) => !["sales", "meta_ads", "google_ads", ...free.flatMap(([, kinds]) => kinds)].includes(kind)).map((kind) => row(kind, form.extras[kind], false));
  const head = ["Archivo", "Métricas", "Detalle", "Desglose", "Estado"];
  return [h("div", {}, h("h2", {}, "Qué archivos hacen falta"), h("p", { className: "soft" }, `Todo se sube en CSV. Pide los datos del ${spoken(firstDay)} al ${spoken(lastDay)}. Si no hay tanta historia, al menos dos años.`)),
    sheet(head, rows, "words"), h("details", {}, h("summary", {}, "Archivos opcionales que afinan el resultado"), sheet(head, extra, "words")),
    h("div", {}, h("h3", {}, "Cinco reglas para todos los archivos"), h("div", { className: "help" }, list(CHECKS)))];
}
