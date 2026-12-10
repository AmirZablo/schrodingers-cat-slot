// Win celebrations over the reels. They only present an amount the engine has
// already paid; nothing here changes an outcome.
//
//   popWin    wins from 1x to 15x the bet: the amount pops up over the reels,
//             bigger for bigger wins, with a burst of coins from 5x.
//   bigWin    15x and more: the reels darken and the amount rolls up; only when
//             the count stops at the final amount does its one title appear
//             (BIG WIN, MEGA WIN from 40x, MONUMENTAL from 100x), so the title
//             always matches the amount. Click or space skips to the end.
//
// Wins below the stake are net losses and are never celebrated (GB rule on
// losses disguised as wins): callers simply don't call these.

import { eur, ms, sleep } from "./ui.js";
import { sfx } from "./sound.js";

export const BIG_WIN_X = 15;
const TIERS = [
  { x: 100, name: "MONUMENTAL", cls: "t3" },
  { x: 40, name: "MEGA WIN", cls: "t2" },
  { x: BIG_WIN_X, name: "BIG WIN", cls: "t1" },
];
const reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function layer() {
  const cab = document.querySelector(".cabinet");
  const el = document.createElement("div");
  el.className = "celebrate";
  cab.append(el);
  return el;
}

// A burst of coins from the centre of `el`.
function coins(el, n, spread) {
  if (reduced()) return;
  for (let i = 0; i < n; i++) {
    const c = document.createElement("span");
    c.className = "fx-coin";
    const a = Math.random() * 2 * Math.PI;
    const d = spread * (0.45 + 0.55 * Math.random());
    c.style.setProperty("--dx", `${(Math.cos(a) * d).toFixed(0)}px`);
    c.style.setProperty("--dy", `${(Math.sin(a) * d * 0.7 - spread * 0.25).toFixed(0)}px`);
    c.style.setProperty("--rot", `${Math.round(Math.random() * 720 - 360)}deg`);
    c.style.animationDelay = `${Math.round(Math.random() * 180)}ms`;
    el.append(c);
  }
}

// Coins falling from the top for the length of a big win.
function coinRain(el, untilRef) {
  if (reduced()) return;
  const drop = () => {
    if (untilRef.done) return;
    const c = document.createElement("span");
    c.className = "fx-coin rain";
    c.style.left = `${Math.random() * 100}%`;
    c.style.setProperty("--rot", `${Math.round(Math.random() * 900 - 450)}deg`);
    c.style.animationDuration = `${900 + Math.random() * 900}ms`;
    el.append(c);
    c.addEventListener("animationend", () => c.remove());
    setTimeout(drop, 35 + Math.random() * 45);
  };
  drop();
}

function rollUp(el, cents, duration, onValue = () => {}, skip = { now: false }) {
  return new Promise((resolve) => {
    const t0 = performance.now();
    const d = Math.max(1, ms(duration));
    let lastTick = 0;
    const tick = (t) => {
      const x = skip.now ? 1 : Math.min(1, (t - t0) / d);
      if (t - lastTick > 75 && x < 1) { lastTick = t; sfx.tick(x); }
      const v = Math.round(cents * (1 - (1 - x) ** 3));
      el.textContent = eur(v);
      onValue(v);
      if (x < 1) requestAnimationFrame(tick); else resolve();
    };
    requestAnimationFrame(tick);
  });
}

// 1x <= win < 15x the bet. `quick` for free spins, which play fast.
export async function popWin(cents, betCents, { quick = false, tierX } = {}) {
  const x = tierX ?? cents / betCents;
  const tier = x >= 7 ? 3 : x >= 3 ? 2 : 1;
  const el = layer();
  el.innerHTML = `<div class="pop p${tier}"><div class="amt">${eur(0)}</div>`
    + `<div class="lab">${x >= 7 ? "GREAT WIN" : x >= 3 ? "NICE WIN" : "WIN"}</div></div>`;
  const pop = el.firstChild;
  if (x >= 5) coins(pop, tier === 3 ? 22 : 12, tier === 3 ? 190 : 140);
  await rollUp(pop.querySelector(".amt"), cents, quick ? 350 : 250 + 90 * Math.min(x, 15));
  await sleep(quick ? 350 : 650 + 60 * tier);
  pop.classList.add("out");
  await sleep(quick ? 250 : 400);
  el.remove();
}

// Win >= 15x the bet. `title` replaces the tier name (the Hold & Win Grand).
export async function bigWin(cents, betCents, { title: forced, tierX } = {}) {
  const x = cents / betCents;
  const tx = tierX ?? x;                                // the tier follows the net result
  const top = TIERS.findIndex((t) => tx >= t.x);      // 0 = monumental ... 2 = big
  const el = layer();
  el.classList.add("big");
  el.innerHTML = `<div class="shade"></div><div class="rain"></div>
    <div class="bigwin t0"><div class="t">&nbsp;</div><div class="v">${eur(0)}</div>
    <div class="x"></div><div class="skip">click or space to skip</div></div>`;
  const box = el.querySelector(".bigwin");
  const title = box.querySelector(".t");
  const cab = document.querySelector(".cabinet");
  const until = { done: false };
  const skip = { now: false };
  const onSkip = (e) => {
    if (e.type === "keydown" && e.code !== "Space") return;
    e.preventDefault(); e.stopPropagation();
    skip.now = true;
  };
  el.addEventListener("click", onSkip);
  document.addEventListener("keydown", onSkip, true);

  coinRain(el.querySelector(".rain"), until);
  coins(box, 30, 260);
  if (!reduced()) cab.classList.add("shake");
  sfx.bigWin();

  // the amount rolls up first; its single title is revealed at the final count
  const duration = [6500, 4500, 3000][top];
  await rollUp(box.querySelector(".v"), cents, duration, () => {}, skip);
  const t = TIERS[top];
  title.textContent = forced || t.name;
  box.className = `bigwin ${t.cls}`;
  void box.offsetWidth;
  box.classList.add("punch");
  coins(box, 36, 320);
  sfx.bigWin();
  box.querySelector(".x").textContent = `${x.toFixed(x < 100 ? 1 : 0)}× your bet`;
  box.querySelector(".skip").remove();
  cab.classList.remove("shake");
  await sleep(skip.now ? 900 : 1600);
  until.done = true;
  el.removeEventListener("click", onSkip);
  document.removeEventListener("keydown", onSkip, true);
  el.classList.add("out");
  await sleep(350);
  el.remove();
}

// The right celebration for a win (nothing below the stake).
// costCents: what the round cost (the bet, or a Bonus Buy's price). A round that returns less than
// it cost is a loss and is never celebrated (no "losses disguised as wins"); above it, the tier is
// set by the net result, as for a spin that netted the same: (win - cost) / bet + 1.
export async function celebrate(cents, betCents, opts = {}) {
  const cost = opts.costCents || betCents;
  if (cents < cost) return;
  const tierX = (cents - cost) / betCents + 1;
  const o = { ...opts, tierX };
  if (tierX >= BIG_WIN_X || (opts.title && cost === betCents)) await bigWin(cents, betCents, o);
  else await popWin(cents, betCents, o);
}
