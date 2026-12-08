"""The game round: the single entry point used by both the browser app and the simulator.

A paid spin, in order:
  1. Take the bet from the player's credits.
  2. Add the jackpot contributions; any pot whose hidden threshold is reached drops
     and is paid to this player.
  3. Spin the base reels (box reveal, ways wins, scatter pays).
  4. If 3+ scatters: open the box. Alive (p_alive) -> Nine Lives, dead -> Hold & Win.
  5. Store this spin's Geiger clicks (with this bet) in the player's meter. When it
     holds clicks_to_fill clicks, a Half-Life round becomes pending; it must be
     played before the next spin.
  6. Pay everything to the player.

The max-win cap (max_win_x_bet x bet) applies to the reels + bonus of one round;
jackpots and Half-Life are paid on top (standard practice).

State machine for Half-Life: spin() -> result.half_life_pending is True ->
  app:        rnd = start_half_life(...); later finish_half_life(player, rnd.collect(t))
  simulator:  play_half_life(player, world, target_multiplier)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

from .base import ReelSpin, spin_reels
from .config import GameConfig, load_config
from .half_life import HalfLifeResult, HalfLifeRound, start_half_life
from .hold_win import HoldWinResult, play_hold_win
from .jackpots import JackpotDrop, contribute
from .nine_lives import NineLivesResult, play_nine_lives
from .state import PlayerState, WorldState


class GameError(Exception):
    pass


@dataclass
class RoundResult:
    kind: str                                   # "spin" or "bonus_buy"
    bet_cents: int
    cost_cents: int                             # what the player paid (bet, or buy price)
    base: ReelSpin | None
    bonus_choice: str | None = None             # "alive" (Nine Lives) / "dead" (Hold & Win)
    feature: NineLivesResult | HoldWinResult | None = None
    jackpots: list[JackpotDrop] = field(default_factory=list)
    reels_win_cents: int = 0                    # base + feature, after the max-win cap
    capped: bool = False
    clicks_added: int = 0
    half_life_pending: bool = False
    credits_after: int = 0
    meter_after: int = 0
    pots_after: dict = field(default_factory=dict)

    @property
    def jackpot_win_cents(self) -> int:
        return sum(j.win_cents for j in self.jackpots)

    @property
    def win_cents(self) -> int:
        return self.reels_win_cents + self.jackpot_win_cents

    def to_dict(self) -> dict:
        return {
            "kind": self.kind, "bet_cents": self.bet_cents, "cost_cents": self.cost_cents,
            "base": self.base.to_dict() if self.base else None,
            "bonus_choice": self.bonus_choice,
            "feature": self.feature.to_dict() if self.feature else None,
            "jackpots": [j.to_dict() for j in self.jackpots],
            "reels_win_cents": self.reels_win_cents, "jackpot_win_cents": self.jackpot_win_cents,
            "win_cents": self.win_cents, "capped": self.capped,
            "clicks_added": self.clicks_added, "half_life_pending": self.half_life_pending,
            "credits_after": self.credits_after, "meter_after": self.meter_after,
            "pots_after": self.pots_after,
        }


class Game:
    def __init__(self, cfg: GameConfig | None = None):
        self.cfg = cfg or load_config()

    # ------------------------------------------------------------------ helpers
    def _check_can_play(self, player: PlayerState, bet_cents: int, cost_cents: int) -> None:
        if bet_cents not in self.cfg.bets_cents:
            raise GameError(f"bet {bet_cents} cents is not one of {self.cfg.bets_cents}")
        if self.half_life_pending(player):
            raise GameError("a Half-Life round is pending: play it before spinning")
        if not player.allow_negative and player.credits_cents < cost_cents:
            raise GameError("not enough credits")

    def _pay(self, player: PlayerState, cents: int) -> None:
        player.credits_cents += cents
        player.won_cents += cents

    def _charge(self, player: PlayerState, cents: int) -> None:
        player.credits_cents -= cents
        player.staked_cents += cents

    def _bonus(self, world: WorldState, bet_cents: int, cap_cents: int):
        alive = world.rng.chance(self.cfg.p_alive)
        if alive:
            return "alive", play_nine_lives(self.cfg, world.rng, bet_cents, cap_cents)
        return "dead", play_hold_win(self.cfg, world.rng, bet_cents, cap_cents)

    def _finish(self, res: RoundResult, player: PlayerState, world: WorldState) -> RoundResult:
        self._pay(player, res.win_cents)
        res.credits_after = player.credits_cents
        res.meter_after = len(player.meter_click_bets)
        res.half_life_pending = self.half_life_pending(player)
        res.pots_after = world.public_view()
        return res

    # ------------------------------------------------------------------ rounds
    def spin(self, player: PlayerState, world: WorldState, bet_cents: int) -> RoundResult:
        cfg = self.cfg
        self._check_can_play(player, bet_cents, bet_cents)
        self._charge(player, bet_cents)
        player.spins += 1

        drops = contribute(cfg, world.pots, world.rng, bet_cents)
        base = spin_reels(cfg, world.rng, "base", bet_cents)
        cap = cfg.max_win_x * bet_cents
        res = RoundResult("spin", bet_cents, bet_cents, base, jackpots=drops)

        reels_win = min(base.win_cents, cap)
        if base.scatters >= cfg.trigger_scatters and reels_win < cap:
            res.bonus_choice, res.feature = self._bonus(world, bet_cents, cap - reels_win)
            reels_win += res.feature.win_cents
        res.reels_win_cents = reels_win
        res.capped = reels_win >= cap

        player.meter_click_bets.extend([bet_cents] * base.clicks)
        res.clicks_added = base.clicks
        return self._finish(res, player, world)

    def bonus_buy_price_cents(self, bet_cents: int) -> int:
        if not self.cfg.buy_enabled:
            raise GameError("bonus buy is disabled in this market configuration")
        if self.cfg.buy_price_x is None:
            raise GameError("bonus buy price not computed yet (the exact calculator sets it in step 3)")
        price = self.cfg.buy_price_x * bet_cents
        return -(-price.numerator // price.denominator)      # round up to the cent

    def buy_bonus(self, player: PlayerState, world: WorldState, bet_cents: int) -> RoundResult:
        """Pay the buy price and go straight to the bonus (no jackpot contribution, no clicks)."""
        price = self.bonus_buy_price_cents(bet_cents)
        self._check_can_play(player, bet_cents, price)
        self._charge(player, price)
        cap = self.cfg.max_win_x * bet_cents
        res = RoundResult("bonus_buy", bet_cents, price, None)
        res.bonus_choice, res.feature = self._bonus(world, bet_cents, cap)
        res.reels_win_cents = res.feature.win_cents
        res.capped = res.reels_win_cents >= cap
        return self._finish(res, player, world)

    # ------------------------------------------------------------------ half-life
    def half_life_pending(self, player: PlayerState) -> bool:
        return len(player.meter_click_bets) >= self.cfg.meter_clicks

    def start_half_life(self, player: PlayerState, world: WorldState) -> HalfLifeRound:
        if not self.half_life_pending(player):
            raise GameError("the meter is not full")
        n = self.cfg.meter_clicks
        clicks, player.meter_click_bets = player.meter_click_bets[:n], player.meter_click_bets[n:]
        return start_half_life(self.cfg, world.rng, clicks)

    def finish_half_life(self, player: PlayerState, result: HalfLifeResult) -> HalfLifeResult:
        self._pay(player, result.win_cents)
        return result

    def play_half_life(self, player: PlayerState, world: WorldState,
                       target_multiplier: float | Fraction = 1) -> HalfLifeResult:
        """Simulator: play a pending round with a fixed 'collect at m x B' strategy."""
        rnd = self.start_half_life(player, world)
        return self.finish_half_life(player, rnd.collect_at_multiplier(float(target_multiplier)))
