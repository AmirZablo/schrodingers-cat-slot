"""Observation Hold & Win (the cat is dead).

Rules (config bonus.hold_and_win):
  * `start_coins` coins are placed on distinct random cells of the 15-cell grid.
  * Respin counter starts at `respins` (3). On each respin, every empty cell
    independently gets a coin with probability p_coin_per_cell.
  * If at least one new coin landed, the counter resets to `respins`; otherwise it
    drops by 1. The feature ends when the counter reaches 0 or the grid is full.
  * Coin values are multiples of the bet, drawn from integer weights.
  * Filling all 15 cells pays the Grand (grand_x_bet x bet) on top of the coins.

Maths note: because every cell has the same chance, the state is just
(cells filled, respins left): a Markov chain with 16 x 4 states, absorbing when
respins = 0 or cells = 15. Coin values are independent of the chain, so
E[win] = E[final coins] * E[coin value] + P(full) * Grand.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .config import GameConfig
from .rng import Rng


@dataclass
class Respin:
    new_coins: dict[int, int]     # cell -> value (x bet) landed on this respin
    respins_left: int


@dataclass
class HoldWinResult:
    start_coins: dict[int, int]   # cell -> value (x bet); cells numbered reel*rows + row
    respins: list[Respin] = field(default_factory=list)
    coins: dict[int, int] = field(default_factory=dict)
    grand: bool = False
    win_cents: int = 0
    capped: bool = False

    def to_dict(self) -> dict:
        return {"feature": "hold_and_win", "start_coins": self.start_coins,
                "respins": [{"new_coins": r.new_coins, "respins_left": r.respins_left} for r in self.respins],
                "coins": self.coins, "grand": self.grand, "win_cents": self.win_cents,
                "capped": self.capped}


def _coin(cfg: GameConfig, rng: Rng) -> int:
    return int(cfg.hw_coin_values[rng.weighted(cfg.hw_coin_weights)])


def play_hold_win(cfg: GameConfig, rng: Rng, bet_cents: int, cap_cents: int) -> HoldWinResult:
    n = cfg.hw_cells
    start = {c: _coin(cfg, rng) for c in sorted(rng.sample_cells(n, cfg.hw_start_coins))}
    res = HoldWinResult(start_coins=dict(start), coins=dict(start))
    left = cfg.hw_respins
    while left > 0 and len(res.coins) < n:
        empty = [cell for cell in range(n) if cell not in res.coins]
        landed = rng.chances(cfg.hw_p_coin, len(empty))
        new = {cell: _coin(cfg, rng) for cell, hit in zip(empty, landed) if hit}
        res.coins.update(new)
        left = cfg.hw_respins if new else left - 1
        res.respins.append(Respin(new, left))
    res.grand = len(res.coins) == n
    total_x = sum(res.coins.values()) + (cfg.hw_grand_x if res.grand else 0)
    res.win_cents = total_x * bet_cents
    if res.win_cents >= cap_cents:
        res.win_cents, res.capped = cap_cents, True
    return res
