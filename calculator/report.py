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
from .badges import badge_odds, nl_length_pmf, nl_occupancy, nl_spectrum
from simulator.stats import AHEAD_K, FAN_BINS, FAN_STEP, NL_LEN_MAX, NL_T, fan_edges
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
    badges: dict = field(default_factory=dict)        # badge id -> exact odds (calculator/badges.py)
    batch_law: dict = field(default_factory=dict)     # batch size -> exact law of a batch's RTP (lab CLT panel)
    return_ge: dict = field(default_factory=dict)     # x (bets) -> share of the reels RTP paid by wins >= x
    ahead: dict = field(default_factory=dict)         # n -> P(n spins return at least their stake), lab panel
    return_fan: dict = field(default_factory=dict)    # quantiles of the return of n spins, and P(return >= y) on a grid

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

    # ---------------- badges (the You tab): exact odds of each first-time event
    rep.badges = badge_odds(cfg, float(p_trig), nl.p_delta, float(hw.p_grand), round_pmf, tail,
                            float(fills_per_spin))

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
    def _sd(pmf):                                       # standard deviation of a win pmf in tenths of the bet, in bets
        k = np.arange(len(pmf)); m = float((k * pmf).sum()) / float(pmf.sum())
        return math.sqrt(max(0.0, float((k * k * pmf).sum()) / float(pmf.sum()) - m * m)) / 10
    lp = np.array(nl_length_pmf(cfg, nl.p_delta, 2_000))   # long enough that the pooled tail is negligible
    ln = np.arange(len(lp))
    nl_sd_spins = math.sqrt(max(0.0, float((ln * ln * lp).sum()) - float((ln * lp).sum()) ** 2))
    rep.features = {
        "nine_lives": {
            "sd_bets": _sd(nl.pmf), "sd_spins": nl_sd_spins,
            "ev_bets": float(nl.ev) / 10, "expected_spins": float(nl.expected_spins),
            "p_free_spin_wins": float(nl.p_win), "lives_drift_per_spin": float(nl.drift),
            "p_lives_change": {str(k): float(v) for k, v in sorted(nl.p_delta.items())},
            "length_pmf": nl_length_pmf(cfg, nl.p_delta, NL_LEN_MAX),
            "occupancy": nl_occupancy(cfg, nl.p_delta, NL_T),
            "spectrum": nl_spectrum(cfg, nl.p_delta),
        },
        "hold_and_win": {
            "sd_bets": _sd(hw.pmf),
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
    paid = np.cumsum((xs * full)[::-1])[::-1]              # sum of x p(x) over wins >= x
    round_x = {float(m * 10 ** k) for k in range(5) for m in (1, 2, 5) if m * 10 ** k <= cfg.max_win_x}
    for xv in sorted(set(np.round(np.logspace(-1, math.log10(cfg.max_win_x), 61), 1)) | round_x):   # + round thresholds
        i = min(len(surv) - 1, int(round(xv * 10)))
        rep.ccdf[str(xv)] = float(surv[i])
        rep.return_ge[str(xv)] = float(paid[i] / paid[0])

    rep.ways_by_symbol = {s: [float(v) / 10 for v in terms] for s, terms in base_cf.ways_by_symbol.items()}
    rep.batch_law = {str(b): batch_law(full, b, rep.rtp["Half-Life"] + rep.rtp["jackpots"]) for b in BATCH_SIZES}
    rep.ahead, rep.return_fan = ahead_curve(full, rep.rtp["Half-Life"] + rep.rtp["jackpots"])
    return rep


AHEAD_N = (1, 2, 3, 5, 7, 10, 15, 20, 30, 50, 70, 100, 150, 200, 300, 500, 700, 1_000, 1_500, 2_000,
           3_000, 5_000, 7_000, 10_000, 15_000, 20_000, 30_000, 50_000, 70_000, 100_000)
FAN_Q = (0.99, 0.95, 0.75, 0.5, 0.25, 0.05, 0.01)     # contour levels: P(return >= y) = q


def ahead_curve(round_pmf: np.ndarray, shift: float) -> tuple[dict, dict]:
    """The session return of n spins, R_n = S_n / n + shift, with S_n the reels-and-bonus win of n
    independent rounds and shift = Half-Life + jackpot RTP (those two counted at their average value).
    The law of S_n is phi^n on a periodic grid of tenths of the bet, inverted by FFT; the period is
    several times the largest threshold read, so the mass that folds back is negligible.

    Returns (ahead, fan):
      ahead[n] = P(R_n >= 1), the chance of being ahead;
      fan = {"n", "q", "y": {q: [y_q(n)]}, "sv": [[P(R_n >= j * FAN_STEP)]], "step", "shift"}, where
      y_q(n) is the largest return reached with probability at least q (an upper quantile: the
      contour of P(R_n >= y) at level q), sv is that probability on the lab's bins (sv[n][j] =
      P(R_n >= j * FAN_STEP)), from which the panel reads the chance of being ahead by 0%, 10% and 50%."""
    ahead, ys, sv = {}, {str(q): [] for q in FAN_Q}, {}
    k = np.arange(len(round_pmf))
    for n in AHEAD_N:
        edges = fan_edges(n, shift)
        top = edges[-1]
        N = max(1 << 20, 1 << int(math.ceil(math.log2(4 * top + 1))))
        folded = np.bincount(k % N, weights=round_pmf, minlength=N)
        S = np.clip(np.fft.irfft(np.fft.rfft(folded) ** n, N), 0.0, None) if n > 1 else folded
        surv = np.clip(1.0 - np.concatenate(([0.0], np.cumsum(S)[:-1])), 0.0, 1.0)   # surv[i] = P(S_n >= i)
        need = int(math.ceil((1.0 - shift) * n * 10 - 1e-9))
        ahead[str(n)] = float(surv[need])
        for q in FAN_Q:
            i = int(np.nonzero(surv >= q)[0][-1])            # surv is non-increasing
            ys[str(q)].append(round(i / (10 * n) + shift, 5))
        sv[str(n)] = [float(f"{surv[e]:.5g}") for e in edges]
    fan = {"n": list(AHEAD_N), "q": list(FAN_Q), "y": ys, "sv": sv, "step": FAN_STEP, "shift": shift}
    return ahead, fan


BATCH_SIZES = (100, 1_000, 10_000)     # the lab's batches: a night of 10^4, 10^5 or 10^6 spins in 100 batches


def batch_law(round_pmf: np.ndarray, B: int, shift: float, top: float = 10.0, step: float = 0.005) -> dict:
    """Exact law of the RTP of a batch of B rounds: the mean of B independent round wins.
    The characteristic function of the sum is phi^B; on a periodic grid of N tenths of the bet
    (sums up to top * B bets) that is the DFT of the folded pmf raised to the power B. Mass beyond
    the period (a batch returning over top x 100%) folds back; it is reported. The jackpot and
    Half-Life parts of a batch (paid plus change in accrued value) are nearly constant per spin,
    so they enter as a shift by their RTPs. Returned on bins of `step` (in RTP units) up to `top`,
    with the mass `beyond` it."""
    N = max(int(round(top * B * 10)), 1 << 20)               # a long period: little mass folds back
    k = np.arange(len(round_pmf))
    folded = np.bincount(k % N, weights=round_pmf, minlength=N)
    S = np.clip(np.fft.irfft(np.fft.rfft(folded) ** B, N), 0.0, None)
    mean = np.arange(N) / (10 * B)                          # RTP of the batch (reels part)
    nb = int(round(top / step))
    keep = mean < top                                       # the shown range; the rest is the tail beyond
    pmf = np.bincount((mean[keep] / step).astype(int), weights=S[keep], minlength=nb)[:nb]
    beyond = max(0.0, float(S.sum() - pmf.sum()))
    x = k / 10
    m1 = float((x * round_pmf).sum()); m2 = float((x * x * round_pmf).sum()); m3 = float((x ** 3 * round_pmf).sum())
    var = m2 - m1 * m1
    skew = (m3 - 3 * m1 * var - m1 ** 3) / var ** 1.5
    return {"step": step, "shift": shift, "pmf": [float(f"{v:.4g}") for v in pmf], "beyond": beyond,
            "sd": math.sqrt(var / B), "skew": skew / math.sqrt(B)}
