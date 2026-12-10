"""Compare a simulation with the exact calculator, statistic by statistic.

For each statistic:   z = (simulated - exact) / standard error.
If engine and calculator implement the same game, each z is approximately N(0, 1).

Standard errors, from the most to the least reliable:
  * exact variance where the calculator knows it (round RTP: exact sigma / sqrt(n));
  * binomial sqrt(p (1 - p) / n) with the EXACT p, for probabilities;
  * batch means for components with persistent state (jackpots, Geiger meter),
    whose spins are correlated: SE = sd(batch values) / sqrt(number of batches);
  * sample standard deviation for per-feature means.
Verdict: every |z| < 4 (about 0.2% false-alarm chance for ~30 statistics) and a
chi-square of all z^2 (an approximation: some statistics are correlated, e.g. the
win buckets sum to 1).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .stats import SimStats

Z_LIMIT = 4.0


@dataclass
class Row:
    name: str
    exact: float
    simulated: float
    se: float
    method: str

    @property
    def z(self) -> float:
        return (self.simulated - self.exact) / self.se if self.se > 0 else 0.0


def _binom(name, p, hits, n):
    return Row(name, p, hits / n, math.sqrt(p * (1 - p) / n), "binomial, exact p")


def _batch_se(st: SimStats, comp_list) -> float:
    vals = np.array([sum(b[c] for c in comp_list) / b["spins"] for b in st.batches if b["spins"]])
    w = np.array([b["spins"] for b in st.batches if b["spins"]], dtype=float)
    if len(vals) < 10:
        return float("nan")
    mean = np.average(vals, weights=w)
    # weighted batch means (batches may differ slightly in length)
    var = np.sum(w ** 2 * (vals - mean) ** 2) / (len(vals) - 1) * len(vals) / w.sum() ** 2
    return float(math.sqrt(var))


def compare(st: SimStats, rep: dict, p_alive: float) -> list[Row]:
    n = st.spins
    r = rep["rtp"]
    exact_reels = r["TOTAL"] - r["Half-Life"] - r["jackpots"]
    rows = [
        Row("RTP: total", r["TOTAL"], st.rtp("total"), _batch_se(st, ("reels", "half_life", "jackpots")), "batch means"),
        Row("RTP: reels + bonus (capped)", exact_reels, st.rtp("reels"),
            rep["stats"]["sd_round_bets"] / math.sqrt(n), "exact sigma"),
        Row("RTP: base game", r["base game ways"] + r["base game scatter pays"], st.rtp("base"),
            _batch_se(st, ("base",)), "batch means"),
        Row("RTP: Half-Life", r["Half-Life"], st.rtp("half_life"), _batch_se(st, ("half_life",)), "batch means"),
        Row("RTP: jackpots", r["jackpots"], st.rtp("jackpots"), _batch_se(st, ("jackpots",)), "batch means"),
        _binom("hit frequency", rep["stats"]["hit_frequency"], st.hits, n),
        _binom("P(win below stake)", rep["stats"]["p_win_below_stake"], st.below_stake, n),
        _binom("P(bonus trigger)", 1 / rep["stats"]["bonus_trigger_1_in"], st.triggers, n),
        _binom("P(max win)", rep["stats"]["p_max_win"], st.max_wins, n),
        _binom("P(1000x or more)", rep["stats"]["p_1000x_plus"],
               sum(c for (lo, hi), c in zip(st.bucket_edges, st.buckets) if lo >= 1000), n),
    ]
    if st.triggers:
        rows.append(_binom("P(cat alive | bonus)", p_alive, st.alive, st.triggers))
    nl, hw = rep["features"]["nine_lives"], rep["features"]["hold_and_win"]
    # Feature means: the standard error uses the exact standard deviation of one feature when the
    # calculator gives it. The sample sd of a few bonuses is almost always far too small (the rare big
    # bonus is seldom in a small sample), which would make |z| huge on a perfectly normal session.
    def feature_row(name, exact_mean, total, total_sq, count, exact_sd):
        m = total / count
        if exact_sd:
            return Row(name, exact_mean, m, exact_sd / math.sqrt(count), "exact sd")
        sd = math.sqrt(max(0.0, total_sq / count - m * m))
        return Row(name, exact_mean, m, sd / math.sqrt(count), "sample sd")
    if st.alive > 1:
        rows.append(feature_row("Nine Lives: mean free spins", nl["expected_spins"], st.nl_spins, st.nl_spins_sq,
                                st.alive, nl.get("sd_spins")))
        rows.append(feature_row("Nine Lives: mean win (x bet)", nl["ev_bets"], st.nl_win, st.nl_win_sq,
                                st.alive, nl.get("sd_bets")))
    if st.hw_count > 1:
        rows.append(feature_row("Hold & Win: mean win, uncapped (x bet)", hw["ev_bets"], st.hw_win, st.hw_win_sq,
                                st.hw_count, hw.get("sd_bets")))
        rows.append(_binom("Hold & Win: P(Grand)", hw["p_grand"], st.grands, st.hw_count))
    fills = 1 / rep["half_life"]["spins_per_fill"]
    rows.append(Row("Half-Life: meter fills per spin", fills, (st.hl_fills + st.accrued_fills) / n,
                    math.sqrt(fills / n), "Poisson (conservative)"))
    if st.bet_cents:
        bet_eur = st.bet_cents / 100
        for tier, j in rep["jackpots"].items():
            rate = bet_eur / j["mean_eur_staked_between_drops"]
            drops = st.jackpot_drops.get(tier, 0) + st.accrued_drops.get(tier, 0.0)
            rows.append(Row(f"{tier.title()}: drops per spin", rate, drops / n,
                            math.sqrt(rate / n), "Poisson (conservative)"))
    for (lo, hi), c, b in zip(st.bucket_edges, st.buckets, rep["buckets"]):
        # "no win", "below stake" and "max win" repeat rows above: testing them twice
        # would double-count in the chi-square
        if lo == 0 or lo >= st.max_win_x:
            continue
        if b["p"] * n >= 5:                       # skip buckets too rare to test at this n
            rows.append(_binom(f"bucket {b['range']}", b["p"], c, n))
    return rows


def verdict(rows: list[Row]) -> dict:
    from scipy.stats import chi2          # lazy: the browser (Pyodide) build has no scipy
    zs = np.array([row.z for row in rows if np.isfinite(row.z)])
    stat = float(np.sum(zs ** 2))
    return {"tests": len(zs), "max_abs_z": float(np.max(np.abs(zs))), "chi2": stat,
            "chi2_p_value": float(chi2.sf(stat, len(zs))),
            "pass": bool(np.all(np.abs(zs) < Z_LIMIT))}


def table(rows: list[Row]) -> str:
    out = [f"{'statistic':42s} {'exact':>12s} {'simulated':>12s} {'std err':>10s} {'z':>7s}  method"]
    for r in rows:
        flag = "  <-- CHECK" if abs(r.z) >= Z_LIMIT else ""
        out.append(f"{r.name:42s} {r.exact:12.6g} {r.simulated:12.6g} {r.se:10.3g} {r.z:+7.2f}  {r.method}{flag}")
    return "\n".join(out)
