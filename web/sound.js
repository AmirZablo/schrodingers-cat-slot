// Sound, synthesized in the browser (Web Audio API): no audio files.
//
// Everything is quiet by default (master gain 0.22) and one mute switch,
// remembered across visits, silences it all. Browsers only allow audio after a
// user gesture, so the audio context is created on the first click or key press.

const MUTE_KEY = "schrodinger-muted";
let ctx = null, master = null, noiseBuf = null;
let muted = localStorage.getItem(MUTE_KEY) === "1";

function init() {
  if (ctx) return ctx;
  const AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) return null;
  ctx = new AC();
  master = ctx.createGain();
  master.gain.value = muted ? 0 : 0.22;
  master.connect(ctx.destination);
  noiseBuf = ctx.createBuffer(1, ctx.sampleRate, ctx.sampleRate);
  const d = noiseBuf.getChannelData(0);
  for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
  return ctx;
}
for (const ev of ["pointerdown", "keydown"]) {
  window.addEventListener(ev, () => { init(); ctx?.state === "suspended" && ctx.resume(); }, { capture: true });
}

export const isMuted = () => muted;
export function setMuted(m) {
  muted = m;
  localStorage.setItem(MUTE_KEY, m ? "1" : "0");
  if (master) master.gain.setTargetAtTime(m ? 0 : 0.22, ctx.currentTime, 0.02);
}

const ready = () => !muted && init() && ctx.state === "running";

// One enveloped oscillator note.
function tone(freq, { at = 0, dur = 0.15, type = "sine", gain = 0.5, glide = null, attack = 0.005 } = {}) {
  const t = ctx.currentTime + at;
  const o = ctx.createOscillator(), g = ctx.createGain();
  o.type = type;
  o.frequency.setValueAtTime(freq, t);
  if (glide) o.frequency.exponentialRampToValueAtTime(glide, t + dur);
  g.gain.setValueAtTime(0.0001, t);
  g.gain.exponentialRampToValueAtTime(gain, t + attack);
  g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  o.connect(g).connect(master);
  o.start(t);
  o.stop(t + dur + 0.02);
}

// A burst of filtered noise.
function noise({ at = 0, dur = 0.05, gain = 0.4, freq = 2000, q = 1, type = "bandpass" } = {}) {
  const t = ctx.currentTime + at;
  const s = ctx.createBufferSource(), f = ctx.createBiquadFilter(), g = ctx.createGain();
  s.buffer = noiseBuf;
  f.type = type; f.frequency.value = freq; f.Q.value = q;
  g.gain.setValueAtTime(gain, t);
  g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  s.connect(f).connect(g).connect(master);
  s.start(t, Math.random() * 0.5);
  s.stop(t + dur + 0.02);
}

const NOTES = [523.25, 587.33, 659.25, 783.99, 880, 1046.5, 1174.7, 1318.5];  // C major pentatonic-ish

export const sfx = {
  spin() { if (ready()) noise({ dur: 0.18, gain: 0.12, freq: 900, q: 0.7 }); },
  reelStop(r, tease = false) {
    if (!ready()) return;
    tone(110 - r * 6, { dur: 0.12, type: "triangle", gain: 0.45 });
    noise({ dur: 0.03, gain: 0.25, freq: 3000 });
    if (tease) tone(660, { dur: 0.25, type: "sine", gain: 0.12, glide: 990 });
  },
  tease() { if (ready()) tone(440, { dur: 0.9, type: "sine", gain: 0.1, glide: 880, attack: 0.2 }); },
  scatter(n = 1) {            // the n-th observer of the spin rings higher than the one before
    if (!ready()) return;
    const f = 1046.5 * 2 ** ((n - 1) * 4 / 12);
    [0, 0.09, 0.18].forEach((at, i) => tone(f * 2 ** (i * 7 / 12), { at, dur: 0.5, gain: 0.16 + 0.04 * n }));
  },
  lineWin(i) {                // one note per traced win line, rising: C E G C' ...
    if (ready()) tone(NOTES[Math.min(i * 2, NOTES.length - 1)], { dur: 0.32, type: "triangle", gain: 0.22 });
  },
  tick(progress) {            // the win counter rolling: a soft tick whose pitch climbs with the count
    if (ready()) tone(900 + 900 * progress, { dur: 0.03, type: "square", gain: 0.035 });
  },
  zap() { if (ready()) tone(1800, { dur: 0.12, glide: 2600, type: "sine", gain: 0.08 }); },
  badge() {
    if (!ready()) return;
    [0, 7, 12, 16, 19, 24].forEach((st, i) => tone(784 * 2 ** (st / 12), { at: i * 0.07, dur: 0.45, type: "triangle", gain: 0.18 }));
    noise({ at: 0.4, dur: 0.6, gain: 0.05, freq: 8000, q: 0.5 });
  },
  click() { if (ready()) for (let i = 0; i < 3; i++) noise({ at: i * 0.05 + Math.random() * 0.03, dur: 0.012, gain: 0.5, freq: 4500, q: 2 }); },
  win(x) {
    if (!ready() || x <= 0) return;
    const n = x < 1 ? 1 : x < 5 ? 3 : x < 15 ? 5 : 8;
    for (let i = 0; i < n; i++) tone(NOTES[i], { at: i * 0.07, dur: 0.25, type: "triangle", gain: 0.25 });
  },
  bigWin() {
    if (!ready()) return;
    [0, 4, 7, 12, 16].forEach((st, i) => tone(392 * 2 ** (st / 12), { at: i * 0.12, dur: 0.6, type: "sawtooth", gain: 0.08 }));
    [0, 4, 7, 12, 16].forEach((st, i) => tone(392 * 2 ** (st / 12), { at: i * 0.12, dur: 0.6, type: "triangle", gain: 0.2 }));
  },
  boxShake() { if (ready()) for (let i = 0; i < 6; i++) noise({ at: i * 0.08, dur: 0.05, gain: 0.3, freq: 400 + 200 * (i % 2), q: 3 }); },
  alive() { if (ready()) { tone(700, { dur: 0.18, glide: 1100, gain: 0.25 }); tone(1100, { at: 0.18, dur: 0.3, glide: 800, gain: 0.25 }); } },
  dead() { if (ready()) { tone(900, { dur: 0.7, glide: 180, type: "triangle", gain: 0.25 }); noise({ at: 0.7, dur: 0.15, gain: 0.3, freq: 200, q: 1 }); } },
  lifeLost() { if (ready()) tone(330, { dur: 0.18, glide: 220, type: "square", gain: 0.06 }); },
  lifeGained() { if (ready()) tone(660, { dur: 0.2, glide: 990, gain: 0.2 }); },
  coin(value = 1) {
    if (!ready()) return;
    const f = value >= 25 ? 2093 : value >= 10 ? 1760 : value >= 5 ? 1568 : 1318.5;
    tone(f, { dur: 0.25, type: "triangle", gain: 0.25 });
    tone(f * 1.5, { at: 0.05, dur: 0.2, type: "sine", gain: 0.12 });
  },
  respinReset() { if (ready()) tone(523.25, { dur: 0.12, gain: 0.12, glide: 784 }); },
  jackpot() {
    if (!ready()) return;
    const seq = [0, 4, 7, 12, 7, 12, 16, 19];
    seq.forEach((st, i) => tone(523.25 * 2 ** (st / 12), { at: i * 0.11, dur: 0.35, type: "triangle", gain: 0.25 }));
    noise({ at: 0.9, dur: 0.8, gain: 0.08, freq: 6000, q: 0.5 });
  },
  geiger(rate = 1) {          // one Geiger click; rate scales its pitch a little
    if (ready()) noise({ dur: 0.008, gain: 0.6, freq: 3500 + 800 * Math.random() * rate, q: 2 });
  },
  hlTone(m) {                 // a soft beep whose pitch climbs with the prize multiplier
    if (ready()) tone(220 * 2 ** (Math.log2(m) / 2), { dur: 0.09, type: "sine", gain: 0.08 });
  },
  decay() {
    if (!ready()) return;
    noise({ dur: 0.02, gain: 0.8, freq: 4000, q: 2 });                     // the click
    tone(160, { at: 0.35, dur: 0.15, type: "square", gain: 0.12 });         // the hammer
    noise({ at: 0.6, dur: 0.5, gain: 0.25, freq: 7000, q: 0.8, type: "highpass" });   // the vial
  },
  collect() { if (ready()) [0, 4, 7, 12].forEach((st, i) => tone(659.25 * 2 ** (st / 12), { at: i * 0.06, dur: 0.3, type: "triangle", gain: 0.22 })); },
  night() { if (ready()) [0, 3, 7].forEach((st, i) => tone(330 * 2 ** (st / 12), { at: i * 0.25, dur: 1.2, gain: 0.1 })); },
};
