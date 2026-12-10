// Game rules and paytable: what a player needs to know, in one scrolling dialog.
// Every number comes from the running RTP version's config and exact report, so
// the rules always describe the game actually being played.

import { symbolSVG } from "./symbols.js";
import { eur, modal } from "./ui.js";

const x = (v) => `${Number(v).toLocaleString("en", { maximumFractionDigits: 1 })}×`;
const pct = (v, d = 2) => `${(100 * v).toFixed(d)}%`;
const oneIn = (v) => `1 in ${Math.round(v).toLocaleString("en")}`;

export async function showRules(cfg, exact, betCents) {
  const sym = cfg.symbols;
  const pays = Object.entries(cfg.paytable).filter(([k]) => !k.startsWith("_"));
  const bet = betCents / 100;
  const tile = ([s, p]) => `<div class="pt-tile">
      <div class="pt-art">${symbolSVG(s)}</div>
      <div class="pt-name">${sym[s].name}</div>
      <table>${[5, 4, 3].map((k) => `<tr><td>${k} in a row</td><td>${x(p[k - 3] / 10)}</td>
        <td class="muted">${eur(Math.round(p[k - 3] * betCents / 10))}</td></tr>`).join("")}</table>
    </div>`;
  const sp = cfg.scatter_pays_x_bet;
  const nl = cfg.bonus.nine_lives, hw = cfg.bonus.hold_and_win;
  const coinValues = Object.keys(hw.coin_value_weights_x_bet).map(Number);
  const jp = Object.entries(cfg.jackpots).filter(([k]) => !k.startsWith("_"));
  const st = exact.stats, f = exact.features;
  const hl = cfg.half_life, meterN = cfg.meter.clicks_to_fill;
  const cap = 2 ** hl.cap_half_lives;
  const buy = cfg.bonus.bonus_buy;
  const special = (s, title, text) => `<div class="sp-row"><div class="pt-art">${symbolSVG(s)}</div>
    <div><b>${title}</b><p>${text}</p></div></div>`;

  const html = `<h3>Game rules</h3>
  <div class="rules-body">
    <h4>How to play</h4>
    <p>Choose your bet (${eur(Math.round(cfg.bets_eur[0] * 100))} to ${eur(Math.round(cfg.bets_eur.at(-1) * 100))}) and press SPIN or the
    space bar. Five reels show three symbols each. Wins are paid in multiples of your total bet; below, they are
    also shown in euros at your current bet of ${eur(betCents)}.</p>

    <h4>243 ways to win</h4>
    <p>A symbol pays when it lands on <b>adjacent reels from the leftmost reel</b>, in any row: 3, 4 or 5 reels in a
    row. Every combination of positions counts as a separate <b>way</b>: two cats on reel 1, one on reel 2 and one
    on reel 3 make 2 × 1 × 1 = 2 ways, each paid. With three rows there are up to 3<sup>5</sup> = 243 ways.
    Wins of different symbols add up.</p>

    <h4>Paytable <span class="muted">(pay per way)</span></h4>
    <div class="pt-grid">${pays.map(tile).join("")}</div>

    <h4>Special symbols</h4>
    ${special("WILD", sym.WILD.name + " (wild)",
      "Appears on reels 2 to 5 and stands in for every paying symbol.")}
    ${special("BOX", sym.BOX.name + " (mystery)",
      `Lands in stacks of ${sym.BOX.stack}. When the reels stop, <b>every box on the screen opens to the same
      paying symbol</b>, and wins are then counted.`)}
    ${special("SCAT", sym.SCAT.name + " (scatter)",
      `Pays anywhere on the screen: 3 pay ${x(sp["3"])}, 4 pay ${x(sp["4"])}, 5 pay ${x(sp["5"])} the bet.
      <b>${cfg.bonus.trigger_scatters} or more open the cat's box</b> and start the bonus
      (on average ${oneIn(st.bonus_trigger_1_in)} spins).`)}
    ${special("CLICK", sym.CLICK.name,
      `Pays nothing by itself; each one adds a click to your Geiger meter (see Half-Life).`)}

    <h4>The bonus: is the cat alive?</h4>
    <p>The box opens. The cat is alive with probability ${pct(cfg.bonus.p_alive, 0)}, dead otherwise.</p>
    <p><b>Alive: Nine Lives.</b> Free spins on special reels with more wilds; every win is
    multiplied by ${nl.multiplier}. You start with ${nl.start_lives} lives. A spin that wins nothing costs a life; every
    observer that lands gives one back (up to ${nl.max_lives}). The feature ends when no lives are left
    (on average ${f.nine_lives.expected_spins.toFixed(1)} spins).</p>
    <p><b>Dead: Hold &amp; Win.</b> ${hw.start_coins} coins land on the grid and stay there, and you get
    ${hw.respins} respins. On each respin, any empty cell can catch a coin; every new coin resets the respins to
    ${hw.respins}. Coins are worth ${coinValues.map(x).join(", ")} the bet, and the feature pays the sum of all
    coins. <b>Fill all ${cfg.grid.reels * cfg.grid.rows} cells to win the Grand: ${x(hw.grand_x_bet)} the bet</b>
    (on average once in ${Math.round(f.hold_and_win.grand_1_in_features).toLocaleString("en")} Hold &amp; Win bonuses).</p>
    ${buy.enabled ? `<p><b>Bonus Buy.</b> Pay ${x(buy.price_x_bet)} the bet (${eur(Math.round(buy.price_x_bet * betCents))}
      now) to open the box straight away. A bought bonus is played exactly like a triggered one; it does not
      add to the jackpots or to the Geiger meter. Its return is ${pct(exact.bonus_buy.buy_rtp_at_price)}.</p>` : ""}

    <h4>Jackpots</h4>
    <p>Three pots grow with every spin, shared by all players. Each one <b>must drop before it reaches its
    limit</b>: it drops at a hidden amount chosen at random between its start and its limit, on the spin that
    takes it there, and that spin wins the pot. The chance of winning a pot is proportional to your bet.</p>
    <table class="rules-table"><tr><th>Pot</th><th>Starts at</th><th>Must drop by</th></tr>
      ${jp.map(([k, j]) => `<tr><td>${k[0] + k.slice(1).toLowerCase()}</td><td>${eur(Math.round(j.seed_eur * 100))}</td>
        <td>${eur(Math.round(j.cap_eur * 100))}</td></tr>`).join("")}</table>

    <h4>Geiger meter and Half-Life</h4>
    <p>Every Geiger click fills your personal meter and remembers the bet it landed on. After ${meterN} clicks
    you play <b>Half-Life</b>, at the average of those bets. The prize starts at ${hl.base_prize_x_avg_bet}× that
    bet and <b>doubles every ${hl.half_life_seconds} seconds</b>. The nucleus decays at a random moment, with the same
    half-life; if it decays before you collect, the prize is lost. Collect whenever you like; at ${cap}× the prize
    is collected for you. Leaving the game during a round counts as collecting. Every way of playing it has the
    same average return; only the risk changes.</p>

    <h4>Limits and return</h4>
    <p>The most a round can pay (reels plus bonus) is <b>${x(cfg.max_win_x_bet)} the bet</b>; jackpots and
    Half-Life are paid on top. The theoretical return to player of this version is
    <b>${pct(exact.rtp.TOTAL)}</b>, including the jackpots (${pct(exact.rtp.jackpots)}) and Half-Life
    (${pct(exact.rtp["Half-Life"])}). It is the long-run average over all players: any one session can end far
    above or below it. About ${pct(st.hit_frequency, 0)} of spins pay something, and
    ${pct(st.p_win_below_stake, 0)} pay less than the bet; those are not shown as wins.</p>
    <p class="muted small">Play money only. A malfunction voids all pays and plays.</p>
  </div>`;
  await modal(html, [{ id: "ok", label: "Back to the game", primary: true }], "rules");
}
