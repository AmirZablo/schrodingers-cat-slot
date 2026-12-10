// Leave for the night (a developer verification tool, themed): the lab's players (the simulator) play on the same
// machine while you are away. Your balance and Geiger meter are untouched; the
// shared jackpot pots are not: they grow and drop with every lab spin.

import { $, eur, modal, stage, hideStage } from "./ui.js";

const CHOICES = [10_000, 100_000, 1_000_000];
const SPINS_PER_SEC = 15_000;          // rough browser speed, for the time estimate
const SECONDS_PER_SPIN = 3;            // a human spin, for "hours of play"

const int = (n) => n.toLocaleString();
const hours = (spins) => {
  const h = spins * SECONDS_PER_SPIN / 3600;
  return h < 1 ? `${Math.round(h * 60)} minutes` : `${int(Math.round(h))} hours`;
};
const sup = { 10000: "10⁴", 100000: "10⁵", 1000000: "10⁶" };

function potsHTML(pots, cfg) {
  return ["MINI", "MINOR", "MAJOR"].map((k) => {
    const { seed_eur, cap_eur } = cfg.jackpots[k];
    const f = Math.max(0, (pots[k] / 100 - seed_eur) / (cap_eur - seed_eur));
    return `<div class="n-pot" id="n-pot-${k}"><span>${k}</span><b>${eur(pots[k])}</b>
      <div class="n-bar"><i style="width:${100 * f}%"></i></div><small>must drop by €${int(cap_eur)}</small></div>`;
  }).join("");
}

// Returns the night's summary, or null if the player changed their mind.
export async function leaveForTheNight(api, S, cfg) {
  const bet = S.bet_cents;
  const choice = await modal(`<h3>Leave for the night</h3>
    <p class="dev-note"><b>Developer tool.</b> This is themed like the game but is not a player feature: it runs the
    simulator to verify the maths, at a speed no player could reach. A real casino game would not offer it.</p>
    <p>While you are away, the lab's players keep playing this machine at your bet, <b>${eur(bet)}</b>.
    They are the simulator: the same engine, the same reels, the same random stream.</p>
    <p>They play on the <b>same jackpot pots</b> you see above the reels, so the pots will have grown or dropped when you come back.
    Your balance and your Geiger meter are not touched.</p>
    <p class="small">Their results collect in the <b>Lab</b> tab, which counts only the lab's spins: the law of large numbers at work,
    next to your own single path in the <b>You</b> tab.</p>`,
    [{ id: "no", label: "Stay", primary: true },
     ...CHOICES.map((n) => ({ id: String(n), label: `${sup[n]} spins<small>≈ ${hours(n)} of play · ${Math.max(1, Math.round(n / SPINS_PER_SEC))} s here</small>` }))],
    "night-choice");
  if (choice === "no") return null;
  const total = Number(choice);

  const m = stage(`<div class="night-sky"></div>
    <h3>The lab at night</h3>
    <p class="n-sub">${sup[total]} spins at ${eur(bet)} · your account is closed for the night</p>
    <div class="n-clock"><b id="n-done">0</b> / ${int(total)} spins</div>
    <div class="n-progress"><i id="n-fill"></i></div>
    <div class="n-pots" id="n-pots">${potsHTML(S.pots_cents, cfg)}</div>
    <div class="n-live"><span>Lab RTP so far <b id="n-rtp">—</b></span><span>Bonuses <b id="n-bonus">0</b></span><span>Grands <b id="n-grand">0</b></span></div>
    <ul class="n-feed" id="n-feed"><li class="muted">Jackpot drops will appear here.</li></ul>
    <div class="buttons"><button id="n-stop">Come back early</button></div>`, "night");

  const done = new Promise((resolve) => {
    const progress = (p) => {
      const g = p.progress;
      $("n-done").textContent = int(g.done);
      $("n-fill").style.width = `${100 * g.done / g.total}%`;
      $("n-rtp").textContent = (100 * g.rtp_so_far).toFixed(2) + "%";
      $("n-bonus").textContent = int(g.bonuses);
      $("n-grand").textContent = int(g.grands);
      $("n-pots").innerHTML = potsHTML(p.pots_cents, cfg);
      const feed = $("n-feed");
      for (const d of p.new_drops) {
        feed.querySelector(".muted")?.remove();
        feed.insertAdjacentHTML("afterbegin", `<li><b class="${d.tier}">${d.tier}</b> dropped${d.count > 1 ? ` ×${d.count}` : ""} · around spin ${int(g.done)}</li>`);
        while (feed.children.length > 6) feed.lastChild.remove();
      }
    };
    const finish = (out) => {
      api.off("night_progress", progress);
      api.off("night_done", finish);
      resolve(out);
    };
    api.on("night_progress", progress);
    api.on("night_done", finish);
  });
  $("n-stop").onclick = () => {
    $("n-stop").disabled = true;
    $("n-stop").textContent = "Coming back…";
    api.send("night_stop");
  };
  const start = await api.send("night", total);
  if (start.error) { hideStage(); return null; }
  const out = await done;
  hideStage();
  return out;
}

// "While you were away": the morning report.
export async function morningReport(out, cfg) {
  const s = out.summary;
  const drops = Object.entries(s.jackpot_drops);
  const potRows = ["MINI", "MINOR", "MAJOR"].map((k) =>
    `<tr><td>${k}</td><td>${eur(s.pots_before_cents[k])}</td><td>→</td><td>${eur(s.pots_after_cents[k])}</td>
     <td>${s.jackpot_drops[k] ? `dropped ${s.jackpot_drops[k]}×` : "no drop"}</td></tr>`).join("");
  return modal(`<h3>While you were away</h3>
    <p>${s.early ? `You came back early: the lab played <b>${int(s.spins)}</b> of ${int(s.requested)} spins`
      : `The lab played <b>${int(s.spins)}</b> spins`} at ${eur(s.bet_cents)}, about ${hours(s.spins)} of human play.</p>
    <div class="report-tiles">
      <div><span>Lab RTP</span><b>${(100 * s.rtp).toFixed(2)}%</b></div>
      <div><span>Bonuses</span><b>${int(s.bonuses)}</b></div>
      <div><span>Max wins</span><b>${int(s.max_wins)}</b></div>
      <div><span>Lab result</span><b>${eur(s.lab_net_cents)}</b></div>
    </div>
    <table class="report-pots">${potRows}</table>
    <p class="small">${drops.length ? "The pots you see now are what the lab's players left behind." : "No jackpot dropped tonight."}
    The lab's RTP includes the value still waiting in the pots and meter. Its results are now in the <b>Lab</b> tab.</p>`,
    [{ id: "game", label: "Back to the game" }, { id: "lab", label: "See the Lab tab", primary: true }], "night-report");
}
