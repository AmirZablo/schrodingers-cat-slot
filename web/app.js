// The game page: draws what the worker decides and runs the presentation.
// Piece 3: bonus screens, Half-Life and jackpots are live. The statistics
// panel arrives in piece 4; night, sound and polish in piece 5.

import { GameAPI, RTP_KEY, chosenRtp, saveKey } from "./game-api.js";
import { showRules } from "./rules.js";
import { showPar } from "./par.js";
import { initBadges, announceBadges } from "./badges.js";
import { installSymbols, symbolSVG } from "./symbols.js";
import { Reels, LINE_COLOURS } from "./reels.js";
import { celebrate, BIG_WIN_X } from "./celebrate.js";
import { $, eur, sleep, say, countUp, modal, pace } from "./ui.js";
import { openTheBox, playNineLives, playHoldWin, jackpotBanner, playHalfLife } from "./features.js";
import { initStats, renderStats } from "./stats.js";
import { leaveForTheNight, morningReport } from "./night.js";
import { sfx, isMuted, setMuted } from "./sound.js";

installSymbols();

const SELFTEST = new URLSearchParams(location.search).has("selftest");
// RTP version of this visit (the selftest uses ?rtp= only, never a stored choice)
const RTP = SELFTEST ? (new URLSearchParams(location.search).get("rtp") || "96") : chosenRtp();

const api = new GameAPI();
let S = null;            // last state from the worker
let cfg = null;          // public game config (strips, paytable, pots)
let exact = null;        // exact values from the calculator
let reels = null;
let busy = false;
let versions = [];       // the RTP versions on offer: [{rtp, total, hit, vi, buy_price}]
const visit = { spins: 0, staked: 0, won: 0, t0: Date.now(), features: {}, jackpots: 0, halfLives: 0 };

// ---------------------------------------------------------------- display
function renderState(st, { balance = true } = {}) {
  S = st;
  if (balance) $("balance").textContent = eur(st.credits_cents);
  $("bet").textContent = eur(st.bet_cents);
  $("buy-price").textContent = st.buy_price_cents ? eur(st.buy_price_cents[st.bet_cents]) : "—";
  $("spins").textContent = st.spins.toLocaleString();
  $("deposits").textContent = eur(st.deposits_cents);
  $("net").textContent = (st.net_cents >= 0 ? "+" : "−") + eur(Math.abs(st.net_cents));
  renderPots(st.pots_cents);
  renderMeter(st.meter, st.half_life_pending);
  updateControls();
}

function updateControls() {
  const i = S.bets_cents.indexOf(S.bet_cents);
  const hl = S.half_life_pending;
  $("spin").disabled = busy || hl;
  $("buy").disabled = busy || hl || !S.buy_price_cents;
  $("bet-down").disabled = busy || i <= 0;
  $("bet-up").disabled = busy || i >= S.bets_cents.length - 1;
  $("topup").disabled = busy;
  $("devmenu").disabled = busy;
  $("hl-open").hidden = !hl;
  $("hl-open").disabled = busy;
}

function setBusy(b) { busy = b; updateControls(); }

function buildPots() {
  $("pots").innerHTML = ["MINI", "MINOR", "MAJOR"].map((k) => `
    <div class="pot ${k}" id="pot-${k}" title="Must drop before it reaches €${cfg.jackpots[k].cap_eur}. Your chance on each spin is proportional to your bet.">
      <div class="name">${k}</div><div class="val">—</div>
      <div class="cap">must drop by €${cfg.jackpots[k].cap_eur.toLocaleString()}</div><div class="bar"></div>
    </div>`).join("");
}

function renderPots(pots) {
  for (const [k, cents] of Object.entries(pots)) {
    const el = $("pot-" + k);
    const { seed_eur, cap_eur } = cfg.jackpots[k];
    el.querySelector(".val").textContent = eur(cents);
    const f = Math.max(0, (cents / 100 - seed_eur) / (cap_eur - seed_eur));
    el.querySelector(".bar").style.width = `${100 * f}%`;
    el.classList.toggle("heat1", f >= 0.75 && f < 0.9);   // how close the pot is to its must-drop limit
    el.classList.toggle("heat2", f >= 0.9);
  }
}

function buildMeter() {
  const g = $("meter-ticks");
  for (let i = 0; i <= 12; i++) {
    const a = Math.PI * (1 - i / 12);
    const r0 = i % 3 ? 52 : 47;
    g.insertAdjacentHTML("beforeend",
      `<line x1="${70 + r0 * Math.cos(a)}" y1="${74 - r0 * Math.sin(a)}" x2="${70 + 57 * Math.cos(a)}" y2="${74 - 57 * Math.sin(a)}"/>`);
  }
}

function renderMeter(m, ready) {
  const f = m.clicks / m.to_fill;
  $("meter-fill").style.strokeDashoffset = 188.5 * (1 - f);
  $("meter-needle").style.transform = `rotate(${-90 + 180 * f}deg)`;
  $("meter-count").textContent = `${m.clicks} / ${m.to_fill}`;
  $("meter-avg").textContent = m.clicks ? `avg stored bet ${eur(m.avg_bet_cents)}` : "Geiger meter";
  $("meter").classList.toggle("ready", ready);
}

async function refreshStats() {
  renderStats(await api.send("stats"));
}

setInterval(() => {
  const s = Math.floor((Date.now() - visit.t0) / 1000);
  $("clock").textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}, 1000);

// ---------------------------------------------------------------- presentation
// "3 × [box] → [magnet]": which symbol the boxes collapsed into this spin.
function describeCollapse(spin) {
  if (!spin.reveal) return "";
  const n = spin.grid.flat().filter((s) => s === "BOX").length;
  const r = spin.grid.findIndex((col) => col.includes("BOX"));
  const into = spin.grid_revealed[r][spin.grid[r].indexOf("BOX")];
  return `<span class="w muted">${n}×${symbolSVG("BOX")}→${symbolSVG(into)}</span>`;
}

// Several wins in one message end with their sum, as in Nine Lives.
const withSum = (parts, cents) => parts.join("") + (parts.length > 1 ? `<span class="gold">= ${eur(cents)}</span>` : "");

function winParts(spin) {          // the collapse has its own line in the feed
  const parts = [];
  parts.push(...spin.way_wins.map((w, i) =>
    `<span class="w" style="--line:${LINE_COLOURS[i % LINE_COLOURS.length]}">${symbolSVG(w.symbol)}×${w.length} · ${w.ways} way${w.ways > 1 ? "s" : ""} · ${eur(w.win_cents)}</span>`));
  if (spin.scatter_win_cents) parts.push(`<span class="w">${symbolSVG("SCAT")}×${spin.scatters} · ${eur(spin.scatter_win_cents)}</span>`);
  return parts;
}
const describeWins = (spin) => withSum(winParts(spin), spin.win_cents);

// Each CLICK sends a glowing particle into the Geiger meter.
function flyToMeter(cells) {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const m = $("meter").getBoundingClientRect();
  cells.forEach((c, i) => {
    const a = c.getBoundingClientRect();
    const p = document.createElement("div");
    p.className = "particle";
    p.style.left = `${a.left + a.width / 2}px`;
    p.style.top = `${a.top + a.height / 2}px`;
    document.body.append(p);
    p.animate([{ transform: "translate(0, 0) scale(1)", opacity: 1 },
               { transform: `translate(${m.left + m.width / 2 - a.left - a.width / 2}px, ${m.top + m.height * 0.7 - a.top - a.height / 2}px) scale(.4)`, opacity: .9 }],
      { duration: 650, delay: i * 90, easing: "cubic-bezier(.5, 0, .8, .6)", fill: "forwards" })
      .finished.then(() => { p.remove(); sfx.zap(); $("meter").animate([{ filter: "drop-shadow(0 0 12px #9be15d)" }, { filter: "none" }], { duration: 500 }); });
  });
}

async function presentSpin(spin) {
  await reels.spin(spin.grid, spin.stops, "base", {
    onTease: () => say("Two observers… one more opens the box!", { tone: "hype", key: "tease" }),
  });
  if (spin.reveal) {
    say("Superposition… the boxes collapse to one symbol");
    await reels.reveal(spin.grid_revealed);
    say(`The boxes collapsed: ${describeCollapse(spin)}`);
    await sleep(600);
  }
  if (spin.clicks) { flyToMeter(reels.pulse("CLICK")); sfx.click(); }
  reels.mark(reels.winningCells(spin));
  reels.trace(spin);
}

// ---------------------------------------------------------------- the feed's event lines
// Every line reports something that really happened, in plain terms. No "hot
// streak" or "you're due" talk, no near-miss emphasis, no pressure to keep
// playing, and wins below the stake are never celebrated (UKGC RTS 14, the
// GB design rules); a reality check reports time and net result every 30 min.
function sayClicks(n, state) {
  const m = state.meter;
  const left = m.to_fill - m.clicks;
  if (state.half_life_pending) {
    say(`☢ METER FULL! Half-Life is ready`, { tone: "hype" });
  } else {
    say(`☢ ${n > 1 ? `${n} Geiger clicks` : "Geiger click"}! Meter <b>${m.clicks} / ${m.to_fill}</b>`
      + (left <= 10 ? ` <span class="gold">· ${left} to Half-Life</span>` : ""), { tone: "win" });
  }
}

const potMark = {};                     // last threshold announced per pot (0, 75 or 90 %)
function watchPots(pots) {
  for (const [k, cents] of Object.entries(pots)) {
    const { seed_eur, cap_eur } = cfg.jackpots[k];
    const f = (cents / 100 - seed_eur) / (cap_eur - seed_eur);
    const mark = f >= 0.9 ? 90 : f >= 0.75 ? 75 : 0;
    if (potMark[k] === undefined) { potMark[k] = mark; continue; }   // no news on the first look
    if (mark > potMark[k]) say(`${k} pot at <b>${eur(cents)}</b> · must drop by ${eur(cap_eur * 100)}`, { tone: "win" });
    potMark[k] = mark;                    // after a drop it falls back to 0
  }
}

// A spin that pays nothing still gets a line: plain about the result, a touch of
// theme, and nothing that suggests the next spin is "due" or that it was close.
const MISS_LINES = ["the box stays closed", "no decay detected", "the wavefunction holds", "nothing observed",
  "the counter stays quiet", "the cat keeps its secret", "no collapse this time", "superposition unchanged"];

let nextCheckMin = 30;
function realityCheck(state) {
  const min = Math.floor((Date.now() - visit.t0) / 60000);
  if (min < nextCheckMin) return;
  nextCheckMin = (Math.floor(min / 30) + 1) * 30;
  say(`Reality check: you have played ${min} minutes · net result ${state.net_cents < 0 ? "−" : "+"}${eur(Math.abs(state.net_cents))}`);
}

async function presentRound(round, state) {
  const bet = round.bet_cents;
  const base = round.base;
  if (base) await presentSpin(base);
  renderMeter(state.meter, state.half_life_pending);     // the meter moves once the reels land
  renderPots(state.pots_cents);
  if (base && base.clicks) sayClicks(base.clicks, state);

  for (const jp of round.jackpots) {
    visit.jackpots += 1;
    await jackpotBanner(jp, cfg);
  }

  if (round.feature) {
    visit.features[round.feature.feature] = (visit.features[round.feature.feature] || 0) + 1;
    if (base) {
      if (base.win_cents) $("win").textContent = eur(base.win_cents);
      if (base.way_wins.length || base.scatter_win_cents) say(describeWins(base), { tone: "win" });
      say("THREE OBSERVERS! The box will be opened…", { tone: "hype" });
      reels.pulse("SCAT");
      await sleep(1400);
    }
    await openTheBox(round);
    const restore = base ? base.grid_revealed : reels.grid;
    if (round.feature.feature === "nine_lives") await playNineLives(reels, round);
    else await playHoldWin(round);
    reels.render(restore);
  }

  const total = round.win_cents;
  const stake = round.kind === "bonus_buy" ? round.cost_cents : bet;   // a bought bonus is measured against its price
  const winEl = $("win");
  if (total === 0) {
    winEl.textContent = "—";
    say(`No win this spin · <span class="muted">${base && base.scatters === 2 ? "two observers"
      : MISS_LINES[visit.spins % MISS_LINES.length]}</span>`);
  } else if (total < stake) {
    // a win smaller than the stake (or the buy price) is still a loss: no fanfare
    winEl.textContent = eur(total);
    say(`${base ? describeWins(base) : `<span class="w">bonus ${eur(total)}</span>`} <span class="muted">(net −${eur(stake - total)}${
      stake > bet ? ` against the ${eur(stake)} price` : ""})</span>`, { tone: stake > bet ? "info" : "win" });
  } else {
    const x = (total - stake) / bet + 1;                   // sized by the net result
    say(withSum([...(base ? winParts(base) : []),
      ...(round.jackpot_win_cents ? [`<span class="w gold">jackpot ${eur(round.jackpot_win_cents)}</span>`] : []),
      ...(round.feature ? [`<span class="w gold">bonus ${eur(round.feature.win_cents)}</span>`] : [])], total)
      + (stake > bet ? ` <span class="muted">(net +${eur(total - stake)} over the ${eur(stake)} price)</span>` : ""),
      { tone: x >= 5 ? "hype" : "win" });
    if (x < BIG_WIN_X) sfx.win(x);
    // bonus and jackpot rounds have had their own screens; a base-game win pops up here
    const show = !round.feature && !round.jackpots.length ? celebrate(total, bet) : null;
    await Promise.all([show, countUp(winEl, total, Math.min(1200, 300 + 60 * Math.min(x, 15)))]);
  }
  watchPots(state.pots_cents);
  realityCheck(state);
  renderState(state);
}

// ---------------------------------------------------------------- actions
async function play(cmd) {
  if (busy) return;
  setBusy(true);
  try {
    reels.clearMarks();
    $("win").textContent = "—";
    const out = await api.send(cmd);
    if (out.error) {
      say(`<span class="muted">${out.error.includes("credits") ? "Not enough credits: top up to keep playing." : out.error}</span>`);
      renderState(out.state);
      return out;
    }
    const r = out.round;
    $("balance").textContent = eur(r.credits_after - r.win_cents);   // the stake leaves first
    say("");
    visit.spins += 1; visit.staked += r.cost_cents; visit.won += r.win_cents;
    await presentRound(r, out.state);
    await announceBadges(out.badges, exact, S.bet_cents);
    await refreshStats();
    await api.save();
    return out;
  } finally {
    setBusy(false);
  }
}

async function buy() {
  if (busy) return;
  const price = S.buy_price_cents[S.bet_cents];
  const ok = await modal(`<h3>Bonus Buy</h3>
    <p>Open the box straight away for <b>${eur(price)}</b> (${(price / S.bet_cents).toFixed(1)}× your bet).
    It returns ${(100 * exact.bonus_buy.buy_rtp_at_price).toFixed(2)}% on average, about the same as spinning: you buy time, not value.</p>`,
    [{ id: "no", label: "Cancel" }, { id: "yes", label: `Buy for ${eur(price)}`, primary: true }]);
  if (ok === "yes") await play("buy");
}

async function changeBet(dir) {
  if (busy) return;
  const i = S.bets_cents.indexOf(S.bet_cents) + dir;
  if (i < 0 || i >= S.bets_cents.length) return;
  const out = await api.send("set_bet", S.bets_cents[i]);
  if (out.state) renderState(out.state);
  await api.save();
}

async function topUp() {
  if (busy) return;
  const out = await api.send("top_up");
  renderState(out.state);
  say(`<span class="muted">Deposited €1,000 of play money.</span>`);
  await api.save();
}

async function halfLife() {
  if (busy || !S.half_life_pending) return;
  setBusy(true);
  try {
    const out = await playHalfLife(api, S);
    if (!out) return;
    visit.halfLives += 1;
    visit.lastHalfLife = out.result;
    if (!out.demo) visit.won += out.result.win_cents;
    if (out.result.win_cents && !out.demo) $("win").textContent = eur(out.result.win_cents);
    await refreshStats();
    renderState(out.state);
    if (out.demo) say(`Developer demo over: ${out.result.win_cents ? `the ${eur(out.result.win_cents)} was not paid` : "the nucleus decayed"}; balance, statistics and badges are unchanged.`, { tone: "info" });
    else if (out.result.win_cents) say(`Half-Life paid ${eur(out.result.win_cents)}!`, { tone: "hype" }); else say("The nucleus decayed.");
    await announceBadges(out.badges, exact, S.bet_cents);
    await api.save();
  } finally {
    setBusy(false);
  }
}

// Leave for the night: the lab plays on the shared pots; then the morning report.
async function night() {
  if (busy) return;
  setBusy(true);
  try {
    sfx.night();
    const out = await leaveForTheNight(api, S, cfg);
    if (!out) return;
    renderState(out.state);
    await refreshStats();
    await api.save();
    say(`<span class="muted">Good morning. The lab played ${out.summary.spins.toLocaleString()} spins while you were away.</span>`);
    if (await morningReport(out, cfg) === "lab") document.querySelector('#stats-tabs [data-tab="lab"]').click();
    return out;
  } finally {
    setBusy(false);
  }
}

// ---------------------------------------------------------------- save files
async function exportSave() {
  await api.save();
  const text = localStorage.getItem(saveKey(RTP));
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type: "application/json" }));
  a.download = `schrodingers-cat-${new Date().toISOString().slice(0, 10)}.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  say(`<span class="muted">Session saved to a file. "Import save" loads it back, here or in another browser.</span>`);
}

async function importSave(file) {
  if (!file || busy) return;
  const text = await file.text();
  const info = await api.send("check_save", text);
  if (!info.ok) {
    await modal(`<h3>Cannot load this file</h3><p>${info.version && info.version !== cfg.version
      ? `It was saved by version ${info.version} of the game; this is version ${cfg.version}, whose maths differs.`
      : "It is not a Schrödinger's Cat save file."}</p>`, [{ id: "ok", label: "OK", primary: true }]);
    return;
  }
  const when = info.saved_at ? new Date(info.saved_at * 1000).toLocaleString() : "an unknown date";
  const other = info.rtp !== RTP;
  const ok = await modal(`<h3>Load this session?</h3><p>Saved ${when}: balance <b>${eur(info.credits_cents)}</b>,
    ${info.spins.toLocaleString()} spins${other ? `, on the <b>${info.rtp}% RTP version</b>` : ""}.
    It replaces your current session${other ? " of that version" : ""} in this browser.</p>
    ${other ? `<p class="small">The game switches to the ${info.rtp}% version to load it.</p>` : ""}`,
    [{ id: "no", label: "Cancel" }, { id: "yes", label: "Load it", primary: true }]);
  if (ok !== "yes") return;
  localStorage.setItem(saveKey(info.rtp), text);
  if (other) return switchRtp(info.rtp);
  location.reload();
}

// The operator's RTP setting. In a real deployment the operator configures the
// version on its server and the player never chooses; this menu plays that role.
function switchRtp(v) {
  localStorage.setItem(RTP_KEY, v);
  const q = new URLSearchParams(location.search);
  q.delete("rtp");
  location.href = location.pathname + (q.toString() ? "?" + q : "");
}

async function operatorMenu() {
  if (busy) return;
  const pct = (x, d = 2) => (100 * x).toFixed(d) + "%";
  const rows = versions.map((v) => `<tr class="${v.rtp === RTP ? "current" : ""}">
    <td><b>${v.rtp}%</b>${v.rtp === RTP ? " <small>(running)</small>" : ""}</td><td>${pct(v.total, 3)}</td>
    <td>${pct(v.hit, 1)}</td><td>${v.vi.toFixed(1)}</td><td>${v.buy_price.toFixed(1)}×</td></tr>`).join("");
  const buttons = versions.filter((v) => v.rtp !== RTP).map((v) => ({ id: v.rtp, label: `Run ${v.rtp}%` }));
  const pick = await modal(`<h3>Operator: RTP version</h3>
    <p class="dev-note"><b>Operator setting.</b> Shown here so the versions can be compared; in a real deployment it is
    configured on the server and players never see or choose it.</p>
    <p>The versions differ only in the base-game reel strips: same paytable, features, Geiger meter and jackpots.</p>
    <table class="versions"><tr><th>Version</th><th>Exact RTP</th><th>Hit freq.</th><th>VI 90%</th><th>Bonus Buy</th></tr>${rows}</table>
    <p class="small">Each version keeps its own balance, pots and statistics in this browser.</p>`,
    [{ id: "close", label: "Close", primary: true }, ...buttons]);
  if (pick && pick !== "close") switchRtp(pick);
}

// "Welcome back": time away, and a Half-Life round settled because you left mid-round.
async function welcomeBack(w) {
  if (!w) return;
  if (w.incompatible) {
    await modal(`<h3>A fresh start</h3><p>${w.corrupt ? "Your saved session could not be read (the file is damaged)."
      : w.save_rtp
      ? `Your saved session belongs to the ${w.save_rtp}% RTP version; this is the ${RTP}% version.`
      : `Your saved session was made with version ${w.save_version} of the game. The maths has changed since
      (this is version ${cfg.version}).`} A new session starts with €1,000.</p>`,
      [{ id: "ok", label: "Play", primary: true }]);
    return;
  }
  const away = w.saved_at ? Date.now() / 1000 - w.saved_at : 0;
  const ago = away < 3600 ? `${Math.max(1, Math.round(away / 60))} minutes` : away < 86400 * 2
    ? `${Math.round(away / 3600)} hours` : `${Math.round(away / 86400)} days`;
  const hl = w.half_life_settled;
  if (!hl && away < 1800) return;
  const hlText = !hl ? "" : w.demo
    ? `<p>You left during a developer-demo Half-Life round; like every demo, it was not paid or counted.</p>`
    : hl.win_cents
    ? `<p>You left during a Half-Life round. Leaving counts as collecting, so it was paid at that moment: <b>${eur(hl.win_cents)}</b>.</p>`
    : `<p>You left during a Half-Life round, and the nucleus had already decayed: the prize was lost.</p>`;
  await modal(`<h3>Welcome back</h3><p>You were away for ${ago}. Your balance is <b>${eur(S.credits_cents)}</b>
    after ${S.spins.toLocaleString()} spins; your Geiger meter is at ${S.meter.clicks} / ${S.meter.to_fill}.</p>${hlText}
    <p class="small">The jackpot pots are where you (and the lab) left them.</p>`, [{ id: "ok", label: "Play", primary: true }]);
}

// Developer: fill the Geiger meter (the Half-Life round it gives is kept out of the stats).
async function debugFill() {
  if (busy || S.half_life || S.half_life_pending) return;
  const out = await api.send("debug_fill");
  renderState(out.state);
  say("Developer demo: meter filled at your bet. Press it to play Half-Life · not paid, not counted.", { tone: "info" });
  await api.save();
}

// Developer: a bonus at the current bet without waiting for three observers. Not paid, not counted.
async function demoBonus(kind) {
  if (busy) return;
  setBusy(true);
  try {
    reels.clearMarks();
    $("win").textContent = "—";
    const out = await api.send("demo_bonus", kind);
    if (out.error) { say(`<span class="muted">${out.error}</span>`); return; }
    say("");
    say(`Developer demo: ${kind === "alive" ? "Nine Lives" : "Hold & Win"} at ${eur(out.round.bet_cents)} · not paid, not counted`, { tone: "info" });
    await presentRound(out.round, out.state);
    $("win").textContent = "—";                     // nothing was paid: the Win readout shows paid rounds only
    say(`Demo over: the ${eur(out.round.win_cents)} was not paid; balance, statistics and badges are unchanged.`, { tone: "info" });
  } finally {
    setBusy(false);
  }
}

// One menu for everything that is not the game itself: verification, operator settings, shortcuts.
async function devMenu() {
  if (busy) return;
  const turbo = pace.factor < 1;
  const hlBusy = S.half_life || S.half_life_pending;
  const item = (id, icon, title, desc, { disabled = false } = {}) =>
    `<button data-id="${id}" class="dm-item"${disabled ? " disabled" : ""}><span class="dm-icon">${icon}</span>
      <span class="dm-text"><b>${title}</b><small>${desc}</small></span></button>`;
  const pick = await modal(`<h3>Developer menu</h3>
    <p class="dev-note"><b>Not part of the game.</b> Tools for checking the maths and the build, the operator's settings,
    and shortcuts to every feature. A real player would see none of them. The demos play the real maths at your bet,
    but nothing they win is paid or counted: balance, RTP, statistics and badges only ever see rounds you paid for.</p>
    <div class="buttons dev-menu">
      <h4>Verify the maths</h4>
      ${item("night", "☾", "Leave for the night", "Simulate 10⁴–10⁶ spins at high speed; compare with the exact maths in the Lab tab")}
      ${item("check", "✓", "Engine self-check", "Opens a page that runs the engine's checks in this browser")}
      <h4>Operator</h4>
      ${item("rtp", "⚙", `RTP version · ${RTP}% running`, "Switch between the 96 / 94 / 92% versions (different base reel strips)")}
      ${item("par", "▤", "PAR sheet", "Exact RTP breakdown, hit rates, volatility, strips, jackpots")}
      <h4>Demos (try every feature now · not paid, not counted)</h4>
      ${item("fill", "☢", "Demo: fill the Geiger meter", hlBusy ? "Already full: press the meter" : "Then press the meter to play Half-Life. Not paid, not counted", { disabled: hlBusy })}
      ${item("nl", "Ⅸ", "Demo: Nine Lives", "The free-spins bonus at your bet. Not paid, not counted", { disabled: hlBusy })}
      ${item("hw", "⚛", "Demo: Hold & Win", "The coin bonus at your bet. Not paid, not counted", { disabled: hlBusy })}
      ${item("reality", "⏱", "Show the reality check", "The responsible-gambling message shown every 30 minutes of play")}
      ${item("turbo", "⏩", `Turbo animations: ${turbo ? "on" : "off"}`, "Speed up reels and bonus screens (the maths is unchanged)")}
      <h4>Documents</h4>
      <p class="dm-links"><a href="docs/SchrodingersCat_PAR.xlsx" download>PAR workbook (.xlsx)</a> ·
        <a href="docs/design_notes.pdf" target="_blank" rel="noopener">Design notes (PDF)</a></p>
    </div>`, [{ id: "close", label: "Close", primary: true }], "dev-menu-modal");
  if (pick === "night") await night();
  else if (pick === "check") window.open("check.html", "_blank", "noopener");
  else if (pick === "rtp") await operatorMenu();
  else if (pick === "par") showPar(cfg, exact, versions, RTP, S.bet_cents);
  else if (pick === "fill") await debugFill();
  else if (pick === "nl") await demoBonus("alive");
  else if (pick === "hw") await demoBonus("dead");
  else if (pick === "reality") {
    const min = Math.floor((Date.now() - visit.t0) / 60000);
    say(`Reality check: you have played ${min} minutes · net result ${S.net_cents < 0 ? "−" : "+"}${eur(Math.abs(S.net_cents))}`);
  } else if (pick === "turbo") {
    pace.factor = turbo ? 1 : 0.35;
    say(`Turbo animations ${turbo ? "off" : "on"}.`, { tone: "info" });
  }
}

async function resetSession() {
  const ok = await modal(`<h3>Reset session?</h3><p>This forgets your balance, meter and history in this browser
    and starts again with €1,000.</p>`, [{ id: "no", label: "Cancel" }, { id: "yes", label: "Reset", primary: true }]);
  if (ok !== "yes") return;
  localStorage.removeItem(saveKey(RTP));
  location.reload();
}

// ---------------------------------------------------------------- boot
async function main() {
  const boot = await api.boot(SELFTEST ? null : localStorage.getItem(saveKey(RTP)), RTP);
  cfg = boot.config;
  exact = boot.exact;
  versions = boot.versions;
  initBadges(boot.badges);
  $("legal-rtp").textContent = (100 * exact.rtp.TOTAL).toFixed(2) + "%";
  reels = new Reels($("reels"), cfg.reel_strips);
  reels.render([0, 1, 2, 3, 4].map((r) => cfg.reel_strips.base[r].slice(0, 3)));
  buildPots();
  buildMeter();
  renderState(boot.state);
  initStats(exact, cfg, boot.sessions);
  await refreshStats();
  $("loading").hidden = true;

  $("spin").onclick = () => play("spin");
  $("buy").onclick = buy;
  $("topup").onclick = topUp;
  $("bet-down").onclick = () => changeBet(-1);
  $("bet-up").onclick = () => changeBet(+1);
  $("hl-open").onclick = halfLife;
  $("reset").onclick = resetSession;
  $("devmenu").onclick = devMenu;
  $("rules").onclick = () => { if (!busy) showRules(cfg, exact, S.bet_cents); };
  $("export").onclick = exportSave;
  $("import").onclick = () => $("import-file").click();
  $("import-file").onchange = (e) => { importSave(e.target.files[0]); e.target.value = ""; };
  const mute = $("mute");
  const showMute = () => { mute.textContent = isMuted() ? "🔇" : "🔊"; mute.title = isMuted() ? "Sound off: click to turn on" : "Sound on: click to mute"; mute.setAttribute("aria-pressed", isMuted()); };
  mute.onclick = () => { setMuted(!isMuted()); showMute(); };
  showMute();
  document.addEventListener("keydown", (e) => {
    if (e.code === "Space" && $("overlay").hidden && !e.repeat) { e.preventDefault(); play("spin"); }
  });
  say(boot.state.half_life_pending ? "Your Geiger meter is full: play Half-Life." : (matchMedia("(pointer: coarse)").matches ? "Press SPIN." : "Press SPIN or the space bar."));
  if (!SELFTEST) await welcomeBack(boot.welcome);
  if (SELFTEST) selftest();
}

// For the screenshot and test scripts: presentation speed and the last state.
window.slotDebug = { pace, state: () => S, api, refresh: () => refreshStats() };

// Headless check (tests/test_web.py). Four spins at real speed, then the
// presentation is sped up 50× to play until both bonuses, a Half-Life round
// and a jackpot have all been shown. A robot presses every primary button.
async function selftest() {
  const beacon = (msg) => fetch("selftest-log?" + encodeURIComponent(msg)).catch(() => {});
  const errors = [];
  window.addEventListener("error", (e) => errors.push(String(e.message)));
  window.addEventListener("unhandledrejection", (e) => errors.push(String(e.reason)));
  const robot = setInterval(() => {
    // the night dialog defaults to Stay, so the robot chooses 10^5 spins there explicitly
    if (!$("overlay").hidden) ($("modal").querySelector('button[data-id="100000"]')
      || $("modal").querySelector("button.primary:not(:disabled):not(#hl-collect)"))?.click();
  }, 50);
  try {
    const t0 = performance.now();
    for (let i = 0; i < 4; i++) await play("spin");
    const spinMs = (performance.now() - t0) / 4;
    pace.factor = 0.02;
    renderState((await api.send("set_bet", 500)).state);   // bigger bets fill the pots faster
    const tEnd = performance.now() + 150_000;
    const need = () => !(visit.features.nine_lives && visit.features.hold_and_win && visit.halfLives && visit.jackpots);
    while (need() && performance.now() < tEnd) {
      if (S.credits_cents < 40000) await api.send("top_up").then((o) => renderState(o.state));
      if (S.half_life_pending) { await halfLife(); continue; }
      if (!visit.features.nine_lives || !visit.features.hold_and_win) await play("buy");
      else await play("spin");
    }
    const cells = document.querySelectorAll("#reels .cell").length;
    // the robot never collects, so the round must end by the worker's timer:
    // a decay (paying nothing) or, 1 time in 256, the cap
    const hl = visit.lastHalfLife;
    const hlOk = !!hl && (hl.win_cents === 0 ? hl.decayed_at > 0 : hl.win_cents >= 256 * hl.base_cents);
    // the stats panel: Python's ledger must agree with what the page counted
    const snap = await api.send("stats");
    const cards = document.querySelectorAll("#stats-body .card").length;
    document.querySelector('#stats-tabs [data-tab="lab"]').click();
    const everyoneOk = !!document.querySelector("#stats-body .empty");
    document.querySelector('#stats-tabs [data-tab="you"]').click();
    const statsOk = snap.you.rounds === visit.spins && snap.you.staked_cents === visit.staked
      && snap.you.won_cents === visit.won && cards >= 8 && everyoneOk;
    // a night of 10^5 lab spins (the robot picks it), then the Lab tab
    const n = await night();
    const ev = (await api.send("stats")).everyone;
    const nightOk = !!n && ev && ev.spins === n.summary.spins && n.summary.spins === 100000
      && document.querySelector('#stats-tabs [data-tab="lab"]').getAttribute("aria-selected") === "true"
      && document.querySelectorAll("#stats-body .card").length >= 4;
    const stats = { rounds: snap.you.rounds, won: snap.you.won_cents, cards, everyoneOk, nightOk, nightSpins: n && n.summary.spins };
    const report = { pass: errors.length === 0 && cells === 15 && !need() && hlOk && statsOk && nightOk, errors, cells, spinMs, stats, visit };
    beacon("UITEST " + JSON.stringify(report));
  } catch (e) {
    beacon("UITEST ERROR " + e.stack);
  } finally {
    clearInterval(robot);
  }
}

// If loading fails or stalls, say so and offer a way out instead of spinning forever.
function loadingTrouble(text) {
  if ($("loading").hidden) return;
  $("loading-msg").innerHTML = `${text}<div class="loading-actions">
    <button class="primary" id="ld-retry">Try again</button>
    <button id="ld-fresh" title="Deletes the save in this browser">Start fresh</button></div>`;
  $("ld-retry").onclick = () => location.reload();
  $("ld-fresh").onclick = () => { localStorage.removeItem(saveKey(RTP)); location.reload(); };
}
setTimeout(() => loadingTrouble("Still loading after 90 s. The Python download may have stalled."), 90_000);

main().catch((e) => {
  loadingTrouble("Could not start the game: " + e.message);
  if (SELFTEST) fetch("selftest-log?" + encodeURIComponent("UITEST ERROR " + e.message));
});
