"""Pack what the browser needs into web/bundle.json.

    python3 tools/build_web.py

The bundle holds the Python sources the Web Worker runs (engine/, the
simulator's accumulators, app/), the game config, and the exact calculator
report and session fan of every RTP version. Run it after changing any of them; the page loads it once at start.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = (sorted((ROOT / "engine").glob("*.py")) + sorted((ROOT / "app").glob("*.py"))
         + [ROOT / "simulator" / n for n in ("__init__.py", "stats.py", "overnight.py", "verify.py")]
         + [ROOT / "config" / "schrodinger.json"])


def report_files() -> list[Path]:
    """The calculator report and the session fan of every RTP version."""
    sys.path.insert(0, str(ROOT))
    from engine.config import report_file, rtp_versions
    raw = json.loads((ROOT / "config" / "schrodinger.json").read_text())
    out = []
    for v in rtp_versions(raw):
        for kind in ("calculator", "sessions"):
            p = ROOT / "reports" / report_file(kind, v)
            if not p.exists():
                raise SystemExit(f"missing {p.relative_to(ROOT)}: run "
                                 + ("python -m calculator --rtp all" if kind == "calculator"
                                    else f"python -m tools.build_sessions --rtp {v}"))
            out.append(p)
    return out


def main() -> None:
    files = {str(p.relative_to(ROOT)): p.read_text() for p in FILES + report_files()}
    digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:12]
    cfg = json.loads(files["config/schrodinger.json"])
    out = {"meta": {"game_version": cfg["version"], "bundle": digest}, "files": files}
    (ROOT / "web" / "bundle.json").write_text(json.dumps(out))
    # the documents the game links to (PAR sheet view): GitHub Pages serves only web/
    docs = ROOT / "web" / "docs"
    docs.mkdir(exist_ok=True)
    for src in (ROOT / "docs" / "par" / "SchrodingersCat_PAR.xlsx", ROOT / "docs" / "design_notes.pdf"):
        if not src.exists():
            raise SystemExit(f"missing {src.relative_to(ROOT)}: build it first (tools/build_par.py; the design notes come from the private guide sources)")
        shutil.copyfile(src, docs / src.name)
    print(f"written web/bundle.json ({len(files)} files, {sum(map(len, files.values())) // 1024} KiB, {digest})")


if __name__ == "__main__":
    main()
