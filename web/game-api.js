// The page's handle on the game worker: send a command, get a Promise of the reply.
//
//   const game = new GameAPI();
//   const { state } = await game.boot(localStorage.getItem(SAVE_KEY));
//   const { round, state } = await game.send("spin");
//   game.on("hl_end", (result) => ...);

export const SAVE_KEY = "schrodingers-cat-save";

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

  boot(saveText) {
    return this.send("boot", saveText);
  }

  // Keep the session in this browser's local storage.
  async save() {
    localStorage.setItem(SAVE_KEY, await this.send("save"));
  }
}
