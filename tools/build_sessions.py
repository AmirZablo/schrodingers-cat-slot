"""Player-session simulation: the percentile fan of the stats panel.

    python3 -m tools.build_sessions [--rtp 94] [--players 2000] [--spins 10000] [--workers 8]

Simulates independent players from their first spin, at each bet, and records
their net result (in bets) at checkpoints n = 1 ... spins. Writes the 5/10/25/50/
75/90/95th percentiles, the mean and P(ahead) to reports/sessions.json. This is
the industry's "player experience" chart; the confidence limits RTP ± VI/sqrt(n)
of the PAR sheet describe the mean only, and at small n they hide the skew: most
players are below the median of a heavy-tailed sum long before they are near the mean.

Each player starts with an empty Geiger meter (a new player) and the jackpot pots
in their STATIONARY state, as found by someone walking up to the machine at a
random time: the threshold in force is length-biased (a long cycle is more likely
to be the current one), density proportional to (T - S) on [S, C], so
T = S + (C - S) sqrt(U); the level is uniform on [S, T].
Half-Life is collected at once (its RTP is the same for every strategy).
"""
from __future__ import annotations

import argparse
import json
import math
import multiprocessing as mp
import os
import time
from pathlib import Path

import numpy as np

from engine import Game, PlayerState, WorldState
from engine.config import load_config, report_file

OUT = Path("reports") / "sessions.json"
PCTS = (5, 10, 25, 50, 75, 90, 95)


def checkpoints(spins: int) -> list[int]:
    logs = np.unique(np.round(np.logspace(0, math.log10(spins), 60)).astype(int))
    lin = np.linspace(0, spins, 41).astype(int)[1:]
    return sorted(set(logs.tolist()) | set(lin.tolist()))


def _players(args) -> np.ndarray:
    seed, n_players, spins, bet_cents, rtp = args
    game = Game(load_config(rtp=rtp))
    cfg = game.cfg
    cps = checkpoints(spins)
    out = np.zeros((n_players, len(cps)))
    rng = np.random.default_rng(seed)
    for i in range(n_players):
        world = WorldState.new(cfg, seed=int(rng.integers(2 ** 62)))
        for jp in cfg.jackpots:
            S, C = jp.seed_micro, jp.cap_micro
            T = S + int((C - S) * math.sqrt(rng.random()))
            pot = world.pots[jp.name]
            pot.threshold_micro = T
            pot.level_micro = S + int((T - S) * rng.random())
        p = PlayerState("sim", 0, allow_negative=True)
        k = 0
        for n in range(1, spins + 1):
            r = game.spin(p, world, bet_cents)
            if r.half_life_pending:
                game.play_half_life(p, world, 1.0)
            if n == cps[k]:
                out[i, k] = p.net_cents / bet_cents
                k += 1
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--players", type=int, default=2000)
    ap.add_argument("--spins", type=int, default=10_000)
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--rtp", type=str, default=None, help="RTP version (96, 94, 92)")
    a = ap.parse_args(argv)
    game = Game(load_config(rtp=a.rtp))
    cps = checkpoints(a.spins)
    result = {"rtp_version": game.cfg.raw.get("rtp_version", "96"), "players": a.players, "spins": a.spins, "n": cps, "pcts": list(PCTS),
              "half_life": "collected at once", "by_bet": {}}
    seeds = np.random.SeedSequence(a.seed)
    chunks = 4 * a.workers
    with mp.Pool(a.workers) as pool:
        for bet in game.cfg.bets_cents:
            t0 = time.time()
            ss = seeds.spawn(chunks)
            per = [a.players // chunks + (i < a.players % chunks) for i in range(chunks)]
            jobs = [(int(s.generate_state(1)[0]), m, a.spins, bet, a.rtp) for s, m in zip(ss, per) if m]
            net = np.vstack(pool.map(_players, jobs))           # players x checkpoints, in bets
            result["by_bet"][f"{bet / 100:.2f}"] = {
                "pct": {str(q): np.percentile(net, q, axis=0).round(3).tolist() for q in PCTS},
                "mean": net.mean(axis=0).round(3).tolist(),
                "p_ahead": (net > 0).mean(axis=0).round(4).tolist(),
            }
            print(f"bet €{bet / 100:.2f}: {a.players} players x {a.spins} spins in {time.time() - t0:.0f} s, "
                  f"median RTP at {a.spins}: {1 + np.median(net[:, -1]) / a.spins:.4f}, "
                  f"P(ahead) {(net[:, -1] > 0).mean():.3f}")
    out = OUT.parent / report_file("sessions", a.rtp)
    out.write_text(json.dumps(result))
    print("written", out)


if __name__ == "__main__":
    main()
