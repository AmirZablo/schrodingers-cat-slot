// Bonus screens. Like the reels, they only replay what the engine decided:
// the round arrives complete from the worker and these functions animate it.
// (Half-Life is the exception: its outcome depends on when you click, so it
// talks to the worker while it runs.)

import { symbolSVG } from "./symbols.js";
import { $, eur, sleep, ms, say, countUp, stage, hideStage, clicked, modal } from "./ui.js";
import { sfx } from "./sound.js";
import { celebrate } from "./celebrate.js";
import { LINE_COLOURS } from "./reels.js";

const art = (name, cls = "art") => `<svg class="${cls}" viewBox="0 0 100 100"><use href="#s-${name}"/></svg>`;

// ------------------------------------------------------------------ the box
// Both outcomes are equally likely (p_alive = 0.5); the result was fixed when
// the bonus triggered, the click only reveals it.
export async function openTheBox(round) {
  const alive = round.bonus_choice === "alive";
  const m = stage(`
    <h3>${round.kind === "bonus_buy" ? "Bonus bought" : "Three observers!"}</h3>
    <p>A nucleus, a Geiger counter, a hammer, a vial of poison and a cat, sealed in a box.
       Until someone looks, the cat is alive <i>and</i> dead.</p>
    <div class="box-stage" id="box-stage">${art("BOX", "box-art")}</div>
    <p class="odds"><span class="alive">50% alive → Nine Lives</span> · <span class="dead">50% dead → Hold &amp; Win</span></p>
    <div class="buttons"><button class="primary" id="open-box">Open the box</button></div>`, "bonus-intro");
  await clicked($("open-box"));
  $("open-box").disabled = true;
  $("box-stage").classList.add("shake");
  sfx.boxShake();
  await sleep(900);
  m.querySelector(".odds").remove();
  $("box-stage").classList.remove("shake");
  $("box-stage").innerHTML = alive ? art("CAT", "cat-art alive") : art("DEAD_CAT", "cat-art dead");
  m.querySelector("h3").textContent = alive ? "Alive!" : "Dead.";
  m.querySelector("p").innerHTML = alive
    ? `<b>Nine Lives.</b> Free spins at ×2 on richer reels. Every spin that pays nothing costs a life;
       every observer that lands gives one back (up to nine). It ends when the last life is gone.`
    : `<b>Hold &amp; Win.</b> Coins stick where they land. Three respins, and every new coin resets them
       to three. Fill all 15 cells for the Grand: ${"5,000×"} your bet.`;
  m.classList.add(alive ? "is-alive" : "is-dead");
  alive ? sfx.alive() : sfx.dead();
  $("open-box").textContent = "Begin";
  $("open-box").disabled = false;
  await clicked($("open-box"));
  hideStage();
}

function enterBonus(kind, barHTML) {
  document.body.classList.add("in-bonus", kind);
  $("bonus-bar").innerHTML = barHTML;
  $("bonus-bar").hidden = false;
}
function exitBonus() {
  document.body.classList.remove("in-bonus", "nl", "hw");
  $("bonus-bar").hidden = true;
}

// One celebration for the whole bonus, sized by its final total, then the summary.
// A bought bonus is measured against its price: below it, no celebration and the loss is stated.
async function summary(title, lines, win, capped, round, bigTitle) {
  const bet = round.bet_cents, bought = round.kind === "bonus_buy", cost = bought ? round.cost_cents : bet;
  await celebrate(win, bet, { title: bigTitle, costCents: cost });
  const net = !bought ? "" : win >= cost
    ? `<p class="small">Bought for ${eur(cost)}: net <b>+${eur(win - cost)}</b>.</p>`
    : `<p class="small">Bought for ${eur(cost)}: <b>${eur(cost - win)} less</b> than the price.</p>`;
  await modal(`<h3>${bought && win < cost ? "Bonus complete" : title}</h3>${lines}<div class="big${bought && win < cost ? " loss" : ""}">${eur(win)}</div>${net}
    ${capped ? `<p class="gold">Maximum win reached: the round pays 5,000× your bet.</p>` : ""}`,
    [{ id: "ok", label: "Collect", primary: true }], "summary");
}

// ------------------------------------------------------------------ Nine Lives
// A free spin's wins, each with its combination and the multiplier:
// "VIAL x3 · 2 ways · €0.40 ×2 = €0.80". The engine's amounts already include it.
function freeSpinWins(spin) {
  const m = spin.multiplier || 1;
  const x = (c) => (m > 1 ? `${eur(c / m)} <b class="mult">×${m}</b> = ${eur(c)}` : eur(c));
  const parts = spin.way_wins.map((w, i) => `<span class="w" style="--line:${LINE_COLOURS[i % LINE_COLOURS.length]}">`
    + `${symbolSVG(w.symbol)}×${w.length} · ${w.ways} way${w.ways > 1 ? "s" : ""} · ${x(w.win_cents)}</span>`);
  if (spin.scatter_win_cents) parts.push(`<span class="w">${symbolSVG("SCAT")}×${spin.scatters} · ${x(spin.scatter_win_cents)}</span>`);
  if (parts.length > 1) parts.push(`<span class="gold">= ${eur(spin.win_cents)}</span>`);
  return parts.join("");
}

export async function playNineLives(reels, round) {
  const f = round.feature;
  enterBonus("nl", `
    <div class="lives" id="lives">${Array.from({ length: 9 }, () => `<span class="life">${art("CAT", "")}</span>`).join("")}</div>
    <div class="bb"><label>Free spin</label><output id="nl-n">0</output></div>
    <div class="bb"><label>Multiplier</label><output>×2</output></div>
    <div class="bb"><label>Bonus win</label><output id="nl-total">€0.00</output></div>`);
  say("NINE LIVES! Every win pays double.", { tone: "hype" });
  const lifeEls = [...document.querySelectorAll("#lives .life")];
  let lives = 9, total = 0;
  await sleep(600);
  for (const [i, { spin, lives_after }] of f.spins.entries()) {
    $("nl-n").textContent = i + 1;
    await reels.spin(spin.grid, spin.stops, "free_spins", { fast: true });
    if (spin.reveal) await reels.reveal(spin.grid_revealed, { fast: true });
    reels.mark(reels.winningCells(spin));
    reels.trace(spin);
    if (spin.scatters) reels.pulse("SCAT");
    const msgs = [];
    if (spin.win_cents) {
      msgs.push(freeSpinWins(spin));
      countUp($("nl-total"), total + spin.win_cents, 500, total);
      total += spin.win_cents;
    }
    // lives: -1 for a spin that paid nothing, +1 per observer, at most 9
    if (lives_after < lives) msgs.push(`<span class="muted">no win: a life is lost</span>`);
    if (spin.scatters) msgs.push(`<span class="alive">${spin.scatters} observer${spin.scatters > 1 ? "s" : ""}: +${spin.scatters} life</span>`);
    // quiet spins update one line in place; wins and observers stack
    if (msgs.length) say(msgs.join(" · "), spin.scatters ? { tone: "hype" } : spin.win_cents ? { tone: "win" } : { key: "fs" });
    lifeEls.forEach((el, k) => {
      const was = k < lives, now = k < lives_after;
      el.classList.toggle("lost", !now);
      if (was && !now) el.classList.add("dying");
      if (!was && now) { el.classList.remove("dying"); el.classList.add("revive"); }
    });
    if (lives_after < lives) sfx.lifeLost();
    else if (lives_after > lives) sfx.lifeGained();
    lives = lives_after;
    await sleep(spin.win_cents || spin.scatters ? 900 : 380);
    lifeEls.forEach((el) => el.classList.remove("dying", "revive"));
  }
  await sleep(400);
  await summary(f.capped ? "Maximum win!" : "The ninth life is gone",
    `${art("DEAD_CAT")}<p>${f.spins.length} free spins at ×2.</p>`, f.win_cents, f.capped, round);
  exitBonus();
}

// ------------------------------------------------------------------ Hold & Win
function coinHTML(x, bet) {
  const tier = x >= 50 ? "t4" : x >= 25 ? "t3" : x >= 10 ? "t2" : x >= 5 ? "t1" : "t0";
  return `<div class="coin ${tier}"><b>${x}×</b><small>${eur(x * bet)}</small></div>`;
}

export async function playHoldWin(round) {
  const f = round.feature, bet = round.bet_cents;
  enterBonus("hw", `
    <div class="bb"><label>Respins</label><div class="lamps" id="lamps"><i></i><i></i><i></i></div></div>
    <div class="bb"><label>Cells</label><output id="hw-n">0 / 15</output></div>
    <div class="bb"><label>Grand</label><output>${eur(5000 * bet)}</output></div>
    <div class="bb"><label>Coins</label><output id="hw-total">€0.00</output></div>`);
  const board = document.createElement("div");
  board.className = "hw-board";
  board.innerHTML = Array.from({ length: 15 }, (_, c) => `<div class="hw-cell" data-c="${c}"></div>`).join("");
  document.querySelector(".cabinet").append(board);
  const cells = [...board.children];        // cell = reel*3 + row (grid flows down each reel)
  let filled = 0, total = 0;
  const lamps = (n) => [...$("lamps").children].forEach((l, k) => l.classList.toggle("on", k < n));
  const place = async (cell, x, delay) => {
    await sleep(delay);
    cells[cell].innerHTML = coinHTML(x, bet);
    cells[cell].classList.add("filled", "land");
    sfx.coin(x);
    filled += 1;
    $("hw-n").textContent = `${filled} / 15`;
    countUp($("hw-total"), total + x * bet, 300, total);
    total += x * bet;
  };
  say("HOLD & WIN! The coins hold. Three respins; any new coin resets them.", { tone: "hype" });
  lamps(3);
  await sleep(400);
  await Promise.all(Object.entries(f.start_coins).map(([c, x], k) => place(+c, x, 180 * k)));
  await sleep(700);
  for (const step of f.respins) {
    const empty = cells.filter((c) => !c.classList.contains("filled"));
    empty.forEach((c) => c.classList.add("rolling"));
    await sleep(650);
    empty.forEach((c) => c.classList.remove("rolling"));
    const fresh = Object.entries(step.new_coins);
    await Promise.all(fresh.map(([c, x], k) => place(+c, x, 120 * k)));
    lamps(step.respins_left);
    if (fresh.length) {
      $("lamps").classList.remove("reset"); void $("lamps").offsetWidth; $("lamps").classList.add("reset");
      sfx.respinReset();
      say(`${fresh.length} new coin${fresh.length > 1 ? "s" : ""}! Respins back to 3`, { tone: "hype", key: "coins" });
    } else {
      say(step.respins_left ? `${step.respins_left} respin${step.respins_left > 1 ? "s" : ""} left` : "No more respins.", { key: "respins" });
    }
    await sleep(fresh.length ? 700 : 450);
  }
  cells.forEach((c) => c.classList.remove("land"));
  if (f.grand) {                       // celebrated once, with the bonus total (summary)
    board.classList.add("grand");
    sfx.jackpot();
  }
  await sleep(500);
  await summary(f.grand ? "Every cell filled!" : "Hold & Win complete",
    `<p>${filled} of 15 cells${f.grand ? " plus the Grand" : ""}.</p>`, f.win_cents, f.capped, round, f.grand ? "GRAND" : undefined);
  board.remove();
  exitBonus();
}

// ------------------------------------------------------------------ jackpots
export async function jackpotBanner(jp, cfg) {
  const pot = $("pot-" + jp.tier);
  pot.classList.add("dropped");
  const m = stage(`<div class="rays"></div>
    <div class="jp-name">${jp.tier}</div><div class="jp-sub">jackpot</div>
    <div class="big" id="jp-amount">${eur(0)}</div>
    <p>The ${jp.tier} pot dropped on your spin. It had to drop before €${cfg.jackpots[jp.tier].cap_eur.toLocaleString()};
       your chance on each spin was proportional to your bet.</p>
    <div class="buttons"><button class="primary" id="jp-ok" disabled>Collect</button></div>`, "jackpot " + jp.tier);
  sfx.jackpot();
  await countUp($("jp-amount"), jp.win_cents, 1800);
  $("jp-ok").disabled = false;
  await clicked($("jp-ok"));
  hideStage();
  pot.classList.remove("dropped");
  void m;
}

// ------------------------------------------------------------------ Half-Life
// The prize grows as 2^(t/T); the nucleus survives to t with probability
// 2^(-t/T). Their product is 1 at every t: a martingale, so no collecting
// strategy beats any other. The screen shows that product live.
export async function playHalfLife(api, S) {
  const base = 10 * S.meter.avg_bet_cents;
  const go = await modal(`<h3>Half-Life</h3>
    ${art("ATOM", "art nucleus")}
    <p>Your Geiger meter is full. A nucleus goes in the box with a prize of <b>${eur(base)}</b>
       (10× your average stored bet).</p>
    <p>The prize <b>doubles every 1.5 s</b>. The nucleus decays at a random moment with a
       <b>half-life of 1.5 s</b>; if it decays first, the prize is lost. Collect whenever you like.
       At 256× it is collected for you.</p>
    <small>Whatever you do, the expected prize is the same: ${eur(base)}.</small>`,
    [{ id: "go", label: "Start the clock", primary: true }], "hl");
  if (go !== "go") return null;

  const start = await api.send("hl_start");
  const h = start.half_life;
  const t0 = performance.now() - h.elapsed * 1000;
  const halfLives = Math.log2(h.cap);
  // dial: 0..8 half-lives along a 240° arc
  const A0 = 150, SWEEP = 240, R = 80;
  const pt = (frac, r) => {
    const a = ((A0 + SWEEP * frac) * Math.PI) / 180;
    return [100 + r * Math.cos(a), 100 + r * Math.sin(a)];
  };
  const [sx, sy] = pt(0, R), [ex, ey] = pt(1, R);
  let ticks = "";
  for (let k = 0; k <= halfLives; k++) {
    const [x1, y1] = pt(k / halfLives, R - 8), [x2, y2] = pt(k / halfLives, R + 4), [tx, ty] = pt(k / halfLives, R + 16);
    ticks += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"/><text x="${tx}" y="${ty + 3}">${2 ** k}×</text>`;
  }
  const m = stage(`<h3>Half-Life</h3>
    <div class="hl-dial">
      <svg viewBox="-14 0 228 190">
        <path d="M${sx} ${sy} A${R} ${R} 0 1 1 ${ex} ${ey}" class="hl-track"/>
        <path d="M${sx} ${sy} A${R} ${R} 0 1 1 ${ex} ${ey}" class="hl-fill" id="hl-fill" pathLength="1"/>
        <g class="hl-ticks">${ticks}</g>
      </svg>
      <div class="hl-core" id="hl-core">${art("ATOM", "nucleus")}</div>
    </div>
    <div class="big" id="hl-prize">${eur(h.base_cents)}</div>
    <div class="hl-math" id="hl-math"></div>
    <div class="buttons"><button class="primary" id="hl-collect">Collect</button></div>
    <small>The nucleus does not age: its chance of decaying in the next second is the same at every moment.</small>`, "hl");

  let resolve;
  const ended = new Promise((r) => { resolve = r; });
  const onEnd = (out) => resolve(out);
  api.on("hl_end", onEnd);
  let running = true;
  let lastBeat = -1, lastT = 0;
  const tick = () => {
    if (!running) return;
    const t = (performance.now() - t0) / 1000;
    const n = Math.min(t / h.tau, halfLives);
    const mult = 2 ** n;
    // sound: a beep at each doubling; background Geiger clicks at a steady 4 per
    // second (a Poisson process, like the nucleus itself: they predict nothing)
    if (Math.floor(n) > lastBeat) { lastBeat = Math.floor(n); sfx.hlTone(2 ** lastBeat); }
    if (Math.random() < 4 * (t - lastT)) sfx.geiger();
    lastT = t;
    $("hl-prize").textContent = eur(Math.floor(h.base_cents * mult));
    $("hl-fill").style.strokeDashoffset = 1 - n / halfLives;
    $("hl-math").innerHTML = `chance it lasted this long <b>${(100 / mult).toFixed(1)}%</b> × prize <b>${mult.toFixed(2)}×</b>
      = <b>1.00×</b> base`;
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
  const saver = setInterval(() => api.save(), 1000);      // closing the tab = collecting now
  $("hl-collect").onclick = async () => {
    $("hl-collect").disabled = true;
    const out = await api.send("hl_collect");
    if (!out.error) resolve(out);                         // else the nucleus beat the click
  };
  const out = await ended;
  running = false;
  clearInterval(saver);
  api.off("hl_end", onEnd);
  $("hl-collect").remove();
  const res = out.result;
  const decayed = res.win_cents === 0;
  if (decayed) {
    // the thought experiment, in order: decay, click, hammer, vial, cat
    $("hl-core").classList.add("decayed");
    sfx.decay();
    $("hl-prize").textContent = eur(0);
    $("hl-math").innerHTML = `<div class="chain" id="chain"></div>`;
    for (const s of ["CLICK", "HAMMER", "VIAL", "DEAD_CAT"]) {
      await sleep(320);
      $("chain").insertAdjacentHTML("beforeend", `<span>${symbolSVG(s)}</span>`);
    }
    m.querySelector("small").textContent = `The nucleus decayed after ${res.decayed_at.toFixed(2)} s. The prize is lost.`;
  } else {
    $("hl-core").innerHTML = art("CAT", "nucleus alive");
    sfx.collect();
    const mult = res.win_cents / res.base_cents;
    $("hl-prize").textContent = eur(res.win_cents);
    $("hl-math").innerHTML = mult >= h.cap - 1e-9
      ? `<b>256×</b>: collected automatically at the cap.`
      : `Collected at <b>${mult.toFixed(2)}×</b> after ${res.collected_at.toFixed(2)} s. The cat lives.`;
    m.querySelector("small").textContent = "";
  }
  m.insertAdjacentHTML("beforeend", `<div class="buttons"><button class="primary" id="hl-done">Back to the reels</button></div>`);
  await clicked($("hl-done"));
  hideStage();
  return out;
}
