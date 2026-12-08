"""Must-drop-by progressive jackpots (Mini, Minor, Major), shared by all players.

For each pot:
  * At every reset the pot starts at its seed S and a hidden drop threshold
    T ~ Uniform{S, ..., C} (micro-euros) is drawn, C being the cap.
  * Every paid spin adds contribution x bet to the pot.
  * The pot drops on the spin that takes it to T or beyond. The winner gets T,
    rounded down to the cent. Anything above T (the overshoot of that last
    contribution) and the sub-cent remainder stay in the pot, which restarts at
    S + leftover. Nothing is ever lost, so long-run accounting is exact:
        total paid + current pots = seeds funded + all contributions.

Why the drop chance is proportional to the bet: at pot level J, a spin with
bet b drops the pot iff T is in (J, J + c*b], which has probability c*b / (C - J).

Long-run RTP of a pot (renewal-reward theorem): per cycle it pays E[T] = (S+C)/2
and collects E[T] - S = (C-S)/2 in contributions, i.e. (C-S)/(2c) in stakes, so
    RTP = c (S + C) / (C - S).
"""
from __future__ import annotations

from dataclasses import dataclass

from .config import GameConfig, Jackpot
from .money import MICRO_PER_CENT, micro_to_cents_floor
from .rng import Rng


@dataclass
class PotState:
    level_micro: int
    threshold_micro: int     # hidden: never sent to the display layer
    drops: int = 0
    seeds_funded_micro: int = 0
    contributed_micro: int = 0
    paid_micro: int = 0


@dataclass
class JackpotDrop:
    tier: str
    win_cents: int

    def to_dict(self) -> dict:
        return {"tier": self.tier, "win_cents": self.win_cents}


def new_pot(jp: Jackpot, rng: Rng, leftover_micro: int = 0) -> PotState:
    return PotState(level_micro=jp.seed_micro + leftover_micro,
                    threshold_micro=rng.uniform_int(jp.seed_micro, jp.cap_micro),
                    seeds_funded_micro=jp.seed_micro)


def _adds(cfg: GameConfig, bet_cents: int) -> list[int]:
    """Micro-euros each pot gains from one spin at this bet (whole numbers, validated); cached."""
    cache = cfg.__dict__.setdefault("_jackpot_adds", {})
    if bet_cents not in cache:
        cache[bet_cents] = [int(jp.contribution * bet_cents * MICRO_PER_CENT) for jp in cfg.jackpots]
    return cache[bet_cents]


def contribute(cfg: GameConfig, pots: dict[str, PotState], rng: Rng, bet_cents: int) -> list[JackpotDrop]:
    """Add one spin's contributions to every pot; return the pots that dropped."""
    drops = []
    for jp, add in zip(cfg.jackpots, _adds(cfg, bet_cents)):
        pot = pots[jp.name]
        pot.level_micro += add
        pot.contributed_micro += add
        if pot.level_micro >= pot.threshold_micro:
            win_cents, _ = micro_to_cents_floor(pot.threshold_micro)
            paid = win_cents * MICRO_PER_CENT
            leftover = pot.level_micro - paid          # overshoot + sub-cent remainder stay in the pot
            fresh = new_pot(jp, rng, leftover)
            pot.drops += 1
            pot.paid_micro += paid
            pot.seeds_funded_micro += fresh.seeds_funded_micro
            pot.level_micro, pot.threshold_micro = fresh.level_micro, fresh.threshold_micro
            drops.append(JackpotDrop(jp.name, win_cents))
    return drops
