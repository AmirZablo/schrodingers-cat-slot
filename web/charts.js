// Tiny SVG charts in the cabinet's style (no plotting library).
//
// chart(spec) returns an <svg> string. spec:
//   { w, h,                                  viewBox size (the svg scales to its box)
//     x: {min, max, log, ticks, fmt, label}, y: {...same},
//     layers: [ {type, ...} ] }              drawn in order
// Layer types:
//   line  {pts: [[x,y]...], cls}             polyline
//   step  {pts, cls}                         right-continuous staircase (survival curves)
//   band  {lo: [[x,y]], hi: [[x,y]], cls}    filled area between two curves
//   bars  {bars: [{x0, x1, y, title}], cls}  rectangles from the axis up to y
//   dots  {pts: [[x,y,title]], cls, r}
//   hline {y, cls, label}
//   errs  {pts: [[x, y, lo, hi, title]], cls}   data points with vertical error bars
//   cells {cells: [{x0, x1, y0, y1, v, title}], cls}   heatmap rectangles, v in [0, 1] sets the opacity
// Points outside the axis range are clipped by an SVG clip path.

const PAD = { l: 46, r: 12, t: 10, b: 30 };
let clipId = 0;

function scale(ax, a, b) {
  const f = ax.log ? Math.log10 : (v) => v;
  const lo = f(ax.min), hi = f(ax.max);
  return (v) => a + (b - a) * (f(Math.max(v, ax.log ? 1e-300 : -Infinity)) - lo) / (hi - lo);
}

// "Nice" linear ticks (1, 2, 5 × 10^k steps); powers of ten on log axes.
export function ticks(ax, count = 5) {
  if (ax.ticks) return ax.ticks;
  if (ax.log) {
    const out = [];
    for (let k = Math.floor(Math.log10(ax.min)); k <= Math.ceil(Math.log10(ax.max)); k++) {
      const v = 10 ** k;
      if (v >= ax.min * 0.999 && v <= ax.max * 1.001) out.push(v);
    }
    return out;
  }
  const span = ax.max - ax.min;
  const raw = span / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw);
  const out = [];
  for (let v = Math.ceil(ax.min / step) * step; v <= ax.max + step * 1e-9; v += step) out.push(+v.toPrecision(12));
  return out;
}

export function compact(v) {
  const a = Math.abs(v);
  if (a >= 1e6) return +(v / 1e6).toPrecision(3) + "M";
  if (a >= 1e3) return +(v / 1e3).toPrecision(3) + "k";
  if (a > 0 && a < 1e-3) return v.toExponential(0);
  return String(+v.toPrecision(3));
}

const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;");

export function chart(spec) {
  const { w = 360, h = 180, x, y, layers } = spec;
  const X = scale(x, PAD.l, w - PAD.r), Y = scale(y, h - PAD.b, PAD.t);
  const id = "clip" + ++clipId;
  const P = (pts) => pts.map(([a, b]) => `${X(a).toFixed(1)},${Y(b).toFixed(1)}`).join(" ");
  const fx = x.fmt || compact, fy = y.fmt || compact;
  let g = "";
  // grid and tick labels
  for (const v of ticks(y)) {
    g += `<line class="grid" x1="${PAD.l}" x2="${w - PAD.r}" y1="${Y(v)}" y2="${Y(v)}"/>`;
    g += `<text class="tick" x="${PAD.l - 6}" y="${Y(v) + 3.5}" text-anchor="end">${fy(v)}</text>`;
  }
  for (const v of ticks(x)) {
    g += `<line class="grid" y1="${PAD.t}" y2="${h - PAD.b}" x1="${X(v)}" x2="${X(v)}"/>`;
    g += `<text class="tick" x="${X(v)}" y="${h - PAD.b + 14}" text-anchor="middle">${fx(v)}</text>`;
  }
  if (x.label) g += `<text class="axis-label" x="${(PAD.l + w - PAD.r) / 2}" y="${h - 3}" text-anchor="middle">${x.label}</text>`;
  if (y.label) g += `<text class="axis-label" transform="translate(11 ${(PAD.t + h - PAD.b) / 2}) rotate(-90)" text-anchor="middle">${y.label}</text>`;

  let body = "";
  for (const L of layers) {
    const cls = L.cls || "";
    if (L.type === "line" && L.pts.length) body += `<polyline class="ln ${cls}" points="${P(L.pts)}"/>`;
    else if (L.type === "step" && L.pts.length) {
      const s = [];
      L.pts.forEach(([a, b], i) => { if (i) s.push([a, L.pts[i - 1][1]]); s.push([a, b]); });
      if (L.to != null) s.push([L.to, L.pts[L.pts.length - 1][1]]);
      body += `<polyline class="ln ${cls}" points="${P(s)}"/>`;
    } else if (L.type === "band" && L.lo.length) {
      body += `<polygon class="band ${cls}" points="${P(L.hi)} ${P([...L.lo].reverse())}"/>`;
    } else if (L.type === "bars") {
      const base = y.log ? y.min : Math.max(y.min, 0);
      for (const b of L.bars) {
        if (!(b.y > base)) continue;
        const x0 = X(b.x0), x1 = X(b.x1), top = Y(b.y);
        body += `<rect class="bar ${cls}" x="${x0 + 1}" width="${Math.max(1, x1 - x0 - 2)}" y="${top}" height="${Y(base) - top}">`
          + (b.title ? `<title>${esc(b.title)}</title>` : "") + `</rect>`;
      }
    } else if (L.type === "cells") {
      for (const c of L.cells) {
        const x0 = X(c.x0), x1 = X(c.x1), y0 = Y(c.y0), y1 = Y(c.y1);
        body += `<rect class="hcell ${cls}" x="${x0}" width="${x1 - x0 + 0.3}" y="${y1}" height="${y0 - y1 + 0.3}" fill-opacity="${c.v.toFixed(3)}">`
          + (c.title ? `<title>${esc(c.title)}</title>` : "") + `</rect>`;
      }
    } else if (L.type === "errs") {
      for (const [a, b, lo, hi, t] of L.pts) {
        const cx = X(a);
        body += `<g class="err ${cls}"><line x1="${cx}" x2="${cx}" y1="${Y(lo)}" y2="${Y(hi)}"/>`
          + `<line x1="${cx - 2.5}" x2="${cx + 2.5}" y1="${Y(lo)}" y2="${Y(lo)}"/><line x1="${cx - 2.5}" x2="${cx + 2.5}" y1="${Y(hi)}" y2="${Y(hi)}"/>`
          + `<circle cx="${cx}" cy="${Y(b)}" r="2.6">${t ? `<title>${esc(t)}</title>` : ""}</circle></g>`;
      }
    } else if (L.type === "dots") {
      for (const [a, b, t] of L.pts) {
        body += `<circle class="dot ${cls}" cx="${X(a)}" cy="${Y(b)}" r="${L.r || 3}">${t ? `<title>${esc(t)}</title>` : ""}</circle>`;
      }
    } else if (L.type === "hline") {
      body += `<line class="ref ${cls}" x1="${PAD.l}" x2="${w - PAD.r}" y1="${Y(L.y)}" y2="${Y(L.y)}"/>`;
      if (L.label) body += `<text class="ref-label ${cls}" x="${w - PAD.r - 4}" y="${Y(L.y) - 4}" text-anchor="end">${L.label}</text>`;
    }
  }
  return `<svg class="chart" viewBox="0 0 ${w} ${h}" preserveAspectRatio="xMidYMid meet">
    <defs><clipPath id="${id}"><rect x="${PAD.l}" y="${PAD.t}" width="${w - PAD.l - PAD.r}" height="${h - PAD.t - PAD.b}"/></clipPath></defs>
    ${g}<g clip-path="url(#${id})">${body}</g>
    <rect class="frame" x="${PAD.l}" y="${PAD.t}" width="${w - PAD.l - PAD.r}" height="${h - PAD.t - PAD.b}"/>
  </svg>`;
}
