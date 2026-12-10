"""One visitor's session: the object the browser talks to (through a Web Worker).

The Web Worker plays the role of a game server: it owns this Session, which owns
the whole world (your account, the lab account, the shared pots and the random
stream). The page only sends commands ("spin at €1", "collect") and draws the
JSON that comes back. Hidden information (pot thresholds, the nucleus' decay
time) never leaves the worker.

Every public method returns plain JSON-ready dicts.
"""
from __future__ import annotations

import json
import secrets
from pathlib import Path
import time
from typing import Callable

from engine import Game, GameError, PlayerState, WorldState
from engine.config import load_config, report_file
from engine.half_life import HalfLifeResult, HalfLifeRound
from engine.game import RoundResult
from engine.hold_win import play_hold_win
from engine.nine_lives import play_nine_lives
from engine.rng import Rng
from simulator.overnight import Overnight, new_stats

from .tracker import Tracker

START_CREDITS_CENTS = 100_000          # €1,000 of play money
TOP_UP_CENTS = 100_000
NIGHT_CHOICES = (10_000, 100_000, 1_000_000)
SAVE_VERSION = 1
REPORTS = Path(__file__).resolve().parent.parent / "reports"


class Session:
    """`rtp` picks the RTP version ("96", "94", "92"); each version is a separate
    game with its own save, pots and statistics, as on an operator's server."""

    def __init__(self, seed: int | None = None, clock: Callable[[], float] = time.monotonic,
                 report: dict | None = None, rtp: str | None = None):
        self.game = Game(load_config(rtp=rtp))
        self.cfg = self.game.cfg
        self.rtp = self.cfg.raw.get("rtp_version", "96")
        self.clock = clock
        self.report = (report if report is not None
                       else json.loads((REPORTS / report_file("calculator", rtp)).read_text()))
        self.world = WorldState.new(self.cfg, seed if seed is not None else secrets.randbits(63))
        self.player = PlayerState("you", START_CREDITS_CENTS)
        self.lab = PlayerState("lab", 0, allow_negative=True)
        self.deposits_cents = START_CREDITS_CENTS
        self.bet_cents = 100 if 100 in self.cfg.bets_cents else self.cfg.bets_cents[0]
        self.started_wall = time.time()
        self._hl: HalfLifeRound | None = None
        self._hl_t0 = 0.0
        self._night: Overnight | None = None
        self.tracker = Tracker(self.game, self.report)
        self._debug_meter = False
        self.welcome: dict | None = None      # set by load(): what happened while you were away

    # ------------------------------------------------------------------ views
    def state(self) -> dict:
        p, cfg = self.player, self.cfg
        clicks = p.meter_click_bets
        n = cfg.meter_clicks
        stored = clicks[:n]
        return {
            "credits_cents": p.credits_cents,
            "net_cents": p.net_cents,
            "deposits_cents": self.deposits_cents,
            "spins": p.spins,
            "bet_cents": self.bet_cents,
            "bets_cents": list(cfg.bets_cents),
            "buy_price_cents": {b: self.game.bonus_buy_price_cents(b) for b in cfg.bets_cents}
            if cfg.buy_enabled else None,
            "meter": {"clicks": min(len(clicks), n), "to_fill": n,
                      "avg_bet_cents": sum(stored) / len(stored) if stored else 0},
            "half_life": self._hl_public() if self._hl else None,
            "half_life_pending": self.game.half_life_pending(p),
            "pots_cents": self.world.public_view(),
            "lab": {"spins": self.lab.spins, "net_cents": self.lab.net_cents},
            "night_running": self._night is not None,
        }

    def _hl_public(self) -> dict:
        h = self._hl
        return {"base_cents": h.base_micro_cents / 1_000_000, "tau": h.tau, "cap": h.cap_multiplier,
                "t_cap": h.t_cap, "elapsed": self.clock() - self._hl_t0}

    # ------------------------------------------------------------------ commands
    def set_bet(self, bet_cents: int) -> dict:
        if bet_cents not in self.cfg.bets_cents:
            return {"error": f"bet {bet_cents} not offered"}
        self.bet_cents = bet_cents
        return {"state": self.state()}

    def spin(self) -> dict:
        try:
            r = self.game.spin(self.player, self.world, self.bet_cents)
        except GameError as e:
            return {"error": str(e), "state": self.state()}
        new = self.tracker.record_round(r, self.player.credits_cents, self.deposits_cents)
        return {"round": r.to_dict(), "badges": new, "state": self.state()}

    def buy(self) -> dict:
        try:
            r = self.game.buy_bonus(self.player, self.world, self.bet_cents)
        except GameError as e:
            return {"error": str(e), "state": self.state()}
        new = self.tracker.record_round(r, self.player.credits_cents, self.deposits_cents)
        return {"round": r.to_dict(), "badges": new, "state": self.state()}

    def top_up(self) -> dict:
        self.player.credits_cents += TOP_UP_CENTS
        self.deposits_cents += TOP_UP_CENTS
        return {"state": self.state()}

    def debug_fill_meter(self) -> dict:
        """DEVELOPER DEMO: fill the Geiger meter at the current bet, to try Half-Life. The clicks
        were not earned by spinning, so the round it gives is not paid and not counted (balance,
        statistics, badges); the flag is saved, so a reload cannot turn it into a real round."""
        p, n = self.player, self.cfg.meter_clicks
        missing = n - len(p.meter_click_bets)
        if missing > 0:
            p.meter_click_bets.extend([self.bet_cents] * missing)
            self._debug_meter = True
        return {"state": self.state()}

    def demo_bonus(self, kind: str) -> dict:
        """DEVELOPER DEMO: play Nine Lives ("alive") or Hold & Win ("dead") at the current bet, to see
        the bonus screens without waiting ~186 spins. Nothing is charged or paid, nothing reaches
        the statistics or badges, and it draws on its own RNG so the game's sequence is untouched."""
        if kind not in ("alive", "dead"):
            return {"error": "kind must be 'alive' or 'dead'", "state": self.state()}
        if self._hl is not None or self.game.half_life_pending(self.player):
            return {"error": "finish the Half-Life round first", "state": self.state()}
        if not hasattr(self, "_demo_rng"):
            self._demo_rng = Rng(secrets.randbits(64))
        bet, cfg = self.bet_cents, self.cfg
        cap = cfg.max_win_x * bet
        res = RoundResult("demo", bet, 0, None, bonus_choice=kind)
        res.feature = (play_nine_lives(cfg, self._demo_rng, bet, cap) if kind == "alive"
                       else play_hold_win(cfg, self._demo_rng, bet, cap))
        res.reels_win_cents = min(res.feature.win_cents, cap)
        res.capped = res.reels_win_cents >= cap
        res.credits_after = self.player.credits_cents          # not paid
        res.meter_after = len(self.player.meter_click_bets)
        res.pots_after = self.world.public_view()
        return {"round": res.to_dict(), "badges": [], "state": self.state()}

    # Half-Life: the clock runs here (in the worker), not in the page.
    def hl_start(self) -> dict:
        if self._hl is None:
            try:
                self._hl = self.game.start_half_life(self.player, self.world)
            except GameError as e:
                return {"error": str(e), "state": self.state()}
            self._hl_t0 = self.clock()
        return {"half_life": self._hl_public(), "state": self.state()}

    def hl_decay_in(self) -> float:
        """Seconds until the nucleus decays (or the cap). For the worker's timer ONLY:
        the worker must never forward this to the page."""
        if self._hl is None:
            return -1.0
        return min(self._hl._decay_time, self._hl.t_cap) - (self.clock() - self._hl_t0)

    def hl_collect(self) -> dict:
        """The player presses Collect."""
        if self._hl is None:
            return {"error": "no Half-Life round running", "state": self.state()}
        return self._hl_settle(self.clock() - self._hl_t0)

    def hl_timeout(self) -> dict:
        """The worker's timer: the nucleus decayed, or the cap was reached.

        Timers and clocks are not exact; settling at the clock's reading could
        land a hair *before* the decay and pay the prize. So the round is
        settled at no earlier than the event the timer was set for."""
        if self._hl is None:
            return {"error": "no Half-Life round running", "state": self.state()}
        due = min(self._hl._decay_time, self._hl.t_cap)
        return self._hl_settle(max(self.clock() - self._hl_t0, due))

    def _hl_settle(self, t: float) -> dict:
        res = self._hl.collect(t)
        demo = self._debug_meter
        if not demo:                                  # a developer-filled meter is not paid
            self.game.finish_half_life(self.player, res)
        self._hl = None
        new = self.tracker.record_half_life(res, self.player.credits_cents, self.deposits_cents, debug=demo)
        self._debug_meter = False
        return {"result": res.to_dict(), "badges": new, "demo": demo, "state": self.state()}

    # Leave for the night: the lab plays; your account and meter are untouched.
    def night_start(self, spins: int) -> dict:
        if spins not in NIGHT_CHOICES:
            return {"error": f"choose one of {NIGHT_CHOICES}"}
        st = new_stats(self.game, self.report)
        st.bet_cents = self.bet_cents
        self._night = Overnight(self.game, self.world, self.lab, self.bet_cents, spins, stats=st)
        return {"state": self.state()}

    def night_step(self, n: int = 2_000) -> dict:
        if self._night is None:
            return {"error": "no night running", "finished": True}   # never leave a caller looping
        on = self._night
        before = dict(on.stats.jackpot_drops)
        snap = on.step(n)
        st = on.stats
        new_drops = [{"tier": t, "count": c - before.get(t, 0)} for t, c in st.jackpot_drops.items()
                     if c > before.get(t, 0)]
        return {"progress": {"done": snap["done"], "total": snap["total"], "rtp_so_far": snap["rtp_so_far"],
                             "bonuses": st.triggers, "grands": st.grands, "max_wins": st.max_wins,
                             "drops": dict(st.jackpot_drops)},
                "new_drops": new_drops, "pots_cents": snap["pots"], "finished": on.finished}

    def night_finish(self) -> dict:
        """End the night: when it is complete, or early ("come back early"),
        keeping the spins played so far."""
        if self._night is None:
            return {"error": "no night running"}
        on = self._night
        if not on.finished:                   # stopped early: settle accrual and the last batch
            on._accrue()
            on.stats.close_batch()
        summary = on.summary()
        summary["requested"] = on.total_spins
        summary["early"] = not on.finished
        if on.done:
            self.tracker.record_night(on.stats, summary)
        self._night = None
        return {"summary": summary, "state": self.state()}

    def stats(self) -> dict:
        """Everything the stats panel draws (You and Everyone tabs)."""
        return self.tracker.snapshot(self.bet_cents)

    # ------------------------------------------------------------------ save / load
    def save(self) -> str:
        """Everything needed to continue later (kept in the browser's local storage)."""
        # A running Half-Life round is stored as what collecting now would pay
        # (a disconnect counts as collecting); saving does not end the round.
        hl = self._hl.collect(self.clock() - self._hl_t0).to_dict() if self._hl else None
        return json.dumps({"v": SAVE_VERSION, "version": self.cfg.raw["version"], "rtp": self.rtp,
                           "half_life_settle": hl, "debug_meter": self._debug_meter,
                           "saved_at": time.time(),
                           "world": self.world.to_dict(), "player": self.player.to_dict(),
                           "lab": self.lab.to_dict(), "deposits_cents": self.deposits_cents,
                           "bet_cents": self.bet_cents, "tracker": self.tracker.to_dict()})

    @classmethod
    def load(cls, text: str, **kw) -> "Session":
        """Restore a save. An unreadable or damaged save never blocks the game: it starts fresh."""
        try:
            return cls._load(text, **kw)
        except Exception:                 # corrupt JSON, missing keys, wrong types...
            s = cls(**kw)
            s.welcome = {"incompatible": True, "corrupt": True}
            return s

    @classmethod
    def _load(cls, text: str, **kw) -> "Session":
        d = json.loads(text)
        s = cls(**kw)
        if d.get("v") != SAVE_VERSION or d.get("version") != s.cfg.raw["version"]:
            s.welcome = {"incompatible": True, "save_version": d.get("version")}
            return s                      # incompatible save: start fresh
        if d.get("rtp", "96") != s.rtp:      # a save of another RTP version: never mix them
            s.welcome = {"incompatible": True, "save_version": d.get("version"), "save_rtp": d.get("rtp", "96")}
            return s
        s.world = WorldState.from_dict(d["world"])
        s.player = PlayerState.from_dict(d["player"])
        s.lab = PlayerState.from_dict(d["lab"])
        s.deposits_cents = d["deposits_cents"]
        s.bet_cents = d["bet_cents"]
        if d.get("tracker"):
            s.tracker = Tracker.from_dict(s.game, s.report, d["tracker"])
        s._debug_meter = d.get("debug_meter", False)
        s.welcome = {"saved_at": d.get("saved_at"), "half_life_settled": d.get("half_life_settle"), "demo": s._debug_meter}
        if d.get("half_life_settle"):
            res = HalfLifeResult(**{k: v for k, v in d["half_life_settle"].items() if k != "feature"})
            if not s._debug_meter:
                s.game.finish_half_life(s.player, res)
            s.tracker.record_half_life(res, s.player.credits_cents, s.deposits_cents, debug=s._debug_meter)
            s._debug_meter = False
        return s
