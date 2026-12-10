// The page's handle on the game worker: send a command, get a Promise of the reply.
//
//   const game = new GameAPI();
//   const { state } = await game.boot(localStorage.getItem(saveKey(rtp)), rtp);
//   const { round, state } = await game.send("spin");
//   game.on("hl_end", (result) => ...);

// RTP version: chosen by the operator (the Operator menu stores it here), or for
// one visit with ?rtp=94 in the address. Each version keeps its own save.
export const RTP_KEY = "schrodingers-cat-rtp";
export function chosenRtp() {
  return new URLSearchParams(location.search).get("rtp") || localStorage.getItem(RTP_KEY) || "96";
}
export function saveKey(rtp) {
  return rtp && rtp !== "96" ? `schrodingers-cat-save-${rtp}` : "schrodingers-cat-save";
}

export class GameAPI {
  constructor(url = "worker.js") {
    this.worker = new Worker(url);
    this.nextId = 1;
    this.pending = new Map();
    this.handlers = {};
    this.worker.onmessage = (e) => {
      const msg = e.data;
      if (msg.event) {
        (this.handlers[msg.event] || []).forEach((h) => h(msg.data));
        return;
      }
      const p = this.pending.get(msg.id);
      this.pending.delete(msg.id);
      if (msg.ok) p.resolve(msg.data);
      else p.reject(new Error(msg.error));
    };
    // A crashed worker (a failed download, out of memory) never answers:
    // fail every waiting call instead of leaving the page waiting forever.
    this.worker.onerror = (e) => {
      const err = new Error("the Python worker stopped" + (e.message ? ": " + e.message : ""));
      for (const p of this.pending.values()) p.reject(err);
      this.pending.clear();
    };
  }

  send(cmd, ...args) {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.worker.postMessage({ id, cmd, args });
    });
  }

  on(event, handler) {
    (this.handlers[event] ||= []).push(handler);
  }

  off(event, handler) {
    this.handlers[event] = (this.handlers[event] || []).filter((h) => h !== handler);
  }

  boot(saveText, rtp = "96") {
    this.rtp = rtp;
    return this.send("boot", saveText, rtp);
  }

  // Keep the session in this browser's local storage (one save per RTP version).
  async save() {
    localStorage.setItem(saveKey(this.rtp), await this.send("save"));
  }
}
