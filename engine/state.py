"""Game state: what belongs to a player and what is shared by everyone.

PlayerState (personal, saved between sessions):
    credits, running totals, and the Geiger meter (the bets its clicks landed on).
    The human player and the "Leave for the night" lab account are two separate
    PlayerStates: the lab never touches your credits or your meter.

WorldState (shared by all players):
    the three jackpot pots (with their hidden thresholds) and the random-number
    stream. Lab spins advance it, exactly as other players would.

Both serialise to plain dicts (JSON) so a session can be saved and restored.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .config import GameConfig
from .jackpots import PotState, new_pot
from .rng import Rng


@dataclass
class PlayerState:
    name: str
    credits_cents: int
    allow_negative: bool = False        # True for the lab account (its own ledger, no top-ups needed)
    meter_click_bets: list[int] = field(default_factory=list)   # bet (cents) of each stored click
    spins: int = 0
    staked_cents: int = 0
    won_cents: int = 0                  # everything paid to this player, including jackpots

    @property
    def net_cents(self) -> int:
        """Net position: what the player has won minus what they have staked."""
        return self.won_cents - self.staked_cents

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "PlayerState":
        return cls(**d)


@dataclass
class WorldState:
    rng: Rng
    pots: dict[str, PotState]

    @classmethod
    def new(cls, cfg: GameConfig, seed: int | None = None) -> "WorldState":
        rng = Rng(seed)
        return cls(rng, {jp.name: new_pot(jp, rng) for jp in cfg.jackpots})

    def public_view(self) -> dict:
        """What a player may see: pot levels in cents (never the thresholds)."""
        return {name: p.level_micro // 10_000 for name, p in self.pots.items()}

    def to_dict(self) -> dict:
        return {"rng_seed": self.rng.seed, "rng_state": self.rng.get_state(),
                "pots": {k: asdict(v) for k, v in self.pots.items()}}

    @classmethod
    def from_dict(cls, d: dict) -> "WorldState":
        rng = Rng(d["rng_seed"])
        rng.set_state(d["rng_state"])
        return cls(rng, {k: PotState(**v) for k, v in d["pots"].items()})
