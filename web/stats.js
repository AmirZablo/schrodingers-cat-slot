// The live statistics panel: "You" (your own play) and "Everyone" (your nights away).
//
// All counting is done in Python (app/tracker.py, using the simulator's SimStats);
// this file only draws the snapshot the worker sends after each round.

import { chart, compact } from "./charts.js";
import { $, eur } from "./ui.js";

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
  $("stats-body").innerHTML = tab === "you" ? youTab(snap) : everyoneTab(snap);
}

// ---------------------------------------------------------------- pieces
const card = (title, body, note = "") =>
  `<section class="card"><h3>${title}</h3>${body}${note ? `<p class="note">${note}</p>` : ""}</section>`;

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

function milestones(m, rounds) {
  const st = exact.stats;
  const typical = {
    bonus: 1 / st.bonus_trigger_1_in, "Nine Lives": cfg.bonus.p_alive / st.bonus_trigger_1_in,
    "Hold & Win": (1 - cfg.bonus.p_alive) / st.bonus_trigger_1_in,
    "10x": ccdfAt(10), "100x": ccdfAt(100), "1000x": ccdfAt(1000),
    "Half-Life": 1 / exact.half_life.spins_per_fill,
  };
  const order = ["bonus", "Nine Lives", "Hold & Win", "Half-Life", "10x", "100x", "1000x", "MINI", "MINOR", "MAJOR", "Grand"];
  const rows = order.map((k) => {
    const at = m.firsts[k];
    const p = typical[k];
    return `<tr class="${at ? "done" : ""}"><td>${k === "10x" || k === "100x" || k === "1000x" ? "a win of " + k : k}</td>
      <td>${at ? "round " + int(at) : "not yet"}</td><td>${p ? "typical wait " + int(Math.round(1 / p)) : ""}</td></tr>`;
  }).join("");
  const best = m.best ? `${eur(m.best.cents)} (${m.best.x.toFixed(1)}×, round ${int(m.best.round)})` : "—";
  return `<table class="miles">${rows}</table>
    <p class="counts">Biggest win <b>${best}</b> · longest run without winning back the stake <b>${int(m.longest_dry)}</b> spins</p>`;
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
  return tiles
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
    + card("Milestones", milestones(y.milestones, n));
}

function everyoneTab(s) {
  const e = s.everyone;
  if (!e) return empty(`Nobody else has played yet. "Leave for the night" sends the lab's players in to play 10⁴–10⁶ spins
    on the same jackpots while you are away; their results collect here.`);
  const nights = e.nights.map((n, i) => `<tr><td>${i + 1}</td><td>${int(n.spins)}</td><td>${eur(n.bet_cents)}</td>
    <td>${pct(n.rtp)}</td><td>${n.bonuses}</td><td>${Object.entries(n.jackpot_drops).map(([t, k]) => `${t} ${k}`).join(", ") || "—"}</td></tr>`).join("");
  return `<div class="tiles">
      ${tile("Nights", int(e.nights.length))}
      ${tile("Spins", int(e.spins))}
      ${tile("RTP", pct(e.rtp), `paid out ${pct(e.rtp_paid)}`)}
      ${tile("Exact", pct(exact.rtp.TOTAL))}
    </div>`
    + card("RTP convergence", funnel(e.path, e.sigma, "spins (log scale)", null),
      "Each point closes a batch of spins. RTP here includes the value already earned but not yet paid (money in the pots, a half-filled meter), which removes the bias of stopping mid-cycle.")
    + card("Win distribution", distribution(e.features.buckets, e.features.spins))
    + card("Compared with the exact maths", counters(e.features) + zTable(e.rows))
    + card("Hold & Win boards", holdWin(e.features), hwNote(e.features))
    + card("Nights", `<table class="ztable"><thead><tr><th>#</th><th>spins</th><th>bet</th><th>RTP</th><th>bonuses</th><th>jackpots</th></tr></thead><tbody>${nights}</tbody></table>`);
}
