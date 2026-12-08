"""Statistics accumulated over simulated rounds, in units of the bet.

One `SimStats` records everything the exact calculator predicts, so the two can
be compared statistic by statistic (simulator/verify.py). Accumulators from
parallel workers are combined with `merge`.

Per-batch sums are kept for the components whose spins are correlated through
persistent state (jackpots, Geiger meter), so their standard errors can be
estimated by batch means.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from engine.game import RoundResult
from engine.half_life import HalfLifeResult

COMPONENTS = ("reels", "base", "nine_lives", "hold_win", "half_life", "jackpots")


@dataclass
class SimStats:
    bucket_edges: list                    # [(lo, hi)] in bets, same bins as the calculator
    max_win_x: int
    grand_x: int                          # Hold & Win Grand, multiples of the bet
    bet_cents: int = 0                    # bet of every recorded spin (0 = mixed bets)
    spins: int = 0
    staked: float = 0.0                   # bets
    won: dict = field(default_factory=lambda: {c: 0.0 for c in COMPONENTS})
    reels_sq: float = 0.0                 # sum of (round reels win)^2, for sigma
    hits: int = 0
    below_stake: int = 0
    max_wins: int = 0
    triggers: int = 0
    alive: int = 0
    nl_spins: int = 0
    nl_spins_sq: int = 0
    nl_win: float = 0.0
    nl_win_sq: float = 0.0
    hw_count: int = 0
    hw_win: float = 0.0                   # uncapped (coins + Grand), to compare with the exact chain
    hw_win_sq: float = 0.0
    grands: int = 0
    hw_final: list = field(default_factory=lambda: [0] * 16)   # Hold & Win bonuses ending with k coins
    hl_fills: int = 0
    jackpot_drops: dict = field(default_factory=dict)
    # value earned but not yet paid (relative value function, see simulator/overnight.py)
    accrued: dict = field(default_factory=lambda: {"half_life": 0.0, "jackpots": 0.0})
    accrued_drops: dict = field(default_factory=dict)
    accrued_fills: float = 0.0
    buckets: list = field(default_factory=list)
    batches: list = field(default_factory=list)   # per-batch {"spins": n, component: won}
    _batch: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.buckets:
            self.buckets = [0] * len(self.bucket_edges)
        if not self._batch:
            self._new_batch()

    def _new_batch(self):
        self._batch = {"spins": 0, **{c: 0.0 for c in COMPONENTS}}

    def close_batch(self) -> None:
        if self._batch["spins"]:
            self.batches.append(self._batch)
        self._new_batch()

    def _bucket(self, x: float) -> int:
        for i, (lo, hi) in enumerate(self.bucket_edges):
            if lo == 0 and hi == 0:
                if x == 0:
                    return i
                continue
            above = x > lo if lo == 0 else x >= lo
            if above and (hi is None or x < hi):
                return i
        raise ValueError(f"win {x} outside the buckets")

    def add_accrual(self, values: dict, drops: dict, fills: float) -> None:
        """Credit the change in accrued (earned, unpaid) value since the last call."""
        for c, v in values.items():
            self.accrued[c] += v
            self._batch[c] += v
        for t, d in drops.items():
            self.accrued_drops[t] = self.accrued_drops.get(t, 0.0) + d
        self.accrued_fills += fills

    def record(self, r: RoundResult, hl: HalfLifeResult | None = None) -> None:
        bet = r.bet_cents
        if self.spins == 0 and not self.bet_cents:
            self.bet_cents = bet
        elif self.bet_cents != bet:
            self.bet_cents = 0
        reels = r.reels_win_cents / bet
        base = min(r.base.win_cents, r.reels_win_cents) / bet if r.base else 0.0
        feat = reels - base
        jp = r.jackpot_win_cents / bet
        hlw = hl.win_cents / bet if hl else 0.0
        parts = {"reels": reels, "base": base, "nine_lives": feat if r.bonus_choice == "alive" else 0.0,
                 "hold_win": feat if r.bonus_choice == "dead" else 0.0, "half_life": hlw, "jackpots": jp}
        self.spins += 1
        self.staked += r.cost_cents / bet
        self._batch["spins"] += 1
        for c, v in parts.items():
            self.won[c] += v
            self._batch[c] += v
        self.reels_sq += reels * reels
        self.hits += reels > 0
        self.below_stake += 0 < reels < 1
        self.max_wins += r.reels_win_cents >= self.max_win_x * bet
        self.buckets[self._bucket(min(reels, self.max_win_x))] += 1
        if r.bonus_choice is not None:
            self.triggers += 1
            f = r.feature
            if r.bonus_choice == "alive":
                self.alive += 1
                self.nl_spins += len(f.spins)
                self.nl_spins_sq += len(f.spins) ** 2
                w = f.win_cents / bet
                self.nl_win += w
                self.nl_win_sq += w * w
            else:
                self.hw_count += 1
                w = sum(f.coins.values()) + (self.grand_x if f.grand else 0)
                self.hw_win += w
                self.hw_win_sq += w * w
                self.grands += f.grand
                self.hw_final[min(len(f.coins), 15)] += 1
        for d in r.jackpots:
            self.jackpot_drops[d.tier] = self.jackpot_drops.get(d.tier, 0) + 1
        if hl is not None:
            self.hl_fills += 1

    def record_half_life(self, hl: HalfLifeResult, bet_cents: float) -> None:
        """A Half-Life round played on its own (in the game it follows the spin that
        filled the meter, possibly much later). Counted in bets of `bet_cents`."""
        w = hl.win_cents / bet_cents
        self.won["half_life"] += w
        self._batch["half_life"] += w
        self.hl_fills += 1

    def merge(self, other: "SimStats") -> None:
        other.close_batch()
        if self.spins == 0:
            self.bet_cents = other.bet_cents
        elif other.bet_cents != self.bet_cents:
            self.bet_cents = 0
        for k in ("spins", "staked", "reels_sq", "hits", "below_stake", "max_wins", "triggers", "alive",
                  "nl_spins", "nl_spins_sq", "nl_win", "nl_win_sq", "hw_count", "hw_win", "hw_win_sq", "grands", "hl_fills"):
            setattr(self, k, getattr(self, k) + getattr(other, k))
        for c in COMPONENTS:
            self.won[c] += other.won[c]
        for t, n in other.jackpot_drops.items():
            self.jackpot_drops[t] = self.jackpot_drops.get(t, 0) + n
        for c, v in other.accrued.items():
            self.accrued[c] += v
        for t, d in other.accrued_drops.items():
            self.accrued_drops[t] = self.accrued_drops.get(t, 0.0) + d
        self.accrued_fills += other.accrued_fills
        self.buckets = [a + b for a, b in zip(self.buckets, other.buckets)]
        self.hw_final = [a + b for a, b in zip(self.hw_final, other.hw_final)]
        self.batches.extend(other.batches)

    # ---------------------------------------------------------------- views
    def rtp(self, component: str = "total", accrued: bool = True) -> float:
        """Return to player of one component, or of everything ("total" = reels + Half-Life + jackpots).

        accrued=True adds the value earned but not yet paid (partly filled meter, money
        in the pots), which removes the finite-horizon bias of the persistent features.
        ("reels" already contains "base", "nine_lives" and "hold_win".)"""
        comps = ("reels", "half_life", "jackpots") if component == "total" else (component,)
        won = sum(self.won[c] + (self.accrued.get(c, 0.0) if accrued else 0.0) for c in comps)
        return won / self.staked

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("_batch", None)
        if not self.staked:                       # nothing recorded yet: no RTP to report
            return d
        d["rtp"] = {c: self.rtp(c) for c in COMPONENTS}
        d["rtp"]["total"] = self.rtp("total")
        d["rtp_paid_only"] = {c: self.rtp(c, accrued=False) for c in COMPONENTS + ("total",)}
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "SimStats":
        d = {k: v for k, v in d.items() if k not in ("rtp", "rtp_paid_only")}
        d["bucket_edges"] = [tuple(e) for e in d["bucket_edges"]]
        return cls(**d)
