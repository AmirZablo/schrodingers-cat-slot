// Piece 1: a bare page that drives the engine and prints raw JSON.
// Open with ?selftest to run an automatic check (used by the headless test).
import { GameAPI, chosenRtp, saveKey } from "./game-api.js";

const $ = (id) => document.getElementById(id);
const eur = (c) => "€" + (c / 100).toFixed(2);
const game = new GameAPI();
let hlTick = null;

function show(obj) {
  $("out").textContent = JSON.stringify(obj, null, 1);
}

function render(st) {
  $("summary").textContent =
    `Credits ${eur(st.credits_cents)} | net ${eur(st.net_cents)} | spins ${st.spins} | ` +
    `meter ${st.meter.clicks}/${st.meter.to_fill} | pots ` +
    Object.entries(st.pots_cents).map(([k, v]) => `${k} ${eur(v)}`).join(", ") +
    ` | lab spins ${st.lab.spins}`;
  $("hlstart").disabled = !st.half_life_pending || !!st.half_life;
  $("spin").disabled = st.half_life_pending;
}

async function act(cmd, ...args) {
  const out = await game.send(cmd, ...args);
  show(out);
  if (out.state) render(out.state);
  await game.save();
  return out;
}

game.on("hl_end", (out) => {
  clearInterval(hlTick);
  $("hl").textContent = out.result.win_cents ? `collected ${eur(out.result.win_cents)}` : "decayed: nothing";
  $("hlcollect").disabled = true;
  show(out);
  render(out.state);
  game.save();
});
game.on("night_progress", (p) => {
  $("nightp").textContent = `${p.progress.done.toLocaleString()} / ${p.progress.total.toLocaleString()} spins`;
});
game.on("night_done", (out) => {
  show(out);
  render(out.state);
  game.save();
});

async function main() {
  const t0 = performance.now();
  const rtp = chosenRtp();
  const boot = await game.boot(new URLSearchParams(location.search).has("selftest") ? null
    : localStorage.getItem(saveKey(rtp)), rtp);
  $("status").textContent = `Ready in ${((performance.now() - t0) / 1000).toFixed(1)} s ` +
    `(game v${boot.meta.game_version}, bundle ${boot.meta.bundle}, exact RTP ${(100 * boot.exact.rtp.TOTAL).toFixed(4)}%)`;
  for (const b of boot.state.bets_cents) $("bet").add(new Option(eur(b), b, false, b === boot.state.bet_cents));
  render(boot.state);
  for (const id of ["spin", "buy", "topup", "night"]) $(id).disabled = false;

  $("bet").onchange = () => act("set_bet", Number($("bet").value));
  $("spin").onclick = () => act("spin");
  $("buy").onclick = () => act("buy");
  $("topup").onclick = () => act("top_up");
  $("night").onclick = () => act("night", Number($("nightn").value));
  $("hlstart").onclick = async () => {
    const out = await act("hl_start");
    const h = out.half_life, t0 = performance.now();
    $("hlcollect").disabled = false;
    hlTick = setInterval(() => {
      const t = (performance.now() - t0) / 1000;
      $("hl").textContent = `prize ${eur(h.base_cents * Math.min(2 ** (t / h.tau), h.cap))}`;
    }, 50);
  };
  $("hlcollect").onclick = async () => {
    clearInterval(hlTick);
    const out = await act("hl_collect");
    if (out.result) $("hl").textContent = out.result.win_cents ? `collected ${eur(out.result.win_cents)}` : "decayed: nothing";
    $("hlcollect").disabled = true;
  };
  $("reset").onclick = () => { localStorage.removeItem(saveKey(game.rtp)); location.reload(); };

  if (new URLSearchParams(location.search).has("selftest")) await selftest(t0);
}

// Self-test progress goes to the local server's log as a harmless 404 request.
const beacon = (msg) => fetch("selftest-log?" + encodeURIComponent(msg)).catch(() => {});

// Automatic check: spins until the meter fills, Half-Life, a bonus buy, a short night.
async function selftest(t0) {
  beacon("booted");
  const report = { boot_s: (performance.now() - t0) / 1000 };
  let st, n = 0;
  const s0 = performance.now();
  do {
    ({ state: st } = await game.send("spin"));
    n++;
  } while (!st.half_life_pending && n < 5000);
  report.spins_to_fill = n;
  report.spins_per_s = n / ((performance.now() - s0) / 1000);
  beacon("spun " + n);
  report.hl_start = (await game.send("hl_start")).half_life;
  report.hl = (await game.send("hl_collect")).result;
  report.buy = (await game.send("buy")).round.feature.feature;
  const night = new Promise((res) => game.on("night_done", res));
  const n0 = performance.now();
  await game.send("night", 10000);
  report.night = (await night).summary;
  report.night_spins_per_s = 10000 / ((performance.now() - n0) / 1000);
  report.state = (await game.send("state")).state;
  report.pass = !!report.hl && report.night.spins === 10000 && report.state.lab.spins === 10000;
  document.title = report.pass ? "SELFTEST PASS" : "SELFTEST FAIL";
  $("out").textContent = "SELFTEST " + JSON.stringify(report);
  beacon("SELFTEST " + JSON.stringify(report));
}

main().catch((e) => { $("status").textContent = "Error: " + e; document.title = "SELFTEST ERROR"; if (new URLSearchParams(location.search).has("selftest")) beacon("SELFTEST ERROR " + e); });
