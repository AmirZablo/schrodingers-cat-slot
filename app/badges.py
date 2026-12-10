"""Badges: the first time something notable happens in your own play.

A badge pays nothing, cannot be bought and never expires: it is a record of what
you have seen, shown with its exact odds (calculator/badges.py). Only natural
spins earn badges: a Bonus Buy does not, so the collection never becomes a
reason to buy bonuses.
"""
from __future__ import annotations

from engine.game import RoundResult
from engine.half_life import HalfLifeResult

THRESHOLDS = {"big": 15, "mega": 40, "monumental": 100}    # round win, x bet (reels + bonus)
LONG_LIFE = 30                                              # free spins in one Nine Lives

NOT_BOUGHT = "Natural trigger only: a bought bonus does not count."
BONUS_BADGES = ("observer", "alive", "dead", "long_life", "grand")

# id -> (name, what earns it); the order is the order of the grid in the You tab
BADGES = {
    "observer": ("First Observation", f"Trigger the bonus with three observers. {NOT_BOUGHT}"),
    "alive": ("It's Alive!", f"Open the box to a living cat: Nine Lives. {NOT_BOUGHT}"),
    "dead": ("Rest in Peace", f"Open the box to a dead cat: Hold & Win. {NOT_BOUGHT}"),
    "critical": ("Critical Mass", "Fill the Geiger meter"),
    "big": ("Big Win", f"A round paying {THRESHOLDS['big']}x the bet or more"),
    "mega": ("Mega Win", f"A round paying {THRESHOLDS['mega']}x the bet or more"),
    "monumental": ("Monumental", f"A round paying {THRESHOLDS['monumental']}x the bet or more"),
    "cat5": ("Five Cats", "Five CATs in a row"),
    "long_life": ("Nine Lives Long", f"A Nine Lives bonus lasting {LONG_LIFE} free spins or more. {NOT_BOUGHT}"),
    "hl_cap": ("Half-Life Master", "Ride Half-Life all the way to the cap"),
    "MINI": ("MINI Jackpot", "Win the MINI pot"),
    "MINOR": ("MINOR Jackpot", "Win the MINOR pot"),
    "MAJOR": ("MAJOR Jackpot", "Win the MAJOR pot"),
    "full_collapse": ("Full Collapse", "Boxes on all five reels at once"),
    "grand": ("Grand Unified", f"Fill all 15 Hold & Win cells: the Grand. {NOT_BOUGHT}"),
}


def round_badges(r: RoundResult, box_id: int) -> list[str]:
    """The badges a natural spin shows (earned or not before)."""
    if r.kind != "spin" or r.base is None:
        return []
    out = []
    b = r.base
    if r.bonus_choice:
        out.append("observer")
        if r.bonus_choice == "alive":
            out.append("alive")
            if len(r.feature.spins) >= LONG_LIFE:
                out.append("long_life")
        else:
            out.append("dead")
            if r.feature.grand:
                out.append("grand")
    if r.clicks_added and r.half_life_pending:
        out.append("critical")
    x = r.reels_win_cents / r.bet_cents
    out += [k for k, t in THRESHOLDS.items() if x >= t]
    if any(w.symbol == "CAT" and w.length == 5 for w in b.way_wins):
        out.append("cat5")
    if all(box_id in reel for reel in b.grid_ids):
        out.append("full_collapse")
    out += [d.tier for d in r.jackpots]
    return out


def half_life_badges(res: HalfLifeResult, tau: float, cap: int) -> list[str]:
    """Collected at the cap: the prize doubled all the way up."""
    if res.decayed_at is None and res.collected_at is not None and 2 ** (res.collected_at / tau) >= cap * (1 - 1e-9):
        return ["hl_cap"]
    return []
