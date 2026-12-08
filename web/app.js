// The game page: draws what the worker decides and runs the presentation.
// Piece 2: reels, symbols, credits, bet, meter, pots. Feature screens are
// simple placeholders until piece 3; the statistics panel arrives in piece 4.

import { GameAPI, SAVE_KEY } from "./game-api.js";
import { installSymbols, symbolSVG } from "./symbols.js";
import { Reels } from "./reels.js";

installSymbols();

const $ = (id) => document.getElementById(id);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const eur = (c) => "€" + (c / 100).toLocaleString("en-IE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const SELFTEST = new URLSearchParams(location.search).has("selftest");

const api = new GameAPI();
let S = null;            // last state from the worker
let cfg = null;          // public game config (strips, paytable, pots)
let exact = null;        // exact values from the calculator
let reels = null;
let busy = false;
const visit = { spins: 0, staked: 0, won: 0, t0: Date.now() };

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
  $("hl-open").hidden = !hl;
  $("hl-open").disabled = busy;
}

function setBusy(b) { busy = b; updateControls(); }

function buildPots() {
  $("pots").innerHTML = ["MINI", "MINOR", "MAJOR"].map((k) => `
    <div class="pot ${k}" id="pot-${k}" title="Must drop before it reaches €${cfg.jackpots[k].cap_eur}. Chance to win it is proportional to your bet.">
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

function say(html) { $("message").innerHTML = html || "&nbsp;"; }

function renderVisit() {
  $("st-spins").textContent = visit.spins.toLocaleString();
  $("st-staked").textContent = eur(visit.staked);
  $("st-won").textContent = eur(visit.won);
  $("st-rtp").textContent = visit.staked ? (100 * visit.won / visit.staked).toFixed(2) + "%" : "—";
}

setInterval(() => {
  const s = Math.floor((Date.now() - visit.t0) / 1000);
  $("clock").textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}, 1000);

// Count a number up on screen.
function countUp(el, cents, ms) {
  return new Promise((resolve) => {
    const t0 = performance.now();
    const tick = (t) => {
      const x = Math.min(1, (t - t0) / ms);
      el.textContent = eur(Math.round(cents * (1 - (1 - x) ** 3)));
      if (x < 1) requestAnimationFrame(tick); else resolve();
    };
    requestAnimationFrame(tick);
  });
}

// ---------------------------------------------------------------- modal
// Show a dialog; resolves with the id of the button pressed.
function modal(html, buttons) {
  return new Promise((resolve) => {
    $("modal").innerHTML = html + `<div class="buttons">${buttons.map((b) =>
      `<button data-id="${b.id}" class="${b.primary ? "primary" : ""}">${b.label}</button>`).join("")}</div>`;
    $("overlay").hidden = false;
    $("modal").querySelectorAll("button").forEach((btn) => btn.onclick = () => {
      $("overlay").hidden = true;
      resolve(btn.dataset.id);
    });
    $("modal").querySelector("button.primary, button")?.focus();
  });
}

// ---------------------------------------------------------------- presentation
function describeWins(spin, bet) {
  const parts = spin.way_wins.map((w) =>
    `<span class="w">${symbolSVG(w.symbol)}×${w.length} · ${w.ways} way${w.ways > 1 ? "s" : ""} · ${eur(w.win_cents)}</span>`);
  if (spin.scatter_win_cents) parts.push(`<span class="w">${symbolSVG("SCAT")}×${spin.scatters} · ${eur(spin.scatter_win_cents)}</span>`);
  return parts.join("");
}

async function presentSpin(spin) {
  await reels.spin(spin.grid, spin.stops, "base");
  if (spin.reveal) {
    say(`<span class="muted">Superposition… the boxes collapse to one symbol</span>`);
    await reels.reveal(spin.grid_revealed);
    await sleep(250);
  }
  if (spin.clicks) reels.pulse("CLICK");
  reels.mark(reels.winningCells(spin));
}

async function presentRound(round, state) {
  const bet = round.bet_cents;
  let shown = 0;
  if (round.base) await presentSpin(round.base);
  // the meter moves after the reels have landed
  renderMeter(state.meter, state.half_life_pending);

  const base = round.base;
  const lines = base ? describeWins(base, bet) : "";
  if (base && base.win_cents) shown += base.win_cents;

  for (const jp of round.jackpots) {
    $("pot-" + jp.tier).classList.add("dropped");
    await modal(`<h3>${jp.tier} jackpot!</h3><div class="big">${eur(jp.win_cents)}</div>
      <p>The ${jp.tier} pot dropped on your spin. Bigger bets have a proportionally bigger chance; the pot
      must drop before €${cfg.jackpots[jp.tier].cap_eur}.</p>`, [{ id: "ok", label: "Collect", primary: true }]);
    $("pot-" + jp.tier).classList.remove("dropped");
  }
  if (round.feature) await featurePlaceholder(round);

  const total = round.win_cents;
  const winEl = $("win");
  if (total === 0) {
    winEl.textContent = "—";
    say(base && base.scatters >= 2 && !round.feature ? `<span class="muted">${base.scatters} observers… one short.</span>` : "");
  } else if (total < bet) {
    // a win smaller than the stake is a loss: no fanfare
    winEl.textContent = eur(total);
    say(`${lines} <span class="muted">(net −${eur(bet - total)})</span>`);
  } else {
    say(lines + (round.jackpot_win_cents ? `<span class="w gold">jackpot ${eur(round.jackpot_win_cents)}</span>` : "")
      + (round.feature ? `<span class="w gold">bonus ${eur(round.feature.win_cents)}</span>` : ""));
    const x = total / bet;
    if (x >= 15 && !round.feature) {
      $("banner").innerHTML = `<div class="t">${x >= 100 ? "MONUMENTAL" : x >= 40 ? "MEGA WIN" : "BIG WIN"}</div><div class="v">${eur(0)}</div>`;
      $("banner").hidden = false;
      await countUp($("banner").querySelector(".v"), total, 1600);
      await sleep(900);
      $("banner").hidden = true;
    }
    await countUp(winEl, total, Math.min(1200, 300 + 60 * x));
  }
  renderState(state);
}

// Piece 3 replaces this with the real bonus screens.
async function featurePlaceholder(round) {
  const f = round.feature;
  const alive = round.bonus_choice === "alive";
  const detail = f.feature === "nine_lives"
    ? `${f.spins.length} free spins at ×2 before the ninth life ran out.`
    : `${Object.keys(f.coins).length} of 15 cells filled${f.grand ? " — GRAND!" : ""}.`;
  await modal(`
    <h3>${round.kind === "bonus_buy" ? "Bonus bought" : "Three observers!"}</h3>
    <p>The box is opened. The cat is…</p>
    <svg class="art" viewBox="0 0 100 100"><use href="#s-${alive ? "CAT" : "DEAD_CAT"}"/></svg>
    <h3>${alive ? "Alive: Nine Lives" : "Dead: Hold &amp; Win"}</h3>
    <p>${detail}</p>
    <div class="big">${eur(f.win_cents)}</div>
    <small>The animated bonus screens arrive in piece 3.</small>`, [{ id: "ok", label: "Collect", primary: true }]);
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
      return;
    }
    const r = out.round;
    $("balance").textContent = eur(r.credits_after - r.win_cents);   // the stake leaves first
    say("");
    visit.spins += 1; visit.staked += r.cost_cents; visit.won += r.win_cents;
    await presentRound(r, out.state);
    renderVisit();
    await api.save();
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

// Half-Life (minimal; piece 3 gives it its own screen).
let hlResolve = null;
api.on("hl_end", (out) => hlResolve && hlResolve(out));

async function halfLife() {
  if (busy || !S.half_life_pending) return;
  setBusy(true);
  try {
    const go = await modal(`<h3>Half-Life</h3>
      <p>Your Geiger meter is full. A nucleus is placed in the box with a prize of
      <b>${eur(10 * S.meter.avg_bet_cents)}</b> (10× your average stored bet).</p>
      <p>The prize doubles every 1.5 s, but the nucleus decays at a random moment with the
      same half-life. When it decays the prize is lost. Collect whenever you like; at 256× it is
      collected for you.</p><small>Whatever you do, the expected prize is the same.</small>`,
      [{ id: "go", label: "Start the clock", primary: true }]);
    if (go !== "go") return;
    const start = await api.send("hl_start");
    const h = start.half_life;
    const t0 = performance.now() - h.elapsed * 1000;
    const ended = new Promise((r) => { hlResolve = r; });
    $("modal").innerHTML = `<h3>Half-Life</h3>
      <svg class="art nucleus" viewBox="0 0 100 100"><use href="#s-ATOM"/></svg>
      <div class="big" id="hl-prize">${eur(h.base_cents)}</div><p id="hl-x">×1.00</p>
      <div class="buttons"><button class="primary" id="hl-collect">Collect</button></div>`;
    $("overlay").hidden = false;
    let running = true;
    const tick = () => {
      if (!running) return;
      const m = Math.min(2 ** ((performance.now() - t0) / 1000 / h.tau), h.cap);
      $("hl-prize").textContent = eur(Math.floor(h.base_cents * m));
      $("hl-x").textContent = `×${m.toFixed(2)}`;
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
    const saver = setInterval(() => api.save(), 1000);      // closing the tab = collecting now
    $("hl-collect").onclick = async () => {
      $("hl-collect").disabled = true;
      const out = await api.send("hl_collect");
      if (!out.error) hlResolve(out);                       // else the nucleus beat the click
    };
    const out = await ended;
    hlResolve = null; running = false; clearInterval(saver);
    const res = out.result;
    const decayed = res.decayed_at !== null && res.decayed_at !== undefined && res.win_cents === 0;
    $("overlay").hidden = true;
    await modal(decayed
      ? `<h3>Decayed</h3><svg class="art" viewBox="0 0 100 100"><use href="#s-DEAD_CAT"/></svg>
         <p>The nucleus decayed after ${res.decayed_at.toFixed(2)} s. The prize is gone.</p>`
      : `<h3>Collected</h3><div class="big">${eur(res.win_cents)}</div>
         <p>${(res.win_cents / res.base_cents).toFixed(2)}× the base prize.</p>`,
      [{ id: "ok", label: "Back to the reels", primary: true }]);
    visit.won += res.win_cents;
    renderVisit();
    renderState(out.state);
    await api.save();
  } finally {
    setBusy(false);
  }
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
  renderVisit();
  $("st-exact").textContent = (100 * exact.rtp.TOTAL).toFixed(4) + "%";
  $("loading").hidden = true;

  $("spin").onclick = () => play("spin");
  $("buy").onclick = buy;
  $("topup").onclick = topUp;
  $("bet-down").onclick = () => changeBet(-1);
  $("bet-up").onclick = () => changeBet(+1);
  $("hl-open").onclick = halfLife;
  $("reset").onclick = resetSession;
  document.addEventListener("keydown", (e) => {
    if (e.code === "Space" && $("overlay").hidden && !e.repeat) { e.preventDefault(); play("spin"); }
  });
  say(boot.state.half_life_pending ? "Your Geiger meter is full: play Half-Life." : "Press SPIN or the space bar.");
  if (SELFTEST) selftest();
}

// Headless check (tests/test_web.py): a few animated spins and a bonus buy.
async function selftest() {
  const beacon = (msg) => fetch("selftest-log?" + encodeURIComponent(msg)).catch(() => {});
  const errors = [];
  window.addEventListener("error", (e) => errors.push(String(e.message)));
  window.addEventListener("unhandledrejection", (e) => errors.push(String(e.reason)));
  const autoClick = setInterval(() => { if (!$("overlay").hidden) $("modal").querySelector("button.primary")?.click(); }, 300);
  const t0 = performance.now();
  for (let i = 0; i < 4; i++) await play("spin");
  const spinMs = (performance.now() - t0) / 4;
  await play("buy");
  clearInterval(autoClick);
  const cells = document.querySelectorAll("#reels .cell").length;
  const report = { pass: errors.length === 0 && cells === 15 && visit.spins === 5, errors, cells, spinMs, visit };
  beacon("UITEST " + JSON.stringify(report));
}

main().catch((e) => {
  $("loading-msg").textContent = "Could not start the game: " + e.message;
  if (SELFTEST) fetch("selftest-log?" + encodeURIComponent("UITEST ERROR " + e.message));
});
