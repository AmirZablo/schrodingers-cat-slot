"""Rule-by-rule tests of the engine (step 2).

These check that the code implements the written rules. Whether the rules give
the right RTP is the job of the exact calculator and the simulator (steps 3-4).
"""
from __future__ import annotations

import copy
import json
import math
from fractions import Fraction

import numpy as np
import pytest

from engine import Game, GameError, PlayerState, WorldState, load_config
from engine.base import evaluate
from engine.config import DEFAULT_PATH, ConfigError
from engine.half_life import HalfLifeRound
from engine.hold_win import play_hold_win
from engine.jackpots import contribute
from engine.nine_lives import play_nine_lives
from engine.rng import Rng


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture
def game(cfg):
    return Game(cfg)


def grid_of(cfg, reels):
    """reels: list of 5 lists of 3 symbol names -> id array (reels, rows)."""
    return np.array([[cfg.sym[s] for s in reel] for reel in reels])


# ----------------------------------------------------------------- config
def write_cfg(tmp_path, raw):
    p = tmp_path / "c.json"
    p.write_text(json.dumps(raw))
    return p


def test_config_loads(cfg):
    assert cfg.bets_cents == [10, 20, 50, 100, 200, 500]
    assert cfg.hl_cap_multiplier == 256
    assert cfg.p_alive == Fraction(1, 2)


def test_config_rejects_wild_on_reel_1(cfg, tmp_path):
    raw = copy.deepcopy(cfg.raw)
    design = raw["strip_design"]["base"][0]
    donor = next(s for s, v in design.items() if isinstance(v, int) and v > 1 and s not in ("SCAT", "BOX"))
    i = raw["reel_strips"]["base"][0].index(donor)
    raw["reel_strips"]["base"][0][i] = "WILD"
    design["WILD"] = 1
    design[donor] -= 1
    with pytest.raises(ConfigError, match="WILD is not allowed"):
        load_config(write_cfg(tmp_path, raw))


def test_config_rejects_strip_not_matching_design(cfg, tmp_path):
    raw = copy.deepcopy(cfg.raw)
    raw["reel_strips"]["base"][2][0] = "CAT"
    with pytest.raises(ConfigError, match="does not match strip_design"):
        load_config(write_cfg(tmp_path, raw))


def test_config_rejects_bet_not_multiple_of_10_cents(cfg, tmp_path):
    raw = copy.deepcopy(cfg.raw)
    raw["bets_eur"] = [0.15, 1.0]
    with pytest.raises(ConfigError, match="multiple of EUR 0.10"):
        load_config(write_cfg(tmp_path, raw))


# ----------------------------------------------------------------- ways evaluation
def test_ways_count_and_pay(cfg):
    # CAT: reel1 x1, reel2 CAT+WILD = 2, reel3 x2, reel4 none -> 3 of a kind, 1*2*2 = 4 ways
    g = grid_of(cfg, [["CAT", "COIL", "PRISM"], ["CAT", "WILD", "COIL"], ["CAT", "CAT", "PRISM"],
                      ["BEAKER", "MAGNET", "ATOM"], ["VIAL", "VIAL", "VIAL"]])
    wins, scat, scat_win, clicks = evaluate(cfg, g, bet_cents=100)
    cat = [w for w in wins if w.symbol == "CAT"][0]
    assert (cat.length, cat.ways) == (3, 4)
    assert cat.win_cents == cfg.pay_tenths[cfg.sym["CAT"], 3] * 4 * 100 // 10
    # the WILD on reel 2 also extends COIL: reel1 COIL, reel2 COIL+WILD=2, reel3 none -> only 2 reels, no win
    assert not [w for w in wins if w.symbol == "COIL"]
    assert (scat, scat_win, clicks) == (0, 0, 0)


def test_five_of_a_kind_243_ways_and_multiplier(cfg):
    g = grid_of(cfg, [["CAT"] * 3] + [["WILD"] * 3] * 4)
    wins, *_ = evaluate(cfg, g, bet_cents=10, multiplier=2)
    cat = [w for w in wins if w.symbol == "CAT"][0]
    assert (cat.length, cat.ways) == (5, 243)
    assert cat.win_cents == cfg.pay_tenths[cfg.sym["CAT"], 5] * 243 * 10 // 10 * 2


def test_scatter_pays_anywhere(cfg):
    g = grid_of(cfg, [["SCAT", "COIL", "PRISM"], ["COIL", "SCAT", "PRISM"], ["PRISM", "COIL", "SCAT"],
                      ["BEAKER", "MAGNET", "ATOM"], ["CLICK", "VIAL", "VIAL"]])
    _, scat, scat_win, clicks = evaluate(cfg, g, bet_cents=200)
    assert scat == 3 and scat_win == cfg.scatter_pay_x[3] * 200 and clicks == 1


def test_all_boxes_reveal_the_same_symbol(game):
    w, p = WorldState.new(game.cfg, seed=3), PlayerState("t", 0, allow_negative=True)
    seen = 0
    for _ in range(3000):
        r = game.spin(p, w, 10)
        if game.half_life_pending(p):
            game.play_half_life(p, w)
        b = r.base
        if b.reveal is None:
            continue
        seen += 1
        for reel, reel_rev in zip(b.grid, b.grid_revealed):
            for s, s_rev in zip(reel, reel_rev):
                assert s_rev == (b.reveal if s == "BOX" else s)
    assert seen > 100


# ----------------------------------------------------------------- features
def test_nine_lives_follows_the_lives_rule(cfg):
    rng = Rng(5)
    for _ in range(200):
        res = play_nine_lives(cfg, rng, 100, cap_cents=10**12)
        lives = cfg.nl_start_lives
        for s in res.spins:
            lives = min(cfg.nl_max_lives, lives + s.spin.scatters - (s.spin.win_cents == 0))
            assert s.lives_after == lives
        assert lives == 0
        assert res.win_cents == sum(s.spin.win_cents for s in res.spins)


def test_hold_win_respin_counter_and_win(cfg):
    rng = Rng(6)
    for _ in range(500):
        res = play_hold_win(cfg, rng, 100, cap_cents=10**12)
        left, coins = cfg.hw_respins, len(res.start_coins)
        for r in res.respins:
            left = cfg.hw_respins if r.new_coins else left - 1
            assert r.respins_left == left
            coins += len(r.new_coins)
        assert left == 0 or coins == cfg.hw_cells
        assert res.grand == (coins == cfg.hw_cells)
        assert res.win_cents == (sum(res.coins.values()) + cfg.hw_grand_x * res.grand) * 100


def test_hold_win_grand_when_grid_fills(cfg):
    c = copy.copy(cfg)
    c.hw_p_coin = Fraction(1)
    res = play_hold_win(c, Rng(1), 100, cap_cents=10**12)
    assert res.grand and len(res.coins) == 15


def test_features_respect_the_max_win_cap(cfg):
    c = copy.copy(cfg)
    c.hw_p_coin = Fraction(1)
    res = play_hold_win(c, Rng(1), 100, cap_cents=5000)
    assert res.win_cents == 5000 and res.capped


# ----------------------------------------------------------------- half-life
def test_half_life_is_fair_for_every_strategy(cfg):
    """E[payout] = B whatever the collection multiplier (optional stopping)."""
    rng = Rng(11)
    B = cfg.hl_base_x * 100
    n = 200_000
    for m in (1, 2, 8, 64, 256):
        total = 0
        for _ in range(n):
            rnd = HalfLifeRound(B * 1_000_000, 1.5, 256, rng.exponential(math.log(2) / 1.5))
            total += rnd.collect_at_multiplier(m).win_cents
        mean = total / n
        se = B * math.sqrt(m - 1) / math.sqrt(n)        # sd of B*m*Bernoulli(1/m) = B*sqrt(m-1)
        assert abs(mean - B) < 5 * se + 1e-9, (m, mean, B)


def test_half_life_cap_and_decay(cfg):
    rnd = HalfLifeRound(1000 * 1_000_000, 1.5, 256, _decay_time=100.0)
    assert rnd.collect(10**6).win_cents == 256 * 1000            # auto-collect at the cap
    rnd = HalfLifeRound(1000 * 1_000_000, 1.5, 256, _decay_time=2.0)
    assert rnd.collect(1.5).win_cents == 2000                     # one half-life: doubled
    assert rnd.collect(3.0).win_cents == 0                        # decayed first


def test_half_life_uses_average_click_bet(game):
    p, w = PlayerState("t", 0, allow_negative=True), WorldState.new(game.cfg, seed=2)
    n = game.cfg.meter_clicks
    p.meter_click_bets = [10] * (n // 2) + [500] * (n - n // 2) + [200]   # one extra click carries over
    rnd = game.start_half_life(p, w)
    avg = (10 * (n // 2) + 500 * (n - n // 2)) / n
    assert rnd.base_micro_cents == int(game.cfg.hl_base_x * avg * 1_000_000)
    assert p.meter_click_bets == [200]


# ----------------------------------------------------------------- jackpots
def test_jackpot_money_is_conserved_and_pots_stay_below_cap(cfg):
    rng = Rng(9)
    w = WorldState.new(cfg, seed=9)
    drops = 0
    for i in range(300_000):
        drops += len(contribute(cfg, w.pots, rng, cfg.bets_cents[i % 6]))
        for jp in cfg.jackpots:
            assert w.pots[jp.name].level_micro <= jp.cap_micro + 10_000 * 10   # cap + at most one overshoot
    assert drops > 0
    for p in w.pots.values():
        assert p.paid_micro + p.level_micro == p.seeds_funded_micro + p.contributed_micro


def test_jackpot_drop_chance_proportional_to_bet(cfg):
    """A spin drops the pot iff the hidden threshold T lies in (J, J + c*b].

    T is uniform, so P(drop | J, b) = c*b / (C - J): proportional to the bet b.
    Checked exactly at the boundary for every bet (no sampling noise)."""
    from engine.jackpots import PotState
    mini = cfg.jackpots[0]
    level = (mini.seed_micro + mini.cap_micro) // 2
    for bet in cfg.bets_cents:
        add = int(mini.contribution * bet * 10_000)
        for threshold, should_drop in ((level + add, True), (level + add + 1, False)):
            pots = {j.name: PotState(level if j is mini else j.seed_micro,
                                     threshold if j is mini else j.cap_micro) for j in cfg.jackpots}
            dropped = any(d.tier == mini.name for d in contribute(cfg, pots, Rng(0), bet))
            assert dropped == should_drop, (bet, threshold)
        # the width of the "drop" window is c*b: proportional to the bet
        assert add == int(mini.contribution * 10 * 10_000) * bet // 10


# ----------------------------------------------------------------- game round & state
def test_credits_accounting_and_net_position(game):
    p, w = PlayerState("you", 1000_00), WorldState.new(game.cfg, seed=4)
    total_cost = total_win = 0
    for i in range(5000):
        r = game.spin(p, w, game.cfg.bets_cents[i % 4])
        total_cost += r.cost_cents
        total_win += r.win_cents
        if r.half_life_pending:
            total_win += game.play_half_life(p, w, 2).win_cents
        assert p.credits_cents == 1000_00 - total_cost + total_win
    assert p.net_cents == total_win - total_cost


def test_cannot_spin_with_pending_half_life_or_without_credits(game):
    p, w = PlayerState("you", 50), WorldState.new(game.cfg, seed=1)
    with pytest.raises(GameError, match="not enough credits"):
        game.spin(p, w, 100)
    p = PlayerState("you", 10**6)
    p.meter_click_bets = [100] * game.cfg.meter_clicks
    with pytest.raises(GameError, match="pending"):
        game.spin(p, w, 100)
    with pytest.raises(GameError, match="not one of"):
        game.spin(PlayerState("x", 10**6), w, 30)


def test_lab_account_has_its_own_ledger_and_meter(game):
    you, lab = PlayerState("you", 100_00), PlayerState("lab", 0, allow_negative=True)
    w = WorldState.new(game.cfg, seed=8)
    for _ in range(2000):
        game.spin(lab, w, 100)
        if lab.meter_click_bets and game.half_life_pending(lab):
            game.play_half_life(lab, w)
    assert you.credits_cents == 100_00 and you.meter_click_bets == [] and you.spins == 0
    assert lab.spins == 2000


def test_replay_from_seed_and_from_saved_state(game):
    def play(p, w, n):
        out = []
        for _ in range(n):
            r = game.spin(p, w, 100)
            if r.half_life_pending:
                game.play_half_life(p, w)
            out.append(json.dumps(r.to_dict()))
        return out

    a = play(PlayerState("a", 0, True), WorldState.new(game.cfg, seed=42), 500)
    b = play(PlayerState("a", 0, True), WorldState.new(game.cfg, seed=42), 500)
    assert a == b

    p, w = PlayerState("a", 0, True), WorldState.new(game.cfg, seed=42)
    play(p, w, 250)
    p2, w2 = PlayerState.from_dict(json.loads(json.dumps(p.to_dict()))), \
        WorldState.from_dict(json.loads(json.dumps(w.to_dict())))
    assert play(p2, w2, 250) == a[250:]


def test_bonus_buy_needs_a_computed_price(game):
    import copy

    from engine.config import config_from_dict
    raw = copy.deepcopy(game.cfg.raw)
    del raw["bonus"]["bonus_buy"]["price_x_bet"]
    g = Game(config_from_dict(raw))
    with pytest.raises(GameError, match="not computed yet"):
        g.buy_bonus(PlayerState("you", 10**6), WorldState.new(g.cfg, 1), 100)


def test_bonus_buy_charges_the_config_price(game):
    p = PlayerState("you", 10**6)
    r = game.buy_bonus(p, WorldState.new(game.cfg, 1), 100)
    assert r.cost_cents == 5580 and r.bonus_choice in ("alive", "dead")
