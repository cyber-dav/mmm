// Charts drawn in the page. Colours follow the channel, and every one has its figures in a table.
import { h } from "./core.js";

const NS = "http://www.w3.org/2000/svg";
const SYMBOLS = { EUR: "€", USD: "$", GBP: "£" };
export const number = (value, digits = 0) => (Math.round(value * 10 ** digits) === 0 ? 0 : value)
  .toLocaleString("es", { minimumFractionDigits: digits, maximumFractionDigits: digits, useGrouping: "always" });
export function money(value, currency) {
  const step = 10 ** Math.max(String(Math.trunc(Math.abs(value))).length - 3, 0);
  return `${number(Math.round(value / step) * step)}\u00a0${SYMBOLS[currency] ?? currency}`;
}
export const percent = (value) => `${number(100 * value)}\u00a0%`;
// The unit goes only once: 22 a 46 %.
export function span(low, high, format) {
  const [a, b] = [format(low), format(high)];
  const unit = b.slice(b.lastIndexOf("\u00a0"));
  return a === b ? a : `${b.includes("\u00a0") && a.endsWith(unit) ? a.slice(0, -unit.length) : a} a ${b}`;
}
// Ranges come as { low, mid, high } or [low, high, mid]. Plans of earlier versions have no mid.
const ends = (range) => (Array.isArray(range) ? range : [range.low, range.high, range.mid]);
const only = (range, format) => { const [low, high, mid] = ends(range); return mid === undefined || format(low) === format(high); };
// Best estimate first and then its range: for tables, for sentences and for big figures.
export const brief = (range, format) => (only(range, format) ? span(...ends(range).slice(0, 2), format) : `${format(ends(range)[2])} (${span(...ends(range).slice(0, 2), format)})`);
export const estimate = (range, format, after = "") => (only(range, format) ? span(...ends(range).slice(0, 2), format) + after : `${format(ends(range)[2])}${after}, con un rango de ${span(...ends(range).slice(0, 2), format)}`);
export const both = (value, text) => [h("span", {}, value), value === text || !text ? null : text.split(". ").map((line, i) => h("span", { className: "range" }, i ? line : `Rango: ${line}`))];
export const big = (range, format) => (only(range, format) ? span(...ends(range).slice(0, 2), format) : both(format(ends(range)[2]), span(...ends(range).slice(0, 2), format)));
export function short(value) {
  for (const [size, unit] of [[1e6, " M"], [1e3, " mil"]]) {
    if (Math.abs(value) >= size) return number(value / size, Math.abs(value / size) >= 100 || Number.isInteger(value / size) ? 0 : 1) + unit;
  }
  return number(value, Number.isInteger(value) ? 0 : 1);
}

export function s(tag, props = {}, ...children) {
  const el = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "tip") el.dataset.tip = value;
    else if (value !== null && value !== undefined && value !== false) el.setAttribute(key, value);
  }
  el.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

export function ticks(top, count = 5) {
  if (!(top > 0)) return [0, 1];
  const raw = top / count;
  const size = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * size).find((m) => m >= raw * 0.999);
  return Array.from({ length: Math.ceil(top / step - 1e-9) + 1 }, (_, i) => i * step);
}

// A drawing that is made again when its place changes size, so its text never shrinks.
export function plot(name, draw) {
  const box = h("div", { className: "plot", role: "img", "aria-label": name });
  let last = 0;
  box.redraw = () => { if (box.clientWidth) box.replaceChildren(draw(box.clientWidth)); };
  new ResizeObserver(() => { if (box.clientWidth !== last) { last = box.clientWidth; box.redraw(); } }).observe(box);
  return box;
}

const axisY = (values, y, left, right, format) => values.map((tick) => [
  s("line", { class: "grid", x1: left, x2: right, y1: y(tick), y2: y(tick) }),
  s("text", { class: "axis", x: left - 8, y: y(tick) + 4, "text-anchor": "end" }, format(tick))]);

// Range of each row on one shared scale, with the break-even line if it is known.
export function track({ low, mid, high }, top, slot, needed = null) {
  const at = (value) => `${Math.max(0, Math.min(100, (100 * value) / top))}%`;
  return h("span", { className: `track s${slot}`, "aria-hidden": "true" },
    h("i", { className: "span", style: `left:${at(low)};right:calc(100% - ${at(high)})` }), h("i", { className: "dot", style: `left:${at(mid)}` }),
    needed === null ? null : h("i", { className: "need", style: `left:${at(needed)}` }));
}
export const reach = (rows, needed) => ticks(Math.max(...rows.map((row) => row.high), needed ?? 0) * 1.02, 4).at(-1);

// The results that are equally likely, as piled dots: odds that can be counted.
export function dotPile(values, needed, format, slot) {
  const top = ticks(Math.max(...values, needed ?? 0) * 1.02, 4);
  return plot(`${values.length} resultados igual de posibles`, (width) => {
    const [left, right] = [10, width - 10];
    const x = (value) => left + ((right - left) * value) / top.at(-1);
    const size = Math.min(15, (right - left) / 24);
    const piles = [];
    for (const value of values) {
      const pile = piles.at(-1);
      if (pile && x(value) - pile.x < size) pile.items.push(value);
      else piles.push({ x: Math.max(x(value), left + size / 2), items: [value] });
    }
    const tall = Math.max(...piles.map((pile) => pile.items.length));
    const [above, floor] = [needed === null ? 6 : 26, (needed === null ? 6 : 26) + Math.max(tall, 3) * size];
    return s("svg", { width, height: floor + 26, class: `s${slot}` },
      s("line", { class: "grid", x1: left, x2: right, y1: floor + 2, y2: floor + 2 }),
      top.map((tick) => s("text", { class: "axis", x: x(tick), y: floor + 20, "text-anchor": tick === 0 ? "start" : tick === top.at(-1) ? "end" : "middle" }, format(tick))),
      piles.map((pile) => pile.items.map((value, i) => s("circle", { class: needed !== null && value < needed ? "seed off" : "seed", cx: pile.x, cy: floor - size * (i + 0.5), r: size / 2 - 1.5 }))),
      needed === null ? null : [s("line", { class: "reference", x1: x(needed), x2: x(needed), y1: above - 6, y2: floor + 2 }),
        s("text", { class: "axis strong", x: x(needed), y: 12, "text-anchor": x(needed) > width / 2 ? "end" : "start" }, `Hace falta ${format(needed)}`)]);
  });
}

// Sales by origin in each month. `parts` go from the bottom to the top.
export function stack(groups, parts, format, name) {
  return plot(name, (width) => {
    const [left, right, above, floor, height] = [58, width - 4, 10, 262, 290];
    const values = ticks(Math.max(...groups.map((group) => parts.reduce((sum, part) => sum + Math.max(group.values[part.key], 0), 0))), 4);
    const y = (value) => floor - ((floor - above) * value) / values.at(-1);
    const step = (right - left) / groups.length;
    const bar = Math.max(2, Math.min(step - 3, 34));
    const every = Math.ceil(groups.length / Math.max(2, Math.floor((right - left) / 64)));
    return s("svg", { width, height }, axisY(values, y, left, right, format),
      groups.map((group, i) => {
        let sum = 0;
        const x = left + step * (i + 0.5);
        const drawn = parts.filter((part) => group.values[part.key] > 0).map((part) => {
          const from = y(sum);
          sum += group.values[part.key];
          const tall = from - y(sum);
          return s("rect", { class: `fill s${part.slot}`, x: x - bar / 2, y: y(sum), width: bar, height: Math.max(tall - (tall > 4 ? 1.5 : 0), 0.5), rx: Math.min(2, tall / 2) });
        });
        return s("g", { class: "month" }, drawn, s("rect", { class: "hit", x: x - step / 2, y: above, width: step, height: floor - above, tip: group.tip }),
          i % every ? null : s("text", { class: "axis", x, y: floor + 20, "text-anchor": "middle" }, group.label));
      }));
  });
}

// Real values as a line over the range that was expected.
export function lines({ labels, axis = labels, real, low = null, high = null, extra = null, tips, format, name, slot = null, mark = null, height = 240 }) {
  return plot(name, (width) => {
    const [left, right, above, floor] = [58, width - 6, 10, height - 28];
    const values = ticks(Math.max(...real, ...(high ?? [0]), ...(extra ?? [0])), 4);
    const y = (value) => floor - ((floor - above) * Math.max(value, 0)) / values.at(-1);
    const x = (i) => left + ((right - left) * i) / Math.max(labels.length - 1, 1);
    const path = (series) => series.map((value, i) => `${x(i)},${y(value)}`);
    const every = Math.ceil(labels.length / Math.max(2, Math.floor((right - left) / (axis === labels ? 100 : 64))));
    const step = (right - left) / Math.max(labels.length - 1, 1);
    return s("svg", { width, height, class: slot === null ? "" : `s${slot}` }, axisY(values, y, left, right, format),
      low ? s("polygon", { class: "band", points: [...path(high), ...path(low).reverse()].join(" ") }) : null,
      mark === null ? null : s("line", { class: "reference", x1: x(mark), x2: x(mark), y1: above, y2: floor }),
      extra ? s("polyline", { class: "line unseen", points: path(extra).join(" ") }) : null,
      s("polyline", { class: "line", points: path(real).join(" ") }),
      labels.length < 16 ? real.map((value, i) => s("circle", { class: "point", cx: x(i), cy: y(value), r: 4 })) : null,
      labels.map((text, i) => [s("rect", { class: "hit", x: x(i) - step / 2, y: above, width: Math.max(step, 2), height: floor - above, tip: tips[i] }),
        i % every || (i && (x(i) > right - 24 || x(i) < left + 56)) ? null : s("text", { class: "axis", x: x(i), y: floor + 20, "text-anchor": i ? "middle" : "start" }, axis[i])]));
  });
}

export function between(xs, ys, at) {
  const i = Math.min(Math.max(xs.findIndex((value) => value >= at), 1), xs.length - 1);
  const part = (at - xs[i - 1]) / (xs[i] - xs[i - 1] || 1);
  return ys[i - 1] + (ys[i] - ys[i - 1]) * part;
}

// Change at each amount, with its range. Choosing one calls `picked` with its place in the list.
export function gains(rows, { now, format, amount, name, picked }) {
  return plot(name, (width) => {
    const [left, right, above, floor, height] = [70, width - 10, 12, 226, 270];
    const [least, most] = [Math.min(0, ...rows.map((row) => row.low)), Math.max(0, ...rows.map((row) => row.high))];
    const step = ticks(Math.max(most - least, 1), 5)[1];
    const values = [];
    for (let at = Math.floor(least / step) * step; at <= Math.ceil(most / step) * step + step / 2; at += step) values.push(Math.round(at / step) * step);
    const y = (value) => floor - ((floor - above) * (value - values[0])) / (values.at(-1) - values[0] || 1);
    const wide = (right - left) / rows.length;
    const every = Math.ceil(rows.length / Math.max(2, Math.floor((right - left) / 70)));
    return s("svg", { width, height }, axisY(values, y, left, right, format), s("line", { class: "reference", x1: left, x2: right, y1: y(0), y2: y(0) }),
      rows.map((row, i) => {
        const x = left + wide * (i + 0.5);
        return s("g", { class: "month" }, s("line", { class: "whisker", x1: x, x2: x, y1: y(row.low), y2: y(row.high) }), s("circle", { class: "point", cx: x, cy: y(row.mid), r: 5 }),
          s("rect", { class: "hit", x: x - wide / 2, y: above, width: wide, height: floor - above, tip: row.tip, onclick: () => picked(i) }),
          i === now || (i % every === now % every && Math.abs(i - now) >= every) ? s("text", { class: i === now ? "axis strong" : "axis", x, y: floor + 20, "text-anchor": "middle" }, i === now ? "Hoy" : amount(row.spend)) : null);
      }), s("text", { class: "axis", x: (left + right) / 2, y: height - 6, "text-anchor": "middle" }, "Gasto total"));
  });
}

// Sales at each level of spend, with a point that can be dragged.
export function curve({ spend, mid, low, high }, { usual, highest, slot, format, name, moved }) {
  let here = usual;
  const box = plot(name, (width) => {
    const [left, right, above, floor, height] = [58, width - 10, 12, 268, 310];
    const [xs, ys] = [ticks(spend.at(-1), width > 520 ? 6 : 3), ticks(Math.max(...high), 4)];
    const x = (value) => left + ((right - left) * value) / spend.at(-1);
    const y = (value) => floor - ((floor - above) * value) / ys.at(-1);
    const path = (series, from = 0, to = spend.length) => spend.slice(from, to).map((value, i) => `${x(value)},${y(series[from + i])}`);
    const edge = spend.findIndex((value) => value >= highest * 0.999);
    const drag = (event) => {
      if (event.type === "pointermove" && !event.buttons) return;
      const place = event.currentTarget.getBoundingClientRect();
      moved(Math.max(0, Math.min(spend.at(-1), ((event.clientX - place.left - left) / (right - left)) * spend.at(-1))));
    };
    return s("svg", { width, height, class: `s${slot} drag`, onpointerdown: drag, onpointermove: drag }, axisY(ys, y, left, right, format),
      xs.filter((tick) => tick <= spend.at(-1)).map((tick) => s("text", { class: "axis", x: x(tick), y: floor + 20, "text-anchor": "middle" }, format(tick))),
      s("rect", { class: "unknown", x: x(highest), y: above, width: right - x(highest), height: floor - above }),
      s("text", { class: "axis", x: x(highest) + 8, y: above + 14 }, "Nunca probado"),
      s("polygon", { class: "band", points: [...path(high), ...path(low).reverse()].join(" ") }),
      s("polyline", { class: "line", points: path(mid, 0, edge + 1).join(" ") }), s("polyline", { class: "line unseen", points: path(mid, edge).join(" ") }),
      s("line", { class: "reference", x1: x(usual), x2: x(usual), y1: above, y2: floor }), s("text", { class: "axis", x: x(usual) - 6, y: floor - 8, "text-anchor": "end" }, "Hoy"),
      s("line", { class: "stem", x1: x(here), x2: x(here), y1: y(between(spend, low, here)), y2: y(between(spend, high, here)) }),
      s("circle", { class: "handle", cx: x(here), cy: y(between(spend, mid, here)), r: 8 }),
      s("text", { class: "axis", x: (left + right) / 2, y: height - 4, "text-anchor": "middle" }, "Gasto"));
  });
  box.move = (value) => { here = value; box.redraw(); };
  return box;
}
