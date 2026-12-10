"""RTP versions: the same game with different base-game reel strips.

Everything except the base game must be identical across versions, so the
bonus trigger, the meter (Half-Life), the box reveal and the jackpots are shared;
and each version must hit its target RTP exactly (calculator) and keep its own
saves (session).
"""
from __future__ import annotations

import copy
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path

import pytest

from app.session import Session
from calculator.reels import closed_form
from engine.config import ConfigError, config_from_dict, load_config, report_file, rtp_versions
from tools.build_strips import build_all

ROOT = Path(__file__).resolve().parent.parent
RAW = json.loads((ROOT / "config" / "schrodinger.json").read_text())
VERSIONS = rtp_versions(RAW)
LOWER = [v for v in VERSIONS if v != "96"]


def test_three_versions_on_offer():
    assert VERSIONS == ["96", "94", "92"]
    assert report_file("calculator", "96") == "calculator.json"
    assert report_file("calculator", "94") == "calculator_94.json"


@pytest.mark.parametrize("v", LOWER)
def test_only_the_base_strips_and_buy_target_differ(v):
    a, b = load_config().raw, load_config(rtp=v).raw
    diff = {k for k in a if a[k] != b[k]}
    assert diff <= {"strip_design", "reel_strips", "bonus", "rtp_version"}
    assert a["reel_strips"]["free_spins"] == b["reel_strips"]["free_spins"]
    ab, bb = copy.deepcopy(a["bonus"]), copy.deepcopy(b["bonus"])
    ab.pop("bonus_buy"), bb.pop("bonus_buy")
    assert ab == bb
    assert b["bonus"]["bonus_buy"]["target_rtp"] == int(v) / 100


@pytest.mark.parametrize("v", LOWER)
def test_shared_parts_are_exactly_equal(v):
    """Same trigger, same meter clicks per spin, same scatter pays: exactly, as fractions."""
    c0, c1 = closed_form(load_config(), "base"), closed_form(load_config(rtp=v), "base")
    assert c1.p_trigger == c0.p_trigger
    assert c1.clicks_ev == c0.clicks_ev
    assert c1.scatter_ev == c0.scatter_ev
    assert c1.ways_ev < c0.ways_ev


@pytest.mark.parametrize("v", LOWER)
def test_stored_strips_are_built_from_the_stored_design(v):
    spec = RAW["rtp_variants"][v]
    raw = copy.deepcopy(RAW)
    raw["strip_design"]["base"] = spec["strip_design_base"]
    assert build_all(raw)["base"] == spec["reel_strips_base"]


def test_a_version_may_not_touch_scatters():
    raw = copy.deepcopy(RAW)
    strip = raw["rtp_variants"]["94"]["reel_strips_base"][0]
    i = strip.index("SCAT")
    j = next(k for k, s in enumerate(strip) if s == "CAT")
    strip[i], strip[j] = "CAT", "CAT"
    with pytest.raises(ConfigError, match="only change paying symbols"):
        config_from_dict(raw, "94")
    with pytest.raises(ConfigError, match="unknown RTP version"):
        config_from_dict(RAW, "90")


@pytest.mark.parametrize("v", VERSIONS)
def test_calculator_reports_hit_their_targets(v):
    p = ROOT / "reports" / report_file("calculator", v)
    if not p.exists():
        pytest.skip("run python -m calculator --rtp all")
    rep = json.loads(p.read_text())
    assert rep["rtp"]["TOTAL"] == pytest.approx(int(v) / 100, abs=2e-5)
    assert float(load_config(rtp=v).buy_price_x) == pytest.approx(rep["bonus_buy"]["price_x_bet"])


def test_each_version_downgrades_the_one_above():
    """Lower versions only replace symbols by lower-paying ones (a nested ladder)."""
    from tools.build_variants import PARENT, downgrade_ok
    design = {"96": RAW["strip_design"]["base"], **{v: RAW["rtp_variants"][v]["strip_design_base"] for v in LOWER}}
    for v in LOWER:
        assert downgrade_ok(design[PARENT[v]], design[v])


def test_sessions_of_different_versions_never_mix():
    s = Session(seed=1, rtp="94")
    assert s.rtp == "94" and s.cfg.buy_price_x == Fraction(57)
    for _ in range(5):
        s.spin()
    text = s.save()
    assert json.loads(text)["rtp"] == "94"
    same = Session.load(text, rtp="94")
    assert same.player.spins == 5 and not (same.welcome or {}).get("incompatible")
    other = Session.load(text, rtp="92")
    assert other.welcome["incompatible"] and other.welcome["save_rtp"] == "94" and other.player.spins == 0
    old = json.loads(text)
    old.pop("rtp")                               # a save from before versions existed is a 96% save
    assert Session.load(json.dumps(old), rtp="96").player.spins == 5
