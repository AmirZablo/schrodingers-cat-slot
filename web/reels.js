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
const SVGNS = "http://www.w3.org/2000/svg";
// one colour per winning symbol of a spin, in the order the engine lists the wins
export const LINE_COLOURS = ["#fbeaa0", "#5fd1c0", "#f08a7e", "#b9a2f0", "#9be15d", "#7cc4f4"];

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
    this.lines = document.createElementNS(SVGNS, "svg");   // win lines, drawn over the reels
    this.lines.classList.add("ways-lines");
    this.lines.setAttribute("aria-hidden", "true");
    el.append(this.lines);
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
    this.clearLines();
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
    let seen = 0;                                   // observers landed so far (for the rising chime)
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
        if (grid[r].includes("SCAT")) {
          seen += grid[r].filter((s) => s === "SCAT").length;
          sfx.scatter(seen);
          this.cellsAt(r).forEach((c) => { if (c.dataset.sym === "SCAT") c.classList.add("landed"); });
        }
        if (teaseFrom < 5 && r === teaseFrom - 1) {   // this reel showed the second observer: tease the rest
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

  // Trace each way win over the reels. A win "CAT x4, 6 ways" is every path that
  // takes one CAT-or-WILD cell from each of reels 1..4; joining every such cell
  // on a reel to every such cell on the next reel draws exactly the union of
  // those paths (at most 9 segments between two reels, never 243 lines).
  trace(spin) {
    this.clearLines();
    const wins = spin.way_wins || [];
    if (!wins.length) return;
    const W = this.el.clientWidth, H = this.el.clientHeight;
    this.lines.setAttribute("viewBox", `0 0 ${W} ${H}`);
    const g = spin.grid_revealed || spin.grid;
    const at = (r, row) => {
      const reel = this.reels[r].reel;
      const h = reel.clientHeight / ROWS;
      return [reel.offsetLeft + reel.offsetWidth / 2, reel.offsetTop + (row + 0.5) * h];
    };
    wins.forEach((w, i) => {
      const dy = (i - (wins.length - 1) / 2) * 5;          // wins that share a cell stay apart
      const cols = [];
      for (let r = 0; r < w.length; r++) {
        cols.push(g[r].map((s, row) => (s === w.symbol || s === "WILD" ? row : -1)).filter((row) => row >= 0));
      }
      let d = "";
      for (let r = 0; r + 1 < cols.length; r++) {
        for (const a of cols[r]) for (const b of cols[r + 1]) {
          const [x0, y0] = at(r, a), [x1, y1] = at(r + 1, b);
          d += `M${x0.toFixed(1)} ${(y0 + dy).toFixed(1)}L${x1.toFixed(1)} ${(y1 + dy).toFixed(1)}`;
        }
      }
      const colour = LINE_COLOURS[i % LINE_COLOURS.length];
      const grp = document.createElementNS(SVGNS, "g");
      grp.style.setProperty("--line", colour);
      for (const cls of ["shadow", "line"]) {
        const path = document.createElementNS(SVGNS, "path");
        path.setAttribute("d", d);
        path.setAttribute("pathLength", "1");
        path.classList.add(cls);
        path.style.animationDelay = `${i * 120}ms`;
        grp.append(path);
      }
      cols.forEach((rows, r) => rows.forEach((row) => {
        const [x, y] = at(r, row);
        const dot = document.createElementNS(SVGNS, "circle");
        dot.setAttribute("cx", x.toFixed(1));
        dot.setAttribute("cy", (y + dy).toFixed(1));
        dot.setAttribute("r", "5");
        grp.append(dot);
      }));
      this.lines.append(grp);
      setTimeout(() => sfx.lineWin(i), ms(i * 160));
      // a ring flashes on each cell of this win as its line is drawn
      cols.forEach((rows, r) => rows.forEach((row) => {
        const c = this.cellsAt(r)[row];
        if (!c) return;
        c.style.setProperty("--ring", colour);
        c.classList.remove("ring"); void c.offsetWidth; c.classList.add("ring");
      }));
    });
  }

  clearLines() {
    if (this.lines) this.lines.replaceChildren();
  }

  pulse(symbol) {
    const hits = [];
    this.reels.forEach((_, r) => this.cellsAt(r).forEach((c) => {
      if (c.dataset.sym === symbol) { c.classList.remove("pulse"); void c.offsetWidth; c.classList.add("pulse"); hits.push(c); }
    }));
    return hits;
  }

  clearMarks() {
    this.clearLines();
    this.el.querySelectorAll(".cell").forEach((c) => c.classList.remove("win", "dim", "pulse", "collapsed", "ring", "landed"));
  }
}
