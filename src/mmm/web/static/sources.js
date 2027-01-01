// More files that make the result better, and the connection with the platforms.
import { FREE_FILES, h, api, complain, busy, base, select, field, icon, notice, card, list, when } from "./core.js";
import { picker, save, PLATFORMS } from "./app.js";
import { guide, guideBox } from "./guides.js";

const MORE = {
  regions: ["Ventas por zona", "Hace falta para probar un canal en unas zonas y no en otras. Es lo que más afina el resultado."],
  region_spend: ["Gasto por zona de otros canales", "Para los canales sin informe propio, como TikTok."],
  customers: ["Clientes nuevos y los que repiten", "Muestra cuánto se vende a gente que compra por primera vez. Así no parece malo un canal que trae clientes nuevos."],
  profit: ["Coste y beneficio", "Calcula el margen real de cada semana, en lugar de usar uno fijo. Solo sirve si la tienda ha rellenado el coste de los productos."],
  sales_channels: ["Ventas por canal de venta", "Separa la web, la tienda física y otros sitios donde se vende."],
  emails: ["Email: campañas", "Cuenta los envíos que decidís vosotros, para que los anuncios no se lleven el mérito de un correo. El cálculo ya los tiene en cuenta."],
  email_flows: ["Email: automáticos", "Carrito abandonado, bienvenida y parecidos. De momento se guardan para comparar y no cambian el resultado: salen porque alguien ya visitó la tienda."],
  search: ["Google Search Console: todo", "Búsquedas en las que la tienda salió gratis en Google. De momento se guardan y no cambian el resultado."],
  search_brand: ["Google Search Console: solo la marca", "Separa a quien ya buscaba la tienda por su nombre de quien la descubre. De momento no cambia el resultado."],
  trends: ["Búsquedas de la marca", "Ayuda a medir los anuncios de Google con el nombre de la tienda."],
};
const ZONE_SPEND = {
  meta_ads: "Con las mismas fechas y columnas que el informe normal, añade al desglose por día el desglose por región. Si el Administrador de anuncios solo deja elegir uno, créalo en Informes de anuncios, con Día, Región y Nombre de la campaña en las filas. No se suma al gasto normal. Pasos sin probar.",
  google_ads: "En Campañas > Estadísticas e informes > Editor de informes, crea una tabla con Día, Campaña y Región (ubicación del usuario) en las filas, y Coste y Código de moneda como métricas. Descárgala en CSV. No se suma al gasto normal. Pasos sin probar.",
};
const FILES = ".csv,.txt,.xlsx";
const accepted = (kind) => (kind.startsWith("search") ? `${FILES},.zip` : FILES); // Search Console gives a ZIP

// One folding box for each file.
function boxes(state, kinds, draw) {
  const { extras } = state.form;
  return kinds.map((kind) => {
    const [title, why] = MORE[kind];
    const extra = extras[kind];
    const box = h("details", { open: state.more === kind }, h("summary", {}, extra ? icon("check") : icon("plus"), title), h("div", { className: "stack" }, h("p", { className: "soft small" }, why),
      picker(state, `extra-${kind}`, extra?.original, kind.startsWith("search") ? "Arrastra aquí el archivo, en ZIP, CSV o Excel" : "Arrastra aquí el archivo, en CSV o Excel", accepted(kind), () => { state.more = kind; draw(); }),
      extra ? columns(state, kind, extra, draw) : null,
      extra ? guideBox(kind, false) : guide(kind)));
    box.addEventListener("toggle", (event) => { if (event.target === box && box.open) state.more = kind; });
    return box;
  });
}

const chosenFree = (form) => Object.keys(FREE_FILES).filter((name) => form.channels.includes(name)).flatMap((name) => FREE_FILES[name]);

// Email and free searches, when the client uses them.
export function freePart(state, draw) {
  const kinds = chosenFree(state.form);
  if (!kinds.length) return null;
  return card(h("div", {}, h("h2", {}, "Canales sin pagar anuncios"), h("p", { className: "soft" }, "No tienen gasto, así que no llevan ROAS ni presupuesto. Basta con un archivo de cada canal, pero con los dos se entiende mejor.")), h("div", { className: "folds" }, boxes(state, kinds, draw)));
}

export function morePart(state, draw) {
  const ready = Object.keys(state.form.extras).length;
  const parts = boxes(state, Object.keys(MORE).filter((kind) => !chosenFree(state.form).includes(kind)), draw);
  const zones = Object.entries(state.form.sources).filter(([platform]) => PLATFORMS[platform]).map(([platform, source]) => h("div", { className: "stack" }, h("p", {}, `Gasto por zona en ${PLATFORMS[platform]}`), h("p", { className: "soft small" }, ZONE_SPEND[platform]),
    source.regions.map((part, i) => h("p", {}, part.original, " ", h("button", { className: "link", type: "button", onclick: () => { source.regions.splice(i, 1); save(state); draw(); } }, "Quitar"))),
    picker(state, `regions-${platform}`, null, "Arrastra aquí el informe por región", FILES, draw)));
  return card(h("div", {}, h("h2", {}, "Datos que ayudan a acertar más"), h("p", { className: "soft" }, `Todos son opcionales.${ready ? ` Has añadido ${ready}.` : ""} Los dos primeros sirven para preparar pruebas y afinar los consejos.`)), h("div", { className: "folds" }, parts, zones.length ? h("details", {}, h("summary", {}, icon("plus"), "Gasto por zona de Meta y Google"), h("div", { className: "pair" }, zones)) : null));
}

function columns(state, kind, extra, draw) {
  const roles = { "": "No usar", ...state.extra_kinds[kind] };
  const used = extra.columns.filter((column) => column.role);
  const drop = async () => { delete state.form.extras[kind]; await save(state); draw(); };
  return h("div", { className: "stack" }, h("p", {}, used.length ? `Hemos reconocido: ${used.map((column) => roles[column.role].toLowerCase()).join(", ")}.` : "No hemos reconocido las columnas. Dinos qué es cada una."),
    h("details", { open: !used.length }, h("summary", {}, "Ver o corregir las columnas"), h("div", { className: "scroll" }, h("table", {}, h("tbody", {}, extra.columns.map((column) => h("tr", {}, h("td", {}, column.column), h("td", { className: "soft" }, extra.samples[column.column] ?? ""), h("td", {}, select(roles, column.role, (value) => { column.role = value; save(state); }, `Qué es ${column.column}`)))))))),
    extra.more.map((part, i) => h("p", {}, part.original, " ", h("button", { className: "link", type: "button", onclick: () => { extra.more.splice(i, 1); save(state); draw(); } }, "Quitar"))),
    kind === "trends" ? null : picker(state, `part-${kind}`, null, "¿Vino en varias partes? Añade otra", accepted(kind), draw), h("div", {}, h("button", { className: "link", type: "button", onclick: drop }, "Quitar este archivo")));
}

// Connections. Hidden for now: see CONNECTIONS in app.js. Keys are kept in this computer and never come back to the page.
const SERVICES = {
  shopify: ["Shopify", "Permiso solo de lectura.", { shop: "Dirección de la tienda, como mitienda.myshopify.com", client_id: "Client ID de la aplicación", client_secret: "Client secret" }],
  google_ads: ["Google Ads", "La herramienta solo consulta y no cambia campañas, aunque el permiso que da Google también lo permitiría.", { client_id: "Client ID", client_secret: "Client secret" }],
  meta_ads: ["Meta Ads", "Permiso solo de lectura.", { token: "Clave de acceso (token) del usuario del sistema" }],
};

export function connectPart(state, draw) {
  const body = h("div", { className: "stack" });
  const box = h("details", {}, h("summary", {}, "Conectar las cuentas en lugar de subir archivos"), body);
  let loaded = false;
  box.addEventListener("toggle", (event) => { if (event.target === box && box.open && !loaded) { loaded = true; show().catch(complain); } });
  const path = `${base(state)}/connections`;
  const show = async (now = null) => {
    const status = now ?? await api("GET", path);
    if (!box.isConnected && loaded && now) return;
    const connected = Object.keys(SERVICES).filter((name) => status[name]?.connected);
    body.replaceChildren(...[notice("warn", "Sin probar con cuentas reales", h("p", {}, "Esta parte solo se ha probado con respuestas simuladas. Hasta comprobarla con una cuenta de verdad, compara lo que descargue con el informe de la plataforma.")),
      h("div", { className: "folds" }, Object.entries(SERVICES).map(([name, service]) => servicePart(path, name, service, status[name] ?? {}, show))),
      connected.length ? h("div", { className: "row" }, h("button", { className: "main", disabled: status.running, onclick: busy(async () => { await wait(await api("POST", `${path}/refresh`)); }) }, status.running ? "Descargando…" : "Traer los datos ahora"), h("p", { className: "soft small" }, "Después hay que volver a revisar los datos.")) : null].filter(Boolean));
  };
  const wait = async (status) => {
    await show(status);
    if (!status.running || !box.isConnected) return;
    setTimeout(async () => { try { const next = await api("GET", path); if (next.running) await wait(next); else { Object.assign(state, await api("GET", base(state))); draw(); } } catch (error) { complain(error); } }, 3000);
  };
  return card(box);
}

function servicePart(path, name, [title, permission, keys], status, show) {
  const values = {};
  const send = busy(async () => show(await api("POST", `${path}/${name}/keys`, name === "shopify" ? { own: true, ...values } : values)));
  const put = (change) => busy(async () => show(await api("PUT", `${path}/${name}`, change)))({ currentTarget: {} });
  const accounts = h("div", {});
  const choose = busy(async () => {
    const found = await api("GET", `${path}/${name}/accounts`);
    accounts.replaceChildren(found.length ? field("Cuenta de anuncios de este cliente", select({ "": "Elige una", ...Object.fromEntries(found.map((item) => [item.id, `${item.name} (${item.currency})`])) }, status.account ?? "", (account) => put({ account }))) : notice("warn", "No hay cuentas con acceso"));
  });
  const login = busy(async () => { location.assign((await api("POST", `${path}/${name}/login`)).address); });
  return h("details", {}, h("summary", {}, icon(status.connected ? "check" : "plus"), title, h("span", { className: "soft" }, status.connected ? "Conectado" : status.has_keys ? "Falta dar permiso o elegir cuenta" : "Sin conectar")), h("div", { className: "stack" }, h("p", { className: "soft small" }, permission),
    status.problem ? notice("bad", "Hay un problema", h("p", {}, status.problem)) : null, status.messages?.length ? list(status.messages) : null, status.last ? h("p", { className: "soft small" }, `Última descarga: ${when(status.last)}`) : null,
    status.has_keys ? null : [h("div", { className: "fields" }, Object.entries(keys).map(([key_, text]) => field(text, h("input", { type: key_.includes("secret") || key_ === "token" ? "password" : "text", autocomplete: "off", onchange: (event) => { values[key_] = event.target.value.trim(); } })))), h("div", {}, h("button", { onclick: send }, "Guardar claves"))],
    status.has_keys ? h("div", { className: "row" }, name === "meta_ads" ? null : h("button", { onclick: login }, status.allowed ? "Volver a dar permiso" : `Entrar en ${title}`), name === "shopify" ? null : h("button", { onclick: choose }, "Elegir cuenta"),
      h("button", { onclick: busy(async () => show(await api("DELETE", `${path}/${name}`, { forget: true }))) }, "Desconectar y borrar claves")) : null, accounts,
    status.connected ? [h("div", { className: "fields" }, field("Traer datos desde", h("input", { type: "date", value: status.start ?? "", onchange: (event) => put({ start: event.target.value }) }))),
      h("label", { className: "check" }, h("input", { type: "checkbox", checked: Boolean(status.regions), onchange: (event) => put({ regions: event.target.checked }) }), "Traer también los datos por zona"),
      h("label", { className: "check" }, h("input", { type: "checkbox", checked: Boolean(status.replace), onchange: (event) => put({ replace: event.target.checked }) }), "Usar lo descargado en lugar del archivo que subí")] : null,
    name === "shopify" ? h("p", { className: "soft small" }, `Si el gasto de algún canal va como columna de tu archivo de ventas, sigue subiendo ese archivo a mano: la conexión no lo trae.`) : null));
}
