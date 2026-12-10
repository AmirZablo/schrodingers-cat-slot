"""The Lab tab's sections 2-4: each new record follows its exact law on a 200,000-spin lab night,
and saves from before these records existed still merge. (Thresholds: p > 0.001, |z| < 4.)"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest
from scipy.stats import chi2, chisquare

from app.session import Session
from simulator.overnight import Overnight, new_stats
from simulator.stats import AHEAD_K, HL_BIN, SimStats

ROOT = Path(__file__).resolve().parents[1]
REPORT = json.loads((ROOT / "reports" / "calculator.json").read_text())


def pooled_chi(counts, probs, min_e=5.0):
    """Pearson chi-square with neighbouring bins pooled to an expectation of at least min_e."""
    counts, probs = np.asarray(counts, float), np.asarray(probs, float)
    n = counts.sum()
    oc, oe, c, e = [], [], 0.0, 0.0
    for i in range(len(probs)):
        c += counts[i]; e += n * probs[i]
        if e >= min_e and n * probs[i + 1:].sum() >= min_e:
            oc.append(c); oe.append(e); c = e = 0.0
    if e > 0:
        oc.append(c); oe.append(e)
    return chisquare(oc, oe).pvalue


@pytest.fixture(scope="module")
def lab() -> SimStats:
    s = Session(seed=2024)
    st = new_stats(s.game, s.report)
    st.bet_cents = s.bet_cents
    o = Overnight(s.game, s.world, s.lab, s.bet_cents, 200_000, stats=st)
    while not o.finished:
        o.step(50_000)
    return st


def test_reel_stops_are_uniform(lab):
    for reel in lab.stops:
        assert pooled_chi(reel, [1 / len(reel)] * len(reel)) > 1e-3


def test_losing_streaks_are_geometric_and_spins_independent(lab):
    h = REPORT["stats"]["hit_frequency"]
    k = np.arange(len(lab.dry_hist))
    probs = h * (1 - h) ** k
    probs[-1] = (1 - h) ** k[-1]
    assert pooled_chi(lab.dry_hist, probs) > 1e-3
    r = (lab.lag_11 / lab.lag_n - h * h) / (h * (1 - h))
    assert abs(r * math.sqrt(lab.lag_n)) < 4


def test_half_life_decay_is_exponential(lab):
    T, per = np.array(lab.hl_T), int(round(1 / HL_BIN))
    K = (len(T) - 1) // per
    counts = [T[k * per:(k + 1) * per].sum() for k in range(K)] + [T[K * per:].sum()]
    probs = [2.0 ** -k - 2.0 ** -(k + 1) for k in range(K)] + [2.0 ** -K]
    assert sum(counts) == lab.hl_fills
    assert pooled_chi(counts, probs) > 1e-3


def test_jackpot_hazard_and_drop_amounts(lab):
    D = sum(np.array(d["d"]) for d in lab.jp.values())
    E = sum(np.array(d["e"]) for d in lab.jp.values())
    keep = E > 0
    z2 = ((D[keep] - E[keep]) ** 2 / E[keep]).sum()          # Poisson counts against their compensator
    assert chi2.sf(z2, keep.sum()) > 1e-3
    U = sum(np.array(d["u"]) for d in lab.jp.values())
    assert U.sum() == sum(lab.jackpot_drops.values())
    assert pooled_chi(U, [1 / len(U)] * len(U)) > 1e-3


def test_chance_of_being_ahead(lab):
    for k, n, up in zip(AHEAD_K, lab.ahead_n, lab.ahead_up):
        if n < 20:
            continue
        p = REPORT["ahead"][str(k)]
        assert abs(up - n * p) / math.sqrt(n * p * (1 - p)) < 4, k


def test_block_returns_follow_the_exact_fan(lab):
    """The lab's block returns, binned by 5% of the stake, follow the exact law of R_n; and the
    binned law agrees with the break-even probability (same thresholds on both sides)."""
    fan = REPORT["return_fan"]
    for k, h, up in zip(AHEAD_K, lab.ahead_hist, lab.ahead_up):
        sv = fan["sv"][str(k)]
        assert sum(h[20:]) == up                              # bin 20 starts at a return of 100%
        assert math.isclose(sv[20], REPORT["ahead"][str(k)], rel_tol=1e-4)     # sv is stored to 5 digits
        if sum(h) < 20:
            continue
        probs = [max(0.0, sv[j] - sv[j + 1]) for j in range(len(sv) - 1)] + [sv[-1]]
        assert pooled_chi(h, probs) > 1e-3, k


def test_fan_quantiles_are_ordered_and_bracket_the_median():
    fan = REPORT["return_fan"]
    ys = [fan["y"][str(q)] for q in fan["q"]]                # q from 0.99 down to 0.01
    for i in range(len(fan["n"])):
        col = [y[i] for y in ys]
        assert col == sorted(col)
    big = fan["n"].index(100_000)
    assert ys[3][big] < REPORT["rtp"]["TOTAL"] < ys[5][big]  # median below the RTP, 5% edge above


def test_box_reveals_follow_the_weights(lab):
    w = json.loads((ROOT / "config" / "schrodinger.json").read_text())["box_reveal"]["weights"]
    syms, tot = list(w), sum(w.values())
    assert pooled_chi([lab.reveals.get(s, 0) for s in syms], [w[s] / tot for s in syms]) > 1e-3


def test_return_by_win_size_adds_up(lab):
    assert math.isclose(sum(lab.bucket_won), lab.won["reels"], rel_tol=1e-9)


def test_old_saves_without_the_new_records_still_merge(lab):
    d = lab.to_dict()
    for k in ("bucket_won", "stops", "hl_T", "jp", "reveals", "dry_hist", "ahead_n", "ahead_up", "ahead_hist"):
        d.pop(k)
    old = SimStats.from_dict(d)
    old.merge(lab)
    assert old.stops == lab.stops and old.hl_T == lab.hl_T and old.reveals == lab.reveals
    assert sum(old.bucket_won) == pytest.approx(sum(lab.bucket_won))
