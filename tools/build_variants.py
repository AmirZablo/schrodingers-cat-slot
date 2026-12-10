"""Tune the lower-RTP versions of the game and store them in the config.

    python tools/build_variants.py            # builds the 94% and 92% versions
    python tools/build_variants.py 94         # only one

An RTP version is the same game with different base-game reel strips: the
industry-standard way to offer several RTPs. Only paying symbols may move.
Every reel keeps its length and its SCAT, CLICK, BOX and WILD counts, so the
bonus trigger rate, the meter fill rate (and with it Half-Life), the box reveal,
the bonus itself and the jackpots are identical in every version. Only the base
game's share of the RTP changes, by exactly the difference in target.

Search: simulated annealing over the symbol counts of the default design
(tools/tune.py), then a greedy polish. Each version starts from the one above
it (96 -> 94 -> 92) and may only replace symbols by lower-paying ones, so the
ladder is nested and every change reads as a downgrade. A move shifts one unit between two paying
symbols on one reel (a single high, a stack of 3 lows, or 3 highs for one low
stack). The objective is the squared distance to the target RTP plus a small cost
per unit changed, so the result is the smallest edit of the 96% strips that hits
the target. Each evaluation is exact (closed form, ~0.07 s).

The Bonus Buy price of a version is E[capped bonus] / target RTP, rounded to
0.1x: the bonus is unchanged, so a lower-RTP version charges more for it.
"""
from __future__ import annotations

import copy
import json
import math
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from calculator.reels import closed_form                    # noqa: E402
from tools.build_strips import build_all                    # noqa: E402
from tools.tune import CONFIG, HIGHS, LOWS, count, metrics, set_count, ways_scatter_joint  # noqa: E402
from engine.config import config_from_dict                  # noqa: E402

TARGETS = {"94": 0.94, "92": 0.92}       # version -> total RTP
TOL = 2e-5                       # pin the total RTP to within 0.002 percentage points
MIN = {**{s: 1 for s in HIGHS}, **{s: 3 for s in LOWS}}
PAY_ORDER = HIGHS + LOWS          # paying symbols, highest pay first
PARENT = {"94": "96", "92": "94"}  # each version is built by downgrading the one above it


def downgrade_ok(parent: list, design: list) -> bool:
    """True if `design` only replaces symbols of `parent` by lower-paying ones: on
    every reel, for every k, the number of symbols among the k best-paying does not
    increase (the change is then a sequence of single downgrades)."""
    for rp, rd in zip(parent, design):
        cp = cd = 0
        for s in PAY_ORDER:
            cp += count(rp[s])
            cd += count(rd[s])
            if cd > cp:
                return False
    return True


def base_rtp(raw: dict, with_hit: bool = False):
    """Base-game RTP (ways + scatter pays) of a design, exactly; and its hit frequency."""
    r = copy.deepcopy(raw)
    r["reel_strips"] = build_all(r)
    cfg = config_from_dict(r)
    cf = closed_form(cfg, "base")
    x = float(cf.ways_ev + cf.scatter_ev) / 10
    if not with_hit:
        return x
    j = ways_scatter_joint(cfg, "base")
    return x, 1 - j[1, :cfg.trigger_scatters].sum()


def distance(a: list, b: list) -> int:
    """Units changed between two base designs (a stack of 3 lows is one unit)."""
    d = 0
    for ra, rb in zip(a, b):
        for s in HIGHS:
            d += abs(count(ra[s]) - count(rb[s]))
        for s in LOWS:
            d += abs(count(ra[s]) - count(rb[s])) // 3
    return d // 2


def moves(design: list):
    """Every allowed single move on a base design: (reel, from, to, n_from, n_to)."""
    out = []
    for r, reel in enumerate(design):
        for a in HIGHS + LOWS:
            for b in HIGHS + LOWS:
                if a == b:
                    continue
                na = 1 if a in HIGHS else 3
                nb = 1 if b in HIGHS else 3
                if a in HIGHS and b in LOWS:
                    na = 3                       # 3 highs out, one low stack in
                if a in LOWS and b in HIGHS:
                    nb = 3                       # one low stack out, 3 highs in
                if count(reel[a]) - na >= MIN[a]:
                    out.append((r, a, b, na, nb))
    return out


def apply(raw: dict, mv) -> dict:
    r, a, b, na, nb = mv
    new = copy.deepcopy(raw)
    reel = new["strip_design"]["base"][r]
    set_count(reel, a, count(reel[a]) - na)
    set_count(reel, b, count(reel[b]) + nb)
    return new


def tune(raw0: dict, target_base: float, hit0: float, steps: int = 2500, seed: int = 1) -> dict:
    """Downgrade raw0's base strips to the target base RTP, keeping the hit
    frequency close to hit0 (the RTP should come out of win sizes, not win
    frequency: a much drier game would feel like a different game)."""
    orig = raw0["strip_design"]["base"]

    def f(raw):
        if not downgrade_ok(orig, raw["strip_design"]["base"]):
            return math.inf, None
        try:
            x, hit = base_rtp(raw, with_hit=True)
        except Exception:                         # scatters could not be placed
            return math.inf, None
        return ((1e5 * (x - target_base)) ** 2 + 3 * (100 * (hit - hit0)) ** 2
                + 0.05 * distance(raw["strip_design"]["base"], orig)), x

    rng = random.Random(seed)
    cur = copy.deepcopy(raw0)
    cur_f, cur_x = f(cur)
    best, best_f = cur, cur_f
    for step in range(steps):
        T = 20 * (1 - step / steps) + 1e-3
        cand = apply(cur, rng.choice(moves(cur["strip_design"]["base"])))
        cf, cx = f(cand)
        if cf < cur_f or rng.random() < math.exp(-(cf - cur_f) / T):
            cur, cur_f, cur_x = cand, cf, cx
            if cf < best_f:
                best, best_f = copy.deepcopy(cand), cf
    # greedy polish: best single move until none helps
    while True:
        trial = [(f(apply(best, m))[0], m) for m in moves(best["strip_design"]["base"])]
        g, m = min(trial, key=lambda t: t[0])
        if g >= best_f:
            break
        best, best_f = apply(best, m), g
    return best


def version_block(raw0: dict, tuned: dict, target: float) -> dict:
    full = copy.deepcopy(tuned)
    full["reel_strips"] = build_all(full)
    m = metrics(tuned)
    cfg = config_from_dict(full)
    from calculator.report import compute
    rep = compute(cfg)                        # the exact calculator: capped bonus EV, final RTP
    price = round(rep.bonus_buy["bonus_ev_bets"] / target, 1)
    return {"bonus_buy_target_rtp": target, "bonus_buy_price_x_bet": price,
            "strip_design_base": tuned["strip_design"]["base"],
            "reel_strips_base": full["reel_strips"]["base"],
            "_check": {"rtp": rep.rtp["TOTAL"], "metrics_total": m["total"],
                       "units_changed": distance(tuned["strip_design"]["base"], raw0["strip_design"]["base"])}}


def write_block(path: Path, variants: dict) -> None:
    """Rewrite only the rtp_variants block (it sits just before reel_strips)."""
    text = path.read_text()
    lines = ['"rtp_variants": {',
             '  "_rule": "an RTP version replaces only the base-game reel strips (same lengths, same SCAT, CLICK, '
             'BOX and WILD counts) and the Bonus Buy target; everything else is shared. Built by tools/build_variants.py",',
             f'  "default": {json.dumps(variants["default"])},']
    keys = [k for k in variants if k not in ("default",)]
    for i, k in enumerate(keys):
        v = variants[k]
        lines.append(f'  {json.dumps(k)}: {{')
        lines.append(f'   "bonus_buy_target_rtp": {v["bonus_buy_target_rtp"]}, '
                     f'"bonus_buy_price_x_bet": {v["bonus_buy_price_x_bet"]},')
        lines.append('   "strip_design_base": [')
        for j, reel in enumerate(v["strip_design_base"]):
            lines.append("    " + json.dumps(reel) + ("," if j < len(v["strip_design_base"]) - 1 else ""))
        lines.append("   ],")
        lines.append('   "reel_strips_base": [')
        for j, strip in enumerate(v["reel_strips_base"]):
            lines.append("    " + json.dumps(strip) + ("," if j < len(v["reel_strips_base"]) - 1 else ""))
        lines.append("   ]")
        lines.append("  }" + ("," if i < len(keys) - 1 else ""))
    lines.append(" },")
    block = "\n ".join(lines) + "\n "
    if '"rtp_variants"' in text:
        new, n = re.subn(r'"rtp_variants":\s*\{.*?\},\s*\n\s*(?="reel_strips")', block, text, count=1, flags=re.S)
    else:
        new, n = re.subn(r'(?="reel_strips":)', block, text, count=1)
    if n != 1:
        raise RuntimeError("could not place the rtp_variants block")
    json.loads(new)
    path.write_text(new)


def main(which: list[str]) -> None:
    raw = json.loads(CONFIG.read_text())
    variants = {k: v for k, v in raw.get("rtp_variants", {}).items() if not k.startswith("_")}
    variants.setdefault("default", "96")
    raw0 = {k: v for k, v in raw.items() if k != "rtp_variants"}
    from calculator.report import compute
    rtp0 = compute(config_from_dict(raw0)).rtp["TOTAL"]     # exact RTP of the default version
    b0, hit0 = base_rtp(raw0, with_hit=True)
    for k in which or list(TARGETS):
        target = TARGETS[k]
        parent = copy.deepcopy(raw0)
        if PARENT[k] != variants["default"]:
            parent["strip_design"]["base"] = copy.deepcopy(variants[PARENT[k]]["strip_design_base"])
        print(f"RTP {k}%: base game {100 * b0:.3f}% -> {100 * (b0 - (rtp0 - target)):.3f}%, "
              f"downgrading the {PARENT[k]}% strips")
        tb = b0 - (rtp0 - target)
        tuned = tune(parent, tb, hit0)
        block = version_block(raw0, tuned, target)
        err = block["_check"]["rtp"] - target
        if abs(err) > 5e-6:              # the max-win cap moves a little with the strips: correct once
            print(f"  first pass {100 * block['_check']['rtp']:.4f}%: retuning with the cap correction")
            tuned = tune(parent, tb - err, hit0)
            block = version_block(raw0, tuned, target)
        chk = block.pop("_check")
        print(f"  exact RTP {100 * chk['rtp']:.4f}%  ({chk['units_changed']} units moved)  "
              f"Bonus Buy {block['bonus_buy_price_x_bet']}x")
        if abs(chk["rtp"] - target) > TOL:
            print(f"  WARNING: {100 * chk['rtp']:.4f}% is more than {100 * TOL}% from the target")
        variants[k] = block
    write_block(CONFIG, variants)
    print(f"written the rtp_variants block of {CONFIG.relative_to(CONFIG.parent.parent)}")


if __name__ == "__main__":
    main(sys.argv[1:])
