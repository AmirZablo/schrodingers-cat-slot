"""Money handling.

All money the player sees is an integer number of euro CENTS: no floats, so no
rounding drift (0.1 + 0.2 != 0.3 in floating point).

Jackpot pots grow by fractions of a cent (1.5% of a 10-cent bet is 0.15 cents),
so they are tracked internally in integer MICRO-euros (1 cent = 10_000 micro).
"""
from __future__ import annotations

from fractions import Fraction

MICRO_PER_CENT = 10_000


def eur_to_cents(eur: float | str) -> int:
    """Convert a euro amount from the config (e.g. 0.10) to integer cents, exactly."""
    c = Fraction(str(eur)) * 100
    if c.denominator != 1:
        raise ValueError(f"{eur} EUR is not a whole number of cents")
    return int(c)


def cents_to_micro(cents: int) -> int:
    return cents * MICRO_PER_CENT


def micro_to_cents_floor(micro: int) -> tuple[int, int]:
    """Split micro-euros into (whole cents paid, leftover micro-euros)."""
    return divmod(micro, MICRO_PER_CENT)


def fmt(cents: int) -> str:
    """Human-readable euros, e.g. 1234 -> '€12.34'."""
    sign = "-" if cents < 0 else ""
    return f"{sign}€{abs(cents) // 100}.{abs(cents) % 100:02d}"
