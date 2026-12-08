"""Tests for the buffered RNG: unbiased integers, correct exponential, exact state restore."""
from __future__ import annotations

import math
from fractions import Fraction

from engine.rng import Rng


def chi2_ok(counts, expected):
    """Chi-square test at roughly the 1e-4 level (generous bound, k-1 dof)."""
    chi2 = sum((c - expected) ** 2 / expected for c in counts)
    k = len(counts) - 1
    return chi2 < k + 6 * math.sqrt(2 * k)


def test_uniform_stops_are_unbiased():
    rng, n, L = Rng(1), 500_000, 50
    counts = [0] * L
    for _ in range(n):
        counts[rng.stop(L)] += 1
    assert chi2_ok(counts, n / L)


def test_rejection_path_for_awkward_range():
    """n = 3 * 2^62 makes Lemire's rejection step fire ~25% of the time; results must stay uniform."""
    rng, n, big = Rng(2), 200_000, 3 * (1 << 62)
    counts = [0, 0, 0]
    for _ in range(n):
        counts[rng._below(big) // (1 << 62)] += 1
    assert chi2_ok(counts, n / 3)


def test_exact_chance():
    rng, n = Rng(3), 400_000
    hits = sum(rng.chance(Fraction(7, 100)) for _ in range(n))
    assert abs(hits / n - 0.07) < 5 * math.sqrt(0.07 * 0.93 / n)


def test_exponential_mean_and_tail():
    rng, n, rate = Rng(4), 400_000, math.log(2) / 1.5
    xs = [rng.exponential(rate) for _ in range(n)]
    assert abs(sum(xs) / n - 1 / rate) < 5 * (1 / rate) / math.sqrt(n)
    # survival at 3 half-lives should be 1/8
    s = sum(x > 4.5 for x in xs) / n
    assert abs(s - 0.125) < 5 * math.sqrt(0.125 * 0.875 / n)


def test_state_restore_mid_block_and_across_blocks():
    a = Rng(5)
    for _ in range(3000):            # land in the middle of the first block
        a.stop(50)
    saved = a.get_state()
    expect = [a.stop(50) for _ in range(10_000)]   # crosses into later blocks
    b = Rng(999)
    b.set_state(saved)
    assert [b.stop(50) for _ in range(10_000)] == expect
