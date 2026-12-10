"""Badges: the exact odds shown in the You tab agree with the engine's real frequencies,
and each badge is earned once, from natural spins only."""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from app.badges import BADGES, round_badges
from app.tracker import Tracker
from engine import load_config
from engine.game import Game
from engine.state import PlayerState, WorldState

ROOT = Path(__file__).resolve().parent.parent
SPINS = 200_000


@pytest.fixture(scope="module")
def played():
    cfg = load_config()
    game = Game(cfg)
    p, w = PlayerState("you", 10**12), WorldState.new(cfg, seed=11)
    counts = dict.fromkeys(BADGES, 0)
    for _ in range(SPINS):
        r = game.spin(p, w, 100)
        for b in set(round_badges(r, cfg.box)):
            counts[b] += 1
        if r.half_life_pending:
            game.play_half_life(p, w, 0)
    return counts, json.loads((ROOT / "reports" / "calculator.json").read_text())["badges"]


@pytest.mark.parametrize("badge", ["observer", "alive", "dead", "critical", "big", "mega", "monumental", "cat5"])
def test_badge_frequency_matches_exact_odds(played, badge):
    counts, odds = played
    p = odds[badge]["p"]
    se = math.sqrt(p * (1 - p) / SPINS)
    z = (counts[badge] / SPINS - p) / se
    assert abs(z) < 4, f"{badge}: {counts[badge]} in {SPINS} spins, exact 1 in {1 / p:.0f}, z = {z:+.2f}"


def test_every_badge_has_exact_odds_except_jackpots():
    odds = json.loads((ROOT / "reports" / "calculator.json").read_text())["badges"]
    assert set(BADGES) - set(odds) == {"MINI", "MINOR", "MAJOR"}   # these depend on the bet: jackpot report


def test_badges_are_earned_once_and_not_by_bonus_buys():
    cfg = load_config()
    game = Game(cfg)
    t = Tracker(game, json.loads((ROOT / "reports" / "calculator.json").read_text()))
    p, w = PlayerState("you", 10**9), WorldState.new(cfg, seed=3)

    def play(r):
        new = t.record_round(r, p.credits_cents, 0)
        if r.half_life_pending:
            game.play_half_life(p, w, 0)
        return new

    for _ in range(20):
        assert play(game.buy_bonus(p, w, 100)) == []
    first = []
    while "observer" not in first:
        first = play(game.spin(p, w, 100))
    while True:
        r = game.spin(p, w, 100)
        new = play(r)
        if r.bonus_choice:
            assert "observer" not in new
            break
