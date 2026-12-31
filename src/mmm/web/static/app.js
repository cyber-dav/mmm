// Pages of the application. Text always goes in as text, never as HTML.
const view = document.getElementById("view");
const crumb = document.getElementById("crumb");
const toast = document.getElementById("toast");
const COUNTRIES = { ES: "España", CO: "Colombia", MX: "México", AR: "Argentina", CL: "Chile", PE: "Perú",
  EC: "Ecuador", US: "Estados Unidos", PT: "Portugal", FR: "Francia", IT: "Italia", DE: "Alemania",
  GB: "Reino Unido" };
const CURRENCIES = ["EUR", "USD", "COP", "MXN", "GBP", "ARS", "CLP", "PEN"];
const KINDS = { no: "No usar", fecha: "Fecha", ventas: "Ventas", gasto: "Gasto de un canal",
  promocion: "Descuento o promoción", organico: "Visitas orgánicas", busquedas: "Búsquedas de la marca", stock: "Falta de stock", control: "Otro dato que influye",
  medicion: "Impresiones o clics" };
const PLATFORMS = {
  meta_ads: ["Meta Ads", "En el administrador de anuncios: Desglose > Por tiempo > Día. Exporta en CSV."],
  google_ads: ["Google Ads", "En Campañas: Segmentar > Tiempo > Día. Descarga en CSV, con las campañas pausadas."],
};
const DATE_FORMATS = { "%d/%m/%Y": "Día/mes/año", "%m/%d/%Y": "Mes/día/año", "%d-%m-%Y": "Día-mes-año" };
let timer = 0;
let saving = Promise.resolve();

function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key in el && key !== "list") el[key] = value;
    else if (value !== undefined && value !== null && value !== false) el.setAttribute(key, value);
  }
  el.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

async function api(method, path, body) {
  const options = { method, headers: { "X-MMM": "1" } };
  if (body instanceof FormData) options.body = body;
  else if (body !== undefined) options.body = JSON.stringify(body);
  let answer;
  try { answer = await fetch(path, options); } catch {
    throw new Error("La aplicación no responde. Comprueba que su ventana sigue abierta.");
  }
  const data = await answer.json();
  if (!answer.ok) throw new Error(data.error);
  return data;
}

function complain(error) {
  toast.textContent = error.message;
  toast.hidden = false;
  clearTimeout(complain.timer);
  complain.timer = setTimeout(() => { toast.hidden = true; }, 8000);
}

const busy = (action) => async (event) => {
  const button = event.currentTarget;
  if (button.disabled !== undefined) button.disabled = true;
  try { await action(event); } catch (error) { complain(error); }
  if (button.disabled !== undefined) button.disabled = false;
};
const go = (...parts) => { location.hash = "#/" + parts.map(encodeURIComponent).join("/"); };
const base = (state) => `/api/clients/${state.form.client}`;
const select = (options, value, change, label) => h("select", { onchange: (e) => change(e.target.value), "aria-label": label },
  Object.entries(options).map(([key, text]) => h("option", { value: key, selected: key === value }, text)));
const codes = (value) => Object.fromEntries([...new Set([...CURRENCIES, value])].map((c) => [c, c]));
const field = (label, control) => h("label", {}, label, control);
const key = (slot) => h("span", { className: `key s${slot}` });
const amount = (value) => value === "" ? null : Number(value);
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", `/static/icons.svg#${name}`);
  svg.append(use);
  return svg;
}
const ICONS = { good: "check", warn: "triangle-alert", bad: "circle-alert" };
const notice = (kind, title, ...rest) => h("div", { className: `notice ${kind}`, role: "status" },
  icon(ICONS[kind] ?? "info"), h("strong", {}, title), ...rest.filter(Boolean));
const card = (...children) => h("section", { className: "card stack" }, children.flat(Infinity));
const list = (items) => h("ul", {}, items.map((item) => h("li", {}, item)));
const when = (text) => new Date(text).toLocaleString("es", { dateStyle: "long", timeStyle: "short" });

// Clients

function clientState(item) {
  if (item.job?.state === "running") return "Calculando";
  if (item.runs.length) return "Con resultados";
  return item.checked ? "Listo para calcular" : "Faltan datos";
}

const EXAMPLE = [["Meta", 1, 12, 46], ["Google", 2, 9, 58], ["YouTube", 3, 2, 24], ["TikTok", 4, 1, 17]];

function hero(demo) {
  const points = [["upload", "Sube las ventas y los informes de Meta y Google"], ["chart-line", "Mira cuánto aporta cada canal, siempre con su rango"],
    ["sliders-horizontal", "Prueba otros repartos antes de mover el dinero"]];
  return h("section", { className: "hero" },
    h("div", { className: "copy" }, h("h1", {}, "Qué vende de verdad cada canal"),
      h("ul", {}, points.map(([name, text]) => h("li", {}, icon(name), text))),
      h("div", { className: "row" }, h("a", { className: "button main", href: "#/nuevo" }, "Crear el primer cliente"), demo)),
    h("div", { className: "frame" }, h("h3", {}, "Ventas que aporta cada canal"), h("p", { className: "soft small" }, "Ejemplo inventado"),
      EXAMPLE.map(([name, slot, from, wide]) => h("div", { className: `bar s${slot}` }, name,
        h("i", { style: `--from:${from}%;--wide:${wide}%` })))));
}

async function home() {
  crumb.textContent = "";
  const clients = await api("GET", "/api/clients");
  const demo = h("button", { onclick: busy(async () => {
    const state = await api("POST", "/api/demo"); go("cliente", state.form.client, "datos");
  }) }, "Probar con una tienda inventada");
  if (!clients.length) return view.replaceChildren(hero(demo));
  view.replaceChildren(h("section", { className: "band" }, h("h1", {}, "Clientes"), demo),
    h("ul", { className: "clients" }, clients.map((c) => h("li", {},
      h("a", { href: `#/cliente/${c.client}/${c.runs.length ? "resultados" : "datos"}` },
        h("strong", {}, c.name), h("span", { className: "soft state" }, clientState(c)), icon("arrow-right"))))));
}

function newClient() {
  crumb.textContent = "Nuevo cliente";
  const data = { name: "", country: "ES", currency: "EUR" };
  const form = h("form", { onsubmit: async (event) => {
    event.preventDefault();
    try {
      const state = await api("POST", "/api/clients", data);
      go("cliente", state.form.client, "datos");
    } catch (error) { complain(error); }
  } },
  h("div", { className: "fields" },
    field("Nombre del cliente", h("input", { required: true, maxLength: 80, oninput: (e) => { data.name = e.target.value; } })),
    field("País donde vende", select(COUNTRIES, data.country, (v) => { data.country = v; })),
    field("Moneda de sus ventas", select(codes("EUR"), data.currency, (v) => { data.currency = v; }))),
  h("p", { className: "soft small" }, "El país sirve para tener en cuenta los festivos."),
  h("div", {}, h("button", { className: "main" }, "Crear cliente")));
  form.className = "card stack";
  view.replaceChildren(h("h1", {}, "Nuevo cliente"), h("div", { className: "sections" }, form));
  form.querySelector("input").focus();
}

// Pages of a client

async function client(id, tab, extra) {
  const state = await api("GET", `/api/clients/${encodeURIComponent(id)}`);
  crumb.textContent = state.form.name;
  const tabs = { datos: ["file-text", "Datos"], calculo: ["play", "Cálculo"], resultados: ["chart-line", "Resultados"], presupuesto: ["sliders-horizontal", "Presupuesto"] };
  const finished = { datos: state.checked, calculo: state.runs.length > 0 };
  const closed = { resultados: !state.runs.length, presupuesto: !state.runs.length };
  const body = h("div", { className: "sections" });
  view.replaceChildren(h("h1", {}, state.form.name),
    h("nav", { className: "tabs" }, Object.entries(tabs).map(([key, [name, text]]) => h("a", {
      href: closed[key] ? undefined : `#/cliente/${id}/${key}`, "aria-current": key === tab ? "page" : null,
      "aria-disabled": closed[key] ? "true" : null }, icon(finished[key] ? "check" : name), text))), h("div", { className: "wash" }), body);
  const pages = { datos: dataPage, calculo: jobPage, resultados: reportPage, presupuesto: budgetPage };
  await (pages[closed[tab] ? "calculo" : tab] ?? dataPage)(state, body, extra);
}

// Data

function save(state) {
  saving = saving.then(() => api("PUT", base(state), state.form)).catch(complain);
  return saving;
}

function picker(state, kind, current, words, accept, done) {
  const send = async (file) => {
    if (!file) return;
    const data = new FormData();
    data.append("file", file);
    try {
      await saving;
      const fresh = await api("POST", `${base(state)}/files/${kind}`, data);
      Object.assign(state, fresh);
      done();
    } catch (error) { complain(error); }
  };
  const input = h("input", { type: "file", accept, onchange: () => send(input.files[0]) });
  const box = h("div", { className: `drop ${current ? "full" : ""}`,
    ondragover: (e) => { e.preventDefault(); box.classList.add("over"); },
    ondragleave: () => box.classList.remove("over"),
    ondrop: (e) => { e.preventDefault(); box.classList.remove("over"); send(e.dataTransfer.files[0]); } },
  h("span", {}, icon(current ? "file-text" : "upload"), current ?? words), input,
  h("button", { type: "button", onclick: () => input.click() }, current ? "Cambiar archivo" : "Elegir archivo"));
  return box;
}

function reading(state, item, draw) {
  const set = (key) => (value) => { item[key] = value || null; save(state); };
  return h("details", { open: Boolean(item.decimal || item.date_format) },
    h("summary", {}, "Si los números o las fechas no se entienden"),
    h("div", { className: "fields" },
      field("Los decimales van con", select({ "": "Detectar solo", ",": "Coma: 1.234,56", ".": "Punto: 1,234.56" }, item.decimal ?? "", set("decimal"))),
      field("Las fechas van como", select({ "": "Detectar solo", ...DATE_FORMATS }, item.date_format ?? "", set("date_format")))));
}

function salesPart(state, draw) {
  const sales = state.form.sales;
  const out = [h("h2", {}, "Ventas de la tienda"),
    h("p", { className: "soft" }, "Una fila por día, con las ventas totales de la tienda y no las que dice cada plataforma. Lo ideal son dos años o más. Puede incluir el gasto de otros canales y las promociones."),
    picker(state, "sales", sales?.original, "Arrastra aquí el archivo CSV de ventas", ".csv,.txt", draw)];
  if (!sales) return card(out);
  const rows = sales.columns.map((role) => {
    const name = h("input", { value: role.name, placeholder: role.kind === "gasto" ? "Canal, por ejemplo TikTok" : "Nombre",
      "aria-label": `Nombre de ${role.column}`, hidden: !["gasto", "control"].includes(role.kind),
      onchange: (e) => { role.name = e.target.value; save(state); } });
    return h("tr", {}, h("td", {}, role.column), h("td", { className: "soft" }, sales.samples[role.column] ?? ""),
      h("td", {}, select(KINDS, role.kind, (value) => {
        role.kind = value;
        name.hidden = !["gasto", "control"].includes(value);
        save(state);
      }, `Qué es ${role.column}`)), h("td", {}, name));
  });
  out.push(h("h3", {}, "Qué contiene cada columna"),
    h("p", { className: "soft small" }, "Lo hemos rellenado con lo que parece. Corrígelo si hace falta."),
    h("details", {}, h("summary", {}, "Dos columnas opcionales que ayudan a acertar"),
      h("p", { className: "soft small" }, "Búsquedas de la marca: cuánta gente busca la tienda por su nombre. Sirve el índice semanal de Google Trends, repetido en cada día de la semana. Con ellas, el informe mide Google aparte para no darle ventas que habrían llegado igual."),
      h("p", { className: "soft small" }, "Falta de stock: qué parte del catálogo estaba agotada. Escribe 0,2 si faltaba el 20 %. Así una bajada por falta de producto no se achaca a la publicidad.")),
    h("div", { className: "scroll" }, h("table", {}, h("thead", {}, h("tr", {},
      ["Columna", "Primer valor", "Qué es", ""].map((t) => h("th", {}, t)))), h("tbody", {}, rows))),
    reading(state, sales));
  return card(out);
}

function sourcePart(state, platform, draw) {
  const [title, how] = PLATFORMS[platform];
  const source = state.form.sources[platform];
  const out = [h("h2", {}, title), h("p", { className: "soft" }, how),
    picker(state, platform, source?.original, `Arrastra aquí el informe de ${title}. Es opcional.`, ".csv,.txt", draw)];
  if (!source) return card(out);
  const foreign = (source.account_currency ?? state.form.currency) !== state.form.currency;
  out.push(h("div", { className: "fields" }, field("Moneda de la cuenta de anuncios",
    select(codes(source.account_currency ?? state.form.currency), source.account_currency ?? state.form.currency, (value) => {
      source.account_currency = value; save(state); draw();
    }))));
  if (foreign) {
    out.push(h("p", {}, `La tienda vende en ${state.form.currency}, así que hay que convertir el gasto. Es mejor un archivo con el cambio de cada día, con las columnas fecha y cambio.`),
      picker(state, `rate-${platform}`, source.exchange_rate_original, "Arrastra aquí el archivo CSV del cambio", ".csv", draw),
      source.exchange_rate_file ? null : h("div", { className: "fields" },
        field(`O un cambio fijo: cuántos ${state.form.currency} vale 1 ${source.account_currency}`,
          h("input", { type: "number", min: 0, step: "any", value: source.exchange_rate ?? "",
            onchange: (e) => { source.exchange_rate = amount(e.target.value); save(state); } }))));
  }
  const suggested = platform === "google_ads" && !source.rules.length ? state.suggested : [];
  const rules = source.rules.map((rule, i) => h("div", { className: "fields" },
    field("Si el nombre de la campaña contiene", h("input", { value: rule.contains, onchange: (e) => { rule.contains = e.target.value; save(state); } })),
    field("cuenta como el canal", h("input", { value: rule.name, placeholder: "YouTube", onchange: (e) => { rule.name = e.target.value; save(state); } })),
    h("button", { type: "button", onclick: () => { source.rules.splice(i, 1); save(state); draw(); } }, "Quitar")));
  out.push(h("details", { open: source.rules.length > 0 || suggested.length > 0 }, h("summary", {}, "Separar campañas en otro canal"),
    h("p", { className: "soft small" }, platform === "google_ads"
      ? "Sirve para medir aparte los anuncios a quien ya busca la tienda (Google de marca), los de quien busca el producto (Google genérico) y YouTube. Cuenta la primera regla que coincide. Si separas la marca, lo que no cumpla ninguna regla es Google genérico."
      : "Cuenta la primera regla que coincide."),
    suggested.length ? h("div", {}, h("button", { type: "button", onclick: () => { source.rules.push(...suggested.map((r) => ({ ...r }))); save(state); draw(); } },
      `Separar por el nombre: ${[...new Set(suggested.map((r) => r.name))].join(", ")}`)) : null,
    rules, h("button", { type: "button", onclick: () => { source.rules.push({ contains: "", name: "" }); draw(); } }, "Añadir regla"),
    source.campaigns.length ? h("p", { className: "soft small" }, `Campañas del archivo: ${source.campaigns.slice(0, 30).join(" · ")}${source.campaigns.length > 30 ? "…" : ""}`) : null),
  h("label", { className: "check" }, h("input", { type: "checkbox", checked: source.partial,
    onchange: (e) => { source.partial = e.target.checked; save(state); } }), "He dejado campañas fuera a propósito"),
  reading(state, source),
  h("button", { className: "link", type: "button", onclick: async () => { delete state.form.sources[platform]; await save(state); draw(); } }, `Quitar el informe de ${title}`));
  return card(out);
}

function datesPart(state, draw) {
  const dates = state.form.commercial_dates;
  const change = (action) => () => { action(); save(state); draw(); };
  const day = (period, key, label) => field(label, h("input", { type: "date", value: period[key] ?? "",
    onchange: (e) => { period[key] = e.target.value || null; save(state); } }));
  return card(h("h2", {}, "Fechas fuertes de la tienda"),
    h("p", { className: "soft" }, "Días en que la tienda vende más por su cuenta, como el Día de la Madre o su aniversario. Sin ellas, esas ventas se achacarían a la publicidad. Los festivos, Black Friday y Navidad ya se tienen en cuenta."),
    dates.map((date, i) => h("div", { className: "date stack" },
      h("div", { className: "fields" }, field("Nombre", h("input", { value: date.name, placeholder: "Día de la Madre", onchange: (e) => { date.name = e.target.value; save(state); } })),
        h("div", {}, h("button", { type: "button", onclick: change(() => dates.splice(i, 1)) }, "Quitar fecha"))),
      date.periods.map((period, j) => h("div", { className: "fields" }, day(period, "start", "Primer día"), day(period, "end", "Último día"),
        h("div", {}, date.periods.length > 1 ? h("button", { type: "button", onclick: change(() => date.periods.splice(j, 1)) }, "Quitar año") : null))),
      h("div", {}, h("button", { type: "button", onclick: change(() => date.periods.push({ start: null, end: null })) }, "Añadir otro año")))),
    dates.length ? h("p", { className: "soft small" }, "Pon los días de cada año del histórico, con los días previos de compra.") : null,
    h("div", {}, h("button", { type: "button", onclick: change(() => dates.push({ name: "", periods: [{ start: null, end: null }] })) }, "Añadir fecha")));
}

function clientPart(state, draw) {
  const { form } = state;
  return card(h("h2", {}, "Cliente e informe"), h("p", { className: "soft" }, "El color y el logo aparecen en el informe que descargas."),
    h("div", { className: "fields" },
      field("Nombre", h("input", { value: form.name, required: true, onchange: (e) => { form.name = e.target.value; save(state); } })),
      field("País donde vende", select({ ...COUNTRIES, [form.country]: COUNTRIES[form.country] ?? form.country }, form.country, (v) => { form.country = v; save(state); })),
      field("Moneda de sus ventas", select(codes(form.currency), form.currency, (v) => { form.currency = v; save(state); draw(); })),
      field("Analizar por", select({ weekly: "Semanas (recomendado)", daily: "Días" }, form.frequency, (v) => { form.frequency = v; save(state); })),
      field("Color del informe", h("input", { type: "color", value: form.color, onchange: (e) => { form.color = e.target.value; save(state); } }))),
    picker(state, "logo", state.has_logo ? "Logo guardado" : null, "Logo del cliente, en PNG o JPG. Es opcional.", ".png,.jpg,.jpeg", draw));
}

async function dataPage(state, body) {
  const result = h("div", { className: "stack" });
  const draw = () => {
    result.replaceChildren();
    body.replaceChildren(salesPart(state, draw),
      h("div", { className: "pair" }, sourcePart(state, "meta_ads", draw), sourcePart(state, "google_ads", draw)), datesPart(state, draw), clientPart(state, draw),
      card(h("div", { className: "row spread" }, h("div", {}, h("h2", {}, "Revisar los datos"),
        h("p", { className: "soft" }, "Comprueba que los archivos se leen bien y avisa de lo que falta. Nunca cambia los originales.")),
      h("button", { className: "main", disabled: !state.form.sales, onclick: busy(check) }, "Revisar datos"))), result);
  };
  const check = async () => {
    await saving;
    result.replaceChildren(h("p", {}, "Leyendo los archivos…"));
    try { showCheck(state, result, await api("POST", `${base(state)}/check`)); } catch (error) {
      result.replaceChildren(notice("bad", "No se han podido leer los datos", h("p", {}, error.message)));
    }
    result.scrollIntoView({ behavior: "smooth", block: "nearest" });
  };
  draw();
  if (state.checked) {
    try { showCheck(state, result, await api("POST", `${base(state)}/check`)); } catch (error) { complain(error); }
  }
}

function showCheck(state, result, found) {
  const errors = found.issues.filter((i) => i.level === "error").map((i) => i.message);
  const warnings = found.issues.filter((i) => i.level !== "error").map((i) => i.message);
  const blocked = found.issues.some((i) => i.blocks);
  const unit = state.form.frequency === "weekly" ? "semanas" : "días";
  const charts = h("div", { className: "charts" }, found.charts.map((c) => {
    const figure = h("figure", { className: "card" }, h("figcaption", {}, c.title, h("span", {}, `${c.total} en total`)));
    figure.insertAdjacentHTML("beforeend", c.svg); // drawn by the server from numbers and escaped names
    return figure;
  }));
  result.replaceChildren(...[
    errors.length ? notice("bad", "Hay que corregir esto antes de seguir", list(errors)) : null,
    found.ok ? notice("good", "Los datos se leen bien", h("p", {}, `${found.rows} ${unit}, del ${found.first} al ${found.last}. Mira si las cifras coinciden con las que conoces.`)) : null,
    warnings.length ? notice("warn", blocked ? "Se puede calcular, pero no recomendará presupuesto" : "Ten en cuenta", list(warnings)) : null,
    charts,
    found.ok ? h("div", {}, h("a", { className: "button main", href: `#/cliente/${state.form.client}/calculo` }, "Continuar al cálculo", icon("arrow-right"))) : null,
  ].filter(Boolean));
}

// Calculation

async function jobPage(state, body) {
  const { job } = state;
  if (job?.state === "running") {
    const left = h("p", { className: "soft" });
    const fill = h("i");
    const bar = h("div", { className: "progress", role: "progressbar", "aria-label": "Avance del cálculo", "aria-valuemin": 0, "aria-valuemax": 100 }, fill);
    const stages = job.quick ? ["Calcular cuánto aporta cada canal", "Crear el informe"]
      : ["Calcular cuánto aporta cada canal", "Comprobar si predice bien", "Probar con otros supuestos", "Crear el informe"];
    const marks = { Calculando: 0, Comprobando: 1, Probando: 2, Creando: stages.length - 1 };
    const steps = h("ol", { className: "steps", "aria-live": "polite" });
    let shown = -1;
    const stop = h("button", { onclick: busy(async () => { await api("DELETE", `${base(state)}/job`); stop.textContent = "Parando…"; }) }, "Parar");
    body.replaceChildren(card(h("h2", {}, "Calculando"), bar, left, steps,
      h("p", { className: "soft small", style: "margin:0" }, "Puedes seguir usando el ordenador, aunque irá más lento. No cierres la ventana de la aplicación ni apagues el equipo."),
      h("div", {}, stop)));
    const paint = (now) => {
      const part = now.done / now.total;
      fill.style.transform = `scaleX(${part})`;
      bar.classList.toggle("waiting", part < 1);
      bar.setAttribute("aria-valuenow", Math.round(100 * part));
      const stage = marks[now.step.split(" ")[0]] ?? 0;
      if (stage !== shown) {
        shown = stage;
        steps.replaceChildren(...stages.map((text, i) => h("li", { className: i < stage ? "done" : i === stage ? "now" : "" }, i < stage ? icon("check") : h("b"), text)));
      }
      const minutes = Math.floor((Date.now() / 1000 - now.started) / 60);
      left.textContent = `${now.total > 1 ? `Parte ${Math.min(now.done + 1, now.total)} de ${now.total}. ` : ""}Lleva ${minutes ? `${minutes} min` : "menos de un minuto"}.`;
    };
    paint(job);
    const here = location.hash;
    const poll = async () => {
      if (location.hash !== here) return;
      try {
        const fresh = await api("GET", base(state));
        if (location.hash !== here) return;
        if (fresh.job.state === "done") return go("cliente", state.form.client, "resultados");
        if (fresh.job.state !== "running") return jobPage(fresh, body);
        paint(fresh.job);
      } catch (error) { complain(error); }
      timer = setTimeout(poll, 2000);
    };
    timer = setTimeout(poll, 2000);
    return;
  }
  const start = (quick) => busy(async () => {
    await api("POST", `${base(state)}/job`, { quick });
    await jobPage(await api("GET", base(state)), body);
  });
  body.replaceChildren(...[
    job?.state === "failed" ? notice("bad", "El último cálculo no terminó", h("p", {}, job.error)) : null,
    job?.state === "cancelled" ? notice("", "Cálculo parado") : null,
    state.checked ? null : notice("warn", "Antes hay que revisar los datos", h("p", {}, "Han cambiado o todavía no se han revisado."),
      h("a", { className: "button", href: `#/cliente/${state.form.client}/datos` }, "Ir a los datos")),
    card(
    h("h2", {}, "Calcular cuánto aporta cada canal"),
    h("p", {}, "Primero calcula el resultado y después lo pone a prueba: predice semanas que no ha visto y repite el cálculo con otros supuestos."),
    h("div", { className: "row" },
      h("button", { className: "main", disabled: !state.checked, onclick: start(false) }, "Calcular"),
      h("button", { disabled: !state.checked, onclick: start(true) }, "Prueba rápida")),
    h("p", { className: "soft small" }, "El cálculo completo suele tardar entre 10 y 30 minutos. La prueba rápida tarda uno o dos, pero su resultado no sirve para decidir. Si hay búsquedas de la marca, se añade un segundo cálculo para Google y tarda algo más.")),
  ].filter(Boolean));
}

// Results

function runPicker(state, run, tab) {
  if (state.runs.length < 2) return h("span", { className: "soft" }, `Análisis del ${when(run.created)}${run.draft ? ", prueba rápida" : ""}`);
  const options = Object.fromEntries(state.runs.map((r) => [r.id, when(r.created) + (r.draft ? " (prueba rápida)" : "")]));
  return field("Análisis", select(options, run.id, (id) => go("cliente", state.form.client, tab, id)));
}
const chosen = (state, id) => state.runs.find((r) => r.id === id) ?? state.runs.find((r) => !r.draft) ?? state.runs[0];

async function reportPage(state, body, id) {
  const run = chosen(state, id);
  const url = `${base(state)}/runs/${run.id}/report`;
  const frame = h("iframe", { src: url, title: "Informe", onload: () => {
    if (!frame.contentDocument) return; // the online demo, which measures it another way
    const fit = () => { frame.style.height = `${frame.contentDocument.documentElement.offsetHeight + 4}px`; };
    fit();
    new ResizeObserver(fit).observe(frame.contentDocument.body);
  } });
  body.replaceChildren(h("div", { className: "row spread" }, runPicker(state, run, "resultados"),
    h("a", { className: "button", href: `${url}?download=1` }, icon("download"), "Descargar informe")), frame);
}

function bars(data, label) {
  const top = Math.max(...data.channels.flatMap((c) => c.amounts), 1);
  return h("div", { className: "plan", role: "img", "aria-label": `Gasto habitual y ${label.toLowerCase()} de cada canal; las cifras están en la tabla` },
    h("p", { className: "soft small" }, `Barra gris: gasto habitual. Barra de color: ${label.toLowerCase()}.`),
    data.channels.map((c) => h("div", { className: `s${c.slot}` }, c.name, h("span", {},
      h("i", { className: "was", style: `--size:${c.amounts[0] / top}` }, c.before), h("i", { style: `--size:${c.amounts[1] / top}` }, c.after)))));
}

function showPlan(target, data, unit, own) {
  if (data.verdict === "bloqueado") {
    target.replaceChildren(notice("bad", "Este análisis no permite recomendar un reparto", list(data.reasons)));
    return;
  }
  const good = data.verdict === "recomendado";
  const worse = data.verdict === "desaconsejado";
  const title = worse ? `Vendería menos: el cambio sería de ${data.low} a ${data.high} por ${unit}` : good ? `Vendería más: entre ${data.low} y ${data.high} por ${unit}, según el modelo` : "No concluyente: no está claro que venda más";
  target.replaceChildren(notice(good ? "good" : worse ? "bad" : "warn", title,
    worse ? null : h("p", {}, good ? `Probabilidad de vender más: ${data.probability}. Pruébalo poco a poco y mira si las ventas responden.` : `El cambio estaría entre ${data.low} y ${data.high} por ${unit}.`),
    data.reasons.length ? list(data.reasons) : null),
  bars(data, own ? "Tu plan" : "Propuesto"),
  h("div", { className: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Canal"),
    ["Gasto habitual", own ? "Tu plan" : "Reparto propuesto", "Cambio en ventas"].map((t) => h("th", { className: "n" }, t)))),
  h("tbody", {}, data.channels.map((c) => h("tr", {}, h("td", {}, key(c.slot), c.name), h("td", { className: "n" }, c.before),
    h("td", { className: "n" }, c.after), h("td", { className: "n" }, `${c.low} a ${c.high}`)))))),
  own ? "" : h("p", { className: "soft small" }, "Este reparto ya aparece en el informe. Busca más ventas, no más beneficio."));
}

async function budgetPage(state, body, id) {
  const run = chosen(state, id);
  const path = `${base(state)}/runs/${run.id}`;
  body.replaceChildren(h("p", {}, "Abriendo el análisis…"));
  const data = await api("GET", `${path}/budget`);
  const head = h("div", {}, runPicker(state, run, "presupuesto"));
  if (data.blockers.length) {
    body.replaceChildren(head, notice("bad", "Este análisis no permite recomendar un reparto", list(data.blockers)));
    return;
  }
  const { currency, unit } = data;
  const number = (value, change, label) => h("input", { type: "number", min: 0, step: "any", value, "aria-label": label, oninput: (e) => change(amount(e.target.value)) });
  const limits = Object.fromEntries(data.channels.map((c) => [c.channel, [null, null]]));
  const plan = Object.fromEntries(data.channels.map((c) => [c.channel, c.usual]));
  let budget = data.channels.reduce((sum, c) => sum + c.usual, 0);
  const found = h("div", { className: "stack" });
  const tried = h("div", { className: "stack" });
  const table = (titles, cells) => h("div", { className: "scroll" }, h("table", {},
    h("thead", {}, h("tr", {}, titles.map((t, i) => h("th", { className: i ? "n" : "" }, t)))),
    h("tbody", {}, data.channels.map((c) => h("tr", {}, h("td", {}, c.name), cells(c).map((cell) => h("td", { className: "n" }, cell)))))));
  const format = (value) => `${value.toLocaleString("es", { useGrouping: "always" })} ${currency}`;
  body.replaceChildren(head, card(h("h2", {}, "Buscar el mejor reparto"),
    h("p", { className: "soft" }, `Reparte un presupuesto por ${unit} para vender más. Si no pones límites, cada canal se mueve como mucho la mitad arriba o abajo.`),
    h("div", { className: "fields" }, field(`Presupuesto por ${unit}, en ${currency}`, number(budget, (v) => { budget = v; }))),
    h("details", {}, h("summary", {}, "Poner límites a un canal"), table(["Canal", "Gasto habitual", "Mínimo", "Máximo"], (c) => [format(c.usual),
      number("", (v) => { limits[c.channel][0] = v; }, `Mínimo de ${c.name}`), number("", (v) => { limits[c.channel][1] = v; }, `Máximo de ${c.name}`)])),
    h("div", {}, h("button", { className: "main", onclick: busy(async () => showPlan(found, await api("POST", `${path}/budget`, { budget, limits }), unit, false)) }, "Buscar reparto")), found),
    card(h("h2", {}, "Probar tu propio plan"),
    h("p", { className: "soft" }, `Cambia el gasto por ${unit} de cada canal y mira qué pasaría. No se guarda en el informe.`),
    table(["Canal", "Gasto habitual", "Mayor gasto visto", "Tu plan"], (c) => [format(c.usual), format(c.highest),
      number(c.usual, (v) => { plan[c.channel] = v; }, `Gasto en ${c.name}`)]),
    h("div", {}, h("button", { onclick: busy(async () => showPlan(tried, await api("POST", `${path}/what-if`, { plan }), unit, true)) }, "Ver qué pasaría")), tried));
}

// Navigation and tooltips

async function route() {
  clearTimeout(timer);
  toast.hidden = true;
  const [page, id, tab, extra] = location.hash.slice(2).split("/").map(decodeURIComponent);
  try {
    await saving;
    if (page === "nuevo") newClient();
    else if (page === "cliente" && id) await client(id, tab ?? "datos", extra);
    else await home();
  } catch (error) {
    view.replaceChildren(notice("bad", "No se ha podido abrir", h("p", {}, error.message)), h("p", {}, h("a", { className: "button", href: "#/" }, "Volver a clientes")));
  }
}

const tip = document.getElementById("tip");
document.addEventListener("pointermove", (event) => {
  const text = event.target.dataset?.tip;
  tip.hidden = !text;
  if (!text) return;
  tip.textContent = text;
  const box = tip.getBoundingClientRect();
  tip.style.left = `${Math.min(event.clientX + 12, innerWidth - box.width - 8)}px`;
  tip.style.top = `${Math.max(event.clientY - box.height - 12, 8)}px`;
});
addEventListener("hashchange", route);
route();
