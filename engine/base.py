"""One reel spin: stops -> grid -> box reveal -> ways and scatter wins.

Used by the base game (base strips, multiplier 1) and by Nine Lives free spins
(free-spin strips, multiplier 2).

Ways evaluation (243 ways, left to right). For a paying symbol s let
    c_r(s) = number of cells on reel r showing s or WILD.
The run length k is the number of consecutive reels from reel 1 with c_r(s) > 0.
If k >= 3 the symbol pays
    pay(s, k) * c_1(s) * ... * c_k(s)        (pay per way x number of ways).
WILD never appears on reel 1, so every win is anchored to a real symbol.

Speed: a reel only has ~50 stops, so every possible window is precomputed once
(`ReelTables`): for each stop we store the window's symbol ids and how many of
each symbol it shows. A spin is then 5 table lookups and a few integer additions
in plain Python (NumPy is slow on 3-element arrays). Symbol-name grids for the
display are built only when asked for.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .config import GameConfig
from .rng import Rng


@dataclass
class WayWin:
    symbol: str
    length: int       # k: number of reels in the run
    ways: int         # product of the counts
    win_cents: int

    def to_dict(self) -> dict:
        return {"symbol": self.symbol, "length": self.length, "ways": self.ways, "win_cents": self.win_cents}


class ReelTables:
    """Precomputed windows for one set of strips ("base" or "free_spins")."""

    def __init__(self, cfg: GameConfig, mode: str):
        strips = cfg.strips[mode]
        n_sym = len(cfg.symbols)
        self.lengths = np.array([len(s) for s in strips], dtype=np.int64)
        self.windows: list[list[tuple[int, ...]]] = []    # [reel][stop] -> symbol ids, top to bottom
        self.counts: list[list[tuple[int, ...]]] = []     # [reel][stop] -> count of each symbol id
        for strip in strips:
            L = len(strip)
            win_r, cnt_r = [], []
            for stop in range(L):
                ids = tuple(int(strip[(stop + i) % L]) for i in range(cfg.n_rows))
                cnt = [0] * n_sym
                for i in ids:
                    cnt[i] += 1
                win_r.append(ids)
                cnt_r.append(tuple(cnt))
            self.windows.append(win_r)
            self.counts.append(cnt_r)


def tables(cfg: GameConfig, mode: str) -> ReelTables:
    """Window tables for `mode`, built on first use and cached on the config."""
    cache = cfg.__dict__.setdefault("_reel_tables", {})
    if mode not in cache:
        cache[mode] = ReelTables(cfg, mode)
    return cache[mode]


@dataclass
class ReelSpin:
    symbols: list[str]                     # symbol names by id (for display only)
    box: int                               # BOX symbol id
    stops: list[int]
    grid_ids: list[tuple[int, ...]]        # [reel] -> symbol ids as landed (BOX still closed)
    reveal: str | None                     # what every BOX opened to (None if no BOX)
    way_wins: list[WayWin] = field(default_factory=list)
    scatters: int = 0
    scatter_win_cents: int = 0
    clicks: int = 0
    multiplier: int = 1

    @property
    def win_cents(self) -> int:
        return sum(w.win_cents for w in self.way_wins) + self.scatter_win_cents

    @property
    def grid(self) -> list[list[str]]:
        """[reel][row] symbol names as landed."""
        return [[self.symbols[i] for i in reel] for reel in self.grid_ids]

    @property
    def grid_revealed(self) -> list[list[str]]:
        """[reel][row] symbol names after the boxes opened."""
        return [[(self.reveal if i == self.box else self.symbols[i]) for i in reel] for reel in self.grid_ids]

    def to_dict(self) -> dict:
        return {"stops": self.stops, "grid": self.grid, "reveal": self.reveal,
                "grid_revealed": self.grid_revealed,
                "way_wins": [w.to_dict() for w in self.way_wins],
                "scatters": self.scatters, "scatter_win_cents": self.scatter_win_cents,
                "clicks": self.clicks, "multiplier": self.multiplier, "win_cents": self.win_cents}


def _plain(cfg: GameConfig):
    """Paytables as plain Python lists (faster than NumPy for single lookups); cached."""
    cached = cfg.__dict__.get("_plain_pays")
    if cached is None:
        cached = cfg.__dict__["_plain_pays"] = (cfg.pay_tenths.tolist(), cfg.scatter_pay_x.tolist())
    return cached


def evaluate_counts(cfg: GameConfig, counts: list[tuple[int, ...]], reveal_id: int | None,
                    bet_cents: int, multiplier: int = 1):
    """Wins from per-reel symbol counts (as landed) and the box reveal.

    Returns (way_wins, scatters, scatter_win_cents, clicks).
    Money: pays are tenths of the bet and bets are multiples of 10 cents, so
    pay * bet_cents / 10 is always a whole number of cents.
    """
    wild, box, n_reels = cfg.wild, cfg.box, cfg.n_reels
    pay, scatter_pay = _plain(cfg)
    way_wins: list[WayWin] = []
    for s in cfg.pay_symbols:
        ways, k = 1, 0
        while k < n_reels:
            cnt = counts[k]
            c = cnt[s] + cnt[wild] + (cnt[box] if s == reveal_id else 0)
            if c == 0:
                break
            ways *= c
            k += 1
        if k >= 3:
            p = pay[s][k]
            if p:
                way_wins.append(WayWin(cfg.symbols[s], k, ways, p * ways * bet_cents // 10 * multiplier))
    scatters = sum(cnt[cfg.scatter] for cnt in counts)
    scatter_win = scatter_pay[min(scatters, 5)] * bet_cents * multiplier
    clicks = sum(cnt[cfg.click] for cnt in counts)
    return way_wins, scatters, scatter_win, clicks


def evaluate(cfg: GameConfig, grid: np.ndarray, bet_cents: int, multiplier: int = 1):
    """Wins for an already-revealed grid of symbol ids, shape (reels, rows).

    Convenience wrapper (used by tests and tools); the game uses evaluate_counts.
    """
    n_sym = len(cfg.symbols)
    counts = [tuple(int((reel == s).sum()) for s in range(n_sym)) for reel in np.asarray(grid)]
    return evaluate_counts(cfg, counts, None, bet_cents, multiplier)


def spin_reels(cfg: GameConfig, rng: Rng, mode: str, bet_cents: int, multiplier: int = 1) -> ReelSpin:
    """Spin the reels of `mode` ("base" or "free_spins") once and evaluate."""
    t = tables(cfg, mode)
    stops = rng.stops(t.lengths)
    counts = [t.counts[r][p] for r, p in enumerate(stops)]
    grid_ids = [t.windows[r][p] for r, p in enumerate(stops)]

    reveal_id = None
    if any(cnt[cfg.box] for cnt in counts):
        reveal_id = int(cfg.box_reveal_ids[rng.weighted(cfg.box_reveal_weights)])

    way_wins, scatters, scatter_win, clicks = evaluate_counts(cfg, counts, reveal_id, bet_cents, multiplier)
    return ReelSpin(cfg.symbols, cfg.box, stops, grid_ids,
                    cfg.symbols[reveal_id] if reveal_id is not None else None,
                    way_wins, scatters, scatter_win, clicks, multiplier)
