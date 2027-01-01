// Pages with the results of an analysis: what to do, where sales come from and what happened later.
import { h, api, busy, go, base, select, field, key, amount, icon, notice, card, list, when } from "./core.js";
import { number, money, percent, span, brief, estimate, both, big, short, track, reach, dotPile, stack, lines, curve, between } from "./charts.js";
import { calendarPart } from "./calendar.js";
import { totalPart, mixPart, newcomersPart, profitPart, promotionsPart, emailPart, searchesPart } from "./shop.js";

const chosen = {}; // analysis that is open for each client
const known = new Map(); // figures of each analysis, which never change
const ACTIONS = { subir: "arrow-up", bajar: "arrow-down", probar: "flask", mantener: "equal" };
const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
export const month = (text) => `${MONTHS[Number(text.slice(5, 7)) - 1]} ${text.slice(2, 4)}`;
export const day = (text) => new Date(`${text}T12:00`).toLocaleDateString("es", { day: "numeric", month: "short", year: "numeric" });
const one = (value) => number(value, 1);
// Zones come without capitals or accents, so that every source names them alike.
const placeName = (zone) => zone.split("_").map((word, i) => (i && ["de", "del", "y", "la", "las", "los"].includes(word) ? word : word.charAt(0).toUpperCase() + word.slice(1))).join(" ");
const tied = (text) => text.replace(/(\d) (?=[€$£%])/g, "$1\u00a0"); // a figure and its sign stay together
const plural = (unit) => ({ semana: "semanas", día: "días" })[unit];

const runOf = (state) => state.runs.find((run) => run.id === chosen[state.form.client]) ?? state.runs.find((run) => !run.draft) ?? state.runs[0];
const where = (state) => `${base(state)}/runs/${runOf(state).id}`;
async function figures(state, id = runOf(state).id) {
  const address = `${base(state)}/runs/${id}/results`;
  if (!known.has(address)) known.set(address, await api("GET", address));
  return known.get(address);
}

// Analysis on screen, with a warning if it cannot be used to decide.
function top(state, data, again, ...more) {
  const run = runOf(state);
  const text = (item) => when(item.created) + (item.draft ? " (prueba rápida)" : "");
  return [h("div", { className: "row spread" }, state.runs.length < 2 ? h("p", { className: "soft small" }, `Análisis del ${text(run)}`)
    : field("Análisis", select(Object.fromEntries(state.runs.map((item) => [item.id, text(item)])), run.id, (id) => { chosen[state.form.client] = id; again(); })), h("div", { className: "row" }, more)),
  data?.blockers.length ? notice("bad", "Este análisis no sirve para decidir", h("p", {}, "Las cifras son provisionales. Motivos:"), list(data.blockers)) : null];
}

// Cards that explain a number. The answers come written from the calculation.
const ANSWERS = [["read", "Cómo leerlo"], ["sure", "Qué seguridad hay"], ["source", "De dónde sale"], ["clear", "Qué lo aclararía"]];
function open(data, info, slot = "") {
  const share = info.value.includes("%");
  const above = info.needed === null ? null : info.dots.filter((value) => value >= info.needed).length;
  const box = h("dialog", { className: "sheet", "aria-label": info.title, onclick: (event) => { if (event.target === box) box.close(); }, onclose: () => box.remove() },
    h("div", { className: "stack" }, h("div", { className: "row spread" }, h("h2", {}, info.title), h("button", { className: "round", "aria-label": "Cerrar", onclick: () => box.close() }, icon("x"))),
      h("p", { className: "big" }, both(info.value, info.span)), h("p", {}, info.says),
      h("div", { className: "do" }, h("h3", {}, "Qué hacer"), h("p", {}, info.do)),
      info.dots.length ? h("figure", {}, h("figcaption", { className: "soft small" }, above === null ? `Cada punto es un resultado igual de posible. Son ${info.dots.length}.`
        : `Cada punto es un resultado igual de posible. En ${above} de cada ${info.dots.length} ganas dinero.`), dotPile(info.dots, info.needed, share ? percent : one, slot)) : null,
      ANSWERS.map(([name, title]) => h("div", {}, h("h3", {}, title), h("p", { className: "soft" }, info[name])))));
  document.body.append(box);
  box.showModal();
}
const figure = (data, info, slot) => h("button", { className: "figure", title: "Ver qué significa y de dónde sale", onclick: () => open(data, info, slot) }, h("span", { className: "both" }, both(info.value, info.span)), icon("info"));
export const tile = (title, value, note) => h("div", { className: "tile" }, h("p", { className: "soft small" }, title), h("div", { className: "big" }, value), note ? h("p", { className: "soft small" }, note) : null);
export const table = (titles, rows) => h("div", { className: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, titles.map((text, i) => h("th", { className: i ? "n" : "" }, text)))),
  h("tbody", {}, rows.map((row) => h("tr", {}, row.map((cell, i) => h("td", { className: i ? "n" : "" }, cell)))))));
export const tableOf = (title, ...rest) => h("details", {}, h("summary", {}, title), table(...rest));
const tag = (advice) => h("span", { className: `tag ${advice.action}` }, icon(ACTIONS[advice.action]), advice.title);
export const onlyEditors = (box) => { box?.classList.add("edit"); return box; };
export const named = (item) => [key(item.slot), item.name];

// What to do now

async function summaryPage(state, body) {
  const data = await figures(state);
  const again = () => summaryPage(state, body);
  const cash = (value) => money(value, data.currency);
  const order = ["bajar", "subir", "probar", "mantener"];
  const rows = data.channels.filter((c) => c.advice).sort((a, b) => order.indexOf(a.advice.action) - order.indexOf(b.advice.action) || (b.advice.step !== b.usual) - (a.advice.step !== a.usual));
  const changes = rows.some((c) => c.advice.step !== c.usual);
  const limit = reach(data.channels.map((c) => c.next), data.needed);
  const doubts = [...data.checks.filter((check) => check.status === "aviso").map((check) => check.message)];
  const open_ = Object.values(state.form.answers).filter((answer) => answer.value === "nose").length;
  if (open_) doubts.push(`Hay ${open_} ${open_ === 1 ? "pregunta contestada" : "preguntas contestadas"} con «No lo sé» en Datos.`);
  if (data.margin === null) doubts.push("Falta el margen de la tienda. Con él se puede decir si cada canal gana o pierde dinero.");
  const keep = busy(async () => {
    await api("POST", `${base(state)}/plans`, { run: runOf(state).id, name: "Primeros pasos recomendados", plan: Object.fromEntries(data.channels.map((c) => [c.channel, c.advice.step])) });
    go("cliente", state.form.client, "seguimiento");
  });
  body.replaceChildren(...[top(state, data, again),
    h("section", { className: "decision" }, h("p", { className: "small" }, "Qué hacer ahora"), h("h2", {}, tied(data.headline[0])), h("p", {}, data.headline[1]),
      data.caution ? h("p", { className: "small" }, "Tómalo como una prueba, no como una certeza. ", data.caution) : null,
      changes ? h("div", { className: "row" }, h("button", { className: "main edit", onclick: keep }, "Guardar estos cambios como plan"), h("a", { className: "button", href: `#/cliente/${state.form.client}/presupuesto` }, "Probar otras cantidades")) : null),
    h("div", { className: "tiles" }, tile("Ventas que trajo la publicidad", figure(data, data.ads.card, 1), "De todas las ventas del periodo"),
      tile(`Gasto por ${data.unit}`, data.step === data.usual ? cash(data.usual) : `${cash(data.usual)} → ${cash(data.step)}`, data.step === data.usual ? "El de los últimos tres meses" : "Hoy y tras el primer paso"),
      data.needed ? tile("Para no perder dinero", one(data.needed), `Ventas que debe traer cada ${data.coin} en anuncios, con un margen del ${percent(data.margin)}`) : null),
    rows.length ? card(h("div", {}, h("h2", {}, "Canal por canal"), h("p", { className: "soft" }, `La barra es lo que vendería un ${data.coin} más en cada canal.${data.needed ? ` La línea blanca marca ${one(data.needed)}: a su derecha se gana dinero.` : ""} Pulsa una cifra para ver de dónde sale.`)),
      h("div", { className: "advices" }, rows.map((c) => h("div", { className: "line-up" }, h("a", { className: "who", href: `#/cliente/${state.form.client}/canales/${c.channel}` }, named(c)), h("div", {}, tag(c.advice), h("p", { className: "soft small" }, c.advice.how)),
        h("div", {}, track(c.next, limit, c.slot, data.needed), figure(data, c.cards.next, c.slot)))))) : null,
    data.experiment ? card(h("h2", {}, "Qué lo aclararía más"), h("p", {}, data.experiment), h("div", {}, h("a", { className: "button", href: `#/cliente/${state.form.client}/pruebas` }, icon("flask"), "Preparar la prueba"))) : null,
    doubts.length ? card(h("h2", {}, "Qué puede fallar"), list(doubts), !open_ && data.margin !== null ? null : h("div", { className: "edit" }, h("a", { className: "button", href: `#/cliente/${state.form.client}/datos/preguntas` }, "Contestar lo que falta"))) : null].flat().filter(Boolean));
}

// Where sales come from

async function salesPage(state, body) {
  const data = await figures(state);
  const cash = (value) => money(value, data.currency);
  const months = data.months.map((item) => item.month);
  const hidden = new Set();
  let [from, to] = [Math.max(0, months.length - 12), months.length - 1];
  const parts = [{ key: "base", name: "Sin publicidad de pago", slot: 0 }, ...data.channels.map((c) => ({ key: c.channel, name: c.name, slot: c.slot }))];
  const place = h("div", { className: "stack" });
  const text = h("div", { className: "stack" });
  let turn = 0;
  const draw = () => {
    const inside = data.months.slice(from, to + 1);
    const value = (item, name) => (name === "base" ? item.base : item.channels[name]);
    const seen = parts.filter((part) => !hidden.has(part.key));
    const groups = inside.map((item) => ({ label: month(item.month), values: Object.fromEntries(parts.map((part) => [part.key, value(item, part.key).mid])),
      tip: [`${month(item.month)}: ${cash(item.sales)} vendidos`, ...[...seen].reverse().map((part) => `${part.name}: ${brief(value(item, part.key), cash)}`)].join("\n") }));
    place.replaceChildren(h("div", { className: "chips", role: "group", "aria-label": "Qué se ve en el gráfico" }, parts.map((part) => h("button", { className: "chip light", "aria-pressed": String(!hidden.has(part.key)), onclick: () => {
      if (hidden.has(part.key)) hidden.delete(part.key); else if (hidden.size < parts.length - 1) hidden.add(part.key);
      draw();
    } }, key(part.slot), part.name))), stack(groups, seen, short, `Ventas de cada mes según de dónde vienen. Las cifras están en la tabla`),
    tableOf("Ver las cifras de cada mes", ["Mes", "Ventas", ...parts.map((part) => part.name)], inside.map((item) => [month(item.month), cash(item.sales), ...parts.map((part) => brief(value(item, part.key), cash))])));
  };
  const totals = async () => {
    const mine = ++turn;
    const last = new Date(Date.UTC(Number(months[to].slice(0, 4)), Number(months[to].slice(5, 7)), 0)).toISOString().slice(0, 10);
    const found = await api("GET", `${where(state)}/period/${months[from]}-01/${last}`);
    if (mine !== turn) return;
    const share = (part) => Object.fromEntries(["low", "mid", "high"].map((end) => [end, part[end] / found.sales]));
    text.replaceChildren(h("p", { className: "lead" }, `De ${month(months[from])} a ${month(months[to])} se vendieron ${cash(found.sales)}. La publicidad de pago trajo ${estimate(found.ads, cash)}. De todo lo vendido, es el ${brief(share(found.ads), percent)}.`),
      table(["De dónde", "Gasto", "Ventas que trajo", "Parte del total"], [...data.channels.map((c) => [named(c), cash(found.channels[c.channel].spend), brief(found.channels[c.channel], cash), brief(share(found.channels[c.channel]), percent)]),
        [[key(0), "Sin publicidad de pago"], "", brief(found.base, cash), brief(share(found.base), percent)]]));
  };
  const set = (a, b) => busy(async () => { [from, to] = [Math.max(0, Math.min(a, b)), Math.max(a, b)]; controls(); draw(); await totals(); })({ currentTarget: {} });
  const bar = h("div", { className: "row filters" });
  const controls = () => {
    const names = Object.fromEntries(months.map((name, i) => [i, month(name)]));
    const end = months.length - 1;
    bar.replaceChildren(field("Desde", select(names, String(from), (i) => set(Number(i), to))), field("Hasta", select(names, String(to), (i) => set(from, Number(i)))),
      ...[["Todo", 0], ["Último año", end - 11], ["Últimos tres meses", end - 2]].filter(([, a]) => a >= 0).map(([name, a]) => h("button", { "aria-pressed": String(from === a && to === end), onclick: () => set(a, end) }, name)));
  };
  const pieces = data.channels.map((c) => ({ ...c.share, c }));
  const limit = reach(pieces, null);
  const labels = data.dates.map(day);
  const expected = (i) => ({ low: data.expected.low[i], mid: data.expected.mid[i], high: data.expected.high[i] });
  const inside = data.sales.filter((value, i) => value >= data.expected.low[i] && value <= data.expected.high[i]).length;
  controls();
  draw();
  body.replaceChildren(...[top(state, data, () => salesPage(state, body)), card(h("div", {}, h("h2", {}, "De dónde vienen las ventas"), h("p", { className: "soft" }, "Cada barra es un mes. El color dice qué canal trajo esas ventas y el gris, las que habrían llegado sin publicidad de pago.")), bar, place, text),
    card(h("div", {}, h("h2", {}, "En todo el periodo"), h("p", { className: "soft" }, "Parte de las ventas que trajo cada canal. Pulsa una cifra para ver de dónde sale.")),
      h("div", { className: "advices" }, pieces.map((row) => h("div", { className: "line-up two" }, h("a", { className: "who", href: `#/cliente/${state.form.client}/canales/${row.c.channel}` }, named(row.c)), h("div", {}, track(row, limit, row.c.slot), figure(data, row.c.cards.share, row.c.slot)))))),
    profitPart(data), newcomersPart(data), mixPart(data), emailPart(data), promotionsPart(data), searchesPart(data),
    card(h("div", {}, h("h2", {}, "¿Se parece el cálculo a la realidad?"), h("p", { className: "soft" }, `La línea son las ventas reales y la banda, lo que el cálculo esperaba. Acierta en ${inside} de ${data.dates.length} ${plural(data.unit)}. Eso descarta errores gordos, pero no demuestra que el reparto entre canales sea exacto.`)),
      lines({ labels, axis: data.dates.map(month), real: data.sales, low: data.expected.low, high: data.expected.high, format: short, name: "Ventas reales y esperadas", tips: labels.map((text, i) => `${text}\nVentas: ${cash(data.sales[i])}\nEsperadas: ${brief(expected(i), cash)}`) }),
      tableOf("Ver las cifras", ["Fecha", "Ventas", "Esperadas"], labels.map((text, i) => [text, cash(data.sales[i]), brief(expected(i), cash)])))].flat().filter(Boolean));
  await totals();
}

// One channel

async function channelPage(state, body, wanted) {
  const data = await figures(state);
  const c = data.channels.find((item) => item.channel === wanted) ?? data.channels.find((item) => item.advice?.action === "bajar" || item.advice?.action === "subir") ?? data.channels[0];
  const cash = (value) => money(value, data.currency);
  const says = c.advice;
  const labels = data.dates.map(day);
  const answer = h("div", { className: "tiles", "aria-live": "polite" });
  const slider = h("input", { type: "range", min: 0, max: c.curve.spend.at(-1), step: c.curve.spend.at(-1) / 300, value: c.usual, "aria-label": `Gasto por ${data.unit} en ${c.name}`, oninput: () => move(Number(slider.value)) });
  const chart = curve(c.curve, { usual: c.usual, highest: c.highest, slot: c.slot, format: short, name: `Ventas de ${c.name} según lo que se gasta`, moved: (value) => move(value) });
  const at = (value) => ["low", "mid", "high"].map((end) => between(c.curve.spend, c.curve[end], value));
  const move = (value) => {
    if (Math.abs(value - c.usual) < c.curve.spend.at(-1) / 150) value = c.usual;
    slider.value = value;
    chart.move(value);
    const [low, mid, high] = at(value);
    const extra = mid - at(c.usual)[1];
    const profit = data.margin === null ? null : extra * data.margin - (value - c.usual);
    answer.replaceChildren(...[tile(`Gasto por ${data.unit}`, cash(value), value > c.highest ? "Nunca se ha gastado tanto: es una suposición" : value === c.usual ? "Lo que gastas hoy" : `${value > c.usual ? "+" : "−"}${cash(Math.abs(value - c.usual))} respecto a hoy`),
      tile("Ventas que traería", big({ low, mid, high }, cash), value === c.usual ? "" : `Unos ${cash(Math.abs(extra))} ${extra < 0 ? "menos" : "más"} que hoy, en el caso intermedio`),
      profit === null ? tile("Beneficio", "Sin margen", "Añade el margen en Datos, paso Preguntas") : tile("Cambio en beneficio", `${profit > 0 ? "+" : profit < 0 ? "−" : ""}${cash(Math.abs(profit))}`, value === c.usual ? "Mueve el punto para verlo" : "En el caso intermedio. El rango exacto está en Presupuesto")].filter(Boolean));
  };
  const late = c.carryover.map((share, i) => ({ share, name: i === 0 ? `La misma ${data.unit}`.replace("misma día", "mismo día") : `${i} ${i === 1 ? data.unit : plural(data.unit)} después` })).filter((item) => item.share >= 0.01);
  const total = c.spend.reduce((sum, value) => sum + value, 0);
  body.replaceChildren(...[top(state, data, () => channelPage(state, body, wanted)),
    h("nav", { className: "chips", "aria-label": "Canal" }, data.channels.map((item) => h("a", { className: "chip light", "aria-current": item === c ? "page" : null, href: `#/cliente/${state.form.client}/canales/${item.channel}` }, named(item)))),
    h("section", { className: "decision plain" }, h("p", { className: "small" }, `Qué hacer con ${c.name}`), h("h2", {}, says ? says.title : "Sin consejo"), says ? h("p", {}, says.how) : h("p", {}, "Este análisis no permite dar consejos."), says ? h("p", { className: "soft" }, `${says.certainty}. ${says.why}`) : null),
    h("div", { className: "tiles" }, tile(`Un ${data.coin} más vendería`, figure(data, c.cards.next, c.slot), "El dato para decidir"),
      tile("ROAS medio", figure(data, c.cards.roas, c.slot), c.claimed === null ? "De todo el periodo" : `La plataforma dice ${one(c.claimed)}`),
      tile("Parte de las ventas", figure(data, c.cards.share, c.slot), `Con ${cash(total)} gastados`),
      tile(data.unit === "semana" ? "Vende la misma semana" : "Vende el mismo día", figure(data, c.cards.lag, c.slot), "El resto llega después")),
    data.google[c.channel] ? notice("", "Google se mide mejor aparte", h("p", {}, `Un segundo cálculo, que tiene en cuenta cuánta gente busca la tienda, da ${estimate(data.google[c.channel].next, one)}, para un ${data.coin} más. Para Google fíjate más en ese.`)) : null,
    card(h("div", {}, h("h2", {}, "¿Y si gasto más o menos?"), h("p", { className: "soft" }, "Arrastra el punto. La banda es el rango posible. En la zona sombreada nunca se ha gastado tanto, así que ahí solo es una suposición.")), chart, slider, answer,
      tableOf("Ver las cifras de la curva", [`Gasto por ${data.unit}`, "Ventas", "Ya probado"], c.curve.spend.map((value, i) => [cash(value), brief({ low: c.curve.low[i], mid: c.curve.mid[i], high: c.curve.high[i] }, cash), value <= c.highest ? "Sí" : "No"]))),
    h("div", { className: "pair" }, card(h("div", {}, h("h2", {}, "Gasto"), h("p", { className: "soft" }, `Por ${data.unit}`)), lines({ labels, axis: data.dates.map(month), real: c.spend, format: short, slot: c.slot, height: 200, name: `Gasto en ${c.name}`, tips: labels.map((text, i) => `${text}\nGasto: ${cash(c.spend[i])}`) })),
      card(h("div", {}, h("h2", {}, "Ventas que trajo"), h("p", { className: "soft" }, `Por ${data.unit}, con su rango`)), lines({ labels, axis: data.dates.map(month), real: c.sales.mid, low: c.sales.low, high: c.sales.high, format: short, slot: c.slot, height: 200, name: `Ventas que trajo ${c.name}`, tips: labels.map((text, i) => `${text}\n${brief({ low: c.sales.low[i], mid: c.sales.mid[i], high: c.sales.high[i] }, cash)}`) }))),
    card(h("div", {}, h("h2", {}, "Cuándo llegan las ventas de un anuncio"), h("p", { className: "soft" }, "Reparto más probable de lo que vende un anuncio según pasa el tiempo.")),
      h("div", { className: `plan wide s${c.slot}` }, late.map((item) => h("div", {}, item.name, h("span", {}, h("i", { style: `--size:${item.share / Math.max(...late.map((x) => x.share))}` }, percent(item.share)))))))].flat().filter(Boolean));
  move(c.usual);
}

// Budget

function verdict(data, result) {
  const cash = (value) => money(value, data.currency);
  const range = result.profit ?? result.sales;
  const [low, high, mid] = range;
  const what = result.profit ? "Ganarías" : "Venderías";
  if (Math.abs(low) + Math.abs(high) < 1) return ["", "Igual que hoy", []];
  if (result.verdict === "recomendado") return ["good", `${what} ${estimate(range, cash, ` más por ${data.unit}`)}`, ["Hazlo poco a poco, espera cuatro semanas y mira si las ventas responden."]];
  if (result.verdict === "desaconsejado") return ["bad", `${what} ${estimate([-high, -low, mid === undefined ? mid : -mid], cash, ` menos por ${data.unit}`)}`, []];
  return ["warn", `No concluyente: ${result.profit ? "el beneficio" : "las ventas"} por ${data.unit} ${result.profit ? "cambiaría" : "cambiarían"} en ${estimate(range, cash)}`, ["Puede salir bien o mal. Con estos datos no se puede asegurar."]];
}

async function budgetPage(state, body) {
  const [data, options, saved] = [await figures(state), await api("GET", `${where(state)}/budget`), await api("GET", `${base(state)}/plans`)];
  const again = () => budgetPage(state, body);
  if (options.blockers.length) return body.replaceChildren(...top(state, data, again).filter(Boolean));
  const cash = (value) => money(value, data.currency);
  const plan = Object.fromEntries(options.channels.map((c) => [c.channel, c.usual]));
  const usual = { ...plan };
  const total = (values) => Object.values(values).reduce((sum, value) => sum + (value ?? 0), 0);
  const slotOf = (name) => data.channels.find((c) => c.channel === name)?.slot ?? 0;
  const result = h("div", { className: "stack", "aria-live": "polite" });
  const controls = {};
  let [turn, wait] = [0, 0];
  const ask = async () => {
    const mine = ++turn;
    try {
      const found = await api("POST", `${where(state)}/what-if`, { plan });
      if (mine === turn) paint(found);
    } catch (error) { if (mine === turn) result.replaceChildren(notice("bad", error.message)); }
  };
  const paint = (found) => {
    const [kind, title, notes] = verdict(data, found);
    const change = total(plan) - total(usual);
    result.replaceChildren(h("div", { className: "tiles" }, tile(`Gasto por ${data.unit}`, cash(total(plan)), Math.abs(change) < 1 ? "Como hoy" : `${change > 0 ? "+" : "−"}${cash(Math.abs(change))} respecto a hoy`),
      tile("Cambio en ventas", big(found.sales, cash), `Por ${data.unit}`), found.profit ? tile("Cambio en beneficio", big(found.profit, cash), "Después de pagar producto, envío y anuncios") : tile("Cambio en beneficio", "Sin margen", "Añádelo en Datos, paso Preguntas")),
    notice(kind, title, [...notes, ...found.reasons].length ? list([...notes, ...found.reasons]) : null));
  };
  const set = (name, value, now = false) => {
    plan[name] = value;
    controls[name].show(value);
    clearTimeout(wait);
    wait = setTimeout(ask, now ? 0 : 140);
  };
  const all = (values) => { for (const [name, value] of Object.entries(values)) set(name, value, true); };
  const rows = options.channels.map((c) => {
    const most = Math.max(c.highest * 1.25, c.usual * 1.6, 1);
    const slider = h("input", { type: "range", min: 0, max: most, step: Math.max(1, Math.round(most / 250)), value: c.usual, "aria-label": `Gasto en ${c.name}`, oninput: () => set(c.channel, Number(slider.value)) });
    const box = h("input", { type: "number", min: 0, step: "any", value: c.usual, "aria-label": `Gasto exacto en ${c.name}`, onchange: () => set(c.channel, amount(box.value) ?? 0) });
    const note = h("p", { className: "soft small" });
    controls[c.channel] = { show: (value) => {
      if (Number(slider.value) !== value) slider.value = value;
      box.value = Math.round(value);
      const part = c.usual ? value / c.usual - 1 : 0;
      note.textContent = value > c.highest ? "Nunca se ha gastado tanto: es una suposición" : Math.abs(part) < 0.005 ? `Hoy, ${cash(c.usual)}. Lo más alto visto, ${cash(c.highest)}` : `${part > 0 ? "+" : "−"}${percent(Math.abs(part))} respecto a hoy`;
    } };
    controls[c.channel].show(c.usual);
    return h("div", { className: `mix s${slotOf(c.channel)}` }, h("strong", {}, key(slotOf(c.channel)), c.name), h("div", { className: "slide" }, h("i", { className: "today", style: `--at:${c.usual / most}`, title: "Hoy" }), slider, note), box);
  });
  const steps = data.channels.every((c) => c.advice) ? Object.fromEntries(data.channels.map((c) => [c.channel, c.advice.step])) : null;
  const name = h("input", { placeholder: "Por ejemplo: menos TikTok en enero", maxLength: 80, "aria-label": "Nombre del plan" });
  const plans = h("div", { className: "stack" });
  const keep = busy(async () => {
    if (!name.value.trim()) { name.focus(); throw new Error("Pon un nombre al plan para guardarlo"); }
    list_(await api("POST", `${base(state)}/plans`, { run: runOf(state).id, name: name.value, plan }));
    name.value = "";
    plans.scrollIntoView({ behavior: "smooth", block: "nearest" });
  });
  const list_ = (items) => {
    plans.replaceChildren(card(h("div", {}, h("h2", {}, "Planes guardados"), h("p", { className: "soft" }, items.length ? "Compáralos y elige uno. Al empezarlo, el Seguimiento mirará si se cumple." : "Todavía no hay ninguno. Mueve los canales y guarda el resultado para compararlo con otros.")),
      items.length ? table(["Plan", `Gasto por ${data.unit}`, "Cambio en ventas", "Cambio en beneficio", ""], items.map((item) => [h("span", {}, item.name, h("br"), h("span", { className: "soft small" }, item.start ? `En marcha desde el ${day(item.start)}` : `Guardado el ${day(item.created.slice(0, 10))}${item.run === runOf(state).id ? "" : ", con otro análisis"}`)),
        cash(total(item.spend)), brief(item.sales, cash), item.profit ? brief(item.profit, cash) : "Sin margen", h("span", { className: "row end" }, h("button", { onclick: () => { all(Object.fromEntries(Object.keys(plan).map((key_) => [key_, item.spend[key_] ?? 0]))); scrollTo({ top: 0, behavior: "smooth" }); } }, "Ver"),
          item.start ? h("a", { className: "button", href: `#/cliente/${state.form.client}/seguimiento` }, "Seguimiento") : h("button", { className: "edit", onclick: () => begin(state, item, list_) }, "Empezarlo"),
          h("button", { className: "round edit", "aria-label": `Quitar ${item.name}`, onclick: busy(async () => list_(await api("DELETE", `${base(state)}/plans/${item.id}`))) }, icon("x")))])) : null));
  };
  list_(saved);
  body.replaceChildren(...[top(state, data, again), card(h("div", {}, h("h2", {}, "Prueba un reparto"), h("p", { className: "soft" }, `Mueve lo que gastas por ${data.unit} en cada canal y mira al momento qué pasaría. La marca de cada barra es lo que gastas hoy.`)),
    h("div", { className: "row" }, h("button", { onclick: () => all(usual) }, "Volver a hoy"), steps ? h("button", { onclick: () => all(steps) }, "Usar los pasos recomendados") : null), h("div", { className: "mixes" }, rows), result,
    h("div", { className: "row edit" }, h("div", { className: "grow" }, name), h("button", { className: "main", onclick: keep }, "Guardar este plan"))), totalPart(data, (values) => all(Object.fromEntries(Object.keys(plan).map((name_) => [name_, Math.round(values[name_] ?? 0)])))), onlyEditors(bestPart(state, data, options, all)), plans].flat().filter(Boolean));
  await ask();
}

// Best split of a fixed amount, with limits if wanted.
function bestPart(state, data, options, use) {
  const limits = Object.fromEntries(options.channels.map((c) => [c.channel, [null, null]]));
  let budget = options.channels.reduce((sum, c) => sum + c.usual, 0);
  const cash = (value) => money(value, data.currency);
  const cell = (change, text) => h("input", { type: "number", min: 0, step: "any", "aria-label": text, oninput: (e) => change(amount(e.target.value)) });
  const out = h("div", { className: "stack" });
  const find = busy(async () => {
    const found = await api("POST", `${where(state)}/budget`, { budget, limits });
    if (found.verdict === "bloqueado") return out.replaceChildren(notice("bad", "Este análisis no permite recomendar un reparto", list(found.reasons)));
    const [kind, title, notes] = verdict(data, found);
    out.replaceChildren(notice(kind, title, list([...notes, ...found.reasons])), table(["Canal", "Hoy, con ese total", "Propuesto", "Cambio en ventas"], found.channels.map((c) => [named(c), c.before, c.after, brief(c.change, cash)])),
      h("div", {}, h("button", { onclick: () => { use(Object.fromEntries(found.channels.map((c) => [c.channel, Math.round(c.amounts[1])]))); scrollTo({ top: 0, behavior: "smooth" }); } }, "Llevarlo a las barras")));
  });
  return card(h("div", {}, h("h2", {}, "Buscar el mejor reparto"), h("p", { className: "soft" }, "Reparte una cantidad fija para vender más. Los canales que no se pueden medir no se mueven y el resto cambia como mucho la mitad.")),
    h("div", { className: "fields" }, field(`Presupuesto por ${data.unit}, en ${data.currency}`, h("input", { type: "number", min: 0, step: "any", value: budget, oninput: (e) => { budget = amount(e.target.value); } }))),
    h("details", {}, h("summary", {}, "Poner límites a un canal"), table(["Canal", "Hoy", "Mínimo", "Máximo"], options.channels.map((c) => [c.name, cash(c.usual), cell((v) => { limits[c.channel][0] = v; }, `Mínimo de ${c.name}`), cell((v) => { limits[c.channel][1] = v; }, `Máximo de ${c.name}`)]))),
    h("div", {}, h("button", { onclick: find }, "Buscar reparto")), out);
}

function begin(state, plan, done) {
  const monday = new Date();
  monday.setDate(monday.getDate() + ((8 - monday.getDay()) % 7 || 7));
  const date = h("input", { type: "date", value: `${monday.getFullYear()}-${String(monday.getMonth() + 1).padStart(2, "0")}-${String(monday.getDate()).padStart(2, "0")}` });
  const box = h("dialog", { className: "sheet small", onclose: () => box.remove() }, h("div", { className: "stack" }, h("h2", {}, `Empezar «${plan.name}»`), h("p", { className: "soft" }, "La aplicación no toca las campañas: cambia tú el presupuesto en cada plataforma ese día. Aquí solo se apunta, para comparar después."),
    field("Primer día con el gasto nuevo", date), h("div", { className: "row" }, h("button", { className: "main", onclick: busy(async () => { const items = await api("PUT", `${base(state)}/plans/${plan.id}`, { start: date.value }); box.close(); done(items); }) }, "Apuntar el inicio"), h("button", { onclick: () => box.close() }, "Cancelar"))));
  document.body.append(box);
  box.showModal();
}

// What happened later

const STATES = {
  "sin datos": ["", "Todavía no hay datos desde que empezó", "Sube los archivos nuevos en Datos y pulsa Revisar. No hace falta volver a calcular."],
  "pocas semanas": ["", "Es pronto para juzgarlo", "Espera a tener al menos cuatro semanas. Los primeros días todavía llegan ventas de los anuncios de antes."],
  "no seguido": ["warn", "El gasto real no fue el del plan", "Así no se puede saber si el plan funcionaba. Mira abajo qué canales se apartaron."],
  esperado: ["good", "Las ventas van como se esperaba", "El cálculo acertó con el gasto que hiciste. Puedes dar el siguiente paso."],
  menos: ["bad", "Se vende menos de lo esperado", "O el plan funciona peor de lo calculado, o ha pasado otra cosa: falta de stock, precios, competencia. Compruébalo antes de seguir."],
  más: ["good", "Se vende más de lo esperado", "Puede ser el plan o puede ser otra cosa, como una promoción sin apuntar. Compruébalo antes de darle el mérito."],
};

async function trackingPage(state, body) {
  const data = await figures(state);
  const plans = await api("GET", `${base(state)}/plans`);
  const again = () => trackingPage(state, body);
  const cards = await Promise.all(plans.map((plan) => (plan.start ? startedPlan(state, plan, again) : waitingPlan(state, data, plan, again))));
  body.replaceChildren(...[cards.length ? cards : card(h("h2", {}, "Seguimiento de lo que decides"), h("p", {}, "Cuando guardes un plan y lo empieces, aquí verás si el gasto fue el previsto y si las ventas respondieron."),
    h("div", {}, h("a", { className: "button main", href: `#/cliente/${state.form.client}/presupuesto` }, "Preparar un plan"))), comparePart(state)].flat().filter(Boolean));
}

function waitingPlan(state, data, plan, again) {
  const cash = (value) => money(value, data.currency);
  return card(h("div", { className: "row spread" }, h("div", {}, h("h2", {}, plan.name), h("p", { className: "soft" }, "Guardado, sin empezar")), h("div", { className: "row edit" }, h("button", { className: "main", onclick: () => begin(state, plan, again) }, "Empezarlo"),
    h("button", { onclick: busy(async () => { await api("DELETE", `${base(state)}/plans/${plan.id}`); await again(); }) }, "Quitar"))),
  table(["Canal", "Hoy", "Plan"], data.channels.filter((c) => c.channel in plan.spend).map((c) => [named(c), cash(plan.usual[c.channel]), cash(plan.spend[c.channel])])));
}

async function startedPlan(state, plan, again) {
  const head = h("div", { className: "row spread" }, h("div", {}, h("h2", {}, plan.name), h("p", { className: "soft" }, `En marcha desde el ${day(plan.start)}`)),
    h("button", { className: "edit", onclick: busy(async () => { await api("PUT", `${base(state)}/plans/${plan.id}`, { start: null }); await again(); }) }, "Dejar de seguirlo"));
  let found;
  try { found = await api("GET", `${base(state)}/plans/${plan.id}/progress`); } catch (error) { return card(head, notice("warn", "No se puede comparar", h("p", {}, error.message))); }
  const cash = (value) => money(value, found.currency);
  const [kind, title, text] = STATES[found.state];
  const labels = found.dates.map(day);
  const real = (c) => c.real.reduce((sum, value) => sum + value, 0) / (c.real.length || 1);
  const sold = found.sales.reduce((sum, value) => sum + value, 0);
  return card(head, notice(kind, title, h("p", {}, text), found.dates.length ? null : h("p", { className: "small" }, `Los datos llegan hasta el ${day(found.last)}.`)), found.dates.length ? [
    h("div", { className: "tiles" }, tile("Ventas desde entonces", cash(sold), `${found.dates.length} ${found.dates.length === 1 ? found.unit : plural(found.unit)}`), tile("Lo que se esperaba", big(found.total, cash), "Con el gasto que hubo de verdad"),
      tile("Efecto del cambio de gasto", big(found.effect, cash), `Por ${found.unit}, según el cálculo`)),
    found.visible ? null : notice("", "El cambio es pequeño para verlo a simple vista", h("p", {}, "Las ventas suben y bajan solas más de lo que mueve este plan. Que vayan como se esperaba no demuestra que funcione. Solo una prueba por zonas lo aclararía.")),
    h("div", { className: "pair" }, h("div", { className: "stack" }, h("h3", {}, "Ventas y lo esperado"), lines({ labels, real: found.sales, low: found.expected.map((x) => x[0]), high: found.expected.map((x) => x[1]), format: short, height: 220, name: "Ventas reales y esperadas desde el inicio del plan", tips: labels.map((label, i) => `${label}\nVentas: ${cash(found.sales[i])}\nEsperadas: ${brief(found.expected[i], cash)}`) })),
      h("div", { className: "stack" }, h("h3", {}, `Gasto por ${found.unit}`), table(["Canal", "Antes", "Plan", "Real"], found.channels.map((c) => [named(c), cash(c.usual), cash(c.plan), h("span", { className: c.away ? "off" : "" }, c.away ? icon("triangle-alert") : null, cash(real(c)))])), h("p", { className: "soft small" }, "El aviso marca los canales que se apartaron más de un 15 % del plan."))),
    tableOf(`Ver cada ${found.unit}`, ["Fecha", "Ventas", "Esperadas", ...found.channels.map((c) => c.name)], labels.map((label, i) => [label, cash(found.sales[i]), brief(found.expected[i], cash), ...found.channels.map((c) => cash(c.real[i]))]))] : null);
}

// Two analyses side by side
function comparePart(state) {
  if (state.runs.length < 2) return card(h("h2", {}, "Qué cambia entre análisis"), h("p", { className: "soft" }, "Cuando repitas el cálculo con datos nuevos, aquí verás qué cifras y qué consejos han cambiado."));
  const names = Object.fromEntries(state.runs.map((run) => [run.id, when(run.created) + (run.draft ? " (prueba rápida)" : "")]));
  let [now, before] = [state.runs[0].id, state.runs[1].id];
  const out = h("div", { className: "stack" });
  const show = async () => {
    const [a, b] = [await figures(state, before), await figures(state, now)];
    const width = (range) => range.high - range.low;
    const says = (old, new_) => {
      if (!old) return "Canal nuevo";
      if (new_.next.low > old.next.high || new_.next.high < old.next.low) return "Cambia de verdad: los rangos no se tocan";
      const part = width(new_.next) / width(old.next);
      return part < 0.8 ? "Parecido, y ahora más preciso" : part > 1.25 ? "Parecido, pero menos preciso" : "Sin cambios que importen";
    };
    const facts = [`Datos: antes hasta el ${day(a.dates.at(-1))} y ahora hasta el ${day(b.dates.at(-1))}.`];
    if (a.margin !== b.margin) facts.push(`Margen: antes ${a.margin ? percent(a.margin) : "sin indicar"} y ahora ${b.margin ? percent(b.margin) : "sin indicar"}.`);
    if (String(a.tested) !== String(b.tested)) facts.push("Han cambiado las pruebas que usa el cálculo.");
    if (String(a.factors) !== String(b.factors)) facts.push("Han cambiado los datos que se descuentan, como promociones o falta de stock.");
    if (a.draft || b.draft) facts.push("Uno de los dos es una prueba rápida, que no sirve para decidir. Las diferencias pueden venir de ahí.");
    out.replaceChildren(list(facts), table(["Canal", `Un ${b.coin} más, antes`, "Ahora", "Consejo antes", "Consejo ahora", "Qué significa"], b.channels.map((c) => {
      const old = a.channels.find((item) => item.channel === c.channel);
      return [named(c), old ? brief(old.next, one) : "", brief(c.next, one), old?.advice?.title ?? "Sin consejo", c.advice?.title ?? "Sin consejo", says(old, c)];
    })));
  };
  const change = (apply) => (id) => busy(async () => { apply(id); await show(); })({ currentTarget: {} });
  change(() => {})();
  return card(h("div", {}, h("h2", {}, "Qué cambia entre análisis"), h("p", { className: "soft" }, "Si una cifra se mueve pero sigue dentro del rango de antes, no ha cambiado nada: es la misma duda.")),
    h("div", { className: "fields" }, field("Antes", select(names, before, change((id) => { before = id; }))), field("Ahora", select(names, now, change((id) => { now = id; })))), out);
}

// Report

async function reportPage(state, body) {
  const data = await figures(state);
  const frame = h("iframe", { src: `${where(state)}/report`, title: "Informe", onload: () => {
    if (!frame.contentDocument) return; // the online demo, which measures it another way
    const fit = () => { frame.style.height = `${frame.contentDocument.documentElement.offsetHeight + 4}px`; };
    fit();
    new ResizeObserver(fit).observe(frame.contentDocument.body);
  } });
  body.replaceChildren(...top(state, null, () => reportPage(state, body), h("a", { className: "button", href: `${where(state)}/tables?download=1` }, icon("download"), "Tablas en Excel"), h("a", { className: "button", href: `${where(state)}/report?download=1` }, icon("download"), "Descargar informe")).filter(Boolean), frame);
  return data;
}

// Tests by zone

async function testsPage(state, body) {
  const [data, zones, calendar] = [await figures(state), await api("GET", `${base(state)}/zones`), await api("GET", `${base(state)}/calendar`)];
  const cash = (value) => money(value, data.currency);
  const again = () => testsPage(state, body);
  const link = (step, text) => h("a", { className: "button", href: `#/cliente/${state.form.client}/datos/${step}` }, text);
  const parts = [top(state, null, again)];
  if (data.experiment) parts.push(h("section", { className: "decision plain" }, h("p", { className: "small" }, "La prueba que más ayudaría"), h("p", { className: "lead" }, data.experiment)));
  parts.push(calendarPart(state, calendar, data, again));
  if (!zones.zones.length) {
    parts.push(card(h("h2", {}, "Elegir zonas y fechas"), h("p", {}, "Una prueba consiste en cambiar un canal en unas zonas, dejarlo igual en otras y comparar las ventas. Para elegir bien las zonas hacen falta las ventas de la tienda por zona y día."),
      h("p", { className: "soft" }, "Sube «Ventas por zona» y, si lo tienes, «Gasto por zona», en el paso Archivos. Después pulsa Revisar."), h("div", { className: "row" }, link("archivos", "Subir ventas por zona"), link("preguntas", "Ya hice una prueba y sé el resultado"))));
    return body.replaceChildren(...parts.flat().filter(Boolean));
  }
  const names = Object.fromEntries(Object.entries(zones.names).filter(([name]) => zones.spend.includes(name)));
  const all = Object.keys(names).length ? names : zones.names;
  const ask = { channel: data.test in all ? data.test : Object.keys(all)[0], design: "apagar", excluded: [] };
  const out = h("div", { className: "stack", "aria-live": "polite" });
  const find = busy(async () => {
    out.replaceChildren(h("p", { className: "soft" }, "Comparando cientos de grupos de zonas…"));
    let found;
    try { found = await api("POST", `${base(state)}/zones/propose`, { ...ask, run: runOf(state).id }); } catch (error) { return out.replaceChildren(notice("warn", "No se puede preparar esta prueba", h("p", {}, error.message))); }
    let pick = found.best;
    const draw = () => {
      const test = found.tests[pick];
      const other = test.design === "apagar" ? "Dejar igual" : "Subir un 50 %";
      const error = test.relative_error === null ? null : Math.round(100 * test.relative_error);
      out.replaceChildren(h("div", { className: "chips", role: "group", "aria-label": "Duración" }, found.tests.map((item, i) => h("button", { className: "chip light", "aria-pressed": String(i === pick), onclick: () => { pick = i; draw(); } }, `${item.weeks + 1} semanas${i === found.best ? " (recomendada)" : ""}`))),
        test.useful === false ? notice("warn", "Esta prueba no mediría bien", h("p", {}, `Se equivocaría en torno a un ${error} % de la diferencia de ventas que se espera ver. Es demasiado: con este canal o estas zonas, no compensa hacerla.`))
          : test.useful ? notice("good", "Esta prueba mediría bien", h("p", {}, `Se equivocaría en torno a un ${error} % de la diferencia de ventas que se espera ver en esas zonas.`)) : notice("", "No se sabe si mediría bien", h("p", {}, "Falta el gasto por zona de este canal para calcularlo.")),
        h("div", { className: "tiles" }, tile("Empieza", day(test.start), "Un lunes sin campañas cerca"), tile("Acaba", day(test.end), "La primera semana no cuenta"), tile("Ventas en las zonas que cambian", percent(test.share), "Del total de la tienda")),
        h("div", { className: "pair" }, h("div", {}, h("h3", {}, test.design === "apagar" ? `Apagar ${zones.names[test.channel]} aquí` : "Bajar a la mitad aquí"), h("p", { className: "soft" }, test.changed.map(placeName).join(", "))), h("div", {}, h("h3", {}, `${other} aquí`), h("p", { className: "soft" }, test.compared.map(placeName).join(", ")))),
        h("p", { className: "soft small" }, test.notes.join(". ")), h("div", {}, h("button", { className: "main", onclick: busy(async () => { await api("POST", `${base(state)}/zones/tests`, { ...test, excluded: ask.excluded }); await again(); }) }, "Guardar esta prueba")));
    };
    draw();
  });
  if (zones.tests.length) parts.push(zones.tests.map((test) => keptTest(state, zones, test, data, again)));
  parts.push(...[card(h("div", {}, h("h2", {}, "Preparar una prueba por zonas"), h("p", { className: "soft" }, "Elige el canal. La aplicación busca qué zonas y qué fechas miden mejor, y dice de antemano si vale la pena.")),
    h("div", { className: "fields" }, field("Canal", select(all, ask.channel, (value) => { ask.channel = value; })), field("Qué hacer", select({ apagar: "Apagarlo en unas zonas", subir_y_bajar: "Bajarlo en unas y subirlo en otras" }, ask.design, (value) => { ask.design = value; }))),
    h("details", {}, h("summary", {}, "Dejar zonas fuera de la prueba"), h("p", { className: "soft small" }, "Marca las que no quieras tocar ni usar para comparar, como la zona donde más vendes."), h("div", { className: "chips" }, zones.zones.map((item) => {
      const button = h("button", { type: "button", className: "chip light", "aria-pressed": "false", onclick: () => { const on = ask.excluded.includes(item.zone); ask.excluded = on ? ask.excluded.filter((zone) => zone !== item.zone) : [...ask.excluded, item.zone]; button.setAttribute("aria-pressed", String(!on)); } }, `${placeName(item.zone)} · ${percent(item.share)}`);
      return button;
    }))), h("div", {}, h("button", { className: "main", onclick: find }, "Buscar zonas y fechas")), out), donePart(state, zones, all, again)].map(onlyEditors));
  body.replaceChildren(...parts.flat().filter(Boolean));
}

function keptTest(state, zones, test, { currency, coin }, again) {
  const path = `${base(state)}/zones/tests/${test.id}`;
  const act = (method, end = "") => busy(async () => { await api(method, path + end); await again(); });
  const { result } = test;
  const name = zones.names[test.channel] ?? test.channel;
  const cash = (value) => money(value, currency);
  const early = zones.last < test.end;
  const shown = () => {
    const [mean, low, high] = result.roas;
    const labels = result.weekly.map((item) => day(item.fecha));
    const sure = result.change[2] < 0 || result.change[1] > 0;
    return [notice(mean === null ? "warn" : sure ? "good" : "warn", mean === null ? "La prueba no mide nada: el gasto apenas cambió" : sure ? `Cada ${coin} gastado en ${name} trae ${estimate([low, high, mean], one, " en ventas")}` : `No está claro que ${name} venda algo en esas zonas`,
      h("p", {}, `En esas zonas se vendieron ${cash(result.sales)} y sin el cambio se habrían vendido unos ${cash(result.expected)}. La diferencia es de ${estimate([result.change[1], result.change[2], result.change[0]], cash)}.`), result.notes.length ? list(result.notes) : null),
    lines({ labels, real: result.weekly.map((item) => item.ventas), low: null, high: null, extra: result.weekly.map((item) => item.ventas_esperadas), mark: result.weekly.findIndex((item) => item.prueba), format: short, name: "Ventas de las zonas de la prueba y lo que habrían vendido sin ella",
      tips: labels.map((text, i) => `${text}\nVentas: ${cash(result.weekly[i].ventas)}\nSin el cambio: ${cash(result.weekly[i].ventas_esperadas)}`) }),
    h("p", { className: "soft small" }, "Línea continua: ventas reales. Línea de puntos: lo que se habría vendido sin el cambio. La raya vertical marca el inicio.")];
  };
  return card(h("div", { className: "row spread" }, h("div", {}, h("h2", {}, `${test.design === "apagar" ? "Apagar" : "Bajar y subir"} ${name}`), h("p", { className: "soft" }, `Del ${day(test.start)} al ${day(test.end)}`)), h("button", { className: "edit", onclick: act("DELETE") }, "Quitar")),
    h("p", {}, h("span", { className: "soft" }, test.design === "apagar" ? "Apagado en: " : "A la mitad en: "), test.changed.map(placeName).join(", ")),
    result ? shown() : early ? notice("", "Esperando los datos", h("p", {}, `Cambia tú las campañas esos días: la aplicación no las toca. Cuando acabe, sube los archivos nuevos y pulsa Revisar. Hoy los datos llegan hasta el ${day(zones.last)}.`)) : h("div", { className: "edit" }, h("button", { className: "main", onclick: act("POST", "/measure") }, "Ver qué midió")),
    result && result.roas[0] !== null ? (test.used ? h("p", { className: "soft" }, "El próximo cálculo ya usará esta prueba. Falta revisar los datos y volver a calcular.") : h("div", { className: "row edit" }, h("button", { className: "main", onclick: act("POST", "/use") }, "Usarla en el próximo cálculo"), h("p", { className: "soft small" }, "Afina el dato de este canal más que cualquier otra cosa."))) : null);
}

// A test that was made without preparing it here
function donePart(state, zones, names, again) {
  const test = { channel: Object.keys(names)[0], design: "apagar", changed: [], start: "", end: "" };
  const day_ = (key_, text) => field(text, h("input", { type: "date", max: zones.last, onchange: (e) => { test[key_] = e.target.value; } }));
  return card(h("details", {}, h("summary", {}, "Ya hice una prueba por zonas y quiero medirla"), h("div", { className: "stack" },
    h("div", { className: "fields" }, field("Canal", select(names, test.channel, (value) => { test.channel = value; })), day_("start", "Primer día"), day_("end", "Último día")),
    h("p", { className: "soft small" }, "Marca las zonas donde apagaste o bajaste el canal."), h("div", { className: "chips" }, zones.zones.map((item) => {
      const button = h("button", { type: "button", className: "chip light", "aria-pressed": "false", onclick: () => { const on = test.changed.includes(item.zone); test.changed = on ? test.changed.filter((zone) => zone !== item.zone) : [...test.changed, item.zone]; button.setAttribute("aria-pressed", String(!on)); } }, placeName(item.zone));
      return button;
    })), h("div", {}, h("button", { onclick: busy(async () => {
      if (!test.changed.length || !test.start || !test.end) throw new Error("Elige las zonas y los dos días");
      await api("POST", `${base(state)}/zones/tests`, test);
      await again();
    }) }, "Guardar y medir")))));
}

export const SCREENS = { resumen: summaryPage, ventas: salesPage, canales: channelPage, presupuesto: budgetPage, pruebas: testsPage, seguimiento: trackingPage, informe: reportPage };
