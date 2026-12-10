"""The browser session object (app/session.py), run in plain Python."""
from __future__ import annotations

import json

from app.session import START_CREDITS_CENTS, Session


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_spin_buy_topup_and_ledger():
    s = Session(seed=1)
    out = s.spin()
    assert "round" in out and out["state"]["spins"] == 1
    s.buy()
    s.top_up()
    st = s.state()
    assert st["deposits_cents"] == 2 * START_CREDITS_CENTS
    assert st["credits_cents"] == st["deposits_cents"] + st["net_cents"]
    json.dumps(st)                                   # JSON-ready


def test_hidden_information_not_in_public_state():
    s = Session(seed=2)
    s.player.meter_click_bets = [100] * s.cfg.meter_clicks
    s.hl_start()
    text = json.dumps(s.state())
    assert "decay" not in text and "threshold" not in text


def test_half_life_clock_runs_in_session():
    clock = Clock()
    s = Session(seed=3, clock=clock)
    s.player.meter_click_bets = [100] * s.cfg.meter_clicks
    s.hl_start()
    d = s._hl._decay_time
    clock.t = min(d, s._hl.t_cap) * 0.5               # collect before the decay
    res = s.hl_collect()["result"]
    assert res["win_cents"] >= 1000 and res["decayed_at"] is None


def test_timer_firing_early_still_settles_as_decay():
    """The worker's timer may fire a hair before the decay time (timer and clock
    granularity): it must settle as a decay, never pay the prize."""
    for seed in range(40):
        clock = Clock()
        s = Session(seed=seed, clock=clock)
        s.player.meter_click_bets = [100] * s.cfg.meter_clicks
        s.hl_start()
        d, cap_t = s._hl._decay_time, s._hl.t_cap
        clock.t = min(d, cap_t) - 1e-4                 # the timer is early
        res = s.hl_timeout()["result"]
        if d <= cap_t:
            assert res["win_cents"] == 0 and res["decayed_at"] == d
        else:                                          # survived to the cap: paid 256x
            assert res["win_cents"] == 1000 * s.cfg.hl_cap_multiplier


def test_save_load_roundtrip_continues_identically():
    a = Session(seed=4)
    for _ in range(50):
        a.spin()
    b = Session.load(a.save())
    for _ in range(50):
        ra, rb = a.spin(), b.spin()
        assert ra["round"] == rb["round"]
    assert a.state() == b.state()


def test_save_during_half_life_settles_on_load():
    clock = Clock()
    s = Session(seed=5, clock=clock)
    s.player.meter_click_bets = [100] * s.cfg.meter_clicks
    s.hl_start()
    before = s.player.credits_cents
    t = s.save()
    assert s._hl is not None                         # saving did not end the round
    r = Session.load(t, clock=clock)
    assert r.player.credits_cents == before + 1000   # collected at t = 0: base prize 10 x €1


def test_night_moves_pots_not_player():
    s = Session(seed=6)
    me = s.player.to_dict()
    s.night_start(10_000)
    while not s.night_step(3_000)["finished"]:
        pass
    out = s.night_finish()
    assert out["summary"]["spins"] == 10_000
    assert s.player.to_dict() == me and s.lab.spins == 10_000


def test_welcome_back_reports_a_half_life_settled_on_load():
    t = [0.0]
    s = Session(seed=21, clock=lambda: t[0])
    s.debug_fill_meter()
    s.hl_start()
    t[0] += 0.5
    text = s.save()
    s2 = Session.load(text)
    w = s2.welcome
    assert w["saved_at"] > 0 and w["half_life_settled"] is not None
    assert Session.load(text.replace('"version": "', '"version": "old-')).welcome["incompatible"]


def test_demo_bonus_is_not_paid_or_counted():
    """The developer menu's demo bonuses: the screens play, but no money moves and nothing is recorded."""
    from app.session import Session
    s = Session(seed=5)
    before_state, before_stats = s.state(), s.stats()
    for kind in ("alive", "dead", "alive", "dead"):
        out = s.demo_bonus(kind)
        assert out["round"]["kind"] == "demo"
        assert out["round"]["feature"]["feature"] == ("nine_lives" if kind == "alive" else "hold_and_win")
        assert out["badges"] == []
    after = s.state()
    assert after["credits_cents"] == before_state["credits_cents"]
    assert after["net_cents"] == before_state["net_cents"]
    assert s.stats()["you"] == before_stats["you"]
    assert "error" in s.demo_bonus("both")


def test_demo_meter_fill_is_not_paid_or_counted_even_after_a_reload():
    """A developer-filled meter gives a Half-Life round that pays nothing and records nothing,
    also when the page is reloaded mid-round (the flag is part of the save)."""
    clock = Clock()
    s = Session(seed=9, clock=clock)
    strip = lambda y: {k: v for k, v in y.items() if k != "debug_fills"}    # the demo counter is meant to move
    credits, you = s.state()["credits_cents"], strip(s.stats()["you"])
    s.debug_fill_meter()
    s.hl_start()
    clock.t += 1.0
    out = s.hl_collect()
    assert out["demo"] and out["badges"] == []
    assert s.state()["credits_cents"] == credits and strip(s.stats()["you"]) == you

    s.debug_fill_meter()
    s.hl_start()
    clock.t += 0.5
    t = Session.load(s.save(), seed=1, clock=clock)          # reload mid-round
    assert t.welcome["demo"] is True
    assert t.state()["credits_cents"] == credits and strip(t.stats()["you"]) == you
    assert not t.state()["half_life_pending"]


def test_a_damaged_save_starts_fresh_instead_of_failing():
    for text in ("<html>404</html>", "", "{}", '{"v": 1', json.dumps({"v": 0, "version": "x"})):
        s = Session.load(text, seed=1)
        assert s.welcome["incompatible"] and s.state()["credits_cents"] == START_CREDITS_CENTS
