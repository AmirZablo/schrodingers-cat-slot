"""The stats panel's numbers: your own play and your nights away."""
import json
import random

from app.session import Session
from app.tracker import PATH_POINTS, kaplan_meier


def _play(s, n, clock):
    for _ in range(n):
        if "error" in s.spin():
            s.top_up()
        if s.state()["half_life_pending"]:
            s.hl_start()
            clock[0] += 2.0
            s.hl_collect()


def test_ledger_matches_the_account():
    t = [0.0]
    s = Session(seed=3, clock=lambda: t[0])
    _play(s, 1500, t)
    s.top_up()
    s.buy()
    y = s.stats()["you"]
    # credits = deposits - staked + won, so the tracker misses no money
    assert s.player.credits_cents == s.deposits_cents - y["staked_cents"] + y["won_cents"]
    assert y["buys"] == 1 and y["features"]["spins"] == y["rounds"] - 1
    assert y["path"][-1][1:3] == [y["staked_cents"], y["won_cents"]]
    assert sum(y["features"]["buckets"]) == y["features"]["spins"]
    assert sum(y["features"]["hw_final"]) == y["features"]["dead"]
    assert sum(y["bonuses"]["hw_final"]) == y["bonuses"]["dead"] >= y["features"]["dead"]
    assert any(r["name"] == "hit frequency" for r in y["rows"])


def test_path_stays_bounded():
    s = Session(seed=5)
    s.player.credits_cents = 10 ** 9
    for _ in range(5000):
        s.spin()
    path = s.stats()["you"]["path"]
    assert PATH_POINTS // 4 <= len(path) <= PATH_POINTS + 2
    assert [p[0] for p in path] == sorted(p[0] for p in path)


def test_kaplan_meier_matches_one_over_m():
    rng = random.Random(1)
    rounds = []
    for _ in range(4000):
        m_decay = 1 / (1 - rng.random())               # P(M > m) = 1/m
        m_collect = 2 ** rng.uniform(0, 6)             # independent censoring
        rounds.append([min(m_decay, m_collect), m_decay <= m_collect])
    for m, S in kaplan_meier(rounds)[1::200]:
        if m < 16:
            assert abs(S - 1 / m) < 0.04, (m, S)


def test_nights_and_save_roundtrip():
    s = Session(seed=9)
    _play(s, 200, [0.0])
    s.night_start(10_000)
    while not s.night_step(5000)["finished"]:
        pass
    s.night_finish()
    ev = s.stats()["everyone"]
    assert ev["spins"] == 10_000 and len(ev["nights"]) == 1 and ev["path"][-1][0] == 10_000
    s2 = Session.load(s.save())
    assert s2.stats() == json.loads(json.dumps(s.stats()))


def test_debug_meter_fill_is_neither_paid_nor_counted():
    t = [0.0]
    s = Session(seed=11, clock=lambda: t[0])
    s.spin()
    s.debug_fill_meter()
    assert s.state()["half_life_pending"]
    s.hl_start()
    t[0] += 1.0
    s.hl_collect()
    y = s.stats()["you"]
    assert y["debug_fills"] == 1 and y["features"]["hl_fills"] == 0 and len(y["hl"]) == 0
    assert s.player.credits_cents == s.deposits_cents - y["staked_cents"] + y["won_cents"]


def test_feature_means_use_the_exact_sd_so_two_small_bonuses_are_not_a_red_flag():
    """Two modest Hold & Win bonuses once gave z = -14.9: the sample sd of two values is tiny. The
    standard error of a feature mean must come from the exact law (Grand included)."""
    from simulator.overnight import new_stats
    from simulator.verify import compare
    s = Session(seed=1)
    st = new_stats(s.game, s.report)
    st.spins, st.staked, st.triggers, st.hw_count = 250, 250.0, 2, 2
    st.hw_win, st.hw_win_sq = 73.0, 36.0 ** 2 + 37.0 ** 2
    row = next(r for r in compare(st, s.report, float(s.game.cfg.p_alive)) if r.name.startswith("Hold & Win: mean"))
    assert row.method == "exact sd" and abs(row.z) < 1, row
