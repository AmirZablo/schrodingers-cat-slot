// The game "server". Runs in a Web Worker so the page never freezes.
//
// It loads Python (Pyodide) and our own engine, and owns the whole world:
// your account, the lab account, the shared pots and the random stream.
// The page sends commands; the worker answers with JSON.
// Hidden information (pot thresholds, the nucleus' decay time) stays here.
//
// Message in:  {id, cmd, args}
// Message out: {id, ok, data} for a reply, or {event, data} for something that
//              happens on its own (the nucleus decays, night progress).

importScripts("https://cdn.jsdelivr.net/pyodide/v0.29.0/full/pyodide.js");

let py = null;          // the Pyodide runtime
let call = null;        // Python helper: call(method_name, *args) -> JSON text
let hlTimer = null;     // fires when the nucleus decays (or at the cap)

async function boot(saveText, rtp) {
  if (!py) {
    py = await loadPyodide();
    await loadNumpy();
    const bundle = await (await fetch("bundle.json", { cache: "no-cache" })).json();
    for (const [path, text] of Object.entries(bundle.files)) {
      const full = "/slot/" + path;
      py.FS.mkdirTree(full.slice(0, full.lastIndexOf("/")));
      py.FS.writeFile(full, text);
    }
    py.runPython(`
import sys, json
sys.path.insert(0, "/slot")
from app.session import Session, SAVE_VERSION
from engine.config import report_file, rtp_versions
CONFIG = json.load(open("/slot/config/schrodinger.json"))
VERSIONS = rtp_versions(CONFIG)

def _report(kind, v):
    try:
        return json.load(open("/slot/reports/" + report_file(kind, v)))
    except FileNotFoundError:
        return None

REPORTS = {v: _report("calculator", v) for v in VERSIONS}
SESSIONS = {v: _report("sessions", v) for v in VERSIONS}
S = None

def versions():
    """What the operator menu shows for each RTP version."""
    out = []
    for v in VERSIONS:
        r = REPORTS[v]
        if r:
            out.append({"rtp": v, "total": r["rtp"]["TOTAL"], "hit": r["stats"]["hit_frequency"],
                        "vi": r["stats"]["volatility_index_90"], "buy_price": r["bonus_buy"]["price_x_bet"]})
    return out

from app.badges import BADGES, BONUS_BADGES

def new_session(save_text, rtp):
    global S
    rtp = rtp if rtp in VERSIONS else VERSIONS[0]
    kw = {"report": REPORTS[rtp], "rtp": rtp}
    S = Session.load(save_text, **kw) if save_text else Session(**kw)
    return json.dumps({"state": S.state(), "exact": REPORTS[rtp], "sessions": SESSIONS[rtp] or SESSIONS[VERSIONS[0]],
                       "config": S.cfg.raw, "welcome": S.welcome, "versions": versions(), "rtp": rtp,
                       "badges": [{"id": k, "name": n, "desc": d, "bonus": k in BONUS_BADGES} for k, (n, d) in BADGES.items()]})

def check_save(text):
    """Can this text be loaded? (for importing a save file)"""
    try:
        d = json.loads(text)
        ok = (d.get("v") == SAVE_VERSION and d.get("version") == S.cfg.raw["version"] and "player" in d
              and d.get("rtp", "96") in VERSIONS)
        return json.dumps({"ok": ok, "version": d.get("version"), "rtp": d.get("rtp", "96"), "credits_cents": d.get("player", {}).get("credits_cents"),
                           "spins": d.get("player", {}).get("spins"), "saved_at": d.get("saved_at")})
    except Exception as e:
        return json.dumps({"ok": False, "error": str(e)})

def call(name, *args):
    return json.dumps(getattr(S, name)(*args), allow_nan=False)
`);
    call = py.globals.get("call");
    self.bundleMeta = bundle.meta;
  }
  const out = JSON.parse(py.globals.get("new_session")(saveText || null, rtp || "96"));
  out.meta = self.bundleMeta;
  return out;
}

// loadPackage reports failures through callbacks instead of throwing: collect
// them, retry once, and fail with a clear message.
async function loadNumpy() {
  const log = [];
  for (let attempt = 1; attempt <= 2; attempt++) {
    await py.loadPackage("numpy", { messageCallback: (m) => log.push(m), errorCallback: (m) => log.push("ERROR " + m) });
    try {
      py.runPython("import numpy");
      return;
    } catch (e) {
      log.push(`attempt ${attempt}: numpy not importable`);
    }
  }
  throw new Error("could not load numpy: " + log.join(" | "));
}

function pyCall(name, ...args) {
  return JSON.parse(call(name, ...args));
}

// Half-Life: the worker schedules the decay; the page only learns the outcome.
function startHalfLife() {
  const out = pyCall("hl_start");
  if (!out.error) {
    const delay = Math.max(0, py.globals.get("S").hl_decay_in() * 1000);
    clearTimeout(hlTimer);
    hlTimer = setTimeout(() => {
      hlTimer = null;
      postMessage({ event: "hl_end", data: pyCall("hl_timeout") });
    }, delay);
  }
  return out;
}

function collectHalfLife() {
  clearTimeout(hlTimer);
  hlTimer = null;
  return pyCall("hl_collect");
}

// Leave for the night: play in chunks so progress can be reported, and so a
// "come back early" message can get in between two chunks.
let nightStop = false;
function runNight(spins) {
  const out = pyCall("night_start", spins);
  if (out.error) return out;
  nightStop = false;
  const t0 = performance.now();
  const step = () => {
    const p = pyCall("night_step", 5000);
    p.elapsed = (performance.now() - t0) / 1000;
    postMessage({ event: "night_progress", data: p });
    if (p.finished || nightStop) postMessage({ event: "night_done", data: pyCall("night_finish") });
    else setTimeout(step, 0);
  };
  setTimeout(step, 0);
  return out;
}

const COMMANDS = {
  boot: (saveText, rtp) => boot(saveText, rtp),
  spin: () => pyCall("spin"),
  buy: () => pyCall("buy"),
  top_up: () => pyCall("top_up"),
  set_bet: (cents) => pyCall("set_bet", cents),
  state: () => ({ state: pyCall("state") }),
  stats: () => pyCall("stats"),
  debug_fill: () => pyCall("debug_fill_meter"),
  demo_bonus: (kind) => pyCall("demo_bonus", kind),
  hl_start: () => startHalfLife(),
  hl_collect: () => collectHalfLife(),
  night: (spins) => runNight(spins),
  night_stop: () => { nightStop = true; return {}; },
  save: () => py.globals.get("S").save(),
  check_save: (text) => JSON.parse(py.globals.get("check_save")(text)),
};

onmessage = async (e) => {
  const { id, cmd, args = [] } = e.data;
  try {
    if (!COMMANDS[cmd]) throw new Error("unknown command " + cmd);
    const data = await COMMANDS[cmd](...args);
    postMessage({ id, ok: true, data });
  } catch (err) {
    postMessage({ id, ok: false, error: String(err) });
  }
};
