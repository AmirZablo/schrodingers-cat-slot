"""Exact odds of the badges shown in the "You" tab.

A badge records the first time something happens. It pays nothing; its odds are
computed here from the same exact quantities as the PAR sheet, so the player sees
how rare each event really is.

    observer        the bonus triggers (3+ scatters)                 P(trigger)
    alive / dead    Nine Lives / Hold & Win                           P(trigger) p / P(trigger) (1 - p)
    grand           Hold & Win fills all 15 cells                     P(trigger) (1 - p) P(Grand)
    long_life       a Nine Lives of 30+ free spins                    P(trigger) p P(N >= 30)
    full_collapse   boxes visible on all five reels                   prod_i P(box in window i)
    cat5            five CATs in a row (any way)                      sum_r w_r prod_i P(c_i(CAT | r) > 0)
    big/mega/monumental   a round (reels + bonus) of 15x / 40x / 100x
    critical        the Geiger meter fills                             clicks per spin / N
    hl_cap          Half-Life ridden to the cap                       1 / cap (the martingale: P(reach m) = 1/m)
    MINI/MINOR/MAJOR  winning a pot: long-run rate per spin depends on the bet (from the jackpot report)
"""
from __future__ import annotations

import numpy as np

from app.badges import LONG_LIFE, THRESHOLDS
from engine.config import GameConfig

from .reels import _reveals, reel_states


def p_nine_lives_at_least(cfg: GameConfig, p_delta: dict, n: int) -> float:
    """P(N >= n) for the Nine Lives length N: still alive after n - 1 free spins."""
    L = cfg.nl_max_lives
    Q = np.zeros((L, L))
    for l in range(1, L + 1):
        for d, p in p_delta.items():
            nxt = min(L, l + d)
            if nxt > 0:
                Q[l - 1, nxt - 1] += float(p)
    v = np.zeros(L)
    v[cfg.nl_start_lives - 1] = 1.0
    for _ in range(n - 1):
        v = v @ Q
    return float(v.sum())


def nl_length_pmf(cfg: GameConfig, p_delta: dict, n_max: int) -> list[float]:
    """P(N = n) for n = 0..n_max - 1, and P(N >= n_max) last: the law of the Nine Lives length."""
    ge = [p_nine_lives_at_least(cfg, p_delta, n) for n in range(n_max + 1)]
    return [max(0.0, ge[n] - ge[n + 1]) for n in range(n_max)] + [ge[n_max]]


def nl_spectrum(cfg: GameConfig, p_delta: dict) -> list[float]:
    """The two largest eigenvalue moduli of the transient block Q: the tail of the length is
    geometric in the first, and the gap to the second sets how fast that tail is reached."""
    L = cfg.nl_max_lives
    Q = np.zeros((L, L))
    for l in range(1, L + 1):
        for d, p in p_delta.items():
            nxt = min(L, l + d)
            if nxt > 0:
                Q[l - 1, nxt - 1] += float(p)
    ev = sorted(np.abs(np.linalg.eigvals(Q)), reverse=True)
    return [float(ev[0]), float(ev[1])]


def nl_occupancy(cfg: GameConfig, p_delta: dict, t_max: int) -> list[list[float]]:
    """P(lives = l after t free spins), t = 0..t_max, l = 0..max_lives (0 absorbing: the bonus is over).
    The forward Kolmogorov equation v_{t+1} = v_t P of the full chain, absorbing state included."""
    L = cfg.nl_max_lives
    P = np.zeros((L + 1, L + 1))
    P[0, 0] = 1.0
    for l in range(1, L + 1):
        for d, p in p_delta.items():
            P[l, max(0, min(L, l + d))] += float(p)
    v = np.zeros(L + 1)
    v[cfg.nl_start_lives] = 1.0
    out = []
    for _ in range(t_max + 1):
        out.append([max(0.0, float(x)) for x in v])
        v = v @ P
    return out


def p_box_on_every_reel(cfg: GameConfig) -> float:
    p = 1.0
    for strip in cfg.strips["base"]:
        L = len(strip)
        win = np.stack([strip[(np.arange(L) + i) % L] for i in range(cfg.n_rows)], axis=1)
        p *= float((win == cfg.box).any(1).mean())
    return p


def p_five_of_a_kind(cfg: GameConfig, symbol_name: str) -> float:
    j = [cfg.symbols[s] for s in cfg.pay_symbols].index(symbol_name)
    out = 0.0
    for r, wr, wtot in _reveals(cfg):
        p = 1.0
        for strip in cfg.strips["base"]:
            st = reel_states(cfg, strip, r)
            p *= float(st.w[st.c[:, j] > 0].sum() / st.w.sum())
        out += wr / wtot * p
    return out


def badge_odds(cfg: GameConfig, p_trig: float, p_delta: dict, p_grand: float, round_pmf: np.ndarray,
               tail: float, fills_per_spin: float) -> dict:
    """id -> {"p": probability per event, "per": the event}."""
    p = float(cfg.p_alive)
    ge = lambda x: float(round_pmf[int(round(10 * x)):].sum()) + tail  # noqa: E731  (grid in tenths of a bet)
    odds = {
        "observer": (p_trig, "spin"),
        "alive": (p_trig * p, "spin"),
        "dead": (p_trig * (1 - p), "spin"),
        "grand": (p_trig * (1 - p) * p_grand, "spin"),
        "long_life": (p_trig * p * p_nine_lives_at_least(cfg, p_delta, LONG_LIFE), "spin"),
        "full_collapse": (p_box_on_every_reel(cfg), "spin"),
        "cat5": (p_five_of_a_kind(cfg, "CAT"), "spin"),
        **{k: (ge(x), "spin") for k, x in THRESHOLDS.items()},
        "critical": (fills_per_spin, "spin"),
        "hl_cap": (1 / cfg.hl_cap_multiplier, "Half-Life round ridden to the cap"),
    }
    return {k: {"p": float(v), "per": per} for k, (v, per) in odds.items()}
