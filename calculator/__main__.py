"""Run the exact calculator:  python -m calculator [config.json]

Prints the RTP breakdown and key statistics and writes reports/calculator.json.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from engine.config import DEFAULT_PATH, load_config

from .report import compute


def main(path: str = str(DEFAULT_PATH)) -> None:
    t = time.time()
    cfg = load_config(path)
    rep = compute(cfg)
    print(f"Exact calculator - {cfg.raw['game']} v{cfg.raw['version']}  ({time.time() - t:.1f}s)\n")
    print("RTP breakdown")
    for k, v in rep.rtp.items():
        print(f"  {k:28s} {100 * v:8.4f}%")
    s = rep.stats
    print("\nRound statistics (reels + bonus, capped)")
    print(f"  hit frequency              {s['hit_frequency']:.4f}  (1 in {s['hit_1_in']:.2f})")
    print(f"  wins below the stake       {s['p_win_below_stake']:.4f}")
    print(f"  bonus trigger              1 in {s['bonus_trigger_1_in']:.1f}")
    print(f"  standard deviation         {s['sd_round_bets']:.2f} bets   VI(90%) = {s['volatility_index_90']:.2f}")
    print(f"  max win ({cfg.max_win_x:,}x)           1 in {s['max_win_1_in']:.3g}")
    f = rep.features
    nl, hw = f["nine_lives"], f["hold_and_win"]
    print("\nFeatures")
    print(f"  Nine Lives   EV {nl['ev_bets']:.2f}x  spins {nl['expected_spins']:.2f}  "
          f"P(win) {nl['p_free_spin_wins']:.3f}  drift {nl['lives_drift_per_spin']:+.3f} lives/spin")
    print(f"  Hold & Win   EV {hw['ev_bets']:.2f}x  final coins {hw['expected_final_coins']:.2f}  "
          f"Grand 1 in {hw['grand_1_in_features']:.0f} features")
    print(f"  Bonus Buy    price {rep.bonus_buy['price_x_bet']}x bet  (RTP {100 * rep.bonus_buy['buy_rtp_at_price']:.2f}%)")
    print(f"  Half-Life    fills every {rep.half_life['spins_per_fill']:.0f} spins")
    print("\nChecks")
    for k, v in rep.checks.items():
        print(f"  {k:52s} {v}")
    out = Path("reports")
    out.mkdir(exist_ok=True)
    (out / "calculator.json").write_text(json.dumps(rep.to_dict(), indent=1, default=str))
    print("\nwritten reports/calculator.json")


if __name__ == "__main__":
    main(*sys.argv[1:])
