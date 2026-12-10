"""Run the exact calculator:  python -m calculator [--rtp 96|94|92|all] [config.json]

Prints the RTP breakdown and key statistics and writes reports/calculator.json
(reports/calculator_94.json for the 94% version, and so on).
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from engine.config import DEFAULT_PATH, load_config, report_file, rtp_versions

from .report import compute


def main(path: str = str(DEFAULT_PATH), rtp: str | None = None) -> None:
    t = time.time()
    cfg = load_config(path, rtp)
    rep = compute(cfg)
    print(f"Exact calculator - {cfg.raw['game']} v{cfg.raw['version']}, RTP version "
          f"{cfg.raw.get('rtp_version', '96')}  ({time.time() - t:.1f}s)\n")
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
    name = report_file("calculator", rtp)
    d = rep.to_dict()
    d["rtp_version"] = cfg.raw.get("rtp_version", "96")
    (out / name).write_text(json.dumps(d, indent=1, default=str))
    print(f"\nwritten reports/{name}\n")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("config", nargs="?", default=str(DEFAULT_PATH))
    ap.add_argument("--rtp", default=None, help="RTP version (96, 94, 92) or 'all'")
    a = ap.parse_args()
    if a.rtp == "all":
        for v in rtp_versions(json.loads(Path(a.config).read_text())):
            main(a.config, v)
    else:
        main(a.config, a.rtp)
