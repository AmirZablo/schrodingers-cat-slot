"""Browser check: the real page, worker and Pyodide in headless Chrome.

Needs google-chrome and internet access (Pyodide comes from a CDN), so it only
runs when asked:  RUN_BROWSER_TESTS=1 python3 -m pytest tests/test_web.py
The page reports back by requesting /selftest-log?<json>, read from the server log.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not os.environ.get("RUN_BROWSER_TESTS") or not shutil.which("google-chrome"),
                                reason="set RUN_BROWSER_TESTS=1 (needs google-chrome and internet)")


def test_page_selftest(tmp_path):
    subprocess.run([sys.executable, str(ROOT / "tools" / "build_web.py")], check=True)
    log = (tmp_path / "http.log").open("w")
    server = subprocess.Popen([sys.executable, "-m", "http.server", "8766", "--bind", "127.0.0.1",
                               "-d", str(ROOT / "web")], stderr=log, stdout=log)
    chrome = subprocess.Popen(["google-chrome", "--headless=new", "--disable-gpu",
                               f"--user-data-dir={tmp_path / 'chrome'}", "http://127.0.0.1:8766/index.html?selftest"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.time() + 150                 # stop as soon as the page reports
        while time.time() < deadline and "selftest-log?SELFTEST" not in (tmp_path / "http.log").read_text():
            time.sleep(1)
    finally:
        chrome.terminate()
        server.terminate()
        log.close()
    msgs = [urllib.parse.unquote(line.split("selftest-log?", 1)[1].split(" HTTP")[0])
            for line in (tmp_path / "http.log").read_text().splitlines() if "selftest-log?" in line]
    final = [m for m in msgs if m.startswith("SELFTEST")]
    assert final, f"no result from the page; got {msgs}"
    assert not final[-1].startswith("SELFTEST ERROR"), final[-1]
    report = json.loads(final[-1].removeprefix("SELFTEST "))
    assert report["pass"], report
