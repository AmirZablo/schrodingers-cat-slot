// The live statistics panel: "You" (your own play) and "Lab" (only the spins the
// simulator played during "Leave for the night": a developer verification tool).
//
// All counting is done in Python (app/tracker.py, using the simulator's SimStats);
// this file only draws the snapshot the worker sends after each round.

import { chart, compact } from "./charts.js";
import { $, eur } from "./ui.js";
import { badgesCard } from "./badges.js";

let exact = null, cfg = null, sessions = null;
let tab = "you";
let last = null;

const pct = (v, d = 2) => (v == null ? "—" : (100 * v).toFixed(d) + "%");
const oneIn = (p) => (p > 0 ? "1 in " + Math.round(1 / p).toLocaleString() : "—");
const int = (n) => n.toLocaleString();

export function initStats(exactReport, config, sessionReport) {
  exact = exactReport;
  sessions = sessionReport;
  cfg = config;
  $("stats-tabs").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-tab]");
    if (!b) return;
    tab = b.dataset.tab;
    for (const x of $("stats-tabs").children) x.setAttribute("aria-selected", x === b);
    if (last) renderStats(last);
  });
}

export function renderStats(snap) {
  last = snap;
  $("stats-body").innerHTML = tab === "you" ? youTab(snap) : labTab(snap);
}

// ---------------------------------------------------------------- pieces
const card = (title, body, note = "", cls = "") =>
  `<section class="card ${cls}"><h3>${title}</h3>${body}${note ? `<p class="note">${note}</p>` : ""}</section>`;

const tile = (label, value, sub = "") =>
  `<div class="tile"><div class="t-label">${label}</div><div class="t-value">${value}</div>${sub ? `<div class="t-sub">${sub}</div>` : ""}</div>`;

const empty = (msg) => `<p class="empty">${msg}</p>`;

// Session percentiles (reports/sessions.json) for a bet: n, and the net result in
// bets of the q-th percentile player after n spins.
function sessionTable(betCents) {
  if (!sessions) return null;
  const keys = Object.keys(sessions.by_bet);
  const key = keys.reduce((best, k) => (Math.abs(k * 100 - betCents) < Math.abs(best * 100 - betCents) ? k : best), keys[0]);
  return { n: sessions.n, ...sessions.by_bet[key], key };
}

// RTP convergence, as in a PAR sheet: confidence limits RTP ± z·σ/√n
// (90%: z = 1.645, the volatility index VI = 1.645σ; 95%: z = 1.96), on a log axis.
// Those limits describe the MEAN; the dotted line is the MEDIAN simulated player,
// which sits below 96% for a long time because the sum of a heavy-tailed variable
// is skewed (most players never meet the rare big wins that pay for the RTP).
function funnel(pts, sigma, xLabel, tbl) {
  const N = pts[pts.length - 1][0];
  const mu = 100 * exact.rtp.TOTAL;
  const run = pts.filter((p) => p[0] > 0 && p[1] > 0).map((p) => [p[0], 100 * p[2] / p[1]]);
  const xmax = Math.max(100, N);
  const layers = [];
  if (sigma) {
    const xs = [];
    for (let k = 0; k <= 80; k++) xs.push(10 ** (Math.log10(xmax) * k / 80));
    for (const [z, cls] of [[1.96, "band-2"], [1.645, "band-1"]]) {
      layers.push({ type: "band", cls, hi: xs.map((n) => [n, mu + 100 * z * sigma / Math.sqrt(n)]),
                    lo: xs.map((n) => [n, mu - 100 * z * sigma / Math.sqrt(n)]) });
    }
  }
  layers.push({ type: "hline", y: mu, cls: "exact", label: `RTP ${mu.toFixed(2)}%` });
  if (tbl) {
    const med = tbl.n.map((n, i) => [n, 100 * (1 + tbl.pct["50"][i] / n)]).filter((p) => p[0] <= xmax);
    layers.push({ type: "line", pts: med, cls: "median" });
  }
  layers.push({ type: "line", pts: run, cls: "you" });
  if (run.length) layers.push({ type: "dots", pts: [[...run[run.length - 1], `${run[run.length - 1][1].toFixed(2)}% after ${int(N)}`]], cls: "you", r: 3.5 });
  const ys = run.map((p) => p[1]);
  const ymax = Math.min(400, Math.max(200, ...ys.map((v) => Math.ceil(v / 50) * 50)));
  return chart({ w: 380, h: 200, x: { min: 1, max: xmax, log: true, label: xLabel },
                 y: { min: 0, max: ymax, label: "RTP %", fmt: (v) => v + "%" }, layers });
}

const legend = (items) => `<div class="legend">${items.map(([cls, label]) => `<span><i class="${cls}"></i>${label}</span>`).join("")}</div>`;

// Player-session fan: percentiles of the net result of simulated players after n
// spins (5–95, 10–90, 25–75, median), in euros at your average bet; your path on top.
function bankroll(path, n, staked, tbl, betEur) {
  const net = path.filter((p) => p[3] != null).map((p) => [p[0], (p[2] - p[1]) / 100]);
  const xmax = Math.max(100, Math.min(Math.ceil(n * 1.25), tbl ? tbl.n[tbl.n.length - 1] : n), n);
  const layers = [];
  const ys = net.map((p) => p[1]);
  if (tbl) {
    const idx = tbl.n.map((v, i) => i).filter((i) => tbl.n[i] <= xmax);
    const P = (q) => [[0, 0], ...idx.map((i) => [tbl.n[i], tbl.pct[q][i] * betEur])];
    for (const [lo, hi, cls] of [["5", "95", "fan-1"], ["10", "90", "fan-2"], ["25", "75", "fan-3"]]) {
      layers.push({ type: "band", lo: P(lo), hi: P(hi), cls });
    }
    layers.push({ type: "line", pts: P("50"), cls: "median" });
    ys.push(...P("5").map((p) => p[1]), ...P("95").map((p) => p[1]));
  }
  layers.push({ type: "line", pts: [[0, 0], [xmax, -(1 - exact.rtp.TOTAL) * xmax * betEur]], cls: "exact" });
  layers.push({ type: "hline", y: 0, cls: "zero" });
  layers.push({ type: "line", pts: net, cls: "you" });
  const lo = Math.min(-10, ...ys), hi = Math.max(10, ...ys);
  return chart({ w: 380, h: 190, x: { min: 0, max: xmax, label: "round" },
                 y: { min: lo, max: hi, label: "net €", fmt: (v) => "€" + compact(v) }, layers });
}

function pAhead(tbl, n) {
  if (!tbl || n < 1) return null;
  let i = 0;
  while (i + 1 < tbl.n.length && tbl.n[i + 1] <= n) i++;
  return { n: tbl.n[i], p: tbl.p_ahead[i] };
}

// Win distribution: your frequency per bucket (bars) against the exact
// probability (dots), log scale so the 1-in-a-million buckets are visible.
function distribution(buckets, n) {
  if (!n) return empty("No spins yet.");
  const k = (v) => (v >= 1000 ? v / 1000 + "k" : String(v));
  const short = exact.buckets.map((b) => (b.lo === 0 && b.hi === 0 ? "0" : b.lo === 0 ? "<1" : k(b.lo)));
  const ymin = 10 ** Math.floor(Math.log10(Math.min(1e-4, 0.5 / n)));
  const bars = buckets.map((c, i) => ({ x0: i, x1: i + 1, y: c / n,
    title: `${exact.buckets[i].range}: ${int(c)} spins (expected ${(n * exact.buckets[i].p).toFixed(1)})` }));
  const dots = exact.buckets.map((b, i) => [i + 0.5, b.p, `${b.range}: exact ${oneIn(b.p)}`]);
  return chart({ w: 380, h: 190,
    x: { min: 0, max: buckets.length, ticks: short.map((_, i) => i + 0.5), fmt: (v) => short[Math.floor(v)], label: "win (× bet)" },
    y: { min: ymin, max: 1, log: true, label: "share of spins" },
    layers: [{ type: "bars", bars, cls: "you" }, { type: "dots", pts: dots, cls: "exact" }] });
}

function fmtRow(r, v) {
  if (v == null) return "—";
  if (r.name.startsWith("RTP")) return pct(v);
  if (r.name.includes("mean")) return v.toFixed(2);
  if (r.name.includes("per spin")) return oneIn(v);
  return v < 0.01 ? oneIn(v) : pct(v, 1);
}

function zBadge(z) {
  if (z == null) return `<span class="z na" title="not enough data for an error estimate">—</span>`;
  const a = Math.abs(z);
  const cls = a < 2 ? "ok" : a < 3 ? "warn" : "bad";
  const sign = a < 0.05 ? "" : z > 0 ? "+" : "−";
  return `<span class="z ${cls}">${sign}${a.toFixed(1)}</span>`;
}

function zTable(rows) {
  rows = rows.filter((r) => !r.name.startsWith("bucket"));
  if (!rows.length) return empty("Play a few spins to start the comparison.");
  return `<table class="ztable"><thead><tr><th>statistic</th><th>exact</th><th>observed</th><th>z</th></tr></thead><tbody>`
    + rows.map((r) => `<tr title="standard error ${r.se == null ? "unknown" : r.se.toPrecision(3)} (${r.method})">
        <td>${r.name}</td><td>${fmtRow(r, r.exact)}</td><td>${fmtRow(r, r.sim)}</td><td>${zBadge(r.z)}</td></tr>`).join("")
    + `</tbody></table>`;
}

function counters(f) {
  const jp = Object.entries(f.jackpot_drops).map(([t, n]) => `${t} ${n}`).join(", ") || "none";
  return `<p class="counts">Bonuses <b>${f.triggers}</b> (alive ${f.alive}, dead ${f.dead}) ·
    Grands <b>${f.grands}</b> · Jackpots <b>${jp}</b> · Meter fills <b>${f.hl_fills}</b></p>`;
}

// Nine Lives: each bonus is a random walk of the lives counter; the exact
// curve is E[lives after t free spins] from the Markov chain (0 absorbing, 9 cap).
function nineLives(walks) {
  if (!walks.length) return empty("No Nine Lives bonus yet: it starts when the box opens with the cat alive.");
  const nl = cfg.bonus.nine_lives, p = exact.features.nine_lives.p_lives_change;
  const longest = Math.max(...walks.map((w) => w.length - 1));
  const T = Math.max(30, Math.min(120, longest));
  let dist = Array(nl.max_lives + 1).fill(0);
  dist[nl.start_lives] = 1;
  const mean = [[0, nl.start_lives]];
  for (let t = 1; t <= T; t++) {
    const nx = Array(nl.max_lives + 1).fill(0);
    nx[0] = dist[0];
    for (let l = 1; l <= nl.max_lives; l++) {
      nx[l - 1] += dist[l] * p["-1"];
      nx[l] += dist[l] * p["0"];
      nx[Math.min(nl.max_lives, l + 1)] += dist[l] * p["1"];
    }
    dist = nx;
    mean.push([t, dist.reduce((s, q, l) => s + q * l, 0)]);
  }
  const layers = walks.map((w, i) => ({ type: "line", cls: i === walks.length - 1 ? "walk last" : "walk",
                                        pts: w.map((l, t) => [t, l]) }));
  layers.push({ type: "line", pts: mean, cls: "exact" });
  return chart({ w: 380, h: 180, x: { min: 0, max: T, label: "free spin" },
                 y: { min: 0, max: nl.max_lives, ticks: [0, 3, 6, 9], label: "lives" }, layers });
}

// Hold & Win: how many of the 15 cells were filled when the respins ran out.
// The board is a Markov chain on (coins, respins left); the exact distribution of
// the final count comes from the calculator. Bars: yours; dots: exact.
function holdWin(f) {
  const n = f.dead;
  if (!n) return empty("No Hold & Win bonus yet: it starts when the box opens with the cat dead.");
  const dist = exact.features.hold_and_win.final_coins_dist;
  const ks = Object.keys(dist).map(Number);
  const lo = Math.min(...ks), hi = 15;
  const bars = [], dots = [];
  for (let k = lo; k <= hi; k++) {
    const p = dist[String(k)] || 0;
    bars.push({ x0: k - 0.5, x1: k + 0.5, y: f.hw_final[k] / n,
                title: `${k} coins: ${f.hw_final[k]} of ${n} (expected ${(n * p).toFixed(1)})` });
    dots.push([k, Math.max(p, 1e-4), `${k} coins: exact ${p < 0.01 ? oneIn(p) : pct(p, 1)}`]);
  }
  return chart({ w: 380, h: 180, x: { min: lo - 0.5, max: hi + 0.5, ticks: [...Array(hi - lo + 1).keys()].map((i) => i + lo),
                 fmt: (v) => (v === 15 ? "15★" : v), label: "coins on the board at the end (15 = Grand)" },
                 y: { min: 1e-4, max: 1, log: true, label: "share of bonuses" },
                 layers: [{ type: "bars", bars, cls: "you" }, { type: "dots", pts: dots, cls: "exact" }] });
}

function hwNote(f) {
  const h = exact.features.hold_and_win;
  const mine = f.dead ? `; yours ${(f.hw_final.reduce((s, c, k) => s + c * k, 0) / f.dead).toFixed(2)} coins, ${(f.hw_win / f.dead).toFixed(1)}× over ${f.dead} bonus${f.dead > 1 ? "es" : ""}` : "";
  return `Start: ${cfg.bonus.hold_and_win.start_coins} coins and ${cfg.bonus.hold_and_win.respins} respins; each empty cell catches a coin with p = ${cfg.bonus.hold_and_win.p_coin_per_cell}, and any new coin resets the respins.
    Exact: ${h.expected_final_coins.toFixed(2)} coins, ${h.ev_bets.toFixed(1)}× the bet, Grand ${oneIn(h.p_grand)} bonuses${mine}.`;
}

// Half-Life: the chance the nucleus lasts until the prize reaches m × base.
// Exact: 1/m (a fair game). Yours: Kaplan–Meier, since a collect only says
// "it lasted at least this long" (a censored observation).
function halfLife(km, rounds) {
  if (!rounds.length) return empty("No Half-Life round yet: fill the Geiger meter.");
  const cap = cfg.half_life.cap_half_lives;
  const M = 2 ** cap;
  const exactPts = [[1, 1], [M, 1 / M]];
  const pow2 = [...Array(cap + 1).keys()].map((k) => 2 ** k).filter((_, k) => k % 2 === 0);
  return chart({ w: 380, h: 190,
    x: { min: 1, max: M, log: true, ticks: pow2, fmt: (v) => v + "×", label: "prize multiplier m" },
    y: { min: 1 / M, max: 1, log: true, ticks: pow2.map((v) => 1 / v), fmt: (v) => v === 1 ? "1" : "1/" + Math.round(1 / v), label: "P(reach m)" },
    layers: [{ type: "line", pts: exactPts, cls: "exact" }, { type: "step", pts: km, cls: "you", to: Math.max(...rounds.map((r) => r[0])) },
             { type: "dots", pts: rounds.filter((r) => !r[1]).map((r) => [r[0], km.filter((k) => k[0] <= r[0]).pop()[1], `collected at ${r[0].toFixed(2)}×`]), cls: "censor", r: 2.5 }] });
}

function ccdfAt(x) {
  const keys = Object.keys(exact.ccdf).map(Number).sort((a, b) => a - b);
  const k = keys.find((v) => v >= x);
  return k == null ? 0 : exact.ccdf[String(k.toFixed(1))] ?? exact.ccdf[String(k)];
}

function bestLine(m) {
  const best = m && m.best ? `${eur(m.best.cents)} (${m.best.x.toFixed(1)}×, round ${int(m.best.round)})` : "—";
  return `<p class="counts">Biggest win <b>${best}</b> · longest run without winning back the stake
    <b>${int(m ? m.longest_dry : 0)}</b> spins</p>`;
}

// ---------------------------------------------------------------- lab: in-depth panels

// Where the return comes from: each component, lab against exact.
function components(e) {
  const r = exact.rtp;
  const rows = [
    ["Base game", e.rtp_components.base, r["base game ways"] + r["base game scatter pays"]],
    ["Nine Lives", e.rtp_components.nine_lives, r["Nine Lives"]],
    ["Hold & Win", e.rtp_components.hold_win, r["Hold & Win"]],
    ["Half-Life", e.rtp_components.half_life, r["Half-Life"]],
    ["Jackpots", e.rtp_components.jackpots, r.jackpots],
  ];
  const max = Math.max(...rows.flatMap(([, a, b]) => [a, b]));
  return `<table class="comp">${rows.map(([k, lab, ex]) => `<tr><td>${k}</td>
    <td class="bars"><i class="lab" style="width:${(100 * lab / max).toFixed(1)}%"></i><i class="ex" style="width:${(100 * ex / max).toFixed(1)}%"></i></td>
    <td class="num">${pct(lab)}</td><td class="num muted">${pct(ex)}</td>
    <td class="num ${Math.abs(lab - ex) > 0.02 ? "far" : ""}">${lab >= ex ? "+" : "−"}${(100 * Math.abs(lab - ex)).toFixed(2)}</td></tr>`).join("")}
    <tr class="hd"><td></td><td>${legend([["k-you", "lab"], ["k-exact", "exact"]])}</td><td>lab</td><td>exact</td><td>pts</td></tr></table>`;
}

// A batch's RTP: the lab's batches against the exact law of the mean of B rounds (phi^B, inverted by FFT
// in the calculator), with the counting noise expected from that many batches.
function batchLaw(e) {
  const xs = e.batch_rtp, B = e.batch_spins, L = exact.batch_law && exact.batch_law[String(B)];
  if (!xs || xs.length < 20) return empty("Needs at least 20 batches: one night of 10⁴ spins or more.");
  if (!L) return empty(`No exact law for batches of ${int(B)} spins (nights from an older version of the lab).`);
  const n = xs.length, cdf = [];
  let acc = 0;
  for (const p of L.pmf) { acc += p; cdf.push(acc); }
  const P = (x) => {                         // exact P(batch RTP < x), linear inside a grid cell
    const t = (x - L.shift) / L.step, i = Math.floor(t);
    if (i < 0) return 0;
    if (i >= cdf.length) return 1;
    return (i ? cdf[i - 1] : 0) + (t - i) * L.pmf[i];
  };
  const q = (u) => L.shift + L.step * (cdf.findIndex((c) => c >= u) + 1);
  const lo = Math.max(0, q(0.002)), hi = q(0.985);
  const nb = Math.max(8, Math.min(24, Math.round(1.5 * Math.sqrt(n)))), w = (hi - lo) / nb;
  // lab: counts per bin as points with sqrt(N) error bars; exact: the density, scaled to the bin width
  const counts = Array(nb).fill(0);
  let below = 0, above = 0;
  for (const v of xs) { if (v < lo) below++; else if (v >= hi) above++; else counts[Math.floor((v - lo) / w)]++; }
  const errs = counts.map((c, i) => {
    const x = lo + (i + 0.5) * w, p = P(lo + (i + 1) * w) - P(lo + i * w), s = Math.sqrt(Math.max(c, 1)) / n;
    return [100 * x, c / n, Math.max(0, c / n - s), c / n + s,
      `${(100 * (x - w / 2)).toFixed(0)}–${(100 * (x + w / 2)).toFixed(0)}%: ${c} of ${n} batches (exact ${(n * p).toFixed(1)})`];
  });
  const curve = [];
  for (let i = 0; i <= 160; i++) {
    const x = lo + (hi - lo) * i / 160, h = w / 2;
    curve.push([100 * x, P(x + h) - P(x - h)]);   // probability of a bin centred at x
  }
  // chi-square on the bins plus the two overflow bins
  const t = chiSquare([below, ...counts, above],
    [P(lo), ...counts.map((_, i) => P(lo + (i + 1) * w) - P(lo + i * w)), 1 - P(hi)]);
  const verdict = t.p < 0.001 ? "a real disagreement" : t.p < 0.01 ? "tension worth a closer look" : "consistent with the exact law";
  const ymax = Math.max(...errs.map((r) => r[3]), ...curve.map((r) => r[1])) * 1.12;
  const vline = (x, cls) => ({ type: "line", pts: [[100 * x, 0], [100 * x, ymax]], cls });
  const sorted = [...xs].sort((a, b) => a - b), labMed = sorted[Math.floor(n / 2)], exMed = q(0.5), mu = exact.rtp.TOTAL;
  return chart({ w: 380, h: 190, x: { min: 100 * lo, max: 100 * hi, label: `RTP of a batch of ${int(B)} spins (%)`, fmt: (v) => v.toFixed(0) },
    y: { min: 0, max: ymax, label: "share of batches", fmt: (v) => (100 * v).toFixed(0) + "%" },
    layers: [vline(mu, "k-mean"), vline(exMed, "k-median"), { type: "line", pts: curve, cls: "exact" }, { type: "errs", pts: errs, cls: "you" }] })
    + legend([["k-dot", `lab (${int(n)} batches, ±√N)`], ["k-exact", "exact law"],
              ["k-mean", `mean ${pct(mu, 1)}`], ["k-median", `median ${pct(exMed, 1)} (lab ${pct(labMed, 1)})`]])
    + `<p class="counts">χ² = ${t.chi.toFixed(1)} on ${t.dof} degrees of freedom, p = ${t.p < 0.001 ? t.p.toExponential(1) : t.p.toFixed(2)}: ${verdict}.
      ${above ? `${above} batch${above > 1 ? "es" : ""} beyond the right edge.` : ""}</p>`
    + `<p class="note">Each batch's RTP is the mean of ${int(B)} independent rounds. Its exact law is the characteristic function of
      one round raised to the power ${int(B)}, inverted by FFT. It is still far from a Gaussian: skewness ${L.skew.toFixed(1)}, one
      round's divided by √${int(B)}. Most batches return less than the RTP, and the few holding a big win pay for the mean, which is
      why the median sits below the mean. Jackpots and Half-Life enter as a shift by their RTP, a close approximation.</p>`;
}

// Nine Lives length: the absorbing walk's exact law against the lab's bonuses.
// ---------------------------------------------------------------- lab: sections 2-4 (new panels)
const fmtP = (p) => (p < 0.001 ? p.toExponential(1) : p.toFixed(2));
const verdictOf = (p) => (p < 0.001 ? "a real disagreement" : p < 0.01 ? "tension worth a closer look" : "consistent with the exact law");
const testLine = (t) => `<p class="counts">χ² = ${t.chi.toFixed(1)} on ${t.dof} degrees of freedom, p = ${fmtP(t.p)}: ${verdictOf(t.p)}.</p>`;
const missing = (what) => empty(`No ${what} recorded yet: run a night (nights from before this panel did not record it).`);

// Empirical survival of a histogram (bins of width w starting at 0): P(X >= edge) at each left edge,
// drawn only up to the last non-empty bin, plus exact counting bands around a reference survival.
function survivalLayers(hist, w, exactS, xmax) {
  const n = hist.reduce((a, b) => a + b, 0);
  const lab = [], b1lo = [], b1hi = [], b2lo = [], b2hi = [], ex = [];
  let ge = n, last = 0;
  hist.forEach((c, i) => { if (c) last = i; });
  const floor = 0.3 / n;
  for (let i = 0; i <= Math.min(hist.length - 1, Math.ceil(xmax / w)); i++) {
    const x = i * w, S = exactS(x), mu = n * S;
    if (i <= last) lab.push([x, ge / n]);
    ge -= hist[i];
    ex.push([x, Math.max(S, floor)]);
    if (mu >= 0.5) {
      const q = (u) => Math.max(countQuantile(mu, n, u) / n, floor);
      b1lo.push([x, q(0.16)]); b1hi.push([x, q(0.84)]); b2lo.push([x, q(0.025)]); b2hi.push([x, q(0.975)]);
    }
  }
  const stair = (pts) => pts.flatMap(([x, y], i) => (i ? [[x, pts[i - 1][1]], [x, y]] : [[x, y]]));
  return { n, floor, last: last * w,
    layers: [{ type: "band", lo: stair(b2lo), hi: stair(b2hi), cls: "exact2" }, { type: "band", lo: stair(b1lo), hi: stair(b1hi), cls: "exact" },
             { type: "step", pts: ex, cls: "exact" }, { type: "step", pts: lab, to: (last + 1) * w, cls: "you" }] };
}

// Section 2: where the return lives. Share of the reels return paid by wins of x or more.
function whereLives(e) {
  const f = e.features, bw = f.bucket_won;
  if (!bw || !bw.length || !f.won_reels) return missing("win amounts");
  const B = exact.buckets, total = f.won_reels;
  const curve = Object.entries(exact.return_ge).map(([x, v]) => [Number(x), v]).filter(([x]) => x >= 1);
  const errs = [];
  for (let i = 1; i < B.length; i++) {
    if (B[i].lo < 1) continue;
    let won = 0, v = 0;
    for (let j = i; j < B.length; j++) { won += bw[j]; if (f.buckets[j]) v += bw[j] ** 2 / f.buckets[j]; }
    const sh = won / total, se = Math.sqrt(v) / total;
    const exv = B.slice(i).reduce((a, b) => a + b.rtp_share, 0) / B.reduce((a, b) => a + (b.rtp_share || 0), 0);
    errs.push([B[i].lo, sh, Math.max(0, sh - se), Math.min(1, sh + se), `wins ≥ ${B[i].lo}×: ${pct(sh, 1)} of the lab's reels return (exact ${pct(exv, 1)})`]);
  }
  const half = curve.find(([, v]) => v <= 0.5) || curve[curve.length - 1];
  // P(win >= x), read at the largest stored threshold <= x (the grid includes the round values 1, 2, 5, 10, ...)
  const cc = Object.entries(exact.ccdf).map(([k, v]) => [Number(k), v]).sort((a, b) => a[0] - b[0]);
  const ccdf = (x) => cc.filter(([k]) => k <= x + 1e-9).pop()[1];
  const r100 = curve.find(([x]) => x >= 100);
  return chart({ w: 380, h: 180, x: { min: 1, max: B[B.length - 1].lo, log: true, label: "win size x (× the bet)" },
    y: { min: 0, max: 1, label: "share of the return", fmt: (v) => (100 * v).toFixed(0) + "%" },
    layers: [{ type: "line", pts: curve, cls: "exact" }, { type: "errs", pts: errs, cls: "you" }] })
    + legend([["k-dot", "lab (± its counting noise)"], ["k-exact", "exact"]])
    + `<p class="note">The share of the reels-and-bonus return paid by wins of x× the bet or more. Half of it comes from wins of
      about ${half[0].toFixed(0)}× or more, which land once every ${int(Math.round(1 / ccdf(half[0])))} spins; ${pct(r100[1], 0)} comes from wins of
      100× or more (once every ${int(Math.round(1 / ccdf(100)))} spins). Until a run has seen enough of those, its RTP is mostly the
      small wins and reads low: this curve is why the RTP converges slowly. The lab's error bars come from the counts
      in each win bucket, and they grow at the big wins, where the counts are smallest.</p>`;
}

// Section 2: the chance of being ahead after n spins, and of being ahead by 10% and 50% or more.
// Exact: P(R_n >= y) with R_n = S_n / n + (Half-Life + jackpot RTP), read off the calculator's FFT on the
// lab's own 5% bins; the lab: its blocks of 10 ... 10,000 spins, binned with the same thresholds.
const AHEAD_LEVELS = [[1.0, "lvl0", "ahead"], [1.1, "lvl1", "ahead by 10% or more"], [1.5, "lvl2", "ahead by 50% or more"]];
function ahead(e) {
  const F = exact.return_fan, a = e.features.ahead || {};
  const ns = F.n, step = F.step;
  const bin = (y) => Math.round(y / step);
  const exAt = (n, y) => F.sv[String(n)][bin(y)];
  const layers = AHEAD_LEVELS.map(([y, cls]) => ({ type: "line", pts: ns.map((n) => [n, exAt(n, y)]), cls: "lvl " + cls }));
  const hist = a.hist || [];
  let chi = 0, dof = 0, N0 = 0;
  const pts = { lvl0: [], lvl1: [], lvl2: [] };
  (a.k || []).forEach((k, i) => {
    const h = hist[i] || [], N = h.reduce((u, v) => u + v, 0);
    if (!N) return;
    N0 += N;
    const sv = F.sv[String(k)];
    const probs = sv.map((v, j) => (j < sv.length - 1 ? Math.max(0, v - sv[j + 1]) : v));
    if (N >= 10) { const t = chiSquare(h, probs); if (t.dof > 0) { chi += t.chi; dof += t.dof; } }
    if (N < 3) return;
    for (const [y, cls, name] of AHEAD_LEVELS) {
      const c = h.slice(bin(y)).reduce((u, v) => u + v, 0), p = c / N, pe = exAt(k, y), se = Math.sqrt(pe * (1 - pe) / N);
      pts[cls].push([k, p, Math.max(0, p - se), p + se,
        `${int(N)} blocks of ${int(k)} spins: ${int(c)} ${name} (${pct(p, 1)}; exact ${pct(pe, 1)} ± ${pct(se, 1)})`]);
    }
  });
  for (const cls in pts) if (pts[cls].length) layers.push({ type: "errs", pts: pts[cls], cls: "lvl " + cls });
  let test;
  if (N0) {
    const p = dof ? gammaQ(dof / 2, chi / 2) : 1;
    test = `<p class="counts">Lab blocks, returns in 5% bins against the exact law: χ² = ${chi.toFixed(1)} on ${dof} degrees of freedom,
      p = ${fmtP(p)}: ${verdictOf(p)}. (Blocks of different sizes share spins, so this is a guide.)</p>`;
  } else if (a.n && a.n.some((v) => v)) {
    test = `<p class="counts">The lab's earlier nights recorded only whether a block was ahead, not by how much: run a night to add the lab's points.</p>`;
  } else test = `<p class="counts">No lab blocks yet: run a night to add the lab's points.</p>`;
  const ah = exact.ahead, peak = Object.entries(ah).reduce((r, [n, p]) => (p > r[1] ? [Number(n), p] : r), [0, 0]);
  const at = (n, y) => pct(exAt(n, y), 1);
  return chart({ w: 380, h: 190, x: { min: 1, max: 1e5, log: true, label: "spins played n" },
    y: { min: 0, max: 0.4, label: "P(ahead after n spins)", fmt: (v) => (100 * v).toFixed(0) + "%" }, layers })
    + legend([["k-lvl0", "ahead (return ≥ 100%)"], ["k-lvl1", "ahead by 10% or more"], ["k-lvl2", "ahead by 50% or more"],
      ["k-labdot", "dots: the lab (±1σ), coloured like their line"]])
    + test
    + `<p class="note">The chance that n spins return at least their stake (gold), at least 110% of it, and at least 150%.
      Being ahead at all peaks at ${pct(peak[1], 0)} near ${int(peak[0])} spins, then the ${pct(1 - exact.rtp.TOTAL, 0)} edge takes over:
      ${at(10000, 1)} after 10,000 spins, ${at(100000, 1)} after 100,000. A big profit fades much faster: ahead by 50% or more is
      ${at(30, 1.5)} after 30 spins, ${at(1000, 1.5)} after 1,000. The bump in the break-even curve past 30,000 spins is real, not noise: that far into a session
      only a max win (5,000×) can still cover the gap, and the chance of seeing one grows with n.
      Exact: P(S<sub>n</sub> ≥ (y − ${(F.shift).toFixed(3)})·n), with S<sub>n</sub> the reels-and-bonus win of n spins (φ<sup>n</sup>, inverted by FFT)
      and Half-Life and jackpots counted at their average value. The lab cuts its spins into consecutive blocks of each size.</p>`;
}

// Section 3: Half-Life. The lab collects at once; the recorded decay times judge every strategy on the same nuclei.
function halfLifePanel(e) {
  const h = e.features.hl_T, w = e.features.hl_bin || 0.1;
  const n = h ? h.reduce((a, b) => a + b, 0) : 0;
  if (!n) return missing("Half-Life decay times");
  const cap = (h.length - 1) * w;
  const sv = survivalLayers(h, w, (t) => 2 ** -t, cap);
  const top = chart({ w: 380, h: 170, x: { min: 0, max: cap + w, label: "decay time (half-lives)" },
    y: { min: sv.floor, max: 1.5, log: true, label: "P(nucleus intact)" }, layers: sv.layers });
  const K = Math.round(cap);
  const S = (k) => h.slice(Math.round(k / w)).reduce((a, b) => a + b, 0) / n;
  const errs = [], band = { lo: [], hi: [] }, mid = [];
  for (let k = 0; k <= K; k++) {
    const m = 2 ** k, v = m * S(k), se = Math.sqrt((m - 1) / n);
    errs.push([k, v, Math.max(0, v - se), v + se, `collect at ${m}×: average ${v.toFixed(2)} B (exact 1 ± ${se.toFixed(2)})`]);
    for (const x of [k - 0.4, k + 0.4]) { band.lo.push([x, Math.max(0, 1 - se)]); band.hi.push([x, 1 + se]); }
  }
  const ymax = Math.max(2.5, ...errs.map((r) => Math.min(r[3], 6))) * 1.05;
  const bottom = chart({ w: 380, h: 170, x: { min: -0.5, max: K + 0.5, ticks: [...Array(K + 1).keys()], fmt: (v) => `${2 ** v}×`, label: "strategy: collect when the prize reaches" },
    y: { min: 0, max: ymax, label: "average payout ÷ B" },
    layers: [{ type: "band", lo: band.lo, hi: band.hi, cls: "exact" }, { type: "hline", y: 1, cls: "exact" }, { type: "errs", pts: errs, cls: "you" }] });
  // chi-square of the decay law on whole half-lives (each nucleus counted once)
  const counts = [], probs = [];
  for (let k = 0; k < K; k++) { counts.push(Math.round(n * (S(k) - S(k + 1)))); probs.push(2 ** -k - 2 ** -(k + 1)); }
  counts.push(Math.round(n * S(K))); probs.push(2 ** -K);
  return top + legend([["k-you", `lab (${int(n)} nuclei)`], ["k-exact", "exact 2^(−t)"], ["k-band", "68% / 95% of labs this size"]])
    + testLine(chiSquare(counts, probs)) + bottom
    + legend([["k-dot", "lab, every strategy on the same nuclei (±1σ)"], ["k-exact", "exact: B for every strategy"]])
    + `<p class="note">The lab collects at once (1×), but it records when each nucleus would have decayed. Top: that decay
      time is exponential, P(T > t) = 2<sup>−t/τ</sup>, a straight line on this log scale (the law of radioactive decay). Bottom: a
      player collecting when the prize reaches 2<sup>k</sup>× wins 2<sup>k</sup>B with probability 2<sup>−k</sup>, so every strategy
      averages B: the prize is a martingale and, with the cap at ${2 ** K}×, optional stopping makes every strategy fair. Choosing
      changes only the risk: the spread grows like √(2<sup>k</sup> − 1), as the widening band and error bars show. All nine strategies
      are judged on the same nuclei, so their points are correlated.</p>`;
}

// Section 3: jackpots. The chance of a drop rises as the pot fills, and the drop amount is uniform.
function jackpotPanel(e) {
  const jp = e.features.jp;
  if (!jp || !Object.keys(jp).length) return missing("jackpot pot levels");
  const tiers = Object.keys(jp), nb = jp[tiers[0]].w.length, nu = jp[tiers[0]].u.length;
  const W = Array(nb).fill(0), D = Array(nb).fill(0), E = Array(nb).fill(0), U = Array(nu).fill(0);
  for (const t of tiers) for (let i = 0; i < nb; i++) { W[i] += jp[t].w[i]; D[i] += jp[t].d[i]; E[i] += jp[t].e[i]; }
  for (const t of tiers) jp[t].u.forEach((c, i) => { U[i] += c; });
  const drops = D.reduce((a, b) => a + b, 0);
  if (!drops) return empty("No jackpot has dropped in the lab yet.");
  const errs = [];
  D.forEach((d, i) => {
    if (!W[i] || !d) return;
    const y = d / W[i], se = Math.sqrt(d) / W[i], f0 = i / nb;
    errs.push([f0 + 0.5 / nb, y, Math.max(0.5, y - se), y + se, `pot ${(100 * f0).toFixed(0)}–${(100 * (f0 + 1 / nb)).toFixed(0)}% of the way: ${d} drops (expected ${E[i].toFixed(1)})`]);
  });
  const curve = [];
  for (let i = 0; i <= 100; i++) { const f = i / 101; curve.push([f, 1 / (1 - f)]); }
  const top = chart({ w: 380, h: 170, x: { min: 0, max: 1, label: "pot level: fraction of the way from seed to cap", fmt: (v) => (100 * v).toFixed(0) + "%" },
    y: { min: 0.5, max: 2 * nb, log: true, label: "drop chance ÷ at seed" },
    layers: [{ type: "line", pts: curve, cls: "exact" }, { type: "errs", pts: errs, cls: "you" }] });
  const tH = chiSquare(D, E.map((v) => v / E.reduce((a, b) => a + b, 0)));
  const nU = U.reduce((a, b) => a + b, 0);
  const uErr = U.map((c, i) => [(i + 0.5) / nu, c / nU, Math.max(0, (c - Math.sqrt(c)) / nU), (c + Math.sqrt(Math.max(c, 1))) / nU,
    `${(100 * i / nu).toFixed(0)}–${(100 * (i + 1) / nu).toFixed(0)}% of the way: ${c} of ${nU} drops`]);
  const bottom = chart({ w: 380, h: 150, x: { min: 0, max: 1, label: "drop amount: fraction of the way from seed to cap", fmt: (v) => (100 * v).toFixed(0) + "%" },
    y: { min: 0, max: Math.max(2.2 / nu, ...uErr.map((r) => r[3])) * 1.1, label: "share of drops", fmt: (v) => (100 * v).toFixed(0) + "%" },
    layers: [{ type: "hline", y: 1 / nu, cls: "exact" }, { type: "errs", pts: uErr, cls: "you" }] });
  const byTier = tiers.map((t) => `${t} ${jp[t].d.reduce((a, b) => a + b, 0)}`).join(" · ");
  return top + legend([["k-dot", "lab, all tiers pooled (±√N)"], ["k-exact", "exact 1 / (1 − f)"]])
    + `<p class="counts">Drops: ${byTier}. Hazard test: χ² = ${tH.chi.toFixed(1)} on ${tH.dof} d.o.f., p = ${fmtP(tH.p)}: ${verdictOf(tH.p)}.</p>`
    + bottom + legend([["k-dot", "lab drop amounts"], ["k-exact", "exact: uniform"]]) + testLine(chiSquare(U, U.map(() => 1 / nu)))
    + `<p class="note">Each pot drops at a hidden point T, uniform between seed S and cap C. Given that it has not dropped at level
      J, T is uniform on (J, C], so a spin adding a drops it with chance a/(C − J): relative to a full pot's start that is
      1/(1 − f), with f the fraction of the way to the cap. Top: that rising hazard. The test compares the drops in each band
      of f with the sum of a/(C − J) over the spins the lab actually played there (the compensator). Bottom: the amounts
      paid are T itself, so they are uniform between seed and cap.</p>`;
}

// Section 4: the RNG. Reel stops should be uniform on every strip.
function stopsPanel(e) {
  const st = e.features.stops;
  if (!st || !st.length || !st[0].reduce((a, b) => a + b, 0)) return missing("reel stops");
  const rows = st.map((r, i) => {
    const n = r.reduce((a, b) => a + b, 0), m = n / r.length;
    const t = chiSquare(r, r.map(() => 1 / r.length));
    const cells = r.map((c, p) => {
      const z = (c - m) / Math.sqrt(m * (1 - 1 / r.length));
      const a = Math.min(1, Math.abs(z) / 3);
      const col = z >= 0 ? `rgba(95, 209, 192, ${a.toFixed(2)})` : `rgba(229, 138, 138, ${a.toFixed(2)})`;
      return `<i style="background:${col}" title="reel ${i + 1}, stop ${p}: ${c} (expected ${m.toFixed(1)}, z = ${z.toFixed(1)})"></i>`;
    }).join("");
    return { t, html: `<tr><td>Reel ${i + 1}</td><td class="strip"><div>${cells}</div></td><td class="num">${r.length}</td>
      <td class="num">${t.chi.toFixed(0)}</td><td class="num ${t.p < 0.01 ? "far" : ""}">${fmtP(t.p)}</td></tr>` };
  });
  const chi = rows.reduce((a, r) => a + r.t.chi, 0), dof = rows.reduce((a, r) => a + r.t.dof, 0), p = gammaQ(dof / 2, chi / 2);
  return `<table class="stops"><tr class="hd"><td></td><td>each stop: deviation from uniform (red low, green high, full colour at 3σ)</td>
      <td>stops</td><td>χ²</td><td>p</td></tr>${rows.map((r) => r.html).join("")}</table>`
    + `<p class="counts">All reels: χ² = ${chi.toFixed(0)} on ${dof} degrees of freedom, p = ${fmtP(p)}: ${verdictOf(p)}.</p>`
    + `<p class="note">The RNG picks each reel's stop uniformly from its strip (PCG64, rejection-sampled, so no modulo bias). Over
      ${int(st[0].reduce((a, b) => a + b, 0))} base-game spins each stop should come up N/L times, with Poisson scatter; a χ² test per
      reel checks it. A test lab (GLI-19, BMM) asks for exactly this, on far more spins. With five reels, a p below 0.05 on one of
      them happens one time in four by chance: look for a pattern, not a single low p.</p>`;
}

// Section 4: independence. Losing streaks follow the geometric law, and one spin says nothing about the next.
function dryPanel(e) {
  const f = e.features, h = f.dry_hist;
  const n = h ? h.reduce((a, b) => a + b, 0) : 0;
  if (!n) return missing("losing streaks");
  const p = exact.stats.hit_frequency, q = 1 - p;
  const sv = survivalLayers(h, 1, (k) => q ** k, h.length - 1);
  const probs = h.map((_, k) => (k === h.length - 1 ? q ** k : p * q ** k));
  const t = chiSquare(h, probs);
  const r = f.lag_n ? (f.lag_11 / f.lag_n - p * p) / (p * q) : 0, z = r * Math.sqrt(f.lag_n);
  const longest = sv.last;
  return chart({ w: 380, h: 170, x: { min: 0, max: Math.max(longest + 2, 12), label: "losing spins in a row k" },
    y: { min: sv.floor, max: 1.5, log: true, label: "P(streak ≥ k)" }, layers: sv.layers })
    + legend([["k-you", `lab (${int(n)} streaks)`], ["k-exact", `exact (1 − h)^k, h = ${pct(p, 1)}`], ["k-band", "68% / 95% of labs this size"]])
    + testLine(t)
    + `<p class="counts">Lag-1 correlation of win / no win: r = ${r.toFixed(4)} over ${int(f.lag_n)} pairs, z = ${z.toFixed(1)}
      (independent spins: r = 0, standard error 1/√n).</p>`
    + `<p class="note">If spins are independent, the number of losing spins before a win is geometric:
      P(streak ≥ k) = (1 − h)<sup>k</sup>, with h the exact hit frequency, a straight line on this log scale. Longest lab streak:
      ${longest} spins. The correlation between one spin's outcome and the next is the simplest test of memory: a game that
      "remembered" (tighter after a win, looser after a loss) would show r ≠ 0 here. Neither test cares about the paytable,
      only about the sequence.</p>`;
}

// Section 4: the other random draws. The box reveal (weighted) and the alive/dead choice (a fair coin).
function drawsPanel(e) {
  const f = e.features, R = f.reveals || {}, Wt = f.reveal_w || {};
  const n = Object.values(R).reduce((a, b) => a + b, 0);
  if (!n) return missing("box reveals");
  const syms = Object.keys(Wt), wsum = syms.reduce((a, s) => a + Wt[s], 0);
  const errs = [], bars = [];
  syms.forEach((s, i) => {
    const c = R[s] || 0, p = c / n, pe = Wt[s] / wsum, se = Math.sqrt(pe * (1 - pe) / n);
    bars.push({ x0: i + 0.6, x1: i + 1.4, y: pe, title: `${s}: weight ${Wt[s]} of ${wsum} = ${pct(pe, 1)}` });
    errs.push([i + 1, p, Math.max(0, p - se), p + se, `${s}: ${c} of ${n} reveals (${pct(p, 1)}; exact ${pct(pe, 1)} ± ${pct(se, 1)})`]);
  });
  const t = chiSquare(syms.map((s) => R[s] || 0), syms.map((s) => Wt[s] / wsum));
  const nb = f.alive + f.dead, pa = f.p_alive, za = nb ? (f.alive - nb * pa) / Math.sqrt(nb * pa * (1 - pa)) : 0;
  return chart({ w: 380, h: 160, x: { min: 0.4, max: syms.length + 0.6, ticks: syms.map((_, i) => i + 1), fmt: (v) => (syms[Math.round(v) - 1] || "").slice(0, 4), label: "what the boxes collapsed to" },
    y: { min: 0, max: Math.max(...errs.map((r) => r[3]), ...bars.map((b) => b.y)) * 1.15, label: "share of reveals", fmt: (v) => (100 * v).toFixed(0) + "%" },
    layers: [{ type: "bars", bars, cls: "exact-bar" }, { type: "errs", pts: errs, cls: "you" }] })
    + legend([["k-dot", `lab (${int(n)} reveals, ±1σ)`], ["k-exactbar", "exact: weight ÷ total"]])
    + testLine(t)
    + `<p class="counts">The box opens: cat alive ${int(f.alive)} of ${int(nb)} (${pct(nb ? f.alive / nb : 0, 1)}; exact ${pct(pa, 0)}),
      z = ${za.toFixed(1)}.</p>`
    + `<p class="note">Two draws besides the reel stops. When boxes land, one symbol is drawn for all of them with the configured
      weights, so a cat (weight 1) is seven times rarer than a coil (weight 7). When the bonus triggers, the cat is alive with
      probability ${pct(pa, 0)}: a fair coin deciding between Nine Lives and Hold & Win. Both are tested like the stops: counts
      against exact probabilities.</p>`;
}

// ---- small exact-statistics helpers (counting bands and a chi-square p-value)
const lnGamma = (z) => {        // Lanczos, g = 7
  const c = [0.99999999999980993, 676.5203681218851, -1259.1392167224028, 771.32342877765313, -176.61502916214059,
    12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7];
  if (z < 0.5) return Math.log(Math.PI / Math.sin(Math.PI * z)) - lnGamma(1 - z);
  z -= 1;
  let x = c[0];
  for (let i = 1; i < 9; i++) x += c[i] / (z + i);
  const t = z + 7.5;
  return 0.5 * Math.log(2 * Math.PI) + (z + 0.5) * Math.log(t) - t + Math.log(x);
};
const gammaQ = (a, x) => {      // regularised upper incomplete gamma Q(a, x)
  if (x <= 0) return 1;
  const lg = lnGamma(a);
  if (x < a + 1) {
    let sum = 1 / a, term = sum;
    for (let n = 1; n < 500; n++) { term *= x / (a + n); sum += term; if (term < sum * 1e-14) break; }
    return 1 - sum * Math.exp(-x + a * Math.log(x) - lg);
  }
  let b = x + 1 - a, c = 1e300, d = 1 / b, h = d;
  for (let i = 1; i < 500; i++) {
    const an = -i * (i - a); b += 2;
    d = an * d + b; if (Math.abs(d) < 1e-300) d = 1e-300;
    c = b + an / c; if (Math.abs(c) < 1e-300) c = 1e-300;
    d = 1 / d; const del = d * c; h *= del;
    if (Math.abs(del - 1) < 1e-14) break;
  }
  return Math.exp(-x + a * Math.log(x) - lg) * h;
};
// Quantile of a count with mean mu out of n trials (binomial; Poisson when small, normal when large).
const countQuantile = (mu, n, q) => {
  if (mu > n / 2) return n - countQuantile(n - mu, n, 1 - q);    // count the failures instead
  if (mu > 60) {
    const z = q < 0.5 ? -Math.sqrt(-2 * Math.log(q)) : Math.sqrt(-2 * Math.log(1 - q));   // rough tail z
    const zq = Math.sign(z) * (Math.abs(z) - (2.515517 + 0.802853 * Math.abs(z) + 0.010328 * z * z)
      / (1 + 1.432788 * Math.abs(z) + 0.189269 * z * z + 0.001308 * Math.abs(z) ** 3));
    return Math.max(0, mu + zq * Math.sqrt(mu * (1 - mu / n)));
  }
  let k = 0, pk = Math.exp(-mu), cum = pk;
  while (cum < q && k < 1000) { k++; pk *= mu / k; cum += pk; }
  return k;
};
// Pearson chi-square of counts against exact probabilities, bins pooled to an expectation of at least 5.
function chiSquare(counts, probs) {
  const n = counts.reduce((a, b) => a + b, 0);
  let chi = 0, bins = 0, c = 0, e = 0;
  for (let i = 0; i < probs.length; i++) {
    c += counts[i]; e += n * probs[i];
    const restE = n * probs.slice(i + 1).reduce((a, b) => a + b, 0);
    if (e >= 5 && restE >= 5) { chi += (c - e) ** 2 / e; bins++; c = 0; e = 0; }
  }
  if (e > 0) { chi += (c - e) ** 2 / e; bins++; }
  const dof = bins - 1;
  return { chi, dof, p: dof > 0 ? gammaQ(dof / 2, chi / 2) : 1 };
}

function nlLength(f) {
  // Normalise by the bonuses whose length was recorded: nights saved before this panel existed
  // count in f.alive but have no lengths, and dividing by f.alive would leave a false plateau.
  const n = (f.nl_len || []).reduce((a, b) => a + b, 0);
  if (!n) return empty(f.alive ? "No lengths recorded yet: run a night (earlier nights did not record them)."
    : "No Nine Lives bonus in the lab yet.");
  const untracked = f.alive - n;
  const pmf = exact.features.nine_lives.length_pmf, M = pmf.length - 1;
  // survival functions S(k) = P(N >= k), both drawn as staircases, with exact counting bands
  const ex = [], b1lo = [], b1hi = [], b2lo = [], b2hi = [];
  let se = 1, kmax = 0;
  const floor = 0.3 / n;
  for (let k = 0; k <= M; k++) {
    if (k) se -= pmf[k - 1];
    const mu = n * Math.max(se, 0);
    if (mu >= 0.5) kmax = k;                     // beyond this, under half a bonus is expected
    const q = (u) => Math.max(countQuantile(mu, n, u) / n, floor);
    ex.push([k, Math.max(se, floor)]);
    b1lo.push([k, q(0.16)]); b1hi.push([k, q(0.84)]); b2lo.push([k, q(0.025)]); b2hi.push([k, q(0.975)]);
  }
  // Lab: the empirical survival of the sorted durations t_1 <= ... <= t_N, P(N >= t_i) = 1 - (i - 1)/N,
  // one point per distinct duration (its first occurrence), ending at 1/N on the longest bonus.
  // Nothing is drawn past the data (lengths of M or more share the histogram's last bin).
  const lab = [];
  let before = 0;                                   // bonuses shorter than k
  f.nl_len.forEach((c, k) => { if (c) { lab.push([k, 1 - before / n]); before += c; } });
  const longest = lab.length ? lab[lab.length - 1][0] : 0;
  const labStair = [];                              // S(k) at every integer up to the longest bonus
  let ge = n;
  for (let k = 0; k <= longest; k++) { labStair.push([k, ge / n]); ge -= f.nl_len[k]; }
  const cut = (pts) => pts.slice(0, kmax + 2);
  const xmax = Math.max(kmax + 1, longest + 1);
  const stair = (pts) => pts.flatMap(([x, y], i) => (i ? [[x, pts[i - 1][1]], [x, y]] : [[x, y]]));
  const t = chiSquare(f.nl_len, pmf);
  const verdict = t.p < 0.001 ? "a real disagreement" : t.p < 0.01 ? "tension worth a closer look" : "consistent with the exact law";
  const [l1, l2] = exact.features.nine_lives.spectrum;
  return chart({ w: 380, h: 180, x: { min: 0, max: xmax, label: "free spins n" },
    y: { min: floor, max: 1.5, log: true, label: "P(bonus lasts ≥ n)" },
    layers: [{ type: "band", lo: stair(cut(b2lo)), hi: stair(cut(b2hi)), cls: "exact2" },
             { type: "band", lo: stair(cut(b1lo)), hi: stair(cut(b1hi)), cls: "exact" },
             { type: "step", pts: cut(ex), cls: "exact" },
             { type: "step", pts: labStair, to: longest + 1, cls: "you" },
             { type: "dots", pts: lab.map(([k, y]) => [k, y, `${int(Math.round(y * n))} of ${int(n)} bonuses lasted ${k}${k === M ? "+" : ""} free spins or more`]), cls: "you", r: 1.8 }] })
    + legend([["k-you", `lab (${int(n)} bonuses)`], ["k-exact", "exact"], ["k-band", "68% / 95% of labs this size"]])
    + (untracked > 0 ? `<p class="counts muted">${int(untracked)} older bonuses have no recorded length and are not shown.</p>` : "")
    + `<p class="counts">χ² = ${t.chi.toFixed(1)} on ${t.dof} degrees of freedom, p = ${t.p < 0.001 ? t.p.toExponential(1) : t.p.toFixed(2)}: ${verdict}.</p>`
    + `<p class="note">Survival function of the bonus length, P(N ≥ n) = e<sub>start</sub> Q<sup>n−1</sup> 1 from the absorbing Markov chain:
      flat at 1 up to 9 (every life must be lost), then geometric, ∝ λ₁<sup>n</sup> with λ₁ = ${l1.toFixed(3)} (λ₂ = ${l2.toFixed(3)}
      is close, so it bends in slowly). Read the tail with care: every point beyond n counts the <i>same</i> few long bonuses,
      so one bonus more or less lifts or drops the whole tail together. The lab curve is the empirical survival of the sorted
      lengths, 1 − (i−1)/N, one dot per length seen, ending at 1/N on the longest bonus; the bands (exact counting quantiles)
      stop where under half a bonus is expected. The χ² test uses each bonus once, so it is the fair verdict.</p>`;
}

// Nine Lives trajectories as a density: where the surviving walks are after t free spins,
// against the exact law of the chain conditioned on survival.
function nlHeat(f) {
  const occ = f.nl_occ, ex = exact.features.nine_lives.occupancy;
  if (!occ || !f.alive) return empty("No Nine Lives bonus in the lab yet.");
  const LV = ex[0].length, T = ex.length - 1;
  const cells = [], labMean = [], exMean = [], exLo = [], exHi = [];
  for (let t = 0; t <= T; t++) {
    const row = occ.slice(t * LV, (t + 1) * LV), alive = row.slice(1).reduce((a, b) => a + b, 0);
    const e = ex[t], s = e.slice(1).reduce((a, b) => a + b, 0);
    if (s > 1e-6) {
      let m = 0, m2 = 0;
      for (let l = 1; l < LV; l++) { m += l * e[l] / s; m2 += l * l * e[l] / s; }
      const sd = Math.sqrt(Math.max(0, m2 - m * m));
      exMean.push([t, m]); exLo.push([t, m - sd]); exHi.push([t, m + sd]);
    }
    if (alive < 10) continue;             // too few walkers left to estimate a density
    let m = 0;
    for (let l = 1; l < LV; l++) {
      const p = row[l] / alive;
      m += l * p;
      if (row[l]) cells.push({ x0: t - 0.5, x1: t + 0.5, y0: l - 0.5, y1: l + 0.5, v: Math.min(1, Math.sqrt(p / 0.45)),
        title: `after ${t} free spins, ${l} lives: ${pct(p, 1)} of the ${int(alive)} still alive (exact ${pct(s ? e[l] / s : 0, 1)})` });
    }
    labMean.push([t, m]);
  }
  return chart({ w: 380, h: 200, x: { min: -0.5, max: T + 0.5, label: "free spins played", fmt: (v) => v.toFixed(0) },
    y: { min: 0.5, max: LV - 0.5, ticks: [1, 3, 5, 7, 9], label: "lives", fmt: (v) => v.toFixed(0) },
    layers: [{ type: "cells", cells, cls: "heat" }, { type: "line", pts: labMean, cls: "k-labmean" },
             { type: "line", pts: exMean, cls: "exact" }, { type: "line", pts: exLo, cls: "k-sd" }, { type: "line", pts: exHi, cls: "k-sd" }] })
    + legend([["k-heat", "lab density"], ["k-labmean", "lab mean"], ["k-exact", "exact mean"], ["k-sd", "exact ± 1σ"]])
    + `<p class="note">Each column is the distribution of lives among the bonuses still running after t free spins (all walks start
      at 9). The exact curves come from the forward equation v<sub>t+1</sub> = v<sub>t</sub>P, conditioned on not being absorbed at 0.
      The drift pulls the walk down, then the conditioned law stops moving: the quasi-stationary (Yaglom) distribution, the
      left eigenvector of the chain's largest eigenvalue, the same one that sets the geometric tail of the length.</p>`;
}

// Waiting for the bonus: spins between triggers, against the geometric law.
function gaps(f) {
  const h = f.gap_hist || [], n = h.reduce((a, b) => a + b, 0);
  if (n < 5) return empty("Needs a few bonuses in the lab.");
  const p = exact.badges.observer.p, q = 1 - p;
  const bars = [], dots = [];
  h.forEach((c, k) => {
    const a = 2 ** k, last = k === h.length - 1, b = 2 ** (k + 1);
    const pe = last ? q ** (a - 1) : q ** (a - 1) - q ** (b - 1);
    bars.push({ x0: k, x1: k + 1, y: c / n, title: `${a}${last ? "+" : "–" + (b - 1)} spins: ${c} of ${n}` });
    dots.push([k + 0.5, Math.max(pe, 1e-5), `exact ${pct(pe, 2)}`]);
  });
  return chart({ w: 380, h: 180, x: { min: 0, max: h.length, ticks: h.map((_, k) => k + 0.5), fmt: (v) => compact(2 ** Math.floor(v)), label: "spins since the last bonus (from)" },
    y: { min: 1e-4, max: 1, log: true, label: "share of bonuses" },
    layers: [{ type: "bars", bars, cls: "you" }, { type: "dots", pts: dots, cls: "exact" }] })
    + `<p class="note">Each spin triggers with the same chance p = 1/${Math.round(1 / p)}, so the wait is geometric: memoryless, a mean of
      ${Math.round(1 / p)} spins, and about ${pct(q ** Math.round(1 / p), 0)} of waits are longer than that mean. No spin is ever "due".</p>`;
}

// ---------------------------------------------------------------- tabs
function youTab(s) {
  const y = s.you, n = y.rounds;
  const rtp = y.staked_cents ? y.won_cents / y.staked_cents : null;
  const se = n ? s.sigma / Math.sqrt(n) : null;
  const tiles = `<div class="tiles">
    ${tile("Rounds", int(n), y.buys ? `incl. ${y.buys} bonus buy${y.buys > 1 ? "s" : ""}` : "")}
    ${tile("Staked", eur(y.staked_cents))}
    ${tile("Won", eur(y.won_cents))}
    ${tile("RTP so far", pct(rtp), se ? `exact ${pct(exact.rtp.TOTAL)} ± ${(164.5 * se).toFixed(1)}% (90% limits)` : `exact ${pct(exact.rtp.TOTAL)}`)}
  </div>`;
  const tbl = sessionTable(s.bet_cents);
  const betEur = s.bet_cents / 100;           // fan in euros at your current bet (a Bonus Buy's price is not a bet)
  const ahead = pAhead(tbl, n);
  const vi = 1.645 * s.sigma;
  const bd = badgesCard(y.badges || {}, exact, s.bet_cents);
  return tiles
    + card(`Badges · ${bd.got} of ${bd.total}`, bd.html + bestLine(y.milestones),
      "A record of what you have seen, with the exact odds of each (the same maths as the PAR sheet). Badges pay nothing, "
      + "cannot be bought and never expire. <b>Only natural spins earn them: a bought bonus never does</b>, so the "
      + "bonus badges (marked “no buys”) need a bonus triggered by three observers.", "wide")
    + card("RTP convergence", n < 2 ? empty("Play a few spins.") : funnel(y.path, s.sigma, "rounds (log scale)", tbl)
      + legend([["k-you", "you"], ["k-median", "median player (simulated)"], ["k-b1", "90% limits"], ["k-b2", "95% limits"]]),
      `Confidence limits as in a PAR sheet: RTP ± VI/√n, with volatility index VI = 1.645σ = ${vi.toFixed(1)} at your bet
       (σ = ${s.sigma.toFixed(1)} bets per spin, jackpots included). They bound the <i>mean</i>; the typical player sits below it,
       on the median line, until enough spins have been played to meet the rare big wins.`)
    + card("Bankroll", n < 2 ? empty("Play a few spins.") : bankroll(y.path, n, y.staked_cents, tbl, betEur)
      + legend([["k-you", "you"], ["k-median", "median"], ["k-f3", "25–75%"], ["k-f2", "10–90%"], ["k-f1", "5–95%"]]),
      tbl ? `Where ${int(sessions.players)} simulated players stood after each number of spins at €${tbl.key} (scaled to your current bet
       €${betEur.toFixed(2)}${y.buys ? "; your path includes Bonus Buys, which the simulated players did not make" : ""}). Dashed: the expected loss, 4% of the stake.${ahead ? ` After ${int(ahead.n)} spins ${pct(ahead.p, 0)} of players are ahead.` : ""}` : "")
    + card("Win distribution", distribution(y.features.buckets, y.features.spins),
      "Bars: your share of spins in each win range. Dots: the exact probability. Hover a bar for counts.")
    + card("Compared with the exact maths", counters(y.features) + zTable(y.rows),
      "z = (observed − exact) / standard error. If the game is the one the maths describes, each z is roughly a standard normal: |z| < 2 about 95% of the time (green), 2–3 rarely (amber), above 3 almost never (red).")
    + card("Nine Lives walks", nineLives(y.walks),
      `Thin lines: your last bonuses (lives after each free spin). Gold: the exact mean from the Markov chain.
       Mean length: exact ${exact.features.nine_lives.expected_spins.toFixed(1)} free spins${y.bonuses.alive ? `, yours ${(y.bonuses.nl_spins / y.bonuses.alive).toFixed(1)} over ${y.bonuses.alive} bonus${y.bonuses.alive > 1 ? "es" : ""}` : ""}.`)
    + card("Hold & Win boards", holdWin(y.bonuses), hwNote(y.bonuses) + (y.buys ? " Bought bonuses included." : ""))
    + card("Half-Life survival", halfLife(y.km, y.hl),
      "A fair game: the chance of reaching m× is exactly 1/m (the gold line), so the expected prize is the same whenever you collect. Your curve is a Kaplan–Meier estimate; dots are rounds you collected (censored).")

}

const DEV_NOTE = `<div class="dev-note"><b>Developer tool.</b> "Leave for the night" and this tab are dressed in the
  game's theme, but they are not player features: they exist to verify the game's maths. The game's own engine
  plays 10⁴–10⁶ spins at high speed, and this tab compares <b>only those lab spins</b> (none of yours) with the exact
  values. A real casino game would not offer either.</div>`;

function labTab(s) {
  const e = s.everyone;           // stored under its old name, so existing save files keep working
  if (!e) return DEV_NOTE + empty(`No lab spins yet. Press "Leave for the night" to have the simulator play 10⁴–10⁶ spins
    on this machine and its jackpot pots; the results collect here.`);
  const nights = e.nights.map((n, i) => [n, i]).reverse().map(([n, i]) => `<tr><td>${i + 1}</td><td>${int(n.spins)}</td><td>${eur(n.bet_cents)}</td>
    <td>${pct(n.rtp)}</td><td>${n.bonuses}</td><td>${Object.entries(n.jackpot_drops).map(([t, k]) => `${t} ${k}`).join(", ") || "—"}</td></tr>`).join("");
  return DEV_NOTE + `<div class="tiles">
      ${tile("Nights", int(e.nights.length))}
      ${tile("Spins", int(e.spins))}
      ${tile("RTP", pct(e.rtp), `paid out ${pct(e.rtp_paid)}`)}
      ${tile("Exact", pct(exact.rtp.TOTAL))}
    </div>`
    + `<nav class="lab-toc">${LAB_SECTIONS.map((t, i) => `<a href="#lab-s${i + 1}"><b>${i + 1}</b> ${t[0]}</a>`).join("")}</nav>`
    + section(1)
    + card("RTP convergence", funnel(e.path, e.sigma, "spins (log scale)", null),
      "Each point closes a batch of spins. RTP here includes the value already earned but not yet paid (money in the pots, a half-filled meter), which removes the bias of stopping mid-cycle.")
    + card("Where the return comes from", components(e),
      "RTP by component, accrued value included. The bonus components move most from night to night: they come in rare, large chunks.")
    + card("Compared with the exact maths", counters(e.features) + zTable(e.rows))
    + card(`Nights · ${e.nights.length}`, `<div class="nights-scroll"><table class="ztable nights"><thead><tr><th>#</th><th>spins</th><th>bet</th><th>RTP</th><th>bonuses</th><th>jackpots</th></tr></thead><tbody>${nights}</tbody></table></div>`, "", "wide")
    + section(2)
    + card("Win distribution", distribution(e.features.buckets, e.features.spins))
    + card("Where the return lives", whereLives(e))
    + card("Chance of being ahead", ahead(e))
    + card("RTP of a batch: the exact law", batchLaw(e))
    + section(3)
    + card("Waiting for the bonus", gaps(e.features))
    + card("Nine Lives trajectories", nlHeat(e.features))
    + card("Nine Lives length", nlLength(e.features))
    + card("Hold & Win boards", holdWin(e.features), hwNote(e.features))
    + card("Half-Life: the nucleus decides", halfLifePanel(e))
    + card("Jackpots: when and how much", jackpotPanel(e))
    + section(4)
    + card("Reel stops", stopsPanel(e), "", "wide")
    + card("Losing streaks and memory", dryPanel(e))
    + card("The other random draws", drawsPanel(e));
}

// The Lab tab reads like a certification report: is the total right, why does it take so long to
// settle, does each feature follow its law, is the random number generator fair.
const LAB_SECTIONS = [
  ["Is the RTP right?", "The lab's return against the exact 96%, component by component, with z-scores for every rate."],
  ["Why does it converge slowly?", "Most of the return arrives in rare, large wins, so short stretches of play are skewed: most fall below the RTP and a few pay for the mean."],
  ["Does each feature follow its law?", "Each feature against its exact law: the wait for the bonus, the Nine Lives walk, the Hold & Win boards, the Half-Life nucleus, the jackpot pots."],
  ["Is the RNG fair?", "What a test lab checks before anything else: every reel stop equally likely, and no memory from one spin to the next."],
];
const section = (i) => `<header class="lab-section" id="lab-s${i}"><span class="n">${i}</span>
  <div><h2>${LAB_SECTIONS[i - 1][0]}</h2><p>${LAB_SECTIONS[i - 1][1]}</p></div></header>`;
