"""Statistics of your own play (the "You" tab) and of your nights away ("Everyone").

The counting is done by simulator.stats.SimStats: the very code that checked
10^8 simulated spins against the exact calculator also counts the spins you play
by hand, and simulator.verify.compare turns both into z-scores the same way.

Units. SimStats works in multiples of the bet, so spins at different bets can be
pooled: a spin at €2 that wins €10 is "5x", like a spin at €0.10 that wins €0.50.
The money ledger (staked, won, bankroll path) is kept separately in cents.

Natural spins and Bonus Buys are counted apart: a buy is not a spin (it costs
55.8 bets and always gives a bonus), so mixing them would spoil "P(bonus per spin)"
and the win distribution. Both enter the money ledger.
"""
from __future__ import annotations

import math

from app.badges import half_life_badges, round_badges
from engine.game import RoundResult
from engine.half_life import HalfLifeResult
from simulator.overnight import new_stats
from simulator.stats import AHEAD_K, HL_BIN, SimStats
from simulator.verify import compare

PATH_POINTS = 600        # the bankroll path keeps at most about this many points
BATCH_SPINS = 100        # batch length for the batch-means errors of your own spins
KEEP_WALKS = 12          # Nine Lives walks kept for the plot
KEEP_HL = 500            # Half-Life rounds kept for the survival curve


def _path_append(path: list, stride: int, n: int, point: list) -> int:
    """Keep every stride-th point; when the list is full, drop every other point
    and double the stride. Returns the (possibly doubled) stride."""
    if n % stride:
        return stride
    path.append(point)
    if len(path) > PATH_POINTS:
        del path[1::2]
        stride *= 2
    return stride


def kaplan_meier(rounds: list) -> list:
    """Survival curve P(the nucleus lasts until multiplier m) from Half-Life rounds.

    Each round is [m_end, decayed]: a decay at m_end is an event; a collect at
    m_end only tells us the nucleus lasted at least that long (right-censored).
    Kaplan-Meier: S(m) = product over event points m_i <= m of (1 - d_i / n_i),
    n_i = rounds still running just before m_i. Exact answer: S(m) = 1/m."""
    pts, S = [[1.0, 1.0]], 1.0
    data = sorted(rounds, key=lambda r: (r[0], not r[1]))      # decays before collects at a tie
    at_risk = len(data)
    for m, decayed in data:
        if decayed and at_risk > 0:
            S *= 1 - 1 / at_risk
            pts.append([m, S])
        at_risk -= 1
    return pts


def _rows(st: SimStats, report: dict, p_alive: float, sigma: float | None) -> list:
    """compare()'s rows as JSON. With few spins, batch means underestimate the error
    of the total RTP (the rare big wins seldom fall in any batch), so when the
    exact sigma per spin is known it replaces them: SE = sigma / sqrt(n)."""
    if st.spins < 2:
        return []
    out = []
    for r in compare(st, report, p_alive):
        if r.name == "RTP: total" and sigma:
            r.se, r.method = sigma / math.sqrt(st.spins), "exact sigma"
        z = r.z if math.isfinite(r.se) and r.se > 0 else float("nan")   # no error estimate: no z
        out.append({"name": r.name, "exact": r.exact, "sim": r.simulated,
                    "se": r.se if math.isfinite(r.se) else None,
                    "z": z if math.isfinite(z) else None, "method": r.method})
    return out


class Tracker:
    def __init__(self, game, report: dict):
        self.game, self.report = game, report
        self.p_alive = float(game.cfg.p_alive)
        self.spins = new_stats(game, report)          # natural spins
        self.buys = new_stats(game, report)           # Bonus Buys
        self.rounds = 0
        self.debug_fills = 0                          # Half-Life rounds from the debug button
        self.staked_cents = 0
        self.won_cents = 0
        self.path = [[0, 0, 0, None, None]]           # [round, staked, won, credits, deposits]
        self.stride = 1
        self.last = self.path[0]                      # newest point, kept even between strides
        self.walks: list = []                         # Nine Lives: lives after each free spin
        self.hl: list = []                            # Half-Life: [multiplier at the end, decayed]
        self.miles = {"best": None, "firsts": {}, "dry": 0, "longest_dry": 0}
        self.badges: dict = {}                        # badge id -> round it was first earned
        self.everyone: SimStats | None = None         # all your nights, merged
        self.nights: list = []                        # one summary per night
        self.night_path = [[0, 0.0, 0.0]]             # [spins, staked bets, won bets], one point per batch

    # ---------------------------------------------------------------- recording
    def _first(self, key: str) -> None:
        self.miles["firsts"].setdefault(key, self.rounds)

    def _earn(self, ids: list[str]) -> list[str]:
        """Record badges; return the ones earned for the first time."""
        new = [b for b in dict.fromkeys(ids) if b not in self.badges]
        for b in new:
            self.badges[b] = self.rounds
        return new

    def record_round(self, r: RoundResult, credits: int, deposits: int) -> list[str]:
        self.rounds += 1
        (self.buys if r.kind == "bonus_buy" else self.spins).record(r)
        st = self.spins
        if r.kind != "bonus_buy" and st.spins % BATCH_SPINS == 0:
            st.close_batch()
        self.staked_cents += r.cost_cents
        self.won_cents += r.win_cents
        m = self.miles
        x = r.win_cents / r.bet_cents
        if m["best"] is None or r.win_cents > m["best"]["cents"]:
            m["best"] = {"cents": r.win_cents, "x": x, "round": self.rounds}
        if r.kind != "bonus_buy":
            m["dry"] = 0 if r.win_cents >= r.cost_cents else m["dry"] + 1
            m["longest_dry"] = max(m["longest_dry"], m["dry"])
        for k, limit in (("10x", 10), ("100x", 100), ("1000x", 1000)):
            if x >= limit:
                self._first(k)
        if r.bonus_choice:
            self._first("bonus")
            self._first("Nine Lives" if r.bonus_choice == "alive" else "Hold & Win")
            if r.bonus_choice == "alive":
                self.walks.append([self.game.cfg.nl_start_lives] + [s.lives_after for s in r.feature.spins])
                del self.walks[:-KEEP_WALKS]
            elif r.feature.grand:
                self._first("Grand")
        for d in r.jackpots:
            self._first(d.tier)
        self._point(credits, deposits)
        return self._earn(round_badges(r, self.game.cfg.box))

    def record_half_life(self, res: HalfLifeResult, credits: int, deposits: int, debug: bool = False) -> list[str]:
        cfg = self.game.cfg
        avg_bet = res.base_cents / cfg.hl_base_x
        if debug:                                     # a developer-filled meter: not paid, not counted, no badges
            self.debug_fills += 1
            return []
        self.spins.record_half_life(res, avg_bet)
        self.won_cents += res.win_cents
        t = res.decayed_at if res.decayed_at is not None else res.collected_at
        self.hl.append([2 ** (t / cfg.hl_half_life_s), res.decayed_at is not None])
        del self.hl[:-KEEP_HL]
        self._first("Half-Life")
        self._point(credits, deposits)
        return self._earn(half_life_badges(res, cfg.hl_half_life_s, cfg.hl_cap_multiplier))

    def _point(self, credits: int, deposits: int) -> None:
        pt = [self.rounds, self.staked_cents, self.won_cents, credits, deposits]
        self.last = pt
        if self.path[-1][0] == self.rounds:            # a Half-Life round adds no new round
            self.path[-1] = pt
            return
        self.stride = _path_append(self.path, self.stride, self.rounds, pt)

    def record_night(self, st: SimStats, summary: dict) -> None:
        st.close_batch()
        s0, w0 = self.night_path[-1][1], self.night_path[-1][2]
        n0 = self.night_path[-1][0]
        for b in st.batches:
            n0 += b["spins"]
            s0 += b["spins"]                           # one bet per spin
            w0 += sum(b[c] for c in ("reels", "half_life", "jackpots"))
            self.night_path.append([n0, s0, w0])
        if len(self.night_path) > PATH_POINTS:
            self.night_path = self.night_path[:1] + self.night_path[1::2]
        if self.everyone is None:
            self.everyone = new_stats(self.game, self.report)
        self.everyone.merge(st)
        self.nights.append({k: summary[k] for k in ("spins", "bet_cents", "rtp", "bonuses", "grands",
                                                     "jackpot_drops", "lab_net_cents")})

    # ---------------------------------------------------------------- views
    def _sigma_per_spin(self, bet_cents: int) -> float:
        """Standard deviation of one spin's return in bets (reels + jackpots + the
        meter's Half-Life if collected at once): the width of the RTP funnel."""
        rep = self.report
        var = rep["stats"]["sd_round_bets"] ** 2
        var += rep["half_life"]["variance_per_spin_bets2"]["collect_immediately"]
        key = f"{bet_cents / 100:.2f}"
        for j in rep["jackpots"].values():
            var += j["variance_per_spin_bets2_by_bet"].get(key, 0.0)
        return math.sqrt(var)

    @staticmethod
    def _batch_size(st: SimStats) -> int:
        sizes = [b["spins"] for b in st.batches if b["spins"]]
        return max(set(sizes), key=sizes.count) if sizes else 0

    def _features(self, st: SimStats) -> dict:
        return {"spins": st.spins, "triggers": st.triggers, "alive": st.alive, "dead": st.hw_count,
                "nl_spins": st.nl_spins, "grands": st.grands, "hw_final": st.hw_final, "hw_win": st.hw_win, "hl_fills": st.hl_fills,
                "nl_len": st.nl_len, "nl_occ": st.nl_occ, "gap_hist": st.gap_hist,
                # lab panels (sections 2-4); empty for nights saved before they existed
                "bucket_won": st.bucket_won, "won_reels": st.won["reels"],
                "ahead": {"k": list(AHEAD_K), "n": st.ahead_n, "up": st.ahead_up, "thr": st.ahead_thr, "hist": st.ahead_hist},
                "dry_hist": st.dry_hist, "lag_n": st.lag_n, "lag_11": st.lag_11,
                "stops": st.stops, "hl_T": st.hl_T, "hl_bin": HL_BIN, "jp": st.jp,
                "reveals": st.reveals, "reveal_w": self.game.cfg.raw["box_reveal"]["weights"],
                "p_alive": float(self.game.cfg.p_alive),
                "jackpot_drops": dict(st.jackpot_drops), "buckets": st.buckets,
                "rtp": {c: (st.won[c] / st.staked if st.staked else None) for c in st.won}}

    def _bonuses(self) -> dict:
        """Bonus-level statistics, pooling natural triggers and Bonus Buys: once the
        box is open, a bought bonus is played exactly like a triggered one."""
        a, b = self.spins, self.buys
        return {"alive": a.alive + b.alive, "dead": a.hw_count + b.hw_count,
                "nl_spins": a.nl_spins + b.nl_spins, "hw_win": a.hw_win + b.hw_win,
                "hw_final": [x + y for x, y in zip(a.hw_final, b.hw_final)], "grands": a.grands + b.grands}

    def snapshot(self, bet_cents: int) -> dict:
        sp, bu = self.spins, self.buys
        you = {
            "rounds": self.rounds, "staked_cents": self.staked_cents, "won_cents": self.won_cents,
            "buys": bu.spins, "buy_staked": bu.staked, "buy_won": bu.won["reels"] + bu.won["jackpots"],
            "bonuses": self._bonuses(),
            "path": self.path + ([self.last] if self.last[0] != self.path[-1][0] else []),
            "features": self._features(sp),
            "rows": _rows(sp, self.report, self.p_alive, self._sigma_per_spin(sp.bet_cents) if sp.bet_cents else None),
            "walks": self.walks, "hl": self.hl, "km": kaplan_meier(self.hl),
            "milestones": self.miles, "debug_fills": self.debug_fills, "badges": self.badges,
        }
        out = {"you": you, "sigma": self._sigma_per_spin(bet_cents), "bet_cents": bet_cents, "everyone": None}
        ev = self.everyone
        if ev is not None:
            out["everyone"] = {
                "spins": ev.spins, "rtp": ev.rtp("total"), "rtp_paid": ev.rtp("total", accrued=False),
                "path": self.night_path, "features": self._features(ev),
                "rows": _rows(ev, self.report, self.p_alive, None), "nights": self.nights,
                # sigma in bets hardly depends on the bet (only through the jackpots' share);
                # nights at mixed bets use the current bet's
                "sigma": self._sigma_per_spin(ev.bet_cents or bet_cents),
                "sigma_bet_cents": ev.bet_cents or bet_cents, "mixed_bets": not ev.bet_cents,
                # each batch's RTP (value earned, paid or accrued): the central limit theorem panel
                # (only batches of the commonest size, so they share one exact law)
                "batch_rtp": [sum(b[c] for c in ("reels", "half_life", "jackpots")) / b["spins"]
                              for b in ev.batches if b["spins"] == self._batch_size(ev)][-3000:],
                "batch_spins": self._batch_size(ev),
                "rtp_components": {c: ev.rtp(c) for c in ("base", "nine_lives", "hold_win", "half_life", "jackpots")},
            }
        return out

    # ---------------------------------------------------------------- save / load
    def to_dict(self) -> dict:
        return {"spins": self.spins.to_dict(), "buys": self.buys.to_dict(), "rounds": self.rounds,
                "staked_cents": self.staked_cents, "won_cents": self.won_cents, "path": self.path,
                "stride": self.stride, "last": self.last, "debug_fills": self.debug_fills, "walks": self.walks, "hl": self.hl, "miles": self.miles,
                "badges": self.badges, "everyone": self.everyone.to_dict() if self.everyone else None,
                "nights": self.nights, "night_path": self.night_path}

    @classmethod
    def from_dict(cls, game, report: dict, d: dict) -> "Tracker":
        t = cls(game, report)
        t.spins = SimStats.from_dict(d["spins"])
        t.buys = SimStats.from_dict(d["buys"])
        t.everyone = SimStats.from_dict(d["everyone"]) if d["everyone"] else None
        t.debug_fills = d.get("debug_fills", 0)
        t.badges = d.get("badges", {})                # saves from before badges have none
        for k in ("rounds", "staked_cents", "won_cents", "path", "stride", "last", "walks", "hl", "miles",
                  "nights", "night_path"):
            setattr(t, k, d[k])
        return t
