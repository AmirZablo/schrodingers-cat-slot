// The game page: draws what the worker decides and runs the presentation.
// Piece 3: bonus screens, Half-Life and jackpots are live. The statistics
// panel arrives in piece 4; night, sound and polish in piece 5.

import { GameAPI, SAVE_KEY } from "./game-api.js";
import { installSymbols, symbolSVG } from "./symbols.js";
import { Reels } from "./reels.js";
import { $, eur, sleep, say, countUp, modal, pace } from "./ui.js";
import { openTheBox, playNineLives, playHoldWin, jackpotBanner, playHalfLife } from "./features.js";
import { initStats, renderStats } from "./stats.js";
import { leaveForTheNight, morningReport } from "./night.js";
import { sfx, isMuted, setMuted } from "./sound.js";

installSymbols();

const SELFTEST = new URLSearchParams(location.search).has("selftest");

const api = new GameAPI();
let S = null;            // last state from the worker
let cfg = null;          // public game config (strips, paytable, pots)
let exact = null;        // exact values from the calculator
let reels = null;
let busy = false;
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
  $("night").disabled = busy;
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
    el.querySelector(".bar").style.width = `${100 * Math.max(0, (cents / 100 - seed_eur) / (cap_eur - seed_eur))}%`;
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

function describeWins(spin) {
  const parts = [describeCollapse(spin)];
  parts.push(...spin.way_wins.map((w) =>
    `<span class="w">${symbolSVG(w.symbol)}×${w.length} · ${w.ways} way${w.ways > 1 ? "s" : ""} · ${eur(w.win_cents)}</span>`));
  if (spin.scatter_win_cents) parts.push(`<span class="w">${symbolSVG("SCAT")}×${spin.scatters} · ${eur(spin.scatter_win_cents)}</span>`);
  return parts.join("");
}

async function presentSpin(spin) {
  await reels.spin(spin.grid, spin.stops, "base", {
    onTease: () => say(`<span class="gold">Two observers… one more opens the box.</span>`),
  });
  if (spin.reveal) {
    say(`<span class="muted">Superposition… the boxes collapse to one symbol</span>`);
    await reels.reveal(spin.grid_revealed);
    say(`<span class="muted">The boxes collapsed:</span> ${describeCollapse(spin)}`);
    await sleep(600);
  }
  if (spin.clicks) { reels.pulse("CLICK"); sfx.click(); }
  reels.mark(reels.winningCells(spin));
}

async function presentRound(round, state) {
  const bet = round.bet_cents;
  const base = round.base;
  if (base) await presentSpin(base);
  renderMeter(state.meter, state.half_life_pending);     // the meter moves once the reels land
  renderPots(state.pots_cents);

  for (const jp of round.jackpots) {
    visit.jackpots += 1;
    await jackpotBanner(jp, cfg);
  }

  if (round.feature) {
    visit.features[round.feature.feature] = (visit.features[round.feature.feature] || 0) + 1;
    if (base) {
      if (base.win_cents) $("win").textContent = eur(base.win_cents);
      say(`${describeWins(base)} <span class="gold">Three observers: the box will be opened.</span>`);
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
  const winEl = $("win");
  if (total === 0) {
    winEl.textContent = "—";
    say((base ? describeCollapse(base) : "")
      + (base && base.scatters === 2 ? `<span class="muted">Two observers… one short.</span>` : ""));
  } else if (total < bet) {
    // a win smaller than the stake is still a loss: no fanfare
    winEl.textContent = eur(total);
    say(`${describeWins(base)} <span class="muted">(net −${eur(bet - total)})</span>`);
  } else {
    say((base ? describeWins(base) : "")
      + (round.jackpot_win_cents ? `<span class="w gold">jackpot ${eur(round.jackpot_win_cents)}</span>` : "")
      + (round.feature ? `<span class="w gold">bonus ${eur(round.feature.win_cents)}</span>` : ""));
    const x = total / bet;
    if (x >= 15 && !round.feature && !round.jackpots.length) {
      $("banner").innerHTML = `<div class="t">${x >= 100 ? "MONUMENTAL" : x >= 40 ? "MEGA WIN" : "BIG WIN"}</div><div class="v">${eur(0)}</div>`;
      $("banner").hidden = false;
      sfx.bigWin();
      await countUp($("banner").querySelector(".v"), total, 1600);
      await sleep(900);
      $("banner").hidden = true;
    }
    if (x < 15) sfx.win(x);
    await countUp(winEl, total, Math.min(1200, 300 + 60 * x));
  }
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
    It returns 96.00% on average, the same as spinning: you buy time, not value.</p>`,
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
    visit.won += out.result.win_cents;
    if (out.result.win_cents) $("win").textContent = eur(out.result.win_cents);
    await refreshStats();
    renderState(out.state);
    say(out.result.win_cents ? `<span class="gold">Half-Life paid ${eur(out.result.win_cents)}</span>` : `<span class="muted">The nucleus decayed.</span>`);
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
    if (await morningReport(out, cfg) === "everyone") document.querySelector('#stats-tabs [data-tab="everyone"]').click();
    return out;
  } finally {
    setBusy(false);
  }
}

// ---------------------------------------------------------------- save files
async function exportSave() {
  await api.save();
  const text = localStorage.getItem(SAVE_KEY);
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
  const ok = await modal(`<h3>Load this session?</h3><p>Saved ${when}: balance <b>${eur(info.credits_cents)}</b>,
    ${info.spins.toLocaleString()} spins. It replaces your current session in this browser.</p>`,
    [{ id: "no", label: "Cancel" }, { id: "yes", label: "Load it", primary: true }]);
  if (ok !== "yes") return;
  localStorage.setItem(SAVE_KEY, text);
  location.reload();
}

// "Welcome back": time away, and a Half-Life round settled because you left mid-round.
async function welcomeBack(w) {
  if (!w) return;
  if (w.incompatible) {
    await modal(`<h3>A fresh start</h3><p>Your saved session was made with version ${w.save_version} of the game.
      The maths has changed since (this is version ${cfg.version}), so a new session starts with €1,000.</p>`,
      [{ id: "ok", label: "Play", primary: true }]);
    return;
  }
  const away = w.saved_at ? Date.now() / 1000 - w.saved_at : 0;
  const ago = away < 3600 ? `${Math.max(1, Math.round(away / 60))} minutes` : away < 86400 * 2
    ? `${Math.round(away / 3600)} hours` : `${Math.round(away / 86400)} days`;
  const hl = w.half_life_settled;
  if (!hl && away < 1800) return;
  const hlText = !hl ? "" : hl.win_cents
    ? `<p>You left during a Half-Life round. Leaving counts as collecting, so it was paid at that moment: <b>${eur(hl.win_cents)}</b>.</p>`
    : `<p>You left during a Half-Life round, and the nucleus had already decayed: the prize was lost.</p>`;
  await modal(`<h3>Welcome back</h3><p>You were away for ${ago}. Your balance is <b>${eur(S.credits_cents)}</b>
    after ${S.spins.toLocaleString()} spins; your Geiger meter is at ${S.meter.clicks} / ${S.meter.to_fill}.</p>${hlText}
    <p class="small">The jackpot pots are where you (and the lab) left them.</p>`, [{ id: "ok", label: "Play", primary: true }]);
}

// DEBUG: fill the Geiger meter (the Half-Life round it gives is kept out of the stats).
async function debugFill() {
  if (busy || S.half_life || S.half_life_pending) return;
  const out = await api.send("debug_fill");
  renderState(out.state);
  say(`<span class="muted">Debug: meter filled at your bet. Press the meter to play Half-Life.</span>`);
  await api.save();
}

async function resetSession() {
  const ok = await modal(`<h3>Reset session?</h3><p>This forgets your balance, meter and history in this browser
    and starts again with €1,000.</p>`, [{ id: "no", label: "Cancel" }, { id: "yes", label: "Reset", primary: true }]);
  if (ok !== "yes") return;
  localStorage.removeItem(SAVE_KEY);
  location.reload();
}

// ---------------------------------------------------------------- boot
async function main() {
  const boot = await api.boot(SELFTEST ? null : localStorage.getItem(SAVE_KEY));
  cfg = boot.config;
  exact = boot.exact;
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
  $("debug-fill").onclick = debugFill;
  $("debug-fill").hidden = !new URLSearchParams(location.search).has("debug");   // ?debug shows it
  $("night").onclick = night;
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
  say(boot.state.half_life_pending ? "Your Geiger meter is full: play Half-Life." : "Press SPIN or the space bar.");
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
    if (!$("overlay").hidden) $("modal").querySelector("button.primary:not(:disabled):not(#hl-collect)")?.click();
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
    document.querySelector('#stats-tabs [data-tab="everyone"]').click();
    const everyoneOk = !!document.querySelector("#stats-body .empty");
    document.querySelector('#stats-tabs [data-tab="you"]').click();
    const statsOk = snap.you.rounds === visit.spins && snap.you.staked_cents === visit.staked
      && snap.you.won_cents === visit.won && cards >= 8 && everyoneOk;
    // a night of 10^5 lab spins (the robot picks the default choice), then the Everyone tab
    const n = await night();
    const ev = (await api.send("stats")).everyone;
    const nightOk = !!n && ev && ev.spins === n.summary.spins && n.summary.spins === 100000
      && document.querySelector('#stats-tabs [data-tab="everyone"]').getAttribute("aria-selected") === "true"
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
  $("ld-fresh").onclick = () => { localStorage.removeItem(SAVE_KEY); location.reload(); };
}
setTimeout(() => loadingTrouble("Still loading after 90 s. The Python download may have stalled."), 90_000);

main().catch((e) => {
  loadingTrouble("Could not start the game: " + e.message);
  if (SELFTEST) fetch("selftest-log?" + encodeURIComponent("UITEST ERROR " + e.message));
});
