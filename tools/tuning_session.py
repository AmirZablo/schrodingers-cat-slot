"""Reproducible tuning of the draft design to the agreed targets.

    python tools/tuning_session.py          # tunes and rewrites config/schrodinger.json

Targets (spec v0.2 + decisions of 2026-12-08):
    total RTP 96.00%   hit frequency ~0.27   bonus 1 in ~180
    RTP budget: base ways ~56.5, scatter ~1.5, Nine Lives 15, Hold & Win 14,
                Half-Life 3, jackpots ~5.95
    Hold & Win: Grand ~1 in 1000 features (set directly, see below)
    max win 5,000x bet

Phases (each a simulated-annealing search over integer design variables, scored
with the fast exact metrics of tools/tune.py):
    1. base reels + paytable -> base ways RTP, hit frequency, trigger rate
    2. free-spin reels       -> Nine Lives share of 15%
    3. paytable fine-tuning  -> total RTP 96.00%
"""
from __future__ import annotations

import copy
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.build_strips import main as rebuild_strips  # noqa: E402
from tools.tune import (CONFIG, HIGHS, LOWS, anneal, count, metrics,  # noqa: E402
                        set_count, show, stack_of)

TARGET = dict(total=0.96, base_ways=0.565, hit=0.27, trigger=180, nine_lives=0.15)


# ------------------------------------------------------------------ starting point
def starting_design(raw: dict) -> dict:
    raw = copy.deepcopy(raw)
    raw["max_win_x_bet"] = 5000
    hw = raw["bonus"]["hold_and_win"]
    hw["p_coin_per_cell"] = 0.0475                     # Grand ~1 in 1011 features
    hw["coin_value_weights_x_bet"] = {"1": 25, "2": 25, "3": 15, "5": 13, "10": 11, "25": 8, "50": 3}
    for reel in raw["strip_design"]["base"]:           # lows in stacks of 3
        for s in LOWS:
            n = count(reel[s])
            reel[s] = {"n": max(3, 3 * round(n / 3)), "stack": 3}
    return raw


# ------------------------------------------------------------------ moves
def mv_base_count(raw, rng):
    reel = rng.choice(raw["strip_design"]["base"])
    s = rng.choice(LOWS + HIGHS)
    step = stack_of(reel[s]) * rng.choice((-1, 1))
    n = count(reel[s]) + step
    if n < (3 if s in LOWS else 1) or n > 18:
        return False
    set_count(reel, s, n)
    return True


def mv_wild(mode):
    def mv(raw, rng):
        r = rng.randrange(1, 5)                        # reels 2-5
        reel = raw["strip_design"][mode][r]
        n = reel.get("WILD", 0) + rng.choice((-1, 1))
        if not 0 <= n <= 5:
            return False
        reel["WILD"] = n
        return True
    return mv


def mv_scatter(mode, hi=3):
    def mv(raw, rng):
        reel = rng.choice(raw["strip_design"][mode])
        n = reel.get("SCAT", 0) + rng.choice((-1, 1))
        if not 0 <= n <= hi:
            return False
        reel["SCAT"] = n
        return True
    return mv


def mv_fs_count(raw, rng):
    reel = rng.choice(raw["strip_design"]["free_spins"])
    s = rng.choice(LOWS + HIGHS)
    n = reel.get(s, 0) + rng.choice((-1, 1))
    if not 1 <= n <= 14:
        return False
    reel[s] = n
    return True


def mv_pay(syms=LOWS + HIGHS):
    def mv(raw, rng):
        s = rng.choice(syms)
        k = rng.randrange(3)
        p = raw["paytable"][s]
        p[k] += rng.choice((-1, 1))
        ok = 1 <= p[0] < p[1] < p[2]                    # pays strictly increase with run length
        # a higher-tier symbol never pays less than a lower one (paytable order)
        order = list(HIGHS + LOWS)
        i = order.index(s)
        if i > 0:
            ok &= raw["paytable"][order[i - 1]][k] >= p[k]
        if i < len(order) - 1:
            ok &= p[k] >= raw["paytable"][order[i + 1]][k]
        return ok
    return mv


def reel_lengths_ok(raw):
    return all(40 <= sum(count(v) for v in reel.values()) <= 64
               for mode in ("base", "free_spins") for reel in raw["strip_design"][mode])


def with_length_penalty(obj):
    return lambda m, raw=None: obj(m)


# ------------------------------------------------------------------ objectives
def obj_base(m):
    return (((m["base_ways"] - TARGET["base_ways"]) / 0.004) ** 2
            + ((m["hit"] - TARGET["hit"]) / 0.005) ** 2
            + ((m["trigger_1_in"] - TARGET["trigger"]) / 3) ** 2)


def obj_fs(m):
    return (((m["nine_lives"] - TARGET["nine_lives"]) / 0.002) ** 2
            + ((m["nl_spins"] - 16) / 3) ** 2)


def obj_final(m):
    return (((m["total"] - TARGET["total"]) / 0.0001) ** 2
            + ((m["hit"] - TARGET["hit"]) / 0.005) ** 2
            + ((m["trigger_1_in"] - TARGET["trigger"]) / 3) ** 2
            + ((m["nine_lives"] - TARGET["nine_lives"]) / 0.003) ** 2)


def guarded(move):
    def mv(raw, rng):
        return move(raw, rng) and reel_lengths_ok(raw)
    return mv


def set_meter(raw: dict, target_rtp: float = 0.03) -> None:
    """clicks_to_fill so that Half-Life is worth `target_rtp` (CLICK counts are fixed at 1 per reel)."""
    from tools.tune import materialise
    cfg = materialise(raw)
    from calculator.reels import closed_form
    clicks = float(closed_form(cfg, "base").clicks_ev)
    raw["meter"]["clicks_to_fill"] = max(1, round(clicks * raw["half_life"]["base_prize_x_avg_bet"] / target_rtp))


def dump_config(raw: dict) -> str:
    """JSON with one level of nesting per line: short lists / small objects stay on one line."""
    def fmt(v, ind):
        flat = json.dumps(v)
        if not isinstance(v, (dict, list)) or len(flat) <= 100:
            return flat
        pad = " " * (ind + 1)
        if isinstance(v, dict):
            items = [f'{pad}{json.dumps(k)}: {fmt(x, ind + 1)}' for k, x in v.items()]
            return "{\n" + ",\n".join(items) + "\n" + " " * ind + "}"
        return "[\n" + ",\n".join(pad + fmt(x, ind + 1) for x in v) + "\n" + " " * ind + "]"
    return fmt(raw, 0) + "\n"


def main(seed: int = 1) -> None:
    raw = starting_design(json.loads(CONFIG.read_text()))
    random.seed(seed)
    print("start:"); show(metrics(raw))

    print("\nphase 1: base reels + paytable")
    raw, _ = anneal(raw, obj_base, [guarded(mv_base_count), guarded(mv_wild("base")),
                                    guarded(mv_scatter("base")), mv_pay()], steps=1500, t0=50, seed=seed)
    show(metrics(raw))

    print("\nphase 2: free-spin reels")
    raw, _ = anneal(raw, obj_fs, [guarded(mv_fs_count), guarded(mv_wild("free_spins")),
                                  guarded(mv_scatter("free_spins", 2))], steps=800, t0=50, seed=seed + 1)
    show(metrics(raw))

    print("\nphase 3: final RTP")
    set_meter(raw)
    raw, _ = anneal(raw, obj_final, [mv_pay(), guarded(mv_base_count), guarded(mv_fs_count)],
                    steps=1200, t0=20, seed=seed + 2)
    set_meter(raw)
    m = metrics(raw)
    show(m)

    raw["version"] = "0.3.0"
    raw["status"] = "TUNED by tools/tuning_session.py - verify with python -m calculator"
    CONFIG.write_text(dump_config(raw))
    rebuild_strips(str(CONFIG))
    print("\nwritten", CONFIG)


def refine(seed: int = 7, steps: int = 1500) -> None:
    """Re-run the final phase only, from the current config (after a manual change)."""
    raw = json.loads(CONFIG.read_text())
    print("before:"); show(metrics(raw))
    raw, _ = anneal(raw, obj_final, [mv_pay(), guarded(mv_base_count), guarded(mv_fs_count)],
                    steps=steps, t0=20, seed=seed)
    set_meter(raw)
    print("after:"); show(metrics(raw))
    CONFIG.write_text(dump_config(raw))
    rebuild_strips(str(CONFIG))


def pin_rtp(target: float = 0.96, max_changes: int = 3) -> None:
    """Final exact step: RTP is linear in the paytable (probabilities do not depend on
    pay sizes), so compute the gradient of total RTP w.r.t. each pay entry and pick the
    combination of up to `max_changes` +-1 (tenths of bet) changes closest to target."""
    import itertools
    raw = json.loads(CONFIG.read_text())
    base_total = metrics(raw)["total"]
    syms = [s for s in raw["paytable"] if not s.startswith("_")]
    grads = {}
    for s in syms:
        for k in range(3):
            r2 = copy.deepcopy(raw)
            r2["paytable"][s][k] += 1
            grads[(s, k)] = metrics(r2)["total"] - base_total
    moves = [(key, d) for key in grads for d in (-1, 1)]
    best = (abs(base_total - target), ())
    for n in range(1, max_changes + 1):
        for combo in itertools.combinations(moves, n):
            if len({key for key, _ in combo}) < n:
                continue
            pt = copy.deepcopy(raw["paytable"])
            for (s, k), d in combo:
                pt[s][k] += d
            order = list(HIGHS + LOWS)
            ok = all(1 <= pt[s][0] < pt[s][1] < pt[s][2] for s in order) and all(
                pt[a][k] >= pt[b][k] for a, b in zip(order, order[1:]) for k in range(3))
            if not ok:
                continue
            tot = base_total + sum(grads[key] * d for key, d in combo)
            if abs(tot - target) < best[0]:
                best = (abs(tot - target), combo)
    for (s, k), d in best[1]:
        raw["paytable"][s][k] += d
    m = metrics(raw)
    print("pay changes:", [(s, k + 3, d / 10) for (s, k), d in best[1]])
    show(m)
    CONFIG.write_text(dump_config(raw))
    rebuild_strips(str(CONFIG))


def pin_with_coins(target: float = 0.96, tol: float = 2e-6) -> None:
    """Pin the RTP by moving Hold & Win coin-value weight between values, without
    touching the (rounded) paytable. Greedy: each step makes the single weight transfer
    (step 10, then 1) that brings the RTP closest to target. Weights must stay
    non-increasing in coin value, so small coins stay the most common."""
    raw = json.loads(CONFIG.read_text())
    cw = raw["bonus"]["hold_and_win"]["coin_value_weights_x_bet"]
    keys = sorted(cw, key=int)

    def ok(w):
        vals = [w[k] for k in keys]
        return all(v >= 1 for v in vals) and all(a >= b for a, b in zip(vals, vals[1:]))

    cur = metrics(raw)["total"]
    for step in (10, 1):
        while abs(cur - target) > tol:
            best = None
            for a in keys:
                for b in keys:
                    if a == b:
                        continue
                    w = dict(cw); w[a] -= step; w[b] += step
                    if not ok(w):
                        continue
                    r2 = copy.deepcopy(raw)
                    r2["bonus"]["hold_and_win"]["coin_value_weights_x_bet"] = w
                    t = metrics(r2)["total"]
                    if best is None or abs(t - target) < abs(best[0] - target):
                        best = (t, w)
            if best is None or abs(best[0] - target) >= abs(cur - target):
                break
            cur, cw = best
            raw["bonus"]["hold_and_win"]["coin_value_weights_x_bet"] = cw
    print("coin weights:", cw)
    show(metrics(raw))
    CONFIG.write_text(dump_config(raw))
    rebuild_strips(str(CONFIG))


if __name__ == "__main__":
    if sys.argv[1:2] == ["refine"]:
        refine(*map(int, sys.argv[2:]))
    elif sys.argv[1:2] == ["pin"]:
        pin_rtp()
    elif sys.argv[1:2] == ["pin-coins"]:
        pin_with_coins()
    else:
        main(*map(int, sys.argv[1:]))
