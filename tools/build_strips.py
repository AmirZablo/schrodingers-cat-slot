"""Build explicit reel strips from the symbol counts in config["strip_design"].

Usage:  python tools/build_strips.py [config/schrodinger.json]

Layout rule (deterministic, so the same counts always give the same strips):
  * BOX positions are kept together as stacks of `stack` symbols.
  * Every other symbol is spread as evenly as possible around the reel: copy j of
    a symbol with n copies gets the key (j + phase) / n, with a golden-ratio phase
    per symbol, and units are laid out in key order (a low-discrepancy layout).
  * Hard constraint: scatters must be >= `rows` positions apart (cyclically), so a
    3-row window never shows two scatters from the same reel. If the layout
    breaks it, the phases are shifted and the layout is retried.

Only the "reel_strips" block of the config file is rewritten; the rest of the
file (and its hand formatting) is left untouched.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

GOLDEN = (5 ** 0.5 - 1) / 2


def layout(counts: dict[str, int], stack: int, rows: int, max_tries: int = 1000) -> list[str]:
    for attempt in range(max_tries):
        units = []  # (key, [symbols])
        for i, (sym, n) in enumerate(sorted(counts.items())):
            if n <= 0:
                continue
            if sym == "BOX":
                if n % stack:
                    raise ValueError(f"BOX count {n} is not a multiple of the stack size {stack}")
                size, n_units = stack, n // stack
            else:
                size, n_units = 1, n
            phase = ((i + 1) * GOLDEN + attempt * GOLDEN ** 2) % 1.0
            for j in range(n_units):
                units.append(((j + phase) / n_units, [sym] * size))
        units.sort(key=lambda u: u[0])
        strip = [s for _, block in units for s in block]
        if scatters_ok(strip, rows):
            return strip
    raise RuntimeError(f"could not place scatters >= {rows} apart for counts {counts}")


def scatters_ok(strip: list[str], rows: int) -> bool:
    pos = [i for i, s in enumerate(strip) if s == "SCAT"]
    if len(pos) < 2:
        return True
    L = len(strip)
    gaps = [b - a for a, b in zip(pos, pos[1:])] + [pos[0] + L - pos[-1]]
    return min(gaps) >= rows


def main(path: str = "config/schrodinger.json") -> None:
    path = Path(path)
    text = path.read_text()
    cfg = json.loads(text)
    stack = cfg["symbols"]["BOX"]["stack"]
    rows = cfg["grid"]["rows"]
    strips = {mode: [layout(c, stack, rows) for c in reels]
              for mode, reels in cfg["strip_design"].items() if not mode.startswith("_")}

    # rewrite only the reel_strips block, one reel per line
    lines = ['"reel_strips": {']
    modes = list(strips)
    for m_i, mode in enumerate(modes):
        lines.append(f'  "{mode}": [')
        for r_i, strip in enumerate(strips[mode]):
            comma = "," if r_i < len(strips[mode]) - 1 else ""
            lines.append("   " + json.dumps(strip) + comma)
        lines.append("  ]" + ("," if m_i < len(modes) - 1 else ""))
    lines.append(" }")
    block = "\n ".join(lines)
    new_text, n = re.subn(r'"reel_strips":\s*\{.*\}\s*(?=\n\}\s*$)', block, text, flags=re.S)
    if n != 1:
        raise RuntimeError("could not find the reel_strips block (it must be the last key)")
    json.loads(new_text)  # must still be valid JSON
    path.write_text(new_text)
    for mode, reels in strips.items():
        print(mode, "lengths:", [len(s) for s in reels])


if __name__ == "__main__":
    main(*sys.argv[1:])
