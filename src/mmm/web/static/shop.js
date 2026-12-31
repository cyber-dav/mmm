// What the total budget, the new customers, the profit and the promotions say, when there is data for them.
import { h, notice, card, list, key } from "./core.js";
import { money, percent, span, short, track, reach, stack, gains, number } from "./charts.js";
import { table, tableOf, named, month } from "./screens.js";

const TOTALS = {
  gastar_menos: ["good", (b, cash, unit) => [`Gasta menos en total: entre ${cash(b.low)} y ${cash(b.high)} por ${unit}`, "Se ganaría más dinero que hoy. Baja como mucho un 20 % de una vez y mira el Seguimiento. En nuestros ensayos con tiendas inventadas, este consejo acertó 54 de 56 veces."]],
  gastar_mas: ["warn", (b, cash, unit) => [`Puede haber sitio para gastar más: entre ${cash(b.low)} y ${cash(b.high)} por ${unit}`, "Hazlo como prueba: sube como mucho un 20 % y mira las ventas a las cuatro semanas. En nuestros ensayos este consejo falló a menudo."]],
  mantener: ["good", () => ["Quédate con el gasto total de hoy", "Tanto gastar más como gastar menos haría ganar menos dinero."]],
  "no concluyente": ["warn", () => ["No está claro si conviene gastar más o menos en total", null]],
  bloqueado: ["bad", () => ["Este análisis no permite decirlo", null]],
};

// How much to spend in total, from half to one and a half times the usual amount.
export function totalPart(data, use) {
  const title = h("div", {}, h("h2", {}, "Cuánto gastar en total"), h("p", { className: "soft" }, `Compara el dinero que ganarías con cada presupuesto, repartido de la mejor manera. Cada raya es el rango posible y el punto, el caso intermedio.`));
  const { budget } = data.shop;
  const cash = (value) => money(value, data.currency);
  if (!budget) return data.margin === null ? card(title, notice("", "Falta el margen", h("p", {}, "Para saber cuánto conviene gastar hace falta el margen de la tienda. Añádelo en Datos, paso Preguntas, y repite el cálculo."))) : null;
  const [kind, say] = TOTALS[budget.verdict];
  const [text, more] = say(budget, cash, data.unit);
  const now = budget.levels.findIndex((row) => row.nivel === 1);
  const change = (value) => `${value > 0 ? "+" : value < 0 ? "−" : ""}${cash(Math.abs(value))}`;
  const rows = budget.levels.map((row) => ({ spend: row.gasto, mid: row.mejora, low: row.mejora_minimo, high: row.mejora_maximo }));
  rows.forEach((row, i) => { row.tip = i === now ? `Hoy: ${cash(row.spend)} por ${data.unit}` : `${cash(row.spend)} por ${data.unit}\nGanancia: ${span(row.low, row.high, change)} respecto a hoy`; });
  // One side can be clear even when the whole is not.
  const sure = (side) => side.length > 0 && side.every((row) => row.high < 0);
  const [less, extra] = [rows.slice(0, now), rows.slice(now + 1)];
  const notes = budget.verdict !== "no concluyente" ? [] : [sure(extra) ? "Gastar más sí parece mala idea: se ganaría menos dinero." : null, sure(less) ? "Gastar bastante menos sí parece mala idea: se ganaría menos dinero." : null,
    data.channels.some((c) => c.advice?.action === "bajar") ? "Lo que sí está claro es bajar los canales que señala el Resumen." : null].filter(Boolean);
  return card(title, notice(kind, text, more ? h("p", {}, more) : null, ...(notes.length ? [list(notes)] : [])),
    gains(rows, { now, format: short, amount: short, name: "Ganancia respecto a hoy con cada gasto total", picked: (i) => { use(budget.plans[i]); scrollTo({ top: 0, behavior: "smooth" }); } }),
    h("p", { className: "soft small" }, "Pulsa una raya para llevar ese reparto a las barras de arriba. Solo cuenta la primera compra: si tus clientes repiten, puedes permitirte gastar algo más."),
    tableOf("Ver las cifras", [`Gasto por ${data.unit}`, "Ventas de la publicidad", "Beneficio", "Respecto a hoy", "Gana más que hoy"], budget.levels.map((row, i) => [cash(row.gasto), span(row.ventas_minimo, row.ventas_maximo, cash), span(row.beneficio_minimo, row.beneficio_maximo, cash), i === now ? "Hoy" : span(row.mejora_minimo, row.mejora_maximo, change), i === now ? "" : `${number(100 * row.probabilidad)} de cada 100 veces`])));
}

// Sales to people who had never bought, month by month.
export function mixPart(data) {
  const cash = (value) => money(value, data.currency);
  const { mix, places } = data.shop;
  const split = mix.filter((item) => item.nuevos !== null && item.nuevos !== undefined && item.recurrentes !== null).slice(-24);
  const parts = [{ key: "recurrentes", name: "Ya habían comprado", slot: 0 }, { key: "nuevos", name: "Clientes nuevos", slot: 9 }];
  const whole = places.reduce((sum, item) => sum + item.sales, 0);
  const out = [];
  if (split.length > 1) {
    const [first, last] = [split[0], split.at(-1)].map((item) => item.nuevos / (item.nuevos + item.recurrentes));
    out.push(card(h("div", {}, h("h2", {}, "Clientes nuevos y los que repiten"), h("p", { className: "soft" }, `En ${month(split.at(-1).month)}, ${percent(last)} de las ventas fueron a clientes nuevos. En ${month(split[0].month)} eran ${percent(first)}.`)),
      h("div", { className: "row" }, parts.map((part) => h("span", {}, key(part.slot), part.name))),
      stack(split.map((item) => ({ label: month(item.month), values: { recurrentes: item.recurrentes, nuevos: item.nuevos }, tip: `${month(item.month)}\nClientes nuevos: ${cash(item.nuevos)}\nYa habían comprado: ${cash(item.recurrentes)}` })), parts, short, "Ventas de cada mes a clientes nuevos y a los que repiten"),
      tableOf("Ver las cifras", ["Mes", "Clientes nuevos", "Ya habían comprado"], split.map((item) => [month(item.month), cash(item.nuevos), cash(item.recurrentes)]))));
  }
  if (places.length > 1) out.push(card(h("div", {}, h("h2", {}, "Dónde se vende"), h("p", { className: "soft" }, "Ventas de cada canal de venta en todo el periodo.")), table(["Canal de venta", "Ventas", "Parte del total"], places.map((item) => [item.name, cash(item.sales), percent(item.sales / whole)]))));
  return out;
}

const NEWNESS = { mas_nuevos: "Trae más clientes nuevos que la media", menos_nuevos: "Trae menos clientes nuevos que la media", dudoso: "No se distingue de la media" };

// Channels that bring people who had never bought.
export function newcomersPart(data) {
  const { customers } = data.shop;
  if (!customers) return null;
  const cash = (value) => money(value, data.currency);
  const all = customers.channels.map((row) => ({ ...row, c: data.channels.find((c) => c.channel === row.canal) })).filter((row) => row.c);
  const [rows, unclear] = [all.filter((row) => row.fiable), all.filter((row) => !row.fiable)];
  const limit = reach(rows.map((row) => ({ high: row.parte_nuevos_maximo })), customers.new_share);
  return card(h("div", {}, h("h2", {}, "Qué canales traen clientes nuevos"), h("p", { className: "soft" }, `Es un segundo cálculo que solo cuenta las primeras compras. En toda la tienda, ${percent(customers.new_share)} de las ventas son a clientes nuevos: es la línea blanca.`)),
    h("div", { className: "advices" }, rows.map((row) => h("div", { className: "line-up" }, h("span", { className: "who" }, named(row.c)), h("div", {}, h("p", {}, NEWNESS[row.resultado]), row.coste_cliente ? h("p", { className: "soft small" }, `Cada cliente nuevo cuesta entre ${cash(row.coste_cliente_minimo)} y ${cash(row.coste_cliente_maximo)}`) : null),
      h("div", {}, track({ low: row.parte_nuevos_minimo, mid: row.parte_nuevos, high: row.parte_nuevos_maximo }, limit, row.c.slot, customers.new_share), h("p", {}, span(row.parte_nuevos_minimo, row.parte_nuevos_maximo, percent)))))),
    unclear.length ? h("p", { className: "soft" }, `${unclear.map((row) => row.c.name).join(" y ")}: no se puede medir con estos datos.`) : null,
    h("p", { className: "soft small" }, "Un canal que parece caro puede compensar si trae gente nueva que luego repite. El consejo del Resumen no tiene en cuenta esas compras futuras."));
}

// What each channel left after paying products and ads.
export function profitPart(data) {
  const { profit, observed } = data.shop;
  if (!profit) return null;
  const cash = (value) => money(value, data.currency);
  const text = data.margin !== null ? `Con el margen del ${percent(data.margin)} que indicaste.` : `Con el margen de cada ${data.unit} que sale de los costes de tus productos, sin contar envíos ni comisiones de pago.`;
  const odd = observed?.reliable && data.margin !== null && Math.abs(observed.margin - data.margin) > 0.05;
  return card(h("div", {}, h("h2", {}, "Qué dejó cada canal"), h("p", { className: "soft" }, `Lo que vendió por el margen, menos lo que costaron los anuncios, en todo el periodo. ${text}`)),
    odd ? notice("warn", `De los costes de tus productos sale un margen del ${percent(observed.margin)}`, h("p", {}, "No incluye el envío ni las comisiones de pago, así que es normal que sea algo mayor que el que pusiste. Si la diferencia es grande, revísalo en Preguntas.")) : null,
    observed && !observed.reliable ? h("p", { className: "soft small" }, `Solo se sabe el coste de ${percent(observed.covered)} de lo vendido, así que no se usa para calcular el margen.`) : null,
    table(["Canal", "Gasto", "Ventas que trajo", "Beneficio", "Ganó dinero"], profit.map((row) => [row.canal === "total" ? "Todos" : named(data.channels.find((c) => c.channel === row.canal)), cash(row.gasto), cash(row.ventas), span(row.beneficio_minimo, row.beneficio_maximo, cash), `${number(100 * row.probabilidad)} de cada 100 veces`])));
}

// Sales that a promotion only moves from one week to another.
export function promotionsPart(data) {
  const { promotions } = data.shop;
  if (!promotions.length) return null;
  const cash = (value) => money(value, data.currency);
  return card(h("div", {}, h("h2", {}, "Qué aportan de verdad las promociones"), h("p", { className: "soft" }, "Mucha gente espera a la promoción o adelanta su compra. Aquí se restan las ventas que se pierden la semana de antes y las dos de después.")),
    table(["Promoción", "Durante", "Antes", "Después", "En total"], promotions.map((row) => [row.name, ...["durante", "antes", "despues", "neto"].map((name) => span(row[`${name}_minimo`], row[`${name}_maximo`], cash))])),
    h("p", { className: "soft small" }, `Ventas de una ${data.unit} con el descuento más alto que se ha hecho. Mira también el margen: vender más con descuento puede dejar menos dinero.`));
}
