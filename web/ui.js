// Small helpers shared by the game page and the bonus screens.

export const $ = (id) => document.getElementById(id);

export const eur = (c) => (c < 0 ? "−€" : "€")
  + (Math.abs(c) / 100).toLocaleString("en-IE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

// Presentation speed: 1 for people. The headless test turns it down so it can
// play hundreds of spins; outcomes never depend on it.
export const pace = { factor: 1 };
export const ms = (t) => t * pace.factor;
export const sleep = (t) => new Promise((r) => setTimeout(r, ms(t)));

export function say(html) { $("message").innerHTML = html || "&nbsp;"; }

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
