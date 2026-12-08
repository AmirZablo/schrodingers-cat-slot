"""Simulator: bookkeeping identities (exact) and reproducibility.

The statistical agreement with the calculator is checked by `python -m simulator`
(z-scores); these tests only check things that must hold exactly."""
from __future__ import annotations

import pytest

from engine import Game, PlayerState, WorldState
from simulator.overnight import Overnight

SPINS, BET = 20_000, 100


def _run(seed=7, hl_m=1.0):
    game = Game()
    world = WorldState.new(game.cfg, seed=seed)
    lab = PlayerState("lab", 0, allow_negative=True)
    on = Overnight(game, world, lab, BET, SPINS, hl_m, batch_spins=1_000)
    start = on._h()
    on.run()
    return on, start


@pytest.fixture(scope="module")
def run():
    return _run()


def test_paid_winnings_match_the_player_ledger(run):
    on, _ = run
    st = on.stats
    assert st.spins == SPINS
    paid = sum(st.won[c] for c in ("reels", "half_life", "jackpots"))
    assert (paid - st.staked) * BET == pytest.approx(on.lab.net_cents, abs=1e-6)


def test_accrued_value_telescopes(run):
    """Accrued corrections over batches add up to h(end) - h(start)."""
    on, start = run
    end, st = on._h(), on.stats
    assert st.accrued["half_life"] * BET == pytest.approx(end["meter_cents"] - start["meter_cents"])
    assert st.accrued["jackpots"] * BET * 10_000 == pytest.approx(end["pots_micro"] - start["pots_micro"])
    assert st.accrued_fills == pytest.approx(end["fills"] - start["fills"])
    assert sum(st.batches[i][c] for i in range(len(st.batches)) for c in ("half_life",)) == \
        pytest.approx(st.won["half_life"] + st.accrued["half_life"])


def test_same_seed_same_night():
    a, _ = _run(seed=11)
    b, _ = _run(seed=11)
    assert a.stats.to_dict() == b.stats.to_dict()
    assert a.world.public_view() == b.world.public_view()
