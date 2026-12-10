"""The Excel PAR sheet: live formulas must equal the Python calculator, also after edits.

Recalculation needs LibreOffice (soffice); the test is skipped without it.
"""
from __future__ import annotations

import copy
import shutil
import subprocess
from pathlib import Path

import pytest
from openpyxl import load_workbook

from calculator.features import hold_win
from calculator.reels import closed_form
from engine.config import config_from_dict, load_config

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(shutil.which("soffice") is None or
                                not (ROOT / "reports" / "calculator.json").exists(),
                                reason="needs LibreOffice and reports/calculator.json")


def _recalc(src: Path, out_dir: Path) -> Path:
    out_dir.mkdir(exist_ok=True)
    subprocess.run(["soffice", "--headless", "--calc", "--convert-to", "xlsx", "--outdir", str(out_dir), str(src)],
                   check=True, capture_output=True, timeout=300,
                   env={"HOME": str(out_dir), "PATH": "/usr/bin:/bin"})
    return out_dir / src.name


def _cell(wb, name):
    dest = next(iter(wb.defined_names[name].destinations))
    return wb[dest[0]][dest[1].replace("$", "").split(":")[0]]


def _value(wb, name):
    return _cell(wb, name).value


@pytest.fixture(scope="module")
def edited(tmp_path_factory):
    """Generate the workbook, edit inputs in it, recalc; and the same edits in a config."""
    from tools.build_par import build, load_versions
    cfgs, reps, _ = load_versions()
    cfg = cfgs["96"]
    wb = build(cfgs, reps, {}).wb
    tmp = tmp_path_factory.mktemp("par")

    raw = copy.deepcopy(cfg.raw)
    # 1. a pay: CAT 5 of a kind 100 -> 120 tenths
    pay5 = wb["Inputs"]["E7"]
    assert wb["Inputs"]["A7"].value == "CAT"
    pay5.value = 12.0
    raw["paytable"]["CAT"][2] = 120
    # 2. the Hold & Win coin chance
    _cell(wb, "HW_q").value = 0.05
    raw["bonus"]["hold_and_win"]["p_coin_per_cell"] = 0.05
    # 3. swap two different neighbouring symbols on base reel 2 (same counts, new arrangement)
    strip = raw["reel_strips"]["base"][1]
    i = next(k for k in range(len(strip) - 1) if strip[k] != strip[k + 1] and "BOX" not in (strip[k], strip[k + 1]))
    strip[i], strip[i + 1] = strip[i + 1], strip[i]
    # base strips live on the Base strips sheet (the Reels sheet shows the selected version)
    wb["Base strips"][f"B{5 + i}"].value, wb["Base strips"][f"B{6 + i}"].value = strip[i], strip[i + 1]

    src = tmp / "par.xlsx"
    wb.save(src)
    out = load_workbook(_recalc(src, tmp / "out"), data_only=True)
    return out, config_from_dict(raw)


def test_live_base_game_follows_edits(edited):
    wb, cfg = edited
    cf = closed_form(cfg, "base", 1)
    assert _value(wb, "B_ways") == pytest.approx(float(cf.ways_ev) / 10, rel=1e-10)
    assert _value(wb, "B_scat") == pytest.approx(float(cf.scatter_ev) / 10, rel=1e-10)
    assert _value(wb, "B_trig") == pytest.approx(float(cf.p_trigger), rel=1e-10)
    assert _value(wb, "Clicks") == pytest.approx(float(cf.clicks_ev), rel=1e-10)


def test_live_free_spins_and_hold_win_follow_edits(edited):
    wb, cfg = edited
    fs = closed_form(cfg, "free_spins", cfg.nl_multiplier)
    assert _value(wb, "F_ev") == pytest.approx(float(fs.ev) / 10, rel=1e-10)
    hw = hold_win(cfg, 1 << 17)
    assert _value(wb, "HW_pgrand") == pytest.approx(float(hw.p_grand), rel=1e-9)
    assert _value(wb, "HW_ev") == pytest.approx(float(hw.ev) / 10, rel=1e-9)


def test_stale_flag_after_strip_edit(edited):
    wb, _ = edited
    assert wb["Summary"]["B15"].value.startswith("NO")


@pytest.fixture(scope="module", params=["94", "92"])
def switched(request, tmp_path_factory):
    """Pick another RTP version on the Inputs sheet and recalculate: no other edit."""
    from tools.build_par import build, load_versions
    cfgs, reps, _ = load_versions()
    wb = build(cfgs, reps, {}).wb
    wb["Inputs"]["G3"].value = f"RTP {request.param}%"
    tmp = tmp_path_factory.mktemp(f"par{request.param}")
    src = tmp / "par.xlsx"
    wb.save(src)
    return load_workbook(_recalc(src, tmp / "out"), data_only=True), request.param, reps[request.param]


def test_version_switch_recomputes_that_version(switched):
    wb, v, rep = switched
    cfg = load_config(rtp=v)
    cf = closed_form(cfg, "base", 1)
    assert _value(wb, "VerIdx") == ["96", "94", "92"].index(v) + 1
    assert _value(wb, "B_ways") == pytest.approx(float(cf.ways_ev) / 10, rel=1e-10)
    assert _value(wb, "B_hit") == pytest.approx(rep["stats"]["hit_frequency"], rel=1e-9)
    assert _value(wb, "RTP_total") == pytest.approx(rep["rtp"]["TOTAL"], rel=1e-10)
    assert _value(wb, "BuyTarget") == pytest.approx(cfg.raw["bonus"]["bonus_buy"]["target_rtp"])
    s = wb["Summary"]
    assert s["B14"].value == "YES"          # every live RTP component matches the version's static column
    assert s["B15"].value == "YES"          # nothing edited, so the static values are valid
