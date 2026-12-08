"""Nine Lives free spins (the cat is alive).

Rules (config bonus.nine_lives):
  * Start with `start_lives` lives. Spins use the free-spin strips, all wins x multiplier.
  * After each spin:  lives += (scatters landed) - (1 if the spin paid nothing else 0),
    then lives = min(lives, max_lives).
  * The bonus ends when lives reach 0, or when the max-win cap is reached.

Maths note: the lives counter is a random walk on {0, ..., max_lives} with an
absorbing barrier at 0 and a reflecting cap at max_lives, so the number of free
spins is a first-passage time (a gambler's-ruin chain).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .base import ReelSpin, spin_reels
from .config import GameConfig
from .rng import Rng


@dataclass
class NineLivesSpin:
    spin: ReelSpin
    lives_after: int

    def to_dict(self) -> dict:
        return {"spin": self.spin.to_dict(), "lives_after": self.lives_after}


@dataclass
class NineLivesResult:
    spins: list[NineLivesSpin] = field(default_factory=list)
    win_cents: int = 0
    capped: bool = False

    def to_dict(self) -> dict:
        return {"feature": "nine_lives", "win_cents": self.win_cents, "capped": self.capped,
                "spins": [s.to_dict() for s in self.spins]}


def play_nine_lives(cfg: GameConfig, rng: Rng, bet_cents: int, cap_cents: int) -> NineLivesResult:
    """Play the whole feature. `cap_cents` = how much may still be won this game round."""
    res = NineLivesResult()
    lives = cfg.nl_start_lives
    while lives > 0:
        s = spin_reels(cfg, rng, "free_spins", bet_cents, cfg.nl_multiplier)
        lives = min(cfg.nl_max_lives, lives + s.scatters - (1 if s.win_cents == 0 else 0))
        res.spins.append(NineLivesSpin(s, lives))
        res.win_cents += s.win_cents
        if res.win_cents >= cap_cents:
            res.win_cents, res.capped = cap_cents, True
            break
    return res
