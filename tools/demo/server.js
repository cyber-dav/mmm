// Stands in for the program in the online demo: same answers, recorded with an invented shop.
// It goes in front of app.js in one module, so its `fetch` and `location` are the ones app.js uses.
const { fetch, location } = await (async () => {
  const data = JSON.parse(document.getElementById("data").textContent);
  const look = document.getElementById("look").textContent;
  const copy = (value) => JSON.parse(JSON.stringify(value));
  const now = () => new Date().toISOString();
  const SHOP = data.form.client;
  const MARK = { full: "completo", quick: "rapido" };

  class Problem extends Error {}
  const finished = () => ({ form: copy(data.form), logo: false, job: null, runs: ["full", "quick"].map((kind) => (
    { id: `${MARK[kind]}-0`, created: data.runs[kind].created, draft: kind === "quick" })) });
  const marked = (form) => {
    const { name, color, margin, ...rest } = form;
    return JSON.stringify(Object.entries(rest).sort(([a], [b]) => (a < b ? -1 : 1)));
  };
  const start = () => {
    const shop = finished();
    shop.checked = marked(shop.form);
    Object.assign(shop, { plans: copy(data.plans), tests: copy(data.zones.tests) });
    return { shops: { [SHOP]: shop }, hash: "#/" };
  };

  // A new version of the page keeps what was being tried.
  const hot = window.claude?.hot;
  const kept = hot?.ready
    ? await Promise.race([new Promise((done) => hot.ready(done)), new Promise((done) => setTimeout(done, 1000))])
    : hot?.data;
  const memory = kept?.shops ? kept : start();
  // What was kept may come from a version with fewer questions.
  const later = { channels: [], answers: {}, margin: null, experiments: [], extras: {} };
  for (const shop of Object.values(memory.shops)) {
    shop.form = { ...copy(later), ...shop.form };
    for (const source of Object.values(shop.form.sources)) source.regions ??= [];
    shop.plans ??= [];
    shop.tests ??= [];
  }
  hot?.snapshot?.(() => memory);

  // Addresses stay inside the page: the one of an artifact cannot hold them.
  const location = {
    get hash() { return memory.hash; },
    set hash(value) {
      if (value === memory.hash) return;
      memory.hash = value;
      scrollTo(0, 0);
      dispatchEvent(new Event("hashchange"));
    },
  };

  // Budget: the same sums as mmm.optimization.budget, on the draws of the model.
  const curve = data.curve;
  const bytes = Uint8Array.from(atob(curve.draws), (c) => c.charCodeAt(0));
  const draws = new Float32Array(bytes.buffer);
  const width = curve.channels.length;
  const count = draws.length / 3 / width;
  const NAMES = Object.fromEntries(data.runs.full.budget.channels.map((c) => [c.channel, c.name]));
  const sum = (values) => values.reduce((a, b) => a + b, 0);

  function sales(j, spend) {
    const x = spend / curve.highest[j];
    const out = new Float64Array(count);
    if (x <= 0) return out;
    for (let i = 0; i < count; i++) {
      const at = i * width + j;
      const slope = draws[count * width + at];
      const share = 1 / (1 + (draws[at] / x) ** slope);
      out[i] = draws[2 * count * width + at] * share * curve.scale;
    }
    return out;
  }

  function interval(values) {
    const sorted = Float64Array.from(values).sort();
    const at = (q) => {
      const place = q * (sorted.length - 1);
      const low = Math.floor(place);
      return sorted[low] + (place - low) * ((sorted[low + 1] ?? sorted[low]) - sorted[low]);
    };
    return [at(0.05), at(0.95), sum(values) / values.length];
  }

  function money(value) {
    const digits = String(Math.trunc(Math.abs(value))).length;
    const step = 10 ** Math.max(digits - 3, 0);
    const rounded = Math.round(value / step) * step || 0;
    return `${String(Math.abs(rounded)).replace(/\B(?=(\d{3})+$)/g, ".").replace(/^/, rounded < 0 ? "-" : "")} €`;
  }

  function compare(plan, usual, held = [], fixed = []) {
    const total = new Float64Array(count);
    const channels = curve.channels.map((name, j) => {
      const [after, before] = [sales(j, plan[j]), sales(j, usual[j])];
      const change = after.map((value, i) => value - before[i]);
      change.forEach((value, i) => { total[i] += value; });
      const [low, high, mid] = interval(change);
      return { channel: name, change: [low, high, mid], mid: money(mid), name: NAMES[name], before: money(usual[j]), after: money(plan[j]), low: money(low), high: money(high),
        slot: j + 1, amounts: [usual[j], plan[j]] };
    });
    const [low, high, mid] = interval(total);
    const reasons = [];
    // Selling less can earn more, so profit decides.
    const extra = sum(plan) - sum(usual);
    const profit = [low, high, mid].map((value) => value * data.form.margin - extra);
    const verdict = profit[0] > 0 ? "recomendado" : profit[1] < 0 ? "desaconsejado" : "no concluyente";
    const beyond = curve.channels.filter((_, j) => plan[j] > curve.highest[j]);
    if (beyond.length) reasons.push(`Gasto nunca visto en ${beyond.join(", ")}: el resultado es una suposición`);
    if (held.length) reasons.push(`${held.map((name) => NAMES[name]).join(", ")} no sube de lo habitual: el modelo suele darle ventas que habrían llegado igual. Hace falta un experimento para subirlo`);
    if (fixed.length) reasons.push(`${fixed.map((name) => NAMES[name]).join(", ")} no se mueve: los datos no bastan para medirlo. Primero hay que probarlo`);
    const google = (values) => sum(values.filter((_, j) => curve.channels[j].startsWith("google")));
    if (google(plan) > google(usual) * 1.01) {
      reasons.push("El plan sube Google, y este reparto usa el cálculo general, que suele darle ventas de más. Compáralo con el cálculo propio de Google antes de mover dinero");
    }
    const chance = total.filter((value) => value > 0).length / count;
    return { verdict, reasons, low: money(low), high: money(high), probability: `${Math.round(100 * chance)} %`, chance, sales: [low, high, mid], profit, channels };
  }

  const checked = (value) => {
    if (value !== null && !(value >= 0 && value < 1e15)) throw new Problem("Las cantidades deben ser números de cero o más");
    return value;
  };

  function bestSplit({ budget, limits }) {
    if (checked(budget) === null) throw new Problem("Escribe el presupuesto");
    if (budget <= 0) throw new Problem("El presupuesto debe ser mayor que cero");
    const usual = curve.usual.map((value) => value * budget / sum(curve.usual));
    const held = [];
    const fixed = [];
    const low = [];
    const high = [];
    curve.channels.forEach((name, j) => {
      let [least, most] = (limits[name] ?? [null, null]).map(checked);
      // Nor does a channel that the data cannot measure.
      if (curve.weak.includes(name) && least === null && most === null) {
        [least, most] = [usual[j], usual[j]];
        fixed.push(name);
      }
      // Brand search does not get more than usual without a test of it.
      if (name === "google_marca" && least === null && most === null) {
        most = usual[j];
        least = Math.min(usual[j] * 0.5, most, curve.highest[j]);
        held.push(name);
      }
      let top = Math.min(usual[j] * 1.5, curve.highest[j]);
      let bottom = Math.min(usual[j] * 0.5, top);
      if (most !== null) [top, bottom] = [most, Math.min(bottom, most)];
      if (least !== null) {
        bottom = least;
        if (most === null) top = Math.max(top, bottom);
      }
      if (bottom > top) throw new Problem(`Límites imposibles para ${name}: de ${Math.round(bottom)} a ${Math.round(top)}`);
      low.push(bottom);
      high.push(top);
    });
    if (sum(low) > budget * (1 + 1e-9)) throw new Problem(`Los mínimos suman ${Math.round(sum(low))}, más que el presupuesto`);
    if (sum(high) < budget * (1 - 1e-9)) {
      throw new Problem(`Con los máximos solo se pueden colocar ${Math.round(sum(high))} de ${Math.round(budget)} por periodo. Sin un máximo indicado, el tope es el mayor gasto visto en el histórico`);
    }
    const free = budget - sum(low);
    if (free <= budget * 1e-9) return compare(low, usual, held, fixed);
    const STEPS = 400;
    const step = free / STEPS;
    const room = high.map((value, j) => value - low[j]);
    const value = room.map((most, j) => Array.from({ length: STEPS + 1 }, (_, k) => (
      k * step > most + step ? -Infinity : sum(sales(j, low[j] + Math.min(k * step, most))) / count)));
    let best = value[0];
    const choices = [];
    for (let j = 1; j < width; j++) {
      const choice = [];
      best = best.map((_, all) => {
        let top = -Infinity;
        for (let k = 0; k <= all; k++) {
          const total = best[all - k] + value[j][k];
          if (total > top) [top, choice[all]] = [total, k];
        }
        return top;
      });
      choices.push(choice);
    }
    const parts = Array(width).fill(0);
    let left = STEPS;
    for (let j = width - 1; j > 0; j--) {
      parts[j] = choices[j - 1][left] ?? 0;
      left -= parts[j];
    }
    parts[0] = left;
    const plan = low.map((value, j) => value + Math.min(parts[j] * step, room[j]));
    plan.map((value, j) => [value - high[j], j]).sort((a, b) => a[0] - b[0]).forEach(([, j]) => {
      plan[j] += Math.min(budget - sum(plan), high[j] - plan[j]);
    });
    return compare(plan, usual, held, fixed);
  }

  function whatIf({ plan }) {
    const usual = curve.usual;
    return compare(curve.channels.map((name, j) => {
      if (checked(plan[name]) === null) throw new Problem("Escribe el gasto de cada canal");
      return plan[name] === Math.round(usual[j]) ? usual[j] : plan[name];
    }), usual);
  }

  // Clients and data

  const plain = (text) => text.normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase()
    .replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  const blank = (client, name, country, currency) => ({ form: { client, name, color: "#257de0", country, currency,
    frequency: "weekly", sales: null, sources: {}, commercial_dates: [], channels: [], answers: {}, margin: null, experiments: [], extras: {} }, logo: false, checked: null, job: null, runs: [], plans: [], tests: [] });

  function create({ name, country, currency, channels }) {
    const client = plain(name);
    if (!client) throw new Problem("Escribe un nombre con letras o números");
    if (memory.shops[client]) throw new Problem(`Ya existe un cliente «${client}». Usa otro nombre`);
    memory.shops[client] = blank(client, name.trim(), country, currency);
    memory.shops[client].form.channels = channels ?? [];
    return show(client);
  }

  function example() {
    const client = "tienda-de-ejemplo";
    if (!memory.shops[client]) {
      const shop = blank(client, "Tienda de ejemplo", "ES", "EUR");
      shop.form = { ...copy(data.form), client, name: "Tienda de ejemplo" };
      memory.shops[client] = shop;
    }
    return show(client);
  }

  function upload(client, kind) {
    const { form } = memory.shops[client];
    if (kind === "sales") form.sales = copy(data.form.sales);
    else if (kind === "logo") memory.shops[client].logo = true;
    else if (kind.startsWith("rate-")) {
      Object.assign(form.sources[kind.slice(5)], { exchange_rate_file: "cambio", exchange_rate_original: "cambio.csv" });
    } else if (kind.startsWith("more-")) {
      (form.sources[kind.slice(5)].more ??= []).push({ file: "parte", original: "segunda parte.csv" });
    } else if (kind.startsWith("spend-")) {
      form.sources[kind.slice(6)] = { file: "gasto", original: "gasto.csv", more: [], regions: [], account_currency: null, campaigns: [], rules: [], partial: false,
        exchange_rate: null, exchange_rate_file: null, exchange_rate_original: null, decimal: null, date_format: null, titles: ["Fecha", "Campaña", "Coste"], columns: { fecha: "Fecha", gasto: "Coste" } };
    } else if (kind.startsWith("extra-")) {
      const known = data.form.extras[kind.slice(6)];
      form.extras[kind.slice(6)] = known ? copy(known) : invent(kind.slice(6));
    } else if (kind.startsWith("part-")) {
      form.extras[kind.slice(5)].more.push({ file: "parte", original: "segunda parte.csv" });
    } else if (kind.startsWith("regions-")) {
      form.sources[kind.slice(8)].regions.push({ file: "zonas", original: "informe por región.csv" });
    } else {
      const fresh = copy(data.form.sources[kind]);
      form.sources[kind] = { ...fresh, rules: form.sources[kind]?.rules ?? fresh.rules };
    }
    if (["sales", "meta_ads", "google_ads"].includes(kind) || kind.startsWith("extra-") || kind.startsWith("spend-")) tidy(form);
    return show(client);
  }

  // A file that the invented shop does not have.
  function invent(kind) {
    const columns = Object.entries(data.extra_kinds[kind]).slice(0, 3).map(([role, name]) => ({ column: name, role }));
    return { file: "inventado", original: "inventado.csv", more: [], columns, samples: {}, decimal: null, date_format: null };
  }

  // The channels that the model tells apart, with their names.
  const DETAIL = { "Google genérico": "google_generica", "Google de marca": "google_marca" };
  function measured(form) {
    const names = {};
    for (const role of spent(form)) names[identifier(role.name)] = role.name;
    for (const [platform, source] of Object.entries(form.sources)) {
      const rules = source.rules.filter((rule) => rule.contains.trim() && rule.name.trim());
      const split = rules.some((rule) => DETAIL[rule.name]);
      if (split) names.google_generica = "Google genérico"; else names[platform] = label(platform);
      for (const rule of rules) names[DETAIL[rule.name] ?? identifier(rule.name)] = rule.name;
    }
    return names;
  }

  // Google counts as one channel, however its campaigns are split.
  const family = (name) => (name.startsWith("google") ? "google_ads" : name);
  const fed = (form) => Object.entries(form.sources).flatMap(([platform, source]) => (
    [platform, ...source.rules.filter((rule) => rule.contains.trim()).map((rule) => family(identifier(rule.name)))]));
  const spent = (form) => (form.sales?.columns ?? []).filter((role) => role.kind === "gasto");

  function tidy(form) {
    const exported = fed(form);
    for (const role of spent(form)) if (exported.includes(identifier(role.name))) role.kind = "no";
    form.channels = [...new Set([...form.channels, ...exported, ...spent(form).map((role) => family(identifier(role.name))), ...Object.keys(FREE_FILES).filter((name) => FREE_FILES[name].some((kind) => form.extras[kind]))])];
  }

  function advance(shop) {
    const { job } = shop;
    if (job?.state !== "running") return;
    const seconds = Date.now() / 1000 - job.started;
    job.done = Math.min(Math.floor(seconds / (job.quick ? 4 : 1.8)), job.total);
    job.step = job.done >= job.total ? "Creando el informe" : job.done < 1 ? "Calculando" : job.done < 4 ? "Comprobando" : "Probando";
    if (seconds < (job.quick ? 6 : 17)) return;
    job.state = "done";
    const kind = job.quick ? "quick" : "full";
    shop.runs.unshift({ id: `${MARK[kind]}-${Date.now()}`, created: now(), draft: job.quick });
  }

  function show(client) {
    const shop = memory.shops[client];
    if (!shop) throw new Problem(`No existe el cliente «${client}»`);
    advance(shop);
    const google = shop.form.sources.google_ads;
    return copy({ form: shop.form, suggested: google && !google.rules.length ? data.suggested : [], measured: measured(shop.form), extra_kinds: data.extra_kinds, has_logo: shop.logo,
      checked: shop.checked === marked(shop.form), job: shop.job, runs: shop.runs });
  }

  function check(client) {
    const shop = memory.shops[client];
    const { form } = shop;
    shop.checked = null;
    const kinds = form.sales.columns.map((role) => role.kind);
    for (const [kind, label] of [["fecha", "la fecha"], ["ventas", "las ventas"]]) {
      if (!kinds.includes(kind)) throw new Problem(`Indica qué columna del archivo de ventas contiene ${label}`);
    }
    for (const [platform, source] of Object.entries(form.sources)) {
      const own = source.account_currency;
      if (own && own !== form.currency && !source.exchange_rate && !source.exchange_rate_file) {
        throw new Problem(`La cuenta de ${label(platform)} está en ${own} y la tienda en ${form.currency}. Indica el cambio`);
      }
    }
    const found = [...fed(form), ...spent(form).map((role) => family(identifier(role.name)))];
    if (!found.length) throw new Problem("Falta el gasto en publicidad. Sube el archivo de algún canal, o indica qué columnas del archivo de ventas son gasto");
    for (const [name, kinds] of Object.entries(FREE_FILES)) {
      if (form.channels.includes(name) && !kinds.some((kind) => form.extras[kind])) throw new Problem(`Falta el archivo de ${label(name)}. Súbelo en el paso Archivos o quita ese canal en el paso Canales`);
    }
    const missing = form.channels.filter((name) => !found.includes(name) && !FREE[name]);
    if (missing.length) {
      throw new Problem(`Falta el gasto de ${missing.map(label).join(" y ")}. Sube su archivo en el paso Archivos. Si no se usa, quítalo en el paso Canales`);
    }
    for (const [question, text] of Object.entries(data.marks)) {
      const given = form.answers[question];
      if (given?.value === "si" && !(given.periods.length && given.periods.every((p) => p.start && p.end))) {
        throw new Problem(`Indica de qué día a qué día hubo ${text}, en el paso Preguntas`);
      }
      if (given?.value === "si" && given.periods.some((p) => p.end < p.start)) throw new Problem("Una de las fechas acaba antes de empezar. Revisa el paso Preguntas");
    }
    for (const test of form.experiments) {
      const name = measured(form)[test.channel];
      if (!name) throw new Problem("Elige el canal de cada prueba, en el paso Preguntas");
      const { weeks, share, usual_spend: usual, test_spend: spend, low, high } = test;
      if ([weeks, share, usual, spend, low, high].some((value) => value === null)) throw new Problem(`Faltan datos de la prueba de ${name}, en el paso Preguntas`);
      if (usual === spend) throw new Problem(`En la prueba de ${name} el gasto no cambió, así que no mide nada`);
      if (low >= high) throw new Problem(`En la prueba de ${name}, el valor más bajo de las ventas debe ser menor que el más alto. Si es una bajada, los dos llevan el signo menos`);
      if ((low + high) * (spend - usual) <= 0) throw new Problem(`En la prueba de ${name}, gasto y ventas van en sentido contrario o no hubo efecto. El cálculo no puede usarla. Si bajó el gasto, escribe las ventas con signo menos`);
    }
    for (const date of form.commercial_dates) {
      if (!date.name.trim()) throw new Problem("Pon un nombre que empiece por una letra a cada fecha fuerte");
      if (["navidad", "black-friday", "festivos"].includes(plain(date.name))) throw new Problem(`«${date.name}» ya se tiene en cuenta. Quítala de las fechas fuertes`);
      if (date.periods.some((p) => !p.start || !p.end)) throw new Problem(`Indica el primer y el último día de «${date.name}» cada año`);
      if (date.periods.some((p) => p.end < p.start)) throw new Problem(`«${date.name}» acaba antes de empezar. Revisa sus días`);
    }
    const { meta_ads: meta, google_ads: google } = form.sources;
    const known = data.checks[`${meta ? "meta" : ""}-${google ? (google.rules.length ? "split" : "whole") : ""}`];
    if (known.error) throw new Problem(known.error);
    shop.checked = marked(form);
    const value = (question) => form.answers[question]?.value ?? "nose";
    const issues = data.notes.filter(([question, given]) => value(question) === given).map(([, , text]) => text);
    const open = Object.keys(data.topics).filter((question) => value(question) === "nose").map((question) => data.topics[question]);
    if (open.length) issues.push(`Queda por saber: ${open.join(", ")}. Puede cambiar el resultado`);
    const unused = form.sales.columns.filter((role) => role.kind === "no" && role.name).map((role) => `Gasto en ${role.name}`);
    return { ...known, charts: known.charts.filter((chart) => !unused.includes(chart.title)),
      issues: [...known.issues, ...issues.map((message) => ({ level: "warning", message, blocks: false }))] };
  }

  function calculate(client, quick) {
    if (Object.values(memory.shops).some((shop) => { advance(shop); return shop.job?.state === "running"; })) {
      throw new Problem("Ya hay un cálculo en marcha");
    }
    memory.shops[client].job = { state: "running", step: "Calculando", done: 0, total: quick ? 1 : 8, started: Date.now() / 1000, quick, error: null };
    return {};
  }

  // What the calculation says. The address of each analysis is the one of this page.
  function results(shop, run) {
    const found = shop.runs.find((item) => item.id === run);
    if (!found) throw new Problem("No existe ese análisis");
    return { ...recorded(run).results, id: run, created: found.created };
  }

  function period(run, first, last) {
    const { periods, results: { channels } } = recorded(run);
    const [sold, ...rest] = periods[`${first.slice(0, 7)} ${last.slice(0, 7)}`];
    const range = (at) => ({ mid: rest[at], low: rest[at + 1], high: rest[at + 2] });
    return { sales: sold, base: range(0), ads: range(3), channels: Object.fromEntries(channels.map((c, i) => [c.channel, { ...range(6 + 4 * i), spend: rest[9 + 4 * i] }])) };
  }

  // Plans

  function plans(shop, method, id, last, body) {
    const item = shop.plans.find((plan) => plan.id === id);
    if (last === "progress") return progress(shop, item);
    if (method === "POST") {
      if (!body.name.trim()) throw new Problem("Pon un nombre al plan");
      if (body.run.startsWith(MARK.quick)) throw new Problem("Este análisis no permite decidir un reparto");
      const found = whatIf(body);
      const each = (at) => Object.fromEntries(found.channels.map((c) => [c.channel, c.amounts[at]]));
      shop.plans.unshift({ id: String(Date.now()), name: body.name.trim().slice(0, 80), created: now(), run: body.run, spend: each(1), usual: each(0), sales: found.sales, profit: found.profit, start: null });
    } else if (method === "PUT") item.start = body.start || null;
    else if (method === "DELETE") shop.plans = shop.plans.filter((plan) => plan.id !== id);
    return copy(shop.plans);
  }

  function progress(shop, plan) {
    const example = data.plans.find((item) => item.id === plan.id);
    if (example && example.start === plan.start) return data.progress;
    return { ...data.progress, state: "sin datos", dates: [], sales: [], expected: [], total: null, effect: null };
  }

  // Calendar of fortnights

  function calendar(shop, method, part, body) {
    const open = shop.checked === marked(shop.form);
    const all = () => ({ ...copy(data.calendar.shown), ...(open ? {} : { names: {} }), kept: copy(shop.calendar ?? null) });
    if (method === "GET") return all();
    if (method === "DELETE") { shop.calendar = null; return all(); }
    if (body.from) throw new Problem("Elegir la fecha obliga a repetir el sorteo, y esta versión de prueba no calcula. En la aplicación de tu ordenador, sí.");
    const plan = data.calendar.plans[[...body.excluded].sort().join(" ")];
    if (!plan) throw new Problem("Deja al menos un canal en la prueba");
    if (part === "propose") return copy(plan);
    shop.calendar = { created: now(), excluded: body.excluded, plan: copy(plan) };
    return all();
  }

  // Tests by zone

  function zones(shop, method, part, id, last, body) {
    if (!shop.form.extras.regions || shop.checked !== marked(shop.form)) {
      if (method === "GET") return { zones: [], tests: copy(shop.tests), names: measured(shop.form) };
      throw new Problem("Faltan las ventas por zona. Súbelas en Datos y pulsa Revisar");
    }
    const all = () => ({ ...copy(data.zones), tests: copy(shop.tests) });
    if (method === "GET") return all();
    if (part === "propose") {
      const found = data.proposals[`${body.channel} ${body.design}`];
      if (found.error) throw new Problem(found.error);
      if (body.excluded?.length) throw new Problem("Dejar zonas fuera obliga a repetir la búsqueda, y esta versión de prueba no calcula. En la aplicación de tu ordenador, sí.");
      return copy(found);
    }
    const test = shop.tests.find((item) => item.id === id);
    if (method === "DELETE") shop.tests = shop.tests.filter((item) => item !== test);
    else if (last === "measure") {
      const known = data.zones.tests[0];
      const same = ["channel", "design", "start", "end"].every((name) => test[name] === known[name]) && String(test.changed) === String(known.changed);
      if (test.end > data.zones.last) throw new Problem("Todavía no han llegado los datos de esas fechas. Sube los archivos nuevos en Datos y pulsa Revisar");
      if (!same) throw new Problem("Esta versión de prueba no calcula: solo trae medida la prueba de Meta de ejemplo. En la aplicación de tu ordenador, sí.");
      test.result = copy(known.result);
    } else if (last === "use") test.used = true;
    else shop.tests.unshift({ id: String(Date.now()), created: now(), channel: body.channel, design: body.design, changed: body.changed, excluded: body.excluded ?? [], start: body.start, end: body.end, result: null, used: false });
    return all();
  }

  const recorded = (run) => data.runs[run.startsWith(MARK.quick) ? "quick" : "full"];

  function answer(method, path, body) {
    if (path === "/api/demo") return example();
    if (path === "/api/me") return {};
    const [client, part, item, last, ...rest] = path.split("/").slice(3).map(decodeURIComponent);
    if (!client) {
      return method === "POST" ? create(body) : Object.keys(memory.shops).map((id) => {
        const state = show(id);
        return { client: id, name: state.form.name, checked: state.checked, job: state.job, runs: state.runs, summary: state.runs.some((run) => !run.draft) ? data.summary : null };
      });
    }
    const shop = memory.shops[client];
    if (!shop) throw new Problem(`No existe el cliente «${client}»`);
    if (!part) {
      if (method === "PUT") {
        const { suggested, ...form } = body;
        shop.form = form;
      }
      return show(client);
    }
    if (part === "files") return upload(client, item);
    if (part === "check") return check(client);
    if (part === "job" && method === "POST") return calculate(client, body.quick);
    if (part === "job") {
      shop.job = { ...shop.job, state: "cancelled" };
      return {};
    }
    if (part === "plans") return plans(shop, method, item, last, body);
    if (part === "calendar") return calendar(shop, method, item, body);
    if (part === "zones") return zones(shop, method, item, last, rest[0], body);
    if (part === "connections") {
      if (method === "GET") return { shopify: {}, google_ads: {}, meta_ads: {}, running: false };
      throw new Problem("Esta versión de prueba no se conecta con ninguna cuenta. En la aplicación de tu ordenador, sí.");
    }
    if (last === "results") return results(shop, item);
    if (last === "period") return period(item, ...rest);
    if (last === "what-if") return whatIf(body);
    return method === "GET" ? recorded(item).budget : bestSplit(body);
  }

  async function fetch(path, { method = "GET", body } = {}) {
    await new Promise((done) => setTimeout(done, 120)); // lets "Leyendo…" be seen
    try {
      return new Response(JSON.stringify(answer(method, path, typeof body === "string" ? JSON.parse(body) : undefined)));
    } catch (error) {
      if (!(error instanceof Problem)) console.error(error);
      return new Response(JSON.stringify({ error: error.message }), { status: 400 });
    }
  }

  // What the frame of an artifact does not do by itself

  const toast = document.getElementById("toast");
  function say(text) {
    toast.textContent = text;
    toast.hidden = false;
    clearTimeout(say.timer);
    say.timer = setTimeout(() => { toast.hidden = true; }, 6000);
  }

  async function keep(file) {
    const saver = await Promise.race([window.claude?.use?.("downloads"), new Promise((done) => setTimeout(done, 3000))]);
    if (!saver) return say("Aquí no se puede descargar. En la aplicación de tu ordenador, sí.");
    try { await saver.save(file); } catch { say("No se ha descargado el archivo."); }
  }

  async function download(path) {
    const [, , , client, , run] = path.split("?")[0].split("/");
    const shop = memory.shops[decodeURIComponent(client)];
    const file = path.includes("/tables")
      ? { filename: `tablas-${shop.form.client}.xlsx`, data: new Blob([Uint8Array.from(atob(recorded(run).tables), (c) => c.charCodeAt(0))], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }) }
      : { filename: `informe-${shop.form.client}.html`, data: recorded(run).report.replace(/<link rel="stylesheet"[^>]*>/, "") };
    await keep(file);
  }

  // No file is ever opened here: choosing one loads the invented one.
  function invented(box) {
    const input = box.querySelector("input[type=file]");
    const files = new DataTransfer();
    files.items.add(new File(["-"], "inventado.csv"));
    input.files = files.files;
    input.dispatchEvent(new Event("change"));
    say("Cargado un archivo inventado. Esta versión de prueba no abre los tuyos.");
  }
  addEventListener("click", (event) => {
    const link = event.target.closest?.("a[href]");
    const address = link?.getAttribute("href") ?? "";
    const box = event.target.closest?.(".drop");
    if (address.startsWith("#/")) {
      event.preventDefault();
      location.hash = address;
    } else if (address.startsWith("data:text/csv")) {
      event.preventDefault();
      keep({ filename: link.download, data: new Blob([decodeURIComponent(address.slice(address.indexOf(",") + 1))], { type: "text/csv" }) });
    } else if (address.includes("?download=1")) {
      event.preventDefault();
      download(address);
    } else if (box && event.target.closest("button")) {
      event.preventDefault();
      event.stopPropagation();
      invented(box);
    }
  }, true);
  addEventListener("drop", (event) => {
    event.preventDefault();
    event.stopPropagation();
    const box = event.target.closest?.(".drop");
    box?.classList.remove("over");
    if (box) invented(box);
  }, true);
  addEventListener("dragover", (event) => event.preventDefault());

  const measure = `<script>new ResizeObserver(() => parent.postMessage({ height: document.documentElement.offsetHeight }, "*")).observe(document.body);<\/script></body>`;
  new MutationObserver(() => {
    const frame = document.querySelector('iframe[src^="/api/"]');
    if (!frame) return;
    const run = frame.getAttribute("src").split("/").at(-2);
    frame.removeAttribute("src");
    frame.srcdoc = recorded(run).report.replace(/<link rel="stylesheet"[^>]*>/, () => `<style>${look}</style>`).replace("</body>", () => measure);
  }).observe(document.getElementById("view"), { childList: true, subtree: true });
  addEventListener("message", (event) => {
    const frame = document.querySelector("iframe");
    if (frame && event.source === frame.contentWindow && event.data?.height > 0) frame.style.height = `${event.data.height + 4}px`;
  });

  document.getElementById("empty").addEventListener("click", () => {
    memory.shops = {};
    memory.hash = "";
    location.hash = "#/";
  });
  document.getElementById("full").addEventListener("click", () => {
    memory.shops = start().shops;
    memory.hash = "";
    location.hash = `#/cliente/${SHOP}/resumen`;
  });
  return { fetch, location };
})();
