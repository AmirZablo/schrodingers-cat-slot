"""Half-Life: the crash minigame triggered by a full Geiger meter.

Rules (config half_life):
  * Prize starts at B = base_prize_x_avg_bet x (average bet of the meter's clicks)
    and doubles every half-life tau:  prize(t) = B * 2^(t / tau).
  * The nucleus decays at a hidden time T ~ Exponential(rate = ln 2 / tau),
    so P(T > t) = 2^(-t / tau): the survival chance halves every half-life.
  * The player may collect at any time t < T and receives prize(t), rounded
    down to the cent. If the nucleus decays first, the prize is 0.
  * At t_cap = cap_half_lives * tau the prize is collected automatically
    (cap multiplier M = 2^cap_half_lives). A disconnect counts as collecting.

Fairness (the key maths fact): for a collection time t,
    E[payout] = prize(t) * P(T > t) = B * 2^(t/tau) * 2^(-t/tau) = B,
so the prize is a martingale. Every strategy stops by the bounded time t_cap,
so by the optional stopping theorem every strategy has expected payout B
(up to the sub-cent rounding). Without the cap "never collect" would pay 0:
the cap is what makes the game fair, not only a payout limit.

The simulator plays with a fixed target multiplier m (collect when the prize
reaches m * B); the browser app calls `collect(t)` with the real elapsed time.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .config import GameConfig
from .rng import Rng


@dataclass
class HalfLifeRound:
    base_micro_cents: int     # B in 1/1_000_000 of a cent, exact (avg bet can be fractional)
    tau: float                # half-life in seconds
    cap_multiplier: int
    _decay_time: float        # hidden: never sent to the display layer

    @property
    def decay_time(self) -> float:
        """SIMULATOR ONLY (the lab's Half-Life panel): the hidden decay time. Never sent to the page."""
        return self._decay_time

    @property
    def t_cap(self) -> float:
        return self.tau * math.log2(self.cap_multiplier)

    def multiplier(self, t: float) -> float:
        return min(2.0 ** (t / self.tau), float(self.cap_multiplier))

    def prize_cents(self, t: float) -> int:
        """Prize on offer at elapsed time t (capped), rounded down to the cent."""
        return self._prize(self.multiplier(t))

    def _prize(self, m: float) -> int:
        return int(self.base_micro_cents * m // 1_000_000)

    def survives_until(self, t: float) -> bool:
        return self._decay_time > min(t, self.t_cap)

    def collect(self, t: float) -> "HalfLifeResult":
        """Player presses Collect at elapsed time t (or the cap/disconnect forces it)."""
        t = min(t, self.t_cap)
        return self._resolve(t, self.multiplier(t))

    def collect_at_multiplier(self, m: float) -> "HalfLifeResult":
        """Simulator strategy: collect when the prize reaches m x B (1 <= m <= cap)."""
        m = min(max(1.0, m), float(self.cap_multiplier))
        return self._resolve(self.tau * math.log2(m), m)

    def _resolve(self, t: float, m: float) -> "HalfLifeResult":
        base = self.base_micro_cents // 1_000_000
        if self._decay_time > t:
            return HalfLifeResult(collected_at=t, decayed_at=None, win_cents=self._prize(m), base_cents=base)
        return HalfLifeResult(collected_at=None, decayed_at=self._decay_time, win_cents=0, base_cents=base)


@dataclass
class HalfLifeResult:
    collected_at: float | None
    decayed_at: float | None
    win_cents: int
    base_cents: int

    def to_dict(self) -> dict:
        return {"feature": "half_life", "collected_at": self.collected_at,
                "decayed_at": self.decayed_at, "win_cents": self.win_cents,
                "base_cents": self.base_cents}


def start_half_life(cfg: GameConfig, rng: Rng, click_bets_cents: list[int]) -> HalfLifeRound:
    """Start a round for a full meter; the prize base uses the average click bet."""
    total = sum(click_bets_cents)
    n = len(click_bets_cents)
    base_micro = cfg.hl_base_x * total * 1_000_000 // n
    tau = cfg.hl_half_life_s
    decay = rng.exponential(math.log(2) / tau)
    return HalfLifeRound(base_micro, tau, cfg.hl_cap_multiplier, decay)
