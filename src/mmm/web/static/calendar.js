// Calendar of fortnights: each channel off or doubled, in a drawn order. Only a plan.
import { h, api, busy, base, field, icon, notice, card, list } from "./core.js";
import { money, percent, number } from "./charts.js";
import { sheet } from "./guides.js";
import { tile, day, onlyEditors } from "./screens.js";

const RULES = ["Apaga y enciende las campañas tú, los días que dice la tabla. La aplicación no las toca.", "No cambies nada más esas semanas: ni precios, ni promociones nuevas, ni canales nuevos.", "Sigue el orden hasta el final, aunque una quincena vaya mal. Si lo cambias por cómo van las ventas, la prueba deja de medir.", "No la hagas a la vez que una prueba por zonas."];
const UNKNOWN = "No sabemos si Meta o Google tardan en volver a rendir después de una pausa. En las tiendas inventadas vuelven enseguida. Nada de esto se ha hecho todavía con una tienda real.";

const short_ = (text) => day(text).replace(/ \d{4}$/, "");

function calendarTable(plan, names, cash, today) {
  const channels = Object.keys(plan.usual);
  const total = (row) => channels.reduce((sum, name) => sum + row[name], 0);
  return sheet(["Quincena", ...channels.map((name) => names[name] ?? name), "Total por semana"], plan.rows.map((row) => [
    h("span", {}, `${short_(row.desde)} al ${short_(row.hasta)}`, row.desde <= today && today <= row.hasta ? h("strong", {}, " · ahora") : null),
    ...channels.map((name) => (row[name] ? cash(row[name]) : h("span", { className: "soft" }, "Apagado"))), cash(total(row))]), "words even");
}

// The same table to open with Excel.
function calendarFile(plan, names) {
  const channels = Object.keys(plan.usual);
  const rows = [["Desde", "Hasta", ...channels.map((name) => `${names[name] ?? name}: gasto por semana`)], ...plan.rows.map((row) => [row.desde, row.hasta, ...channels.map((name) => Math.round(row[name]))])];
  const text = `\ufeff${rows.map((row) => row.join(";")).join("\r\n")}\r\n`;
  return h("a", { className: "button", download: "calendario-quincenas.csv", href: `data:text/csv;charset=utf-8,${encodeURIComponent(text)}` }, icon("download"), "Descargar el calendario");
}

// Amounts go in the currency of the shop, which may not be that of the account.
function calendarCoins(calendar, plan, currency) {
  const away = Object.keys(plan.usual).filter((name) => calendar.foreign[name]);
  return away.length ? notice("warn", `Los importes están en ${currency}`, h("p", {}, `${away.map((name) => `${calendar.names[name] ?? name} se paga en ${calendar.foreign[name]}`).join(". ")}. Conviértelo antes de poner el presupuesto.`)) : null;
}

const calendarCost = (plan, cash) => `Unos ${cash(plan.cost)} menos de ventas en las 12 semanas, un ${number(100 * plan.share, 1)}\u00a0%, según las tiendas inventadas`;

function keptCalendar(state, calendar, data, again) {
  const { plan } = calendar.kept;
  const cash = (value) => money(value, data.currency);
  const { today } = calendar;
  const now = plan.rows.find((row) => row.desde <= today && today <= row.hasta);
  const named = (test) => Object.keys(plan.usual).filter(test).map((name) => calendar.names[name] ?? name);
  const status = today < plan.start ? notice("", `Empieza el ${day(plan.start)}`, h("p", {}, "Hasta entonces, sigue como siempre. Háblalo antes con el cliente."))
    : now ? notice("", `Hasta el ${day(now.hasta)}`, h("p", {}, `Apagado: ${named((name) => !now[name]).join(", ") || "ninguno"}. Al doble de lo habitual: ${named((name) => now[name]).join(", ") || "ninguno"}.`))
      : calendar.last >= plan.end ? notice("good", "El calendario ha terminado y los datos ya están", h("p", {}, "Repite el cálculo completo en el apartado Cálculo. No hay que escribir ningún resultado."))
        : notice("", "El calendario ha terminado", h("p", {}, "Sube en Datos el gasto y las ventas hasta el último día, pulsa Revisar y repite el cálculo. No hay que escribir ningún resultado."));
  return card(h("div", { className: "row spread" }, h("div", {}, h("h2", {}, "Calendario por quincenas"), h("p", { className: "soft" }, `Del ${day(plan.start)} al ${day(plan.end)}`)),
    h("button", { className: "edit", onclick: busy(async () => { await api("DELETE", `${base(state)}/calendar`); await again(); }) }, "Quitar")),
  status, calendarCoins(calendar, plan, data.currency), calendarTable(plan, calendar.names, cash, today), h("p", { className: "soft small" }, "Gasto de cada semana. Entre las seis quincenas, cada canal gasta lo mismo que siempre."),
  h("div", {}, calendarFile(plan, calendar.names)), h("details", {}, h("summary", {}, "Reglas para que la prueba sirva"), h("div", { className: "help" }, list(RULES))));
}

export function calendarPart(state, calendar, data, again) {
  if (calendar.kept) return keptCalendar(state, calendar, data, again);
  if (!Object.keys(calendar.names).length) return null;
  const cash = (value) => money(value, data.currency);
  const ask = { excluded: [], from: null };
  const out = h("div", { className: "stack", "aria-live": "polite" });
  const prepare = busy(async () => {
    const plan = await api("POST", `${base(state)}/calendar/propose`, ask);
    const sent = { ...ask, excluded: [...ask.excluded] };
    out.replaceChildren(...[h("div", { className: "tiles" }, tile("Empieza", day(plan.start), "Un lunes, lejos de las campañas fuertes"), tile("Acaba", day(plan.end), "Son 12 semanas"), tile("Lo que puede costar", cash(plan.cost), calendarCost(plan, cash).replace(/^Unos .*? menos/, "Menos"))),
      calendarCoins(calendar, plan, data.currency), calendarTable(plan, calendar.names, cash, ""), h("p", { className: "soft small" }, "Gasto de cada semana. El orden sale de un sorteo, para que no coincida con las semanas buenas o malas. Al final se gasta lo mismo, pero unas semanas mucho más que otras: cuenta con ello."),
      h("div", {}, h("button", { className: "main", onclick: busy(async () => { await api("POST", `${base(state)}/calendar`, sent); await again(); }) }, "Guardar este calendario"))].filter(Boolean));
  });
  const chips = Object.entries(calendar.names).map(([name, text]) => {
    const button = h("button", { type: "button", className: "chip light", "aria-pressed": "true", onclick: () => {
      const away = ask.excluded.includes(name);
      ask.excluded = away ? ask.excluded.filter((item) => item !== name) : [...ask.excluded, name];
      button.setAttribute("aria-pressed", String(away));
      out.replaceChildren();
    } }, text);
    return button;
  });
  return onlyEditors(card(h("div", {}, h("h2", {}, "Saber mejor cuánto vende toda la publicidad"), h("p", { className: "soft" }, "Un calendario de 12 semanas: cada canal pasa unas quincenas apagado y otras con el doble de gasto. En total se gasta lo mismo.")),
    h("div", {}, h("h3", {}, "Para qué sirve"), h("p", {}, "El cálculo nunca ha visto la tienda sin anuncios, así que tiene que suponer cuánto vendería. Con este calendario lo ve. En las tiendas inventadas, el rango del total de la publicidad pasó de 28 puntos a 17, y contenía el valor real en 27 de 29.")),
    h("div", {}, h("h3", {}, "Qué cuesta"), h("p", {}, `Cerca de un ${number(3.8, 1)}\u00a0% menos de ventas en esas semanas, con el mismo gasto.`)),
    h("div", {}, h("h3", {}, "Qué no sabemos"), h("p", {}, UNKNOWN)),
    h("details", {}, h("summary", {}, "Reglas para que la prueba sirva"), h("div", { className: "help" }, list(RULES))),
    h("div", {}, h("h3", {}, "Canales que participan"), h("p", { className: "soft small" }, "Quita los que no se puedan apagar. Seguirán con su gasto de siempre.")), h("div", { className: "chips" }, chips),
    h("div", { className: "fields" }, field("No empezar antes del (opcional)", h("input", { type: "date", min: calendar.today, onchange: (e) => { ask.from = e.target.value || null; out.replaceChildren(); } }))),
    h("div", {}, h("button", { className: "main", onclick: prepare }, "Preparar el calendario")), out));
}
