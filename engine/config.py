"""Load and validate the game config (the single source of truth).

`load_config()` reads config/schrodinger.json, checks every rule that the maths
relies on, and returns a GameConfig with ready-to-use arrays (symbol ids instead
of names, cents instead of euros, exact Fractions instead of decimals).

RTP versions: the file describes the default version (96%). Its "rtp_variants"
block holds other versions; each replaces only the base-game reel strips and the
Bonus Buy target. `load_config(rtp="94")` returns that version, after checking
that its strips have the same lengths and the same SCAT, CLICK, BOX and WILD
counts, so the bonus trigger, the meter, Half-Life and the jackpots are those
of the default version exactly.

Validation failures raise ConfigError with a message saying what is wrong:
a broken config must never silently produce a different game.
"""
from __future__ import annotations

import copy
import json
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np

from .money import MICRO_PER_CENT, cents_to_micro, eur_to_cents

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "config" / "schrodinger.json"
DEFAULT_RTP = "96"


def report_file(kind: str, rtp: str | None = None) -> str:
    """File name of a report for an RTP version: calculator.json for the default
    version, calculator_94.json for the 94% one, and so on."""
    return f"{kind}.json" if rtp in (None, DEFAULT_RTP) else f"{kind}_{rtp}.json"


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Jackpot:
    name: str
    seed_micro: int
    cap_micro: int
    contribution: Fraction


@dataclass
class GameConfig:
    raw: dict
    symbols: list[str]                 # symbol names; the index is the symbol id
    sym: dict[str, int]                # name -> id
    wild: int
    scatter: int
    box: int
    click: int
    pay_symbols: list[int]             # ids of paying symbols
    n_reels: int
    n_rows: int
    bets_cents: list[int]
    pay_tenths: np.ndarray             # (n_symbols, 6): tenths of bet per way, by run length k
    scatter_pay_x: np.ndarray          # (6,): multiples of bet, by number of scatters
    box_reveal_ids: np.ndarray         # symbols a BOX can reveal
    box_reveal_weights: np.ndarray     # their integer weights
    strips: dict[str, list[np.ndarray]]  # "base" / "free_spins" -> 5 arrays of symbol ids
    trigger_scatters: int
    p_alive: Fraction
    nl_start_lives: int
    nl_max_lives: int
    nl_multiplier: int
    hw_start_coins: int
    hw_respins: int
    hw_p_coin: Fraction
    hw_coin_values: np.ndarray         # multiples of bet
    hw_coin_weights: np.ndarray
    hw_grand_x: int
    buy_enabled: bool
    buy_target_rtp: Fraction
    buy_price_x: Fraction | None       # filled in by the exact calculator (step 3)
    meter_clicks: int
    hl_base_x: int
    hl_half_life_s: float
    hl_cap_half_lives: int
    jackpots: list[Jackpot]
    max_win_x: int

    @property
    def hw_cells(self) -> int:
        return self.n_reels * self.n_rows

    @property
    def hl_cap_multiplier(self) -> int:
        return 2 ** self.hl_cap_half_lives


def _design_count(v) -> int:
    """strip_design entry: a count, or {"n": count, "stack": size}."""
    return int(v["n"]) if isinstance(v, dict) else int(v)


def _frac(x) -> Fraction:
    return Fraction(str(x))


def load_config(path: str | Path = DEFAULT_PATH, rtp: str | None = None) -> GameConfig:
    """Load and validate a config file; `rtp` picks an RTP version ("96", "94", ...)."""
    return config_from_dict(json.loads(Path(path).read_text()), rtp)


def rtp_versions(raw: dict) -> list[str]:
    """The RTP versions a config offers, the default first."""
    v = raw.get("rtp_variants")
    if not v:
        return [str(raw.get("rtp_version", "96"))]
    return [v["default"]] + [k for k in v if not k.startswith("_") and k != "default" and k != v["default"]]


# symbols whose counts an RTP version may not change: they drive the bonus
# trigger, the meter (and so Half-Life), the box reveal and the wilds
FIXED_SYMBOL_TYPES = ("scatter", "meter", "mystery", "wild")


def with_rtp_version(raw: dict, rtp: str | None) -> dict:
    """A copy of `raw` describing RTP version `rtp` (None: the default)."""
    v = raw.get("rtp_variants")
    out = copy.deepcopy(raw)
    if not v:
        if rtp not in (None, str(raw.get("rtp_version", "96"))):
            raise ConfigError(f"this config has no RTP version {rtp}")
        return out
    rtp = str(rtp or v["default"])
    out["rtp_version"] = rtp
    if rtp == v["default"]:
        return out
    if rtp not in v or rtp.startswith("_") or rtp == "default":
        raise ConfigError(f"unknown RTP version {rtp}: choose one of {rtp_versions(raw)}")
    spec = v[rtp]
    base0, base1 = raw["reel_strips"]["base"], spec["reel_strips_base"]
    fixed = [s for s, d in raw["symbols"].items() if d["type"] in FIXED_SYMBOL_TYPES]
    for r, (a, b) in enumerate(zip(base0, base1)):
        if len(a) != len(b):
            raise ConfigError(f"RTP version {rtp}: base reel {r + 1} has length {len(b)}, not {len(a)}")
        ca, cb = Counter(a), Counter(b)
        for s in fixed:
            if ca[s] != cb[s]:
                raise ConfigError(f"RTP version {rtp}: base reel {r + 1} has {cb[s]} {s}, not {ca[s]} "
                                  "(an RTP version may only change paying symbols)")
    if len(base1) != len(base0):
        raise ConfigError(f"RTP version {rtp}: expected {len(base0)} base reels")
    out["strip_design"]["base"] = spec["strip_design_base"]
    out["reel_strips"]["base"] = base1
    buy = out["bonus"]["bonus_buy"]
    buy["target_rtp"] = spec["bonus_buy_target_rtp"]
    buy["price_x_bet"] = spec["bonus_buy_price_x_bet"]
    return out


def config_from_dict(raw: dict, rtp: str | None = None) -> GameConfig:
    """Validate a config held in memory (used by load_config and by the tuner)."""
    raw = with_rtp_version(raw, rtp)
    errors: list[str] = []

    def check(cond: bool, msg: str) -> None:
        if not cond:
            errors.append(msg)

    symbols = list(raw["symbols"])
    sym = {s: i for i, s in enumerate(symbols)}
    types = {s: d["type"] for s, d in raw["symbols"].items()}

    def one_of(t: str) -> int:
        found = [s for s in symbols if types[s] == t]
        if len(found) != 1:
            raise ConfigError(f"expected exactly one symbol of type '{t}', found {found}")
        return sym[found[0]]

    wild, scatter, box, click = (one_of(t) for t in ("wild", "scatter", "mystery", "meter"))
    pay_symbols = [sym[s] for s in symbols if types[s] == "pay"]

    n_reels, n_rows = raw["grid"]["reels"], raw["grid"]["rows"]
    check(raw["grid"]["mode"] == "ways_243" and n_reels == 5 and n_rows == 3,
          "only the 5x3 243-ways grid is supported")

    # --- bets: multiples of 10 cents, so tenths-of-bet pays are whole cents ---
    bets_cents = [eur_to_cents(b) for b in raw["bets_eur"]]
    check(all(b > 0 and b % 10 == 0 for b in bets_cents),
          "every bet must be a positive multiple of EUR 0.10 (pays are in tenths of the bet)")

    # --- paytable ---
    pay_tenths = np.zeros((len(symbols), 6), dtype=np.int64)
    for s, p in raw["paytable"].items():
        if s.startswith("_"):
            continue
        check(s in sym and types.get(s) == "pay", f"paytable symbol {s} is not a paying symbol")
        check(len(p) == 3 and all(isinstance(v, int) and v >= 0 for v in p),
              f"paytable for {s} must be three non-negative integers")
        if s in sym:
            pay_tenths[sym[s], 3:6] = p
    check(all(pay_tenths[s, 3:].any() for s in pay_symbols), "every paying symbol needs a paytable entry")

    scatter_pay_x = np.zeros(6, dtype=np.int64)
    for k, v in raw["scatter_pays_x_bet"].items():
        scatter_pay_x[int(k)] = v

    # --- box reveal: paying symbols only (a revealed WILD on reel 1 would break the wild rule) ---
    bw = raw["box_reveal"]["weights"]
    check(all(types.get(s) == "pay" for s in bw), "BOX may only reveal paying symbols")
    box_reveal_ids = np.array([sym[s] for s in bw], dtype=np.int64)
    box_reveal_weights = np.array(list(bw.values()), dtype=np.int64)
    check(bool((box_reveal_weights > 0).all()), "box reveal weights must be positive integers")

    # --- reel strips ---
    strips: dict[str, list[np.ndarray]] = {}
    wild_reels = set(raw["symbols"][symbols[wild]]["allowed_reels"])
    stack = raw["symbols"][symbols[box]]["stack"]
    for mode in ("base", "free_spins"):
        reels = raw["reel_strips"].get(mode)
        if not reels or len(reels) != n_reels:
            raise ConfigError(f"reel_strips.{mode} must have {n_reels} reels (run tools/build_strips.py)")
        strips[mode] = []
        for r, strip in enumerate(reels):
            unknown = set(strip) - set(sym)
            check(not unknown, f"{mode} reel {r + 1}: unknown symbols {unknown}")
            ids = np.array([sym.get(s, -1) for s in strip], dtype=np.int64)
            strips[mode].append(ids)
            design = {k: n for k, n in ((k, _design_count(v)) for k, v in raw["strip_design"][mode][r].items()) if n}
            check(Counter(strip) == Counter(design),
                  f"{mode} reel {r + 1}: strip does not match strip_design counts (rebuild the strips)")
            check(r + 1 in wild_reels or symbols[wild] not in strip,
                  f"{mode} reel {r + 1}: WILD is not allowed on this reel")
            sc = [i for i, s in enumerate(strip) if s == symbols[scatter]]
            if len(sc) > 1:
                gaps = [b - a for a, b in zip(sc, sc[1:])] + [sc[0] + len(strip) - sc[-1]]
                check(min(gaps) >= n_rows, f"{mode} reel {r + 1}: two scatters could show in one window")
            check(strip.count(symbols[box]) % stack == 0, f"{mode} reel {r + 1}: BOX count not a multiple of {stack}")

    # --- bonus ---
    b = raw["bonus"]
    p_alive = _frac(b["p_alive"])
    check(0 <= p_alive <= 1, "p_alive must be a probability")
    nl, hw, buy = b["nine_lives"], b["hold_and_win"], b["bonus_buy"]
    check(1 <= nl["start_lives"] <= nl["max_lives"], "nine lives: need 1 <= start_lives <= max_lives")
    hw_p = _frac(hw["p_coin_per_cell"])
    check(0 < hw_p < 1, "hold and win: p_coin_per_cell must be in (0, 1)")
    check(0 < hw["start_coins"] < n_reels * n_rows, "hold and win: start_coins must leave empty cells")
    cv = hw["coin_value_weights_x_bet"]
    hw_coin_values = np.array([int(k) for k in cv], dtype=np.int64)
    hw_coin_weights = np.array(list(cv.values()), dtype=np.int64)
    check(bool((hw_coin_weights > 0).all()), "coin value weights must be positive integers")
    buy_price = buy.get("price_x_bet")

    # --- meter, half-life ---
    meter_clicks = raw["meter"]["clicks_to_fill"]
    check(meter_clicks >= 1, "meter needs at least one click")
    hl = raw["half_life"]
    check(hl["half_life_seconds"] > 0 and hl["cap_half_lives"] >= 1, "half-life parameters must be positive")

    # --- jackpots: contributions must be whole micro-euros for every allowed bet ---
    jackpots = []
    for name, j in raw["jackpots"].items():
        if name.startswith("_"):
            continue
        c = _frac(j["contribution"])
        jp = Jackpot(name, cents_to_micro(eur_to_cents(j["seed_eur"])),
                     cents_to_micro(eur_to_cents(j["cap_eur"])), c)
        check(jp.seed_micro < jp.cap_micro, f"jackpot {name}: seed must be below cap")
        check(all((c * b * MICRO_PER_CENT).denominator == 1 for b in bets_cents),
              f"jackpot {name}: contribution is not a whole number of micro-euros for every bet")
        jackpots.append(jp)

    if errors:
        raise ConfigError("invalid config:\n  - " + "\n  - ".join(errors))

    return GameConfig(
        raw=raw, symbols=symbols, sym=sym, wild=wild, scatter=scatter, box=box, click=click,
        pay_symbols=pay_symbols, n_reels=n_reels, n_rows=n_rows, bets_cents=bets_cents,
        pay_tenths=pay_tenths, scatter_pay_x=scatter_pay_x,
        box_reveal_ids=box_reveal_ids, box_reveal_weights=box_reveal_weights, strips=strips,
        trigger_scatters=b["trigger_scatters"], p_alive=p_alive,
        nl_start_lives=nl["start_lives"], nl_max_lives=nl["max_lives"], nl_multiplier=nl["multiplier"],
        hw_start_coins=hw["start_coins"], hw_respins=hw["respins"], hw_p_coin=hw_p,
        hw_coin_values=hw_coin_values, hw_coin_weights=hw_coin_weights, hw_grand_x=hw["grand_x_bet"],
        buy_enabled=buy["enabled"], buy_target_rtp=_frac(buy["target_rtp"]),
        buy_price_x=_frac(buy_price) if buy_price is not None else None,
        meter_clicks=meter_clicks, hl_base_x=hl["base_prize_x_avg_bet"],
        hl_half_life_s=hl["half_life_seconds"], hl_cap_half_lives=hl["cap_half_lives"],
        jackpots=jackpots, max_win_x=raw["max_win_x_bet"],
    )
