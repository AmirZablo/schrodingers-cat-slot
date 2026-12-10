// Badges: a record of the notable things you have seen, with their exact odds.
// They pay nothing, cannot be bought, never expire, and only natural spins earn
// them (app/badges.py decides; calculator/badges.py computes the odds).

import { symbolSVG } from "./symbols.js";
import { eur, sleep, say } from "./ui.js";
import { sfx } from "./sound.js";

let defs = [];
const ART = {
  observer: "SCAT", alive: "CAT", dead: "VIAL", critical: "CLICK", cat5: "CAT", long_life: "WILD", hl_cap: "ATOM", full_collapse: "BOX", grand: "BEAKER",
};

export function initBadges(list) { defs = list || []; }

const oneIn = (p) => `1 in ${Math.round(1 / p).toLocaleString("en")}`;

// The odds of a badge, in words. Jackpots: the long-run rate at the current bet.
function odds(id, exact, betCents) {
  const j = exact.jackpots[id];
  if (j) {
    const n = j.mean_spins_between_drops_by_bet[(betCents / 100).toFixed(2)];
    return n ? `about 1 in ${Math.round(n).toLocaleString("en")} spins at ${eur(betCents)}` : "";
  }
  const b = exact.badges && exact.badges[id];
  if (!b) return "";
  return b.per === "spin" ? `${oneIn(b.p)} spins` : `${oneIn(b.p)} · ${b.per}`;
}

// The win-size badges get their own medallion, not a reel symbol (they are about the size of a win,
// not about any symbol): the threshold engraved in the centre, a deco sunburst, and the rim in the
// colour of that tier's celebration (BIG WIN gold, MEGA WIN jade, MONUMENTAL coral).
const MEDAL = { big: ["15×", "#d9b44a", 12], mega: ["40×", "#5fd1c0", 16], monumental: ["100×", "#f08a7e", 20] };

function medal(id) {
  const [label, rim, n] = MEDAL[id];
  let rays = "";
  for (let i = 0; i < n; i++) {
    const a = (2 * Math.PI * i) / n - Math.PI / 2;
    rays += `<line x1="${(50 + 42 * Math.cos(a)).toFixed(1)}" y1="${(50 + 42 * Math.sin(a)).toFixed(1)}" `
      + `x2="${(50 + 49 * Math.cos(a)).toFixed(1)}" y2="${(50 + 49 * Math.sin(a)).toFixed(1)}"/>`;
  }
  const fs = label.length > 3 ? 27 : 33;
  return `<svg viewBox="0 0 100 100" class="sym medal medal-${id}" role="img" aria-label="${label} win">
    <g stroke="${rim}" stroke-width="3" stroke-linecap="round">${rays}</g>
    <circle cx="50" cy="50" r="39" fill="#112130" stroke="${rim}" stroke-width="4"/>
    <circle cx="50" cy="50" r="34" fill="none" stroke="url(#g-gold)" stroke-width="1.2"/>
    <text x="50" y="${50 + fs * 0.36}" text-anchor="middle" font-family="Josefin Sans, Futura, sans-serif" font-weight="700" font-size="${fs}"
      fill="url(#g-gold)">${label}</text>
  </svg>`;
}

function art(id) {
  if (MEDAL[id]) return medal(id);
  return ART[id] ? symbolSVG(ART[id]) : `<span class="b-pot">${id}</span>`;
}

// The card in the You tab: compact tiles in a full-width grid, earned ones lit
// with the round they were earned; the description is in the tooltip.
export function badgesCard(earned, exact, betCents) {
  const got = defs.filter((d) => earned[d.id] !== undefined).length;
  const tiles = defs.map((d) => {
    const at = earned[d.id];
    const has = at !== undefined;
    return `<div class="badge ${has ? "got" : "locked"}" title="${d.name}: ${d.desc}">
      <div class="b-art">${art(d.id)}</div>
      <div class="b-text"><div class="b-name">${d.name}${d.bonus ? ' <span class="b-nobuy">no buys</span>' : ""}</div>
        <div class="b-odds">${odds(d.id, exact, betCents)}</div>
        <div class="b-when">${has ? `earned in round ${at.toLocaleString("en")}` : "not yet"}</div></div>
    </div>`;
  }).join("");
  return { got, total: defs.length, html: `<div class="badges">${tiles}</div>` };
}

// A badge earned just now: a card slides in over the reels, and a line in the feed.
export async function announceBadges(ids, exact, betCents) {
  for (const id of ids || []) {
    const d = defs.find((x) => x.id === id);
    if (!d) continue;
    say(`Badge earned: <b>${d.name}</b> <span class="muted">(${odds(id, exact, betCents)})</span>`, { tone: "hype" });
    const cab = document.querySelector(".cabinet");
    const el = document.createElement("div");
    el.className = "badge-toast";
    el.innerHTML = `<div class="b-art">${art(id)}</div><div><div class="bt-k">Badge earned</div>
      <div class="bt-n">${d.name}</div><div class="bt-o">${odds(id, exact, betCents)}</div></div>`;
    cab.append(el);
    sfx.badge();
    await sleep(2200);
    el.classList.add("out");
    await sleep(400);
    el.remove();
  }
}
