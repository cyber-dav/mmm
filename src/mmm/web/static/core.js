// Pieces shared by every page. Text always goes in as text, never as HTML.
export const view = document.getElementById("view");
export const crumb = document.getElementById("crumb");
export const toast = document.getElementById("toast");
export const CHANNELS = { meta_ads: "Meta", google_ads: "Google", youtube: "YouTube", demand_gen: "Demand Gen", tiktok: "TikTok",
  pinterest: "Pinterest", amazon_dsp: "Amazon DSP", microsoft_ads: "Microsoft Ads", linkedin: "LinkedIn", influencers: "Influencers" };
// Channels without ads to pay for, and the files where their data comes.
export const FREE = { email: "Email", search_console: "Google Search Console" };
export const FREE_FILES = { email: ["emails", "email_flows"], search_console: ["search", "search_brand"] };
export const CURRENCIES = ["EUR", "USD", "COP", "MXN", "GBP", "ARS", "CLP", "PEN"];

export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key in el && key !== "list") el[key] = value;
    else if (value !== undefined && value !== null && value !== false) el.setAttribute(key, value);
  }
  el.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

export async function api(method, path, body) {
  const options = { method, headers: { "X-MMM": "1" } };
  if (body instanceof FormData) options.body = body;
  else if (body !== undefined) options.body = JSON.stringify(body);
  let answer;
  try { answer = await fetch(path, options); } catch {
    throw new Error("La aplicación no responde. Comprueba que su ventana sigue abierta.");
  }
  if (answer.status === 401) window.location.assign("/entrar");
  const data = await answer.json();
  if (!answer.ok) throw new Error(data.error);
  return data;
}

export function complain(error) {
  toast.textContent = error.message;
  toast.hidden = false;
  clearTimeout(complain.timer);
  complain.timer = setTimeout(() => { toast.hidden = true; }, 8000);
}

export const busy = (action) => async (event) => {
  const button = event.currentTarget;
  if (button.disabled !== undefined) button.disabled = true;
  try { await action(event); } catch (error) { complain(error); }
  if (button.disabled !== undefined) button.disabled = false;
};
export const go = (...parts) => { location.hash = "#/" + parts.map(encodeURIComponent).join("/"); };
export const base = (state) => `/api/clients/${state.form.client}`;
export const select = (options, value, change, label) => h("select", { onchange: (e) => change(e.target.value), "aria-label": label },
  Object.entries(options).map(([key, text]) => h("option", { value: key, selected: key === value }, text)));
export const codes = (value) => Object.fromEntries([...new Set([...CURRENCIES, value])].map((c) => [c, c]));
export const field = (label, control) => h("label", {}, label, control);
export const key = (slot) => h("span", { className: `key s${slot}` });
export const amount = (value) => value === "" ? null : Number(value);
export function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", `/static/icons.svg#${name}`);
  svg.append(use);
  return svg;
}
export const ICONS = { good: "check", warn: "triangle-alert", bad: "circle-alert" };
export const notice = (kind, title, ...rest) => h("div", { className: `notice ${kind}`, role: "status" },
  icon(ICONS[kind] ?? "info"), h("strong", {}, title), ...rest.filter(Boolean));
export const card = (...children) => h("section", { className: "card stack" }, children.flat(Infinity));
export const label = (name) => CHANNELS[name] ?? FREE[name] ?? (name.charAt(0).toUpperCase() + name.slice(1)).replaceAll("_", " ");
export const plain = (text) => text.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
export const identifier = (text) => Object.keys({ ...CHANNELS, ...FREE }).find((key) => label(key).toLowerCase() === text.trim().toLowerCase()) ?? plain(text);
export const list = (items) => h("ul", {}, items.map((item) => h("li", {}, item)));
export const when = (text) => new Date(text).toLocaleString("es", { dateStyle: "long", timeStyle: "short" });
