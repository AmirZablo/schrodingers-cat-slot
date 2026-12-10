"""Long verification runs:  python -m simulator --spins 100000000 [--rtp 94] [--bet 1.00] [--seed 1] [--workers 8]

The run is split into independent tasks (at least 100). Each task starts a fresh
world: pots at their seeds and an empty meter, which is exactly a renewal point
of every persistent process, so tasks are i.i.d. batches and batch-means
standard errors are valid. Tasks run in parallel on all CPU cores, each with its
own random stream (numpy SeedSequence.spawn).

Writes reports/simulation.json (simulation_94.json for the 94% version...) (statistics, comparison table, verdict) for the
PAR sheet, and prints the z-score table.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import sys
import time
from pathlib import Path

import numpy as np

from engine import Game, PlayerState, WorldState
from engine.config import load_config, report_file
from engine.money import eur_to_cents

from .overnight import Overnight, new_stats
from .stats import SimStats
from .verify import compare, table, verdict

REPORT = Path("reports")


def _task(args) -> dict:
    seed, spins, bet_cents, hl_m, rtp = args
    game = Game(load_config(rtp=rtp))
    rep = json.loads((REPORT / report_file("calculator", rtp)).read_text())
    world = WorldState.new(game.cfg, seed=seed)
    lab = PlayerState("lab", 0, allow_negative=True)
    st = new_stats(game, rep)
    st.bet_cents = bet_cents
    on = Overnight(game, world, lab, bet_cents, spins, hl_m, batch_spins=spins, stats=st)
    return on.run().to_dict()


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m simulator")
    ap.add_argument("--spins", type=float, default=1e7)
    ap.add_argument("--rtp", type=str, default=None, help="RTP version (96, 94, 92)")
    ap.add_argument("--bet", type=str, default="1.00")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    ap.add_argument("--half-life-multiplier", type=float, default=1.0,
                    help="lab Half-Life strategy: collect at m x base prize (1 = immediately)")
    a = ap.parse_args(argv)

    total = int(a.spins)
    n_tasks = max(100, total // 1_000_000)
    per = total // n_tasks
    total = per * n_tasks
    bet = eur_to_cents(a.bet)
    seeds = [int(s.generate_state(1, dtype=np.uint64)[0]) for s in np.random.SeedSequence(a.seed).spawn(n_tasks)]
    game = Game(load_config(rtp=a.rtp))
    rep = json.loads((REPORT / report_file("calculator", a.rtp)).read_text())
    merged = new_stats(game, rep)
    merged.bet_cents = bet

    print(f"RTP version {game.cfg.raw.get('rtp_version', '96')}: {total:,} spins at EUR {a.bet}: {n_tasks} tasks x {per:,} spins on {a.workers} workers")
    t0 = time.time()
    with mp.get_context("fork").Pool(a.workers) as pool:
        for i, d in enumerate(pool.imap_unordered(_task, [(s, per, bet, a.half_life_multiplier, a.rtp) for s in seeds]), 1):
            merged.merge(SimStats.from_dict(d))
            el = time.time() - t0
            print(f"\r  {i}/{n_tasks} tasks  {merged.spins:,} spins  {merged.spins / el:,.0f} spins/s  "
                  f"RTP so far {100 * merged.rtp('total'):.3f}%", end="", file=sys.stderr)
    print(file=sys.stderr)

    rows = compare(merged, rep, float(game.cfg.p_alive))
    v = verdict(rows)
    print(table(rows))
    print(f"\n{v['tests']} statistics, max |z| = {v['max_abs_z']:.2f}, chi2 = {v['chi2']:.1f} "
          f"(p = {v['chi2_p_value']:.3f})  ->  {'PASS' if v['pass'] else 'FAIL'}   [{time.time() - t0:.0f}s]")
    out = {"meta": {"spins": total, "bet_eur": a.bet, "seed": a.seed, "tasks": n_tasks,
                    "half_life_multiplier": a.half_life_multiplier, "seconds": time.time() - t0,
                    "game_version": game.cfg.raw["version"], "rtp_version": game.cfg.raw.get("rtp_version", "96")},
           "stats": merged.to_dict(), "comparison": [r.__dict__ | {"z": r.z} for r in rows], "verdict": v}
    REPORT.mkdir(exist_ok=True)
    name = report_file("simulation", a.rtp)
    (REPORT / name).write_text(json.dumps(out, indent=1))
    print(f"written reports/{name}")


if __name__ == "__main__":
    main()
