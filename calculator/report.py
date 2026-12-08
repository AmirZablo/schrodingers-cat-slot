"""Compose the exact maths into a full game report (the numbers behind the PAR sheet).

Round = one paid spin: base reels, plus the bonus if 3+ scatters land, capped at
max_win_x_bet. Its distribution (tenths of the bet, on an FFT grid):
    round = base (no trigger)  +  base (trigger) * bonus        (* = convolution)
    bonus = p_alive * NineLives + (1 - p_alive) * HoldWin
Jackpots and Half-Life are paid on top of the cap; their RTP is exact in closed form:
    jackpot tier:  c (S + C) / (C - S)            (renewal-reward, see engine/jackpots.py)
    Half-Life:     E[clicks per spin] / clicks_to_fill * base_prize_x   (any strategy)

Exact rational values are kept where the maths allows (means, probabilities);
distributions are floating point (FFT), and the report states the size of the
discarded tail.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from fractions import Fraction

import numpy as np

from engine.config import GameConfig

from .features import hold_win, nine_lives
from .reels import closed_form, enumerate_spin

GRID = 1 << 20        # tenths of bet: 104,857x bet; mass beyond it is reported
Z90 = 1.6448536269514722

BUCKETS_X = [0, 1, 2, 5, 10, 20, 50, 100, 250, 500, 1000, 2500, 5000, 10000]


@dataclass
class Report:
    rtp: dict = field(default_factory=dict)          # component -> RTP (float)
    exact: dict = field(default_factory=dict)        # exact Fractions (as strings)
    stats: dict = field(default_factory=dict)
    features: dict = field(default_factory=dict)
    jackpots: dict = field(default_factory=dict)
    half_life: dict = field(default_factory=dict)
    bonus_buy: dict = field(default_factory=dict)
    buckets: list = field(default_factory=list)
    ways_by_symbol: dict = field(default_factory=dict)
    ccdf: dict = field(default_factory=dict)          # x (bets) -> P(round win >= x)
    checks: dict = field(default_factory=dict)

    round_pmf: object = None                          # capped round distribution (not serialised)

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if k != "round_pmf"}


def _pmf_on_grid(win, prob, n=GRID):
    return np.bincount(win, weights=prob, minlength=n)[:n]


def compute(cfg: GameConfig) -> Report:
    rep = Report()
    cap = cfg.max_win_x * 10

    # ---------------- reels: two independent methods
    base_cf = closed_form(cfg, "base")
    fs_cf = closed_form(cfg, "free_spins", cfg.nl_multiplier)
    base = enumerate_spin(cfg, "base")
    fs = enumerate_spin(cfg, "free_spins", cfg.nl_multiplier)
    rep.checks["base mean: closed form == enumeration"] = base_cf.ev == base.mean()
    rep.checks["free spin mean: closed form == enumeration"] = fs_cf.ev == fs.mean()
    p_trig = Fraction(int(base.count[base.scat >= cfg.trigger_scatters].sum()), base.total)
    rep.checks["P(trigger): closed form == enumeration"] = p_trig == base_cf.p_trigger

    # ---------------- features
    nl = nine_lives(cfg, fs, GRID)
    hw = hold_win(cfg, GRID)
    rep.checks["Nine Lives: FFT mean == exact (rel. err)"] = \
        abs(float((np.arange(GRID) * nl.pmf).sum()) / float(nl.ev) - 1)
    rep.checks["Nine Lives: probability mass on grid (1 - tail)"] = float(nl.pmf.sum())
    p = cfg.p_alive
    bonus_ev = p * nl.ev + (1 - p) * hw.ev                   # tenths of bet, uncapped
    bonus_pmf = float(p) * nl.pmf + float(1 - p) * hw.pmf

    # ---------------- round distribution
    trig = base.scat >= cfg.trigger_scatters
    pmf_no = _pmf_on_grid(base.win[~trig], base.prob[~trig])
    pmf_tr = _pmf_on_grid(base.win[trig], base.prob[trig])
    conv = np.fft.irfft(np.fft.rfft(pmf_tr, 2 * GRID) * np.fft.rfft(bonus_pmf, 2 * GRID), 2 * GRID)[:GRID]
    conv[conv < 0] = 0
    round_pmf = pmf_no + conv
    tail = max(0.0, 1.0 - round_pmf.sum())
    capped = round_pmf[:cap].copy()
    p_cap = round_pmf[cap:].sum() + tail
    x = np.arange(cap) / 10.0                                  # bets
    mean_c = float((x * capped).sum() + cfg.max_win_x * p_cap)
    m2_c = float((x * x * capped).sum() + cfg.max_win_x ** 2 * p_cap)
    sd = math.sqrt(m2_c - mean_c ** 2)

    reels_uncapped = (base.mean() + p_trig * bonus_ev) / 10
    rep.exact["reels RTP, uncapped"] = str(reels_uncapped)

    # ---------------- jackpots
    jp_total = Fraction(0)
    for jp in cfg.jackpots:
        S, C, c = jp.seed_micro, jp.cap_micro, jp.contribution
        rtp = c * (S + C) / (C - S)
        jp_total += rtp
        stake_per_drop_eur = float((C - S) / 2 / c) / 1e6
        ET2 = (S * S + S * C + C * C) / 3 / 1e12            # E[T^2] in EUR^2 (continuous approx)
        rep.jackpots[jp.name] = {
            "seed_eur": S / 1e6, "cap_eur": C / 1e6, "contribution": float(c), "rtp": float(rtp),
            "mean_eur_staked_between_drops": stake_per_drop_eur,
            "mean_spins_between_drops_by_bet": {f"{b / 100:.2f}": stake_per_drop_eur / (b / 100)
                                                for b in cfg.bets_cents},
            "variance_per_spin_bets2_by_bet": {f"{b / 100:.2f}": (b / 100 / stake_per_drop_eur) * ET2 / (b / 100) ** 2
                                               for b in cfg.bets_cents},
        }

    # ---------------- half-life
    fills_per_spin = base_cf.clicks_ev / cfg.meter_clicks
    hl_rtp = fills_per_spin * cfg.hl_base_x
    rep.half_life = {
        "clicks_per_spin": float(base_cf.clicks_ev), "spins_per_fill": float(1 / fills_per_spin),
        "rtp_any_strategy": float(hl_rtp), "cap_multiplier": cfg.hl_cap_multiplier,
        "variance_per_spin_bets2": {
            "collect_immediately": float(fills_per_spin) * cfg.hl_base_x ** 2,
            "ride_to_cap": float(fills_per_spin) * cfg.hl_base_x ** 2 * cfg.hl_cap_multiplier,
        },
    }

    # ---------------- RTP summary
    base_ways = float(base_cf.ways_ev) / 10
    base_scat = float(base_cf.scatter_ev) / 10
    nl_part = float(p_trig * p * nl.ev) / 10
    hw_part = float(p_trig * (1 - p) * hw.ev) / 10
    cap_effect = mean_c - float(reels_uncapped)
    rep.rtp = {
        "base game ways": base_ways, "base game scatter pays": base_scat,
        "Nine Lives": nl_part, "Hold & Win": hw_part, "max-win cap effect": cap_effect,
        "Half-Life": float(hl_rtp), "jackpots": float(jp_total),
    }
    rep.rtp["TOTAL"] = sum(rep.rtp.values())
    rep.exact["total RTP, uncapped (exact)"] = str(reels_uncapped + hl_rtp + jp_total)

    # ---------------- statistics of the round (reels + bonus, capped)
    hit = 1 - capped[0]
    rep.stats = {
        "hit_frequency": hit, "hit_1_in": 1 / hit,
        "p_win_below_stake": float(capped[1:10].sum()),
        "bonus_trigger_1_in": float(1 / p_trig),
        "sd_round_bets": sd, "volatility_index_90": Z90 * sd,
        "p_max_win": p_cap, "max_win_1_in": 1 / p_cap if p_cap > 0 else math.inf,
        "grid_tail_mass": tail,
    }
    rep.features = {
        "nine_lives": {
            "ev_bets": float(nl.ev) / 10, "expected_spins": float(nl.expected_spins),
            "p_free_spin_wins": float(nl.p_win), "lives_drift_per_spin": float(nl.drift),
            "p_lives_change": {str(k): float(v) for k, v in sorted(nl.p_delta.items())},
        },
        "hold_and_win": {
            "ev_bets": float(hw.ev) / 10, "expected_respins": float(hw.expected_respins),
            "expected_final_coins": float(sum(f * q for f, q in hw.final_filled.items())),
            "p_grand": float(hw.p_grand), "grand_1_in_features": float(1 / hw.p_grand),
            "final_coins_dist": {str(f): float(q) for f, q in sorted(hw.final_filled.items())},
        },
        "bonus_ev_bets": float(bonus_ev) / 10,
    }

    # ---------------- bonus buy
    b_cap = bonus_pmf[:cap].copy()
    bonus_ev_capped = float((np.arange(cap) / 10 * b_cap).sum() + cfg.max_win_x * bonus_pmf[cap:].sum())
    price = round(bonus_ev_capped / float(cfg.buy_target_rtp), 1)
    rep.bonus_buy = {"bonus_ev_bets": bonus_ev_capped, "price_x_bet": price,
                     "buy_rtp_at_price": bonus_ev_capped / price}

    # ---------------- win distribution buckets and CCDF
    full = np.concatenate([capped, [p_cap]])
    rep.round_pmf = full                                   # index i = win of i/10 bets; last = max win
    xs = np.concatenate([x, [cfg.max_win_x]])
    body = xs < 1000                                       # "felt" volatility: without the rare top prizes
    pb = full[body] / full[body].sum()
    mb = float((xs[body] * pb).sum())
    rep.stats["sd_excluding_1000x_plus"] = math.sqrt(float(((xs[body] - mb) ** 2 * pb).sum()))
    rep.stats["p_1000x_plus"] = float(full[~body].sum())
    rep.buckets.append({"range": "no win", "lo": 0, "hi": 0, "p": float(capped[0])})
    edges = [b for b in BUCKETS_X if b < cfg.max_win_x] + [cfg.max_win_x]
    for lo, hi in zip(edges, edges[1:] + [None]):
        sel = (xs > lo) if lo == 0 else (xs >= lo)
        if hi is not None:
            sel &= xs < hi
        pr = float(full[sel].sum())
        label = f"{lo}x - {hi}x" if hi else f"{lo}x (max win)"
        if lo == 0:
            label = f"> 0x - {hi}x"
        rep.buckets.append({"range": label, "lo": lo, "hi": hi, "p": pr, "one_in": (1 / pr) if pr > 0 else None,
                            "rtp_share": float((xs[sel] * full[sel]).sum())})
    surv = np.cumsum(full[::-1])[::-1]
    for xv in sorted(set(np.round(np.logspace(-1, math.log10(cfg.max_win_x), 61), 1))):
        rep.ccdf[str(xv)] = float(surv[min(len(surv) - 1, int(round(xv * 10)))])

    rep.ways_by_symbol = {s: [float(v) / 10 for v in terms] for s, terms in base_cf.ways_by_symbol.items()}
    return rep
