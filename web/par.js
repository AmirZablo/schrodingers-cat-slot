// PAR sheet view: the running RTP version's par figures, for operators and
// developers (not a player screen). The numbers are the exact calculator report
// the worker loaded; the full Excel workbook (all versions, live formulas) and
// the design notes can be downloaded from here.

import { eur, modal } from "./ui.js";
import { symbolSVG } from "./symbols.js";

const pct = (v, d = 2) => `${(100 * v).toFixed(d)}%`;
const num = (v, d = 2) => Number(v).toLocaleString("en", { minimumFractionDigits: d, maximumFractionDigits: d });
const oneIn = (v) => `1 in ${Math.round(v).toLocaleString("en")}`;

export async function showPar(cfg, exact, versions, rtp, betCents) {
  const r = exact.rtp, st = exact.stats, f = exact.features;
  const nl = f.nine_lives, hw = f.hold_and_win;
  const comps = [
    ["Base game: ways", r["base game ways"]],
    ["Base game: scatter pays", r["base game scatter pays"]],
    ["Nine Lives (cat alive)", r["Nine Lives"]],
    ["Hold & Win (cat dead)", r["Hold & Win"]],
    ["Max-win cap", r["max-win cap effect"]],
    ["Half-Life (Geiger meter)", r["Half-Life"]],
    ["Progressive jackpots", r.jackpots],
  ];
  const maxc = Math.max(...comps.map(([, v]) => Math.abs(v)));
  const rtpRows = comps.map(([k, v]) => `<tr><td>${k}</td><td class="num">${pct(v, 3)}</td>
    <td class="bar"><i style="width:${(100 * Math.abs(v) / maxc).toFixed(1)}%"${v < 0 ? ' class="neg"' : ""}></i></td></tr>`).join("");

  const figures = [
    ["Hit frequency", `${pct(st.hit_frequency)} (1 in ${num(st.hit_1_in)})`],
    ["Wins below the stake", pct(st.p_win_below_stake)],
    ["Bonus trigger", oneIn(st.bonus_trigger_1_in)],
    ["Nine Lives: mean free spins / mean win", `${num(nl.expected_spins, 1)} / ${num(nl.ev_bets, 1)}× bet`],
    ["Hold & Win: mean win / Grand odds", `${num(hw.ev_bets, 1)}× bet / ${oneIn(hw.grand_1_in_features)} features`],
    ["Bonus Buy price", `${num(exact.bonus_buy.price_x_bet, 1)}× bet (RTP ${pct(exact.bonus_buy.buy_rtp_at_price)})`],
    ["Geiger meter fills", `every ${num(exact.half_life.spins_per_fill, 0)} spins`],
    ["Standard deviation per round", `${num(st.sd_round_bets)}× bet`],
    ["Volatility index (90%)", num(st.volatility_index_90)],
    ["Max win (5,000×)", oneIn(st.max_win_1_in)],
  ];
  const figRows = figures.map(([k, v]) => `<tr><td>${k}</td><td class="num">${v}</td></tr>`).join("");

  const bRows = exact.buckets.map((b) => `<tr><td>${b.range}</td><td class="num">${b.p >= 1e-4 ? pct(b.p, 4) : (100 * b.p).toExponential(2) + "%"}</td>
    <td class="num">${b.one_in ? num(b.one_in, b.one_in < 100 ? 1 : 0) : "—"}</td>
    <td class="num">${b.rtp_share != null ? pct(b.rtp_share, 1) : "—"}</td></tr>`).join("");

  const strips = cfg.reel_strips.base;
  const syms = Object.keys(cfg.symbols);
  const counts = syms.map((s) => strips.map((reel) => reel.filter((x) => x === s).length));
  const stripRows = syms.map((s, i) => `<tr><td class="sym">${symbolSVG(s)}<span>${s}</span></td>
    ${counts[i].map((c) => `<td class="num">${c || "·"}</td>`).join("")}</tr>`).join("")
    + `<tr class="tot"><td>Reel length</td>${strips.map((reel) => `<td class="num">${reel.length}</td>`).join("")}</tr>`;

  const bk = (betCents / 100).toFixed(2);
  const jpRows = Object.entries(exact.jackpots).map(([k, j]) => `<tr><td>${k}</td><td class="num">${eur(j.seed_eur * 100)}</td>
    <td class="num">${eur(j.cap_eur * 100)}</td><td class="num">${pct(j.contribution, 1)}</td><td class="num">${pct(j.rtp)}</td>
    <td class="num">${j.mean_spins_between_drops_by_bet[bk] ? Math.round(j.mean_spins_between_drops_by_bet[bk]).toLocaleString("en") : "—"}</td></tr>`).join("");

  const verRows = versions.map((v) => `<tr class="${v.rtp === rtp ? "current" : ""}"><td>${v.rtp}%${v.rtp === rtp ? " (running)" : ""}</td>
    <td class="num">${pct(v.total, 3)}</td><td class="num">${pct(v.hit, 1)}</td><td class="num">${num(v.vi, 1)}</td>
    <td class="num">${num(v.buy_price, 1)}×</td></tr>`).join("");

  await modal(`<h3>PAR sheet · RTP ${rtp}%</h3>
  <div class="rules-body par">
    <p class="dev-note"><b>Operator / developer view.</b> The probability-accounting report a game supplier gives
    operators and test labs. Every number is exact (computed, not simulated) for the version running now.</p>
    <p class="downloads">
      <a href="docs/SchrodingersCat_PAR.xlsx" download>⬇ Full PAR workbook (Excel: all versions, live formulas)</a>
      <a href="docs/design_notes.pdf" target="_blank" rel="noopener">⬇ Design notes (PDF): how every number is derived</a>
    </p>

    <h4>Return to player: ${pct(r.TOTAL, 4)}</h4>
    <table class="rules-table par-rtp">${rtpRows}<tr class="tot"><td>Total</td><td class="num">${pct(r.TOTAL, 3)}</td><td></td></tr></table>

    <h4>Key figures</h4>
    <table class="rules-table">${figRows}</table>

    <h4>Win distribution of a base-game round</h4>
    <table class="rules-table"><tr><th>Win (× bet)</th><th>Probability</th><th>1 in</th><th>Share of RTP</th></tr>${bRows}</table>
    <p class="muted">Reels and bonus, after the max-win cap; jackpots and Half-Life are paid on top.</p>

    <h4>Base-game reel strips: symbols per reel</h4>
    <table class="rules-table strips"><tr><th>Symbol</th>${strips.map((_, i) => `<th>Reel ${i + 1}</th>`).join("")}</tr>${stripRows}</table>

    <h4>Progressive jackpots (must drop by)</h4>
    <table class="rules-table"><tr><th>Pot</th><th>Seed</th><th>Must drop by</th><th>Contribution</th><th>RTP</th>
      <th>Spins between drops at ${eur(betCents)}</th></tr>${jpRows}</table>

    <h4>RTP versions</h4>
    <table class="rules-table"><tr><th>Version</th><th>Exact RTP</th><th>Hit freq.</th><th>VI 90%</th><th>Bonus Buy</th></tr>${verRows}</table>
    <p class="muted">The versions differ only in the paying symbols on the base strips; switch with ⚙ RTP.</p>
  </div>`, [{ id: "ok", label: "Close", primary: true }], "rules");
}
