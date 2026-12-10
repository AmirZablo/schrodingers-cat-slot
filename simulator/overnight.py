"""'Leave for the night': other players keep playing while you are away.

Accrued value. A finite run stops in the middle of the meter's and the pots'
cycles, so the money paid out underestimates the long-run return (a renewal
process observed for a finite time). For a Markov reward process the fix is a
relative value function h (a solution of the Poisson equation): the quantity
    paid + h(state at end) - h(state at start)
has the long-run mean at any horizon. Solved for this game (to first order in
the contribution per spin, which is tiny):
    meter:   h = (sum of stored click bets) * base_prize_x / clicks_to_fill
             (each click is worth that much in expectation: Half-Life is a martingale)
    pot:     h_money = (J - S) * C / (C - S),   h_drops = (J - S) / (C - S)
             (J pot level, S seed, C cap; one euro in the pot is paid back C/(C-S)
              euros on average because the operator funds the seeds)
Because h depends only on the state, the corrections telescope over batches.

The lab account is an ordinary PlayerState with its own ledger and its own Geiger
meter. It plays the real game (engine.Game.spin) against the shared WorldState,
so the jackpots it grows, drops and resets are the same pots the player sees.
The player's credits and meter are never touched.

The browser calls `step()` repeatedly (e.g. 5,000 spins at a time) to keep the
page responsive and show progress; `summary()` gives the "while you were away"
report.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from engine import Game, PlayerState, WorldState

from engine.jackpots import _adds

from .stats import HL_BIN, SimStats


def new_stats(game: Game, report: dict | None = None) -> SimStats:
    """Empty accumulator with the calculator's win buckets."""
    if report is not None:
        edges = [(b["lo"], b["hi"]) for b in report["buckets"]]
    else:
        mx = game.cfg.max_win_x
        xs = [b for b in (0, 1, 2, 5, 10, 20, 50, 100, 250, 500, 1000, 2500) if b < mx] + [mx]
        edges = [(0, 0)] + list(zip(xs, xs[1:] + [None]))
    st = SimStats(bucket_edges=edges, max_win_x=game.cfg.max_win_x, grand_x=game.cfg.hw_grand_x,
                  nl_start=game.cfg.nl_start_lives)
    st.stops = [[0] * len(s) for s in game.cfg.strips["base"]]
    st.hl_T = [0] * (int(round(game.cfg.hl_cap_half_lives / HL_BIN)) + 1)
    if report is not None:     # "ahead" blocks count Half-Life and jackpots at their average value
        st.ahead_thr = 1.0 - report["rtp"]["Half-Life"] - report["rtp"]["jackpots"]
    return st


@dataclass
class Overnight:
    game: Game
    world: WorldState
    lab: PlayerState
    bet_cents: int
    total_spins: int
    hl_target_multiplier: float = 1.0      # lab players' Half-Life strategy: collect at m x B
    batch_spins: int = 0                   # spins per batch for batch-means errors (0: total/100)
    stats: SimStats | None = None
    done: int = 0
    pots_before: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.stats is None:
            self.stats = new_stats(self.game)
            self.stats.bet_cents = self.bet_cents
        if not self.batch_spins:
            self.batch_spins = max(1, self.total_spins // 100)
        self.pots_before = self.world.public_view()
        self._h_last = self._h()

    def _h(self) -> dict:
        """Relative value of the current state (meter + pots)."""
        cfg = self.game.cfg
        h = {"meter_cents": sum(self.lab.meter_click_bets) * cfg.hl_base_x / cfg.meter_clicks,
             "fills": len(self.lab.meter_click_bets) / cfg.meter_clicks, "pots_micro": 0.0, "drops": {}}
        for jp in cfg.jackpots:
            J = self.world.pots[jp.name].level_micro
            h["pots_micro"] += (J - jp.seed_micro) * jp.cap_micro / (jp.cap_micro - jp.seed_micro)
            h["drops"][jp.name] = (J - jp.seed_micro) / (jp.cap_micro - jp.seed_micro)
        return h

    def _accrue(self) -> None:
        h, old, b = self._h(), self._h_last, self.bet_cents
        self.stats.add_accrual(
            {"half_life": (h["meter_cents"] - old["meter_cents"]) / b,
             "jackpots": (h["pots_micro"] - old["pots_micro"]) / (b * 10_000)},
            {t: h["drops"][t] - old["drops"][t] for t in h["drops"]},
            h["fills"] - old["fills"])
        self._h_last = h

    @property
    def finished(self) -> bool:
        return self.done >= self.total_spins

    def step(self, n: int) -> dict:
        """Play up to n more spins; return a progress snapshot."""
        game, world, lab, st = self.game, self.world, self.lab, self.stats
        end = min(self.total_spins, self.done + n)
        while self.done < end:
            before = {name: p.level_micro for name, p in world.pots.items()}
            r = game.spin(lab, world, self.bet_cents)
            st.record_pots(game.cfg, before, _adds(game.cfg, self.bet_cents), {d.tier: d.win_cents for d in r.jackpots})
            hl = None
            if r.half_life_pending:   # the lab collects at m x B; the decay time is recorded for the Half-Life panel
                rnd = game.start_half_life(lab, world)
                st.record_decay(rnd.decay_time / rnd.tau, game.cfg.hl_cap_half_lives)
                hl = game.finish_half_life(lab, rnd.collect_at_multiplier(float(self.hl_target_multiplier)))
            st.record(r, hl)
            self.done += 1
            if self.done % self.batch_spins == 0:
                self._accrue()
                st.close_batch()
        if self.finished:
            self._accrue()
            st.close_batch()
        return {"done": self.done, "total": self.total_spins, "rtp_so_far": st.rtp("total"),
                "pots": world.public_view()}

    def run(self) -> SimStats:
        while not self.finished:
            self.step(100_000)
        return self.stats

    def summary(self) -> dict:
        """The 'while you were away' report."""
        st = self.stats
        return {
            "spins": self.done,
            "bet_cents": self.bet_cents,
            "jackpot_drops": dict(st.jackpot_drops),
            "pots_before_cents": self.pots_before,
            "pots_after_cents": self.world.public_view(),
            "bonuses": st.triggers, "grands": st.grands, "max_wins": st.max_wins,
            "lab_net_cents": self.lab.net_cents,
            "rtp": st.rtp("total"),
        }
