"""Fast exact evaluation of a candidate design, and a local-search tuner.

`metrics(raw)` computes, exactly and in well under a second:
    RTP of every component, hit frequency, bonus trigger rate, Nine Lives EV and
    length, Hold & Win EV and Grand odds.
It avoids the full win distribution (14 s): that is only computed by
`python -m calculator` on the final design (volatility, max-win odds).

Key shortcut: a ways win needs reels 1-3, so "does this spin pay?" only needs the
joint law of (any ways win on reels 1-3, total scatters), obtained from reels 1-3
by enumeration and reels 4-5 by convolution of their scatter counts.

Usage:
    python tools/tune.py            # print metrics of config/schrodinger.json
"""
from __future__ import annotations

import copy
import json
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from calculator.features import hold_win                      # noqa: E402
from calculator.reels import _reveals, closed_form, reel_states  # noqa: E402
from engine.config import GameConfig, config_from_dict          # noqa: E402
from tools.build_strips import build_all                       # noqa: E402

CONFIG = Path(__file__).resolve().parent.parent / "config" / "schrodinger.json"


def materialise(raw: dict) -> GameConfig:
    raw = copy.deepcopy(raw)
    raw["reel_strips"] = build_all(raw)
    return config_from_dict(raw)


def ways_scatter_joint(cfg: GameConfig, mode: str) -> np.ndarray:
    """P[no_ways, K] with no_ways in {0, 1} (no ways win at all), K = total scatters (0..5)."""
    strips = cfg.strips[mode]
    # scatters on reels 4-5 (independent of the reveal)
    d45 = np.array([1.0])
    for strip in strips[3:]:
        st = reel_states(cfg, strip, cfg.pay_symbols[0])
        pk = np.bincount(st.scat, weights=st.w / st.w.sum())
        d45 = np.convolve(d45, pk)
    out = np.zeros((2, 6))
    for r, wr, wtot in _reveals(cfg):
        S = [reel_states(cfg, s, r) for s in strips[:3]]
        anyw = ((S[0].c[:, None, None, :] > 0) & (S[1].c[None, :, None, :] > 0)
                & (S[2].c[None, None, :, :] > 0)).any(-1)
        sc = S[0].scat[:, None, None] + S[1].scat[None, :, None] + S[2].scat[None, None, :]
        w = (S[0].w[:, None, None] * S[1].w[None, :, None] * S[2].w[None, None, :]).astype(float)
        w /= w.sum()
        for nw in (0, 1):
            sel = (~anyw) if nw else anyw
            p123 = np.bincount(sc[sel], weights=w[sel], minlength=4)
            full = np.convolve(p123, d45)
            out[nw, :len(full)] += wr / wtot * full[:6]
    return out


def nine_lives_ev(cfg: GameConfig, joint_fs: np.ndarray, spin_ev: float):
    """(EV in tenths, expected spins, P(free spin pays), drift)."""
    L = cfg.nl_max_lives
    p_delta: dict[int, float] = {}
    for nw in (0, 1):
        for k in range(6):
            lose = nw and k < cfg.trigger_scatters     # pays nothing at all
            d = k - (1 if lose else 0)
            p_delta[d] = p_delta.get(d, 0.0) + joint_fs[nw, k]
    A = np.eye(L)
    for l in range(1, L + 1):
        for d, p in p_delta.items():
            nxt = min(L, l + d)
            if nxt > 0:
                A[l - 1, nxt - 1] -= p
    n = np.linalg.solve(A, np.ones(L))[cfg.nl_start_lives - 1]
    p_win = 1 - joint_fs[1, :cfg.trigger_scatters].sum()
    return n * spin_ev, n, p_win, sum(d * p for d, p in p_delta.items())


def metrics(raw: dict) -> dict:
    cfg = materialise(raw)
    base = closed_form(cfg, "base")
    fs = closed_form(cfg, "free_spins", cfg.nl_multiplier)
    jb = ways_scatter_joint(cfg, "base")
    jf = ways_scatter_joint(cfg, "free_spins")
    nl_ev, nl_n, nl_pw, drift = nine_lives_ev(cfg, jf, float(fs.ev))
    hw = hold_win(cfg, 1 << 17)
    hw_ev = float(hw.ev)
    cap10 = 10 * cfg.max_win_x
    full_y = 10 * (cfg.hw_cells * float(hw.coin_ev) + cfg.hw_grand_x)     # E[win | full grid], tenths
    if 10 * (cfg.hw_grand_x + cfg.hw_cells * int(cfg.hw_coin_values.min())) >= cap10:
        hw_ev -= float(hw.p_grand) * (full_y - cap10)                     # a full grid is always capped
    pt = float(base.p_trigger)
    p = float(cfg.p_alive)
    jp = sum(float(j.contribution * (j.seed_micro + j.cap_micro) / (j.cap_micro - j.seed_micro))
             for j in cfg.jackpots)
    hl = float(base.clicks_ev / cfg.meter_clicks * cfg.hl_base_x)
    m = {
        "base_ways": float(base.ways_ev) / 10, "base_scatter": float(base.scatter_ev) / 10,
        "nine_lives": pt * p * nl_ev / 10, "hold_win": pt * (1 - p) * hw_ev / 10,
        "half_life": hl, "jackpots": jp,
    }
    m["total"] = sum(m.values())
    m.update({
        "hit": 1 - jb[1, :cfg.trigger_scatters].sum(),
        "trigger_1_in": 1 / pt,
        "nl_ev_x": nl_ev / 10, "nl_spins": nl_n, "nl_p_win": nl_pw, "nl_drift": drift,
        "hw_ev_x": hw_ev / 10, "grand_1_in": 1 / float(hw.p_grand),
        "lows_rtp": sum(sum(float(t) for t in base.ways_by_symbol[s]) for s in ("BEAKER", "MAGNET", "PRISM", "COIL")) / 10,
    })
    return m


def show(m: dict) -> None:
    print(f"RTP total {100 * m['total']:.3f}%  = base ways {100 * m['base_ways']:.2f} + scatter {100 * m['base_scatter']:.2f}"
          f" + NL {100 * m['nine_lives']:.2f} + HW {100 * m['hold_win']:.2f} + HL {100 * m['half_life']:.2f}"
          f" + JP {100 * m['jackpots']:.2f}")
    print(f"  hit {m['hit']:.4f}  trigger 1 in {m['trigger_1_in']:.1f}  (lows RTP {100 * m['lows_rtp']:.1f}%)")
    print(f"  Nine Lives {m['nl_ev_x']:.2f}x, {m['nl_spins']:.2f} spins, P(win) {m['nl_p_win']:.3f}, drift {m['nl_drift']:+.3f}")
    print(f"  Hold & Win {m['hw_ev_x']:.2f}x, Grand 1 in {m['grand_1_in']:.0f} features")


if __name__ == "__main__":
    show(metrics(json.loads(Path(sys.argv[1] if len(sys.argv) > 1 else CONFIG).read_text())))


# =====================================================================================
# Local-search tuner (simulated annealing over integer design variables)
# =====================================================================================
import math  # noqa: E402
import random  # noqa: E402

LOWS = ("BEAKER", "MAGNET", "PRISM", "COIL")
HIGHS = ("CAT", "VIAL", "HAMMER", "ATOM")


def count(v) -> int:
    return v["n"] if isinstance(v, dict) else int(v)


def set_count(reel: dict, sym: str, n: int) -> None:
    v = reel.get(sym, 0)
    reel[sym] = {"n": n, "stack": v["stack"]} if isinstance(v, dict) else n


def stack_of(v) -> int:
    return v.get("stack", 1) if isinstance(v, dict) else 1


def anneal(raw: dict, objective, moves, steps: int = 1500, t0: float = 1.0, seed: int = 0,
           verbose: bool = True) -> tuple[dict, float]:
    """Minimise objective(metrics(raw)) with random integer moves.

    `moves` is a list of functions move(raw, rng) -> bool that change `raw` in
    place and return False if the move is not allowed (then it is discarded).
    """
    rng = random.Random(seed)
    cur = copy.deepcopy(raw)
    cur_m = metrics(cur)
    cur_f = objective(cur_m)
    best, best_f = copy.deepcopy(cur), cur_f
    for step in range(steps):
        T = t0 * (1 - step / steps) + 1e-3
        cand = copy.deepcopy(cur)
        if not rng.choice(moves)(cand, rng):
            continue
        try:
            m = metrics(cand)
        except Exception:
            continue
        f = objective(m)
        if f < cur_f or rng.random() < math.exp(-(f - cur_f) / T):
            cur, cur_f = cand, f
            if f < best_f:
                best, best_f = copy.deepcopy(cand), f
                if verbose:
                    print(f"  step {step:5d}  objective {f:10.4f}")
    return best, best_f
