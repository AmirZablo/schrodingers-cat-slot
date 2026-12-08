"""Pack what the browser needs into web/bundle.json.

    python3 tools/build_web.py

The bundle holds the Python sources the Web Worker runs (engine/, the
simulator's accumulators, app/), the game config and the exact calculator
report. Run it after changing any of them; the page loads it once at start.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = (sorted((ROOT / "engine").glob("*.py")) + sorted((ROOT / "app").glob("*.py"))
         + [ROOT / "simulator" / n for n in ("__init__.py", "stats.py", "overnight.py", "verify.py")]
         + [ROOT / "config" / "schrodinger.json", ROOT / "reports" / "calculator.json",
            ROOT / "reports" / "sessions.json"])


def main() -> None:
    files = {str(p.relative_to(ROOT)): p.read_text() for p in FILES}
    digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:12]
    cfg = json.loads(files["config/schrodinger.json"])
    out = {"meta": {"game_version": cfg["version"], "bundle": digest}, "files": files}
    (ROOT / "web" / "bundle.json").write_text(json.dumps(out))
    print(f"written web/bundle.json ({len(files)} files, {sum(map(len, files.values())) // 1024} KiB, {digest})")


if __name__ == "__main__":
    main()
