// The five reels. They only draw what the engine already decided: the page
// never chooses an outcome, it animates the stops the worker sent.
//
// Each reel is a window 3 cells tall over a strip of cells. To spin, the strip
// is rebuilt as [new window, the strip's next symbols, old window] and slid
// down until the new window sits in view. The filler symbols are the real
// strip, so what scrolls past is what is actually on the reel.

import { symbolSVG } from "./symbols.js";
import { ms, sleep } from "./ui.js";
import { sfx } from "./sound.js";

const ROWS = 3;
const BASE_MS = 1100;         // first reel stops after this
const STAGGER_MS = 280;       // each later reel stops this much later
const TEASE_MS = 900;         // extra time when the bonus is one scatter away
const FAST = { base: 520, stagger: 130 };   // free spins: quicker, no anticipation

export class Reels {
  constructor(el, strips) {
    this.el = el;
    this.strips = strips;          // {base: [[names]...5], free_spins: [...]}
    this.reels = [];
    this.grid = null;
    el.innerHTML = "";
    for (let r = 0; r < 5; r++) {
      const reel = document.createElement("div");
      reel.className = "reel";
      const strip = document.createElement("div");
      strip.className = "strip";
      reel.append(strip);
      el.append(reel);
      this.reels.push({ reel, strip });
    }
  }

  cell(name) {
    const d = document.createElement("div");
    d.className = "cell";
    d.dataset.sym = name;
    d.innerHTML = symbolSVG(name);
    return d;
  }

  // Draw a grid at rest (grid[reel][row]).
  render(grid) {
    this.grid = grid;
    this.reels.forEach(({ strip }, r) => {
      strip.getAnimations().forEach((a) => a.cancel());
      strip.replaceChildren(...grid[r].map((s) => this.cell(s)));
      strip.style.transform = "";
    });
  }

  cellsAt(r) {
    return [...this.reels[r].strip.children].slice(0, ROWS);
  }

  // Spin to a result. With fast (free spins) the reels stop sooner and there
  // is no anticipation, since scatters cannot trigger anything there.
  async spin(grid, stops, mode = "base", { fast = false, onReelStop = () => {}, onTease = () => {} } = {}) {
    this.clearMarks();
    if (!fast) sfx.spin();
    const old = this.grid || grid;
    const h = this.reels[0].reel.clientHeight / ROWS;
    let scattersSoFar = 0;
    let extra = 0;                                  // anticipation delays every later reel too
    const landings = [];
    let teaseFrom = 5;                              // first reel that spins on while 2 observers show
    for (let r = 0; r < 5; r++) {
      const { reel, strip } = this.reels[r];
      const tape = this.strips[mode][r];
      const L = tape.length;
      const tease = !fast && scattersSoFar >= 2;   // 2 scatters showing: one more triggers the bonus
      if (tease) { extra += TEASE_MS; teaseFrom = Math.min(teaseFrom, r); }
      const duration = ms(fast ? FAST.base + FAST.stagger * r : BASE_MS + STAGGER_MS * r + extra);
      const filler = Math.max(3, Math.round(duration / 60));    // keeps the scroll speed about the same on every reel
      const names = [...grid[r]];
      for (let i = 0; i < filler; i++) names.push(tape[(stops[r] + ROWS + i) % L]);
      names.push(...old[r]);
      strip.getAnimations().forEach((a) => a.cancel());
      strip.replaceChildren(...names.map((s) => this.cell(s)));
      const from = -(names.length - ROWS) * h;
      reel.classList.add("spinning");
      reel.classList.remove("tease");               // lit only once the second observer has landed
      const anim = strip.animate(
        [{ transform: `translateY(${from}px)` }, { transform: "translateY(0)" }],
        { duration, easing: "cubic-bezier(.3,.08,.25,1.04)", fill: "forwards" });
      landings.push(anim.finished.then(() => {
        strip.replaceChildren(...[...strip.children].slice(0, ROWS));
        anim.cancel();
        reel.classList.remove("spinning", "tease");
        sfx.reelStop(r);
        if (grid[r].includes("SCAT")) sfx.scatter();
        if (r === teaseFrom - 1) {                  // this reel showed the second observer: tease the rest
          sfx.tease();
          for (let k = teaseFrom; k < 5; k++) this.reels[k].reel.classList.add("tease");
          onTease();
        }
        onReelStop(r);
      }));
      scattersSoFar += grid[r].filter((s) => s === "SCAT").length;
    }
    await Promise.all(landings);
    this.grid = grid;
  }

  // Superposition collapse: every BOX turns into the same symbol at once.
  async reveal(gridRevealed, { fast = false } = {}) {
    const boxes = [];
    this.reels.forEach((_, r) => this.cellsAt(r).forEach((c, row) => {
      if (c.dataset.sym === "BOX") boxes.push([c, gridRevealed[r][row]]);
    }));
    if (!boxes.length) return false;
    boxes.forEach(([c]) => c.classList.add("superposed"));
    await sleep(fast ? 300 : 550);
    await Promise.all(boxes.map(([c, name]) => c.animate(
      [{ transform: "rotateY(0)" }, { transform: "rotateY(90deg)" }], { duration: ms(160), easing: "ease-in" }).finished
      .then(() => {
        c.classList.remove("superposed");
        c.dataset.sym = name;
        c.innerHTML = symbolSVG(name);
        c.classList.add("collapsed");
        return c.animate([{ transform: "rotateY(90deg)" }, { transform: "rotateY(0)" }],
          { duration: ms(220), easing: "ease-out" }).finished;
      })));
    this.grid = gridRevealed;
    return true;
  }

  // Which cells make each win. Ways pay left to right: for a win of `length`,
  // every cell on reels 1..length holding the symbol or a wild is part of it.
  winningCells(spin) {
    const marks = new Set();
    const g = spin.grid_revealed;
    for (const w of spin.way_wins) {
      for (let r = 0; r < w.length; r++) {
        g[r].forEach((s, row) => { if (s === w.symbol || s === "WILD") marks.add(`${r},${row}`); });
      }
    }
    if (spin.scatter_win_cents > 0) {
      g.forEach((col, r) => col.forEach((s, row) => { if (s === "SCAT") marks.add(`${r},${row}`); }));
    }
    return marks;
  }

  mark(marks, { dimOthers = true } = {}) {
    this.reels.forEach((_, r) => this.cellsAt(r).forEach((c, row) => {
      const on = marks.has(`${r},${row}`);
      c.classList.toggle("win", on);
      c.classList.toggle("dim", dimOthers && marks.size > 0 && !on);
    }));
  }

  pulse(symbol) {
    const hits = [];
    this.reels.forEach((_, r) => this.cellsAt(r).forEach((c) => {
      if (c.dataset.sym === symbol) { c.classList.remove("pulse"); void c.offsetWidth; c.classList.add("pulse"); hits.push(c); }
    }));
    return hits;
  }

  clearMarks() {
    this.el.querySelectorAll(".cell").forEach((c) => c.classList.remove("win", "dim", "pulse", "collapsed"));
  }
}
