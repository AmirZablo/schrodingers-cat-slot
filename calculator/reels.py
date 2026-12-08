"""Exact reel maths: one spin of the base game or of a Nine Lives free spin.

Independent of engine/ (only the validated config data is shared). Money unit
here is TENTHS OF THE BET (the paytable's unit), so every win is an integer.

Two independent methods, which must agree on the mean:

1. Closed form (exact Fractions). Condition on the box reveal r (drawn with
   weight w_r; if no box shows, r is irrelevant, so we may always draw it).
   Given r the reels are independent, and for a paying symbol s on reel i
       c_i(s) = n_i(s) + n_i(WILD) + [s == r] n_i(BOX)
   (counts in the 3-row window). The expected ways win factorises:
       E[W_s,k] = pay(s,k) * prod_{i<=k} E[c_i(s)] * P(c_{k+1}(s) = 0).
   Scatter pays use the distribution of K = sum of per-reel scatter counts.

2. Full enumeration (exact integer counts) of every combination of stops and
   reveals: the joint distribution of (win, scatters). Done efficiently by
   grouping reels 1-3 by their "signature" (the ways product still alive for each
   symbol + scatters so far): a win needs reels 1-3, so all combinations with the
   same signature behave identically on reels 4-5.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

import numpy as np

from engine.config import GameConfig


@dataclass
class ReelState:
    """Distinct windows of one reel for a given reveal, with multiplicities."""
    c: np.ndarray        # (n_states, n_pay): c(s) for each paying symbol
    scat: np.ndarray     # (n_states,): scatters in the window
    w: np.ndarray        # (n_states,): number of stops giving this state


def reel_states(cfg: GameConfig, strip: np.ndarray, reveal: int) -> ReelState:
    L, rows = len(strip), cfg.n_rows
    win = np.stack([strip[(np.arange(L) + i) % L] for i in range(rows)], axis=1)
    n = lambda sym: (win == sym).sum(1)  # noqa: E731
    cols = [n(s) + n(cfg.wild) + (n(cfg.box) if s == reveal else 0) for s in cfg.pay_symbols]
    rows_ = np.stack(cols + [n(cfg.scatter)], axis=1)
    uniq, w = np.unique(rows_, axis=0, return_counts=True)
    return ReelState(uniq[:, :-1].astype(np.int64), uniq[:, -1].astype(np.int64), w.astype(np.int64))


def _reveals(cfg: GameConfig):
    tot = int(cfg.box_reveal_weights.sum())
    return [(int(r), int(w), tot) for r, w in zip(cfg.box_reveal_ids, cfg.box_reveal_weights)]


# ---------------------------------------------------------------- 1. closed form
@dataclass
class SpinMeans:
    ways_by_symbol: dict          # name -> [E 3oak, E 4oak, E 5oak] (tenths of bet, exact)
    scatter_dist: list            # P(K = k), k = 0..5 (exact)
    scatter_ev: Fraction
    ways_ev: Fraction
    clicks_ev: Fraction

    @property
    def ev(self) -> Fraction:
        return self.ways_ev + self.scatter_ev

    @property
    def p_trigger(self) -> Fraction:
        return sum(self.scatter_dist[3:], Fraction(0))


def closed_form(cfg: GameConfig, mode: str, multiplier: int = 1) -> SpinMeans:
    strips = cfg.strips[mode]
    pay = cfg.pay_tenths
    ways_by_symbol = {cfg.symbols[s]: [Fraction(0)] * 3 for s in cfg.pay_symbols}
    for r, wr, wtot in _reveals(cfg):
        pr = Fraction(wr, wtot)
        states = [reel_states(cfg, s, r) for s in strips]
        for j, s in enumerate(cfg.pay_symbols):
            E = [Fraction(int((st.c[:, j] * st.w).sum()), int(st.w.sum())) for st in states]
            P0 = [Fraction(int(st.w[st.c[:, j] == 0].sum()), int(st.w.sum())) for st in states]
            terms = [pay[s, 3] * E[0] * E[1] * E[2] * P0[3],
                     pay[s, 4] * E[0] * E[1] * E[2] * E[3] * P0[4],
                     pay[s, 5] * E[0] * E[1] * E[2] * E[3] * E[4]]
            for k in range(3):
                ways_by_symbol[cfg.symbols[s]][k] += pr * multiplier * terms[k]

    dist = [Fraction(1)]
    for strip in strips:
        st = reel_states(cfg, strip, cfg.pay_symbols[0])
        L = int(st.w.sum())
        pk = [Fraction(int(st.w[st.scat == k].sum()), L) for k in range(int(st.scat.max()) + 1)]
        new = [Fraction(0)] * (len(dist) + len(pk) - 1)
        for a, pa in enumerate(dist):
            for b, pb in enumerate(pk):
                new[a + b] += pa * pb
        dist = new
    dist = (dist + [Fraction(0)] * 6)[:6]
    scatter_ev = multiplier * sum(10 * int(cfg.scatter_pay_x[k]) * dist[k] for k in range(6))
    clicks_ev = sum(Fraction(3 * int((s == cfg.click).sum()), len(s)) for s in strips)
    ways_ev = sum(sum(v) for v in ways_by_symbol.values())
    return SpinMeans(ways_by_symbol, dist, scatter_ev, ways_ev, clicks_ev)


# ---------------------------------------------------------------- 2. enumeration
@dataclass
class SpinDistribution:
    """Exact joint distribution of (win in tenths of bet, scatters) for one spin."""
    win: np.ndarray        # (n,) win in tenths of bet
    scat: np.ndarray       # (n,) scatters on the grid
    count: np.ndarray      # (n,) number of (stops, reveal) combinations, int64
    total: int             # number of all combinations (denominator)

    @property
    def prob(self) -> np.ndarray:
        return self.count / self.total

    def mean(self) -> Fraction:
        return Fraction(int((self.win.astype(object) * self.count.astype(object)).sum()), self.total)


def enumerate_spin(cfg: GameConfig, mode: str, multiplier: int = 1) -> SpinDistribution:
    strips = cfg.strips[mode]
    pay = cfg.pay_tenths[cfg.pay_symbols]          # (n_pay, 6)
    spay10 = 10 * cfg.scatter_pay_x                # tenths of bet, by scatter count
    keys_all, w_all = [], []
    for r, wr, _ in _reveals(cfg):
        S = [reel_states(cfg, s, r) for s in strips]
        # reels 1-3: alive ways product per symbol, and scatters so far
        prod = (S[0].c[:, None, None, :] * S[1].c[None, :, None, :] * S[2].c[None, None, :, :])
        sc3 = S[0].scat[:, None, None] + S[1].scat[None, :, None] + S[2].scat[None, None, :]
        w3 = S[0].w[:, None, None] * S[1].w[None, :, None] * S[2].w[None, None, :]
        sig = np.concatenate([prod.reshape(-1, prod.shape[-1]), sc3.reshape(-1, 1)], axis=1)
        uniq, inv = np.unique(sig, axis=0, return_inverse=True)
        sig_w = np.bincount(inv.ravel(), weights=w3.ravel()).astype(np.int64)

        c4, c5 = S[3].c, S[4].c
        w45 = (S[3].w[:, None] * S[4].w[None, :]).ravel()
        sc45 = (S[3].scat[:, None] + S[4].scat[None, :]).ravel()
        for row, W in zip(uniq, sig_w):
            P, s123 = row[:-1], row[-1]
            win = np.zeros((len(c4), len(c5)), dtype=np.int64)
            for j in np.nonzero(P)[0]:
                p, a, b = int(P[j]), c4[:, j][:, None], c5[:, j][None, :]
                win += p * (pay[j, 3] * (a == 0) + pay[j, 4] * a * (b == 0) + pay[j, 5] * a * b)
            scat = s123 + sc45
            total = (win.ravel() + spay10[np.minimum(scat, 5)]) * multiplier
            keys_all.append(total * 8 + scat)
            w_all.append(int(W) * int(wr) * w45)
    keys = np.concatenate(keys_all)
    ws = np.concatenate(w_all).astype(np.int64)
    uk, inv = np.unique(keys, return_inverse=True)
    counts = np.zeros(len(uk), dtype=np.int64)
    np.add.at(counts, inv.ravel(), ws)
    total = int(np.prod([len(s) for s in strips])) * int(cfg.box_reveal_weights.sum())
    assert int(counts.sum()) == total, "enumeration lost combinations"
    return SpinDistribution(uk // 8, uk % 8, counts, total)
