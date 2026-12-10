// Small helpers shared by the game page and the bonus screens.

export const $ = (id) => document.getElementById(id);

export const eur = (c) => (c < 0 ? "−€" : "€")
  + (Math.abs(c) / 100).toLocaleString("en-IE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

// Presentation speed: 1 for people. The headless test turns it down so it can
// play hundreds of spins; outcomes never depend on it.
export const pace = { factor: 1 };
export const ms = (t) => t * pace.factor;
export const sleep = (t) => new Promise((r) => setTimeout(r, ms(t)));

// The message feed under the reels, read like a chat log: the newest message is
// at the bottom, highlighted; older ones scroll up and fade, so a quick sequence
// (free spins, respins, the box collapse) can still be read.
//   say(html, { tone, key })
//     tone  "info" (calm), "win" (bright, win pills), "hype" (big gold: bonus
//           triggers, new coins, lives gained, wins of 5x and more)
//     key   a status line with the same key as the newest line updates it in
//           place instead of stacking ("2 respins left" -> "1 respin left")
//   say("") marks every line as belonging to the previous spin (greyed, kept).
const FEED_MAX = 4;
export function say(html, { tone = "info", key = "" } = {}) {
  const feed = $("message");
  [...feed.childNodes].forEach((n) => { if (n.nodeType !== 1) n.remove(); });
  if (!html) {
    for (const l of feed.children) { l.classList.remove("now"); l.classList.add("stale"); }
    return;
  }
  const last = feed.lastElementChild;
  if (key && last && last.dataset.key === key && !last.classList.contains("stale")) {
    last.innerHTML = html;
    last.className = `line ${tone} now`;
    last.animate([{ transform: "scale(1.04)" }, { transform: "scale(1)" }], { duration: 220, easing: "ease-out" });
    return;
  }
  // scroll: remember where the old lines were, add the new one, slide them up from there
  const before = new Map([...feed.children].map((l) => [l, l.getBoundingClientRect().top]));
  const line = document.createElement("div");
  line.className = `line ${tone} now`;
  line.dataset.key = key;
  line.innerHTML = html;
  for (const l of feed.children) l.classList.remove("now");
  feed.append(line);
  while (feed.children.length > FEED_MAX) feed.firstElementChild.remove();
  for (const [l, top] of before) {
    if (!l.isConnected) continue;
    const dy = top - l.getBoundingClientRect().top;
    if (dy) l.animate([{ transform: `translateY(${dy}px)` }, { transform: "translateY(0)" }],
      { duration: ms(320), easing: "cubic-bezier(.2, .8, .3, 1)" });
  }
}

// Count a euro amount up on screen.
export function countUp(el, cents, duration, from = 0) {
  return new Promise((resolve) => {
    const t0 = performance.now();
    const d = Math.max(1, ms(duration));
    const tick = (t) => {
      const x = Math.min(1, (t - t0) / d);
      el.textContent = eur(Math.round(from + (cents - from) * (1 - (1 - x) ** 3)));
      if (x < 1) requestAnimationFrame(tick); else resolve();
    };
    requestAnimationFrame(tick);
  });
}

// Full-screen stage: put HTML in the dialog and show it.
export function stage(html, cls = "") {
  $("modal").className = "modal " + cls;
  $("modal").innerHTML = html;
  $("overlay").hidden = false;
  return $("modal");
}
export function hideStage() { $("overlay").hidden = true; $("modal").className = "modal"; }

// Resolves when the element is clicked.
export const clicked = (el) => new Promise((r) => el.addEventListener("click", r, { once: true }));

// A dialog with buttons; resolves with the id of the button pressed.
export async function modal(html, buttons, cls = "") {
  const m = stage(html + `<div class="buttons">${buttons.map((b) =>
    `<button data-id="${b.id}" class="${b.primary ? "primary" : ""}">${b.label}</button>`).join("")}</div>`, cls);
  const btns = [...m.querySelectorAll(".buttons button")];
  (m.querySelector(".buttons button.primary") || btns[0])?.focus();
  const id = await Promise.race(btns.map((b) => clicked(b).then(() => b.dataset.id)));
  hideStage();
  return id;
}
