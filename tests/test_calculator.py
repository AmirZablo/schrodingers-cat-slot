"""Exact calculator: internal consistency, and agreement with the engine."""
from __future__ import annotations

import math
from fractions import Fraction

import numpy as np
import pytest

from calculator.features import hold_win, nine_lives
from calculator.reels import closed_form, enumerate_spin
from engine import load_config
from engine.hold_win import play_hold_win
from engine.rng import Rng

GRID = 1 << 18


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def fs(cfg):
    return enumerate_spin(cfg, "free_spins", cfg.nl_multiplier)


@pytest.mark.parametrize("mode,mult", [("base", 1), ("free_spins", 2)])
def test_closed_form_equals_enumeration_exactly(cfg, mode, mult):
    cf, en = closed_form(cfg, mode, mult), enumerate_spin(cfg, mode, mult)
    assert cf.ev == en.mean()
    assert cf.p_trigger == Fraction(int(en.count[en.scat >= 3].sum()), en.total)


def test_nine_lives_fft_distribution_matches_exact_mean(cfg, fs):
    nl = nine_lives(cfg, fs, GRID)
    assert nl.pmf.sum() == pytest.approx(1, abs=1e-9)
    assert float((np.arange(GRID) * nl.pmf).sum()) == pytest.approx(float(nl.ev), rel=1e-9)
    assert nl.drift < 0           # sub-critical: the feature ends


def test_hold_win_chain_and_distribution(cfg):
    hw = hold_win(cfg, GRID)
    assert sum(hw.final_filled.values()) == 1
    assert float((np.arange(GRID) * hw.pmf).sum()) == pytest.approx(float(hw.ev), rel=1e-12)


def test_hold_win_exact_matches_engine(cfg):
    hw = hold_win(cfg, GRID)
    rng, n = Rng(77), 40_000
    wins = [play_hold_win(cfg, rng, 10, 10**12).win_cents for _ in range(n)]   # bet 10c: win cents = tenths
    mean, se = np.mean(wins), np.std(wins) / math.sqrt(n)
    assert abs(mean - float(hw.ev)) < 5 * se
    grand = np.mean([w >= 10 * cfg.hw_grand_x for w in wins])
    assert abs(grand - float(hw.p_grand)) < 5 * math.sqrt(float(hw.p_grand) / n)


def test_config_buy_price_matches_calculator():
    """The Bonus Buy price stored in the config is the one the calculator derives."""
    import json
    from pathlib import Path
    rep = Path(__file__).resolve().parent.parent / "reports" / "calculator.json"
    if not rep.exists():
        pytest.skip("run python -m calculator first")
    price = json.loads(rep.read_text())["bonus_buy"]["price_x_bet"]
    assert float(load_config().buy_price_x) == pytest.approx(price)
