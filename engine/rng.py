"""Seeded random number generator with saveable state.

Source of randomness: NumPy's PCG64. Every random decision in the game goes
through this class, so a whole session can be replayed exactly from its seed
(or from a saved state).

Speed: calling NumPy once per draw costs ~9 microseconds of overhead, so raw
64-bit outputs are pulled from PCG64 in blocks and turned into integers in plain
Python. Uniform integers in [0, n) use Lemire's multiply-shift method with
rejection, which is exactly unbiased (no modulo bias).

Exactness: probabilities given in the config as decimals (e.g. 0.07) are exact
Fractions and are drawn with integer arithmetic: chance(7/100) is true for
exactly 7 of 100 equally likely integers, matching the rational probabilities
used by the exact calculator.

State: the PCG64 state at the moment the current block was drawn, plus the
position inside the block. Restoring redraws the same block and skips ahead.

Note for the PAR sheet / README: a certified game uses the operator's
lab-tested RNG on the server; this seeded generator is for development, replay
and simulation.
"""
from __future__ import annotations

import math
from fractions import Fraction

import numpy as np

_BLOCK = 4096
_TWO64 = 1 << 64
_MASK64 = _TWO64 - 1
_CUM_CACHE: dict[bytes, list[int]] = {}


def _cumulative(weights) -> list[int]:
    """Cumulative integer weights, cached (the same few weight tables are used every spin)."""
    key = np.asarray(weights, dtype=np.int64).tobytes()
    cum = _CUM_CACHE.get(key)
    if cum is None:
        cum = _CUM_CACHE[key] = np.cumsum(weights).tolist()
    return cum


class Rng:
    def __init__(self, seed: int | None = None):
        self.seed = seed
        self._bg = np.random.PCG64(seed)
        self._refill()

    # ---- raw stream ----
    def _refill(self) -> None:
        self._block_state = self._bg.state
        self._buf = self._bg.random_raw(_BLOCK).tolist()
        self._pos = 0

    def _raw(self) -> int:
        if self._pos == _BLOCK:
            self._refill()
        x = self._buf[self._pos]
        self._pos += 1
        return x

    def _below(self, n: int) -> int:
        """Uniform integer in [0, n), exactly unbiased (Lemire 2019), for 1 <= n <= 2^64."""
        m = self._raw() * n
        low = m & _MASK64
        if low < n:
            threshold = (_TWO64 - n) % n
            while low < threshold:
                m = self._raw() * n
                low = m & _MASK64
        return m >> 64

    # ---- state save / restore ----
    def get_state(self) -> dict:
        return {"block_state": self._block_state, "pos": self._pos}

    def set_state(self, state: dict) -> None:
        self._bg.state = state["block_state"]
        self._refill()
        self._pos = state["pos"]

    # ---- draws ----
    def stop(self, length: int) -> int:
        """Uniform reel stop in 0..length-1."""
        return self._below(length)

    def stops(self, lengths) -> list[int]:
        """One uniform stop per reel."""
        return [self._below(int(L)) for L in lengths]

    def uniform_int(self, low: int, high: int) -> int:
        """Uniform integer in [low, high] (both ends included)."""
        return low + self._below(high - low + 1)

    def chance(self, p: Fraction) -> bool:
        """True with probability exactly p (p a Fraction)."""
        return self._below(p.denominator) < p.numerator

    def chances(self, p: Fraction, n: int) -> list[bool]:
        """n independent events, each true with probability exactly p."""
        d, k = p.denominator, p.numerator
        return [self._below(d) < k for _ in range(n)]

    def weighted(self, weights) -> int:
        """Index i with probability weights[i] / sum(weights); integer weights."""
        cum = _cumulative(weights)
        r = self._below(cum[-1])
        for i, c in enumerate(cum):
            if r < c:
                return i
        raise AssertionError("unreachable")

    def sample_cells(self, n_cells: int, k: int) -> list[int]:
        """k distinct cells out of n_cells, uniformly (partial Fisher-Yates shuffle)."""
        cells = list(range(n_cells))
        for i in range(k):
            j = i + self._below(n_cells - i)
            cells[i], cells[j] = cells[j], cells[i]
        return cells[:k]

    def exponential(self, rate: float) -> float:
        """Exponential waiting time with the given rate (mean 1/rate)."""
        u = (self._raw() >> 11) * (1.0 / (1 << 53))      # uniform in [0, 1), 53-bit
        return -math.log1p(-u) / rate
