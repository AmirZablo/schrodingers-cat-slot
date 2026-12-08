"""Exact maths of the two bonus features.

Money unit: tenths of the bet (as in reels.py).

NINE LIVES. Free spins are i.i.d.; each has a joint outcome (win w, scatters k).
The lives counter moves by  D = k - [w == 0]  and is capped at max_lives, with
an absorbing state at 0. So lives form a Markov chain on {1..9} (transient) and 0.
  * Expected number of free spins: fundamental matrix, n = (I - Q)^-1 1 (exact).
  * Expected feature win: Wald's identity, E[sum of wins] = E[N] E[w]
    (N is a stopping time for the i.i.d. spins).
  * Full win distribution: characteristic functions. With phi_l(t) the
    characteristic function of the total win starting from l lives,
        phi_l(t) = sum_D A_D(t) phi_{min(9, l + D)}(t),   phi_0 = 1,
    where A_D(t) = E[e^{itw}; D]. For every frequency t this is a 9x9 linear
    system; an inverse FFT of phi_9 gives the distribution of the feature win.

HOLD & WIN. With the same coin chance q for every cell, the state is
(filled f, respins left r). From (f, r): m ~ Binomial(15 - f, q) new coins;
m > 0 -> (f + m, 3), m = 0 -> (f, r - 1). Absorbing at r = 0 or f = 15.
Coin values are i.i.d. and independent of the chain, so the win given the final
f is an f-fold convolution of the coin distribution (+ Grand if f = 15).
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from math import comb

import numpy as np

from engine.config import GameConfig

from .reels import SpinDistribution


def solve_exact(A: list[list[Fraction]], b: list[Fraction]) -> list[Fraction]:
    """Gaussian elimination in exact rational arithmetic (small systems)."""
    n = len(b)
    M = [row[:] + [bi] for row, bi in zip(A, b)]
    for col in range(n):
        piv = next(r for r in range(col, n) if M[r][col] != 0)
        M[col], M[piv] = M[piv], M[col]
        for r in range(n):
            if r != col and M[r][col] != 0:
                f = M[r][col] / M[col][col]
                M[r] = [x - f * y for x, y in zip(M[r], M[col])]
    return [M[i][n] / M[i][i] for i in range(n)]


# ---------------------------------------------------------------- Nine Lives
@dataclass
class NineLivesExact:
    p_delta: dict                 # D -> P(D) per free spin (exact)
    p_win: Fraction               # P(a free spin pays)
    drift: Fraction               # E[D] (ignoring the cap at max lives)
    expected_spins: Fraction      # from start_lives
    spin_ev: Fraction             # E[w] per free spin, tenths of bet
    ev: Fraction                  # E[feature win], tenths of bet
    pmf: np.ndarray               # distribution of the feature win on the grid (tenths of bet)


def nine_lives(cfg: GameConfig, fs: SpinDistribution, grid: int) -> NineLivesExact:
    L, start = cfg.nl_max_lives, cfg.nl_start_lives
    delta = fs.scat - (fs.win == 0)
    p_delta: dict[int, Fraction] = {}
    for d in np.unique(delta):
        p_delta[int(d)] = Fraction(int(fs.count[delta == d].sum()), fs.total)
    p_win = Fraction(int(fs.count[fs.win > 0].sum()), fs.total)
    spin_ev = fs.mean()

    # expected spins: n_l = 1 + sum_D P(D) n_{min(L, l+D)}, n_0 = 0
    A = [[Fraction(int(i == j)) for j in range(L)] for i in range(L)]
    for l in range(1, L + 1):
        for d, p in p_delta.items():
            nxt = min(L, l + d)
            if nxt > 0:
                A[l - 1][nxt - 1] -= p
    n = solve_exact(A, [Fraction(1)] * L)
    expected_spins = n[start - 1]

    # distribution via characteristic functions (rfft on a grid of `grid` points)
    A_D = {}
    for d in p_delta:
        pmf = np.bincount(fs.win[delta == d], weights=fs.count[delta == d] / fs.total, minlength=grid)
        if len(pmf) > grid:
            raise ValueError("grid too small for a single free spin")
        A_D[d] = np.fft.rfft(pmf)
    nf = grid // 2 + 1
    phi_start = np.empty(nf, dtype=complex)
    chunk = 16384
    for a in range(0, nf, chunk):
        sl = slice(a, min(nf, a + chunk))
        m = sl.stop - sl.start
        Mat = np.zeros((m, L, L), dtype=complex)
        rhs = np.zeros((m, L), dtype=complex)
        for l in range(1, L + 1):
            Mat[:, l - 1, l - 1] += 1
            for d, Ad in A_D.items():
                nxt = min(L, l + d)
                if nxt == 0:
                    rhs[:, l - 1] += Ad[sl]
                else:
                    Mat[:, l - 1, nxt - 1] -= Ad[sl]
        phi_start[sl] = np.linalg.solve(Mat, rhs[..., None])[:, start - 1, 0]
    pmf = np.fft.irfft(phi_start, n=grid)
    pmf[pmf < 0] = 0.0                 # remove floating-point noise (~1e-17)
    return NineLivesExact(p_delta, p_win, sum(d * p for d, p in p_delta.items()),
                          expected_spins, spin_ev, expected_spins * spin_ev, pmf)


# ---------------------------------------------------------------- Hold & Win
@dataclass
class HoldWinExact:
    final_filled: dict            # f -> P(final cells filled = f) (exact)
    expected_respins: Fraction
    coin_ev: Fraction             # E[coin value], x bet
    p_grand: Fraction
    ev: Fraction                  # E[win], tenths of bet
    pmf: np.ndarray               # win distribution, tenths of bet


def hold_win(cfg: GameConfig, grid: int) -> HoldWinExact:
    N, q, R = cfg.hw_cells, cfg.hw_p_coin, cfg.hw_respins
    final: dict[int, Fraction] = {}
    mass = {(cfg.hw_start_coins, R): Fraction(1)}
    respins = Fraction(0)
    for f in range(cfg.hw_start_coins, N):
        for r in range(R, 0, -1):
            p = mass.pop((f, r), Fraction(0))
            if p == 0:
                continue
            respins += p
            e = N - f
            for m in range(e + 1):
                pm = comb(e, m) * q ** m * (1 - q) ** (e - m)
                if m == 0:
                    if r == 1:
                        final[f] = final.get(f, 0) + p * pm
                    else:
                        mass[(f, r - 1)] = mass.get((f, r - 1), 0) + p * pm
                elif f + m == N:
                    final[N] = final.get(N, 0) + p * pm
                else:
                    mass[(f + m, R)] = mass.get((f + m, R), 0) + p * pm
    assert sum(final.values()) == 1

    vals, wts = cfg.hw_coin_values, cfg.hw_coin_weights
    coin_ev = Fraction(int((vals * wts).sum()), int(wts.sum()))
    p_grand = final.get(N, Fraction(0))
    ev = 10 * (sum(f * p for f, p in final.items()) * coin_ev + p_grand * cfg.hw_grand_x)

    coin = np.zeros(int(vals.max()) * 10 + 1)
    coin[vals * 10] = wts / wts.sum()
    pmf = np.zeros(grid)
    conv = np.array([1.0])
    for f in range(1, N + 1):
        conv = np.convolve(conv, coin)
        if f in final:
            shift = 10 * cfg.hw_grand_x if f == N else 0
            pmf[shift:shift + len(conv)] += float(final[f]) * conv
    return HoldWinExact(final, respins, coin_ev, p_grand, ev, pmf)
