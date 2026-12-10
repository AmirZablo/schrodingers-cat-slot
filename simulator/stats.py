"""Statistics accumulated over simulated rounds, in units of the bet.

One `SimStats` records everything the exact calculator predicts, so the two can
be compared statistic by statistic (simulator/verify.py). Accumulators from
parallel workers are combined with `merge`.

Per-batch sums are kept for the components whose spins are correlated through
persistent state (jackpots, Geiger meter), so their standard errors can be
estimated by batch means.
"""
from __future__ import annotations

import bisect
from dataclasses import asdict, dataclass, field

from engine.game import RoundResult
from engine.half_life import HalfLifeResult

COMPONENTS = ("reels", "base", "nine_lives", "hold_win", "half_life", "jackpots")


NL_LEN_MAX = 60          # Nine Lives lengths above this share the last bin
NL_T = 40                # trajectory occupancy: free spins 0..NL_T
NL_LIVES = 10            # lives 0..9 (0: the bonus has ended)
GAP_BINS = 14            # spins between bonus triggers, in powers of two up to 8192+
AHEAD_K = (10, 30, 100, 300, 1000, 3000, 10_000)   # block lengths for "chance of being ahead"
FAN_STEP = 0.05          # session return of a block (as a share of its stake): bins of 5%...
FAN_TOP = 3.0            # ... from 0% to 300%; the last bin holds everything at or above FAN_TOP
FAN_BINS = int(round(FAN_TOP / FAN_STEP)) + 1


def fan_edges(k: int, shift: float) -> list:
    """Integer thresholds, in tenths of the bet, on the reels-and-bonus win of a block of k spins:
    the block's return is at least j * FAN_STEP iff its win in tenths is >= edges[j]. The calculator
    uses the same thresholds, so lab and exact bins agree to the tenth."""
    import math
    return [max(0, math.ceil((j * FAN_STEP - shift) * k * 10 - 1e-9)) for j in range(FAN_BINS)]
DRY_MAX = 60             # losing streaks of this length or more share the last bin
HL_BIN = 0.1             # Half-Life decay times, bins of 0.1 half-lives (last bin: at or past the cap)
JP_FBINS = 20            # jackpot pot level, as a fraction of the way from seed to cap
JP_UBINS = 10            # jackpot drop amounts, same scale

@dataclass
class SimStats:
    bucket_edges: list                    # [(lo, hi)] in bets, same bins as the calculator
    max_win_x: int
    grand_x: int                          # Hold & Win Grand, multiples of the bet
    nl_start: int = 9                     # Nine Lives starting lives
    bet_cents: int = 0                    # bet of every recorded spin (0 = mixed bets)
    spins: int = 0
    staked: float = 0.0                   # bets
    won: dict = field(default_factory=lambda: {c: 0.0 for c in COMPONENTS})
    reels_sq: float = 0.0                 # sum of (round reels win)^2, for sigma
    hits: int = 0
    below_stake: int = 0
    max_wins: int = 0
    triggers: int = 0
    alive: int = 0
    nl_spins: int = 0
    nl_spins_sq: int = 0
    nl_win: float = 0.0
    nl_win_sq: float = 0.0
    hw_count: int = 0
    hw_win: float = 0.0                   # uncapped (coins + Grand), to compare with the exact chain
    hw_win_sq: float = 0.0
    grands: int = 0
    hw_final: list = field(default_factory=lambda: [0] * 16)   # Hold & Win bonuses ending with k coins
    hl_fills: int = 0
    nl_len: list = field(default_factory=lambda: [0] * (NL_LEN_MAX + 1))   # Nine Lives bonuses by free spins (last: more)
    nl_occ: list = field(default_factory=lambda: [0] * ((NL_T + 1) * NL_LIVES))  # [t * NL_LIVES + lives]: bonuses with those lives after t free spins
    gap_hist: list = field(default_factory=lambda: [0] * GAP_BINS)        # spins between triggers, bin k: [2^k, 2^(k+1))
    since_trigger: int = 0
    # --- lab panels (empty in saves from before they existed; see merge) ---
    bucket_won: list = field(default_factory=list)   # reels win (bets) per win bucket: where the return lives
    ahead_thr: float = 1.0                # a block is "ahead" if its reels win >= thr x spins (thr = 1 - HL - jackpot RTP)
    ahead_n: list = field(default_factory=lambda: [0] * len(AHEAD_K))     # completed blocks of AHEAD_K spins
    ahead_up: list = field(default_factory=lambda: [0] * len(AHEAD_K))    # ... of which ahead
    ahead_sum: list = field(default_factory=lambda: [0.0] * len(AHEAD_K)) # running block sums and lengths
    ahead_cnt: list = field(default_factory=lambda: [0] * len(AHEAD_K))
    ahead_hist: list = field(default_factory=lambda: [[0] * FAN_BINS for _ in AHEAD_K])  # block returns, bins of FAN_STEP
    dry_hist: list = field(default_factory=lambda: [0] * (DRY_MAX + 1))   # losing spins before each win
    dry_cur: int = 0
    lag_n: int = 0                        # consecutive pairs of base-game spins
    lag_11: int = 0                       # ... both winning (lag-1 dependence)
    last_hit: int = -1
    stops: list = field(default_factory=list)       # [reel][stop] base-game stop counts (sized by new_stats)
    hl_T: list = field(default_factory=list)        # Half-Life decay times / tau, bins of HL_BIN (sized by new_stats)
    jp: dict = field(default_factory=dict)          # tier -> {"w", "e", "d", "u"}: pot-level and drop-amount histograms
    reveals: dict = field(default_factory=dict)     # base game: what the boxes collapsed to, by symbol
    jackpot_drops: dict = field(default_factory=dict)
    # value earned but not yet paid (relative value function, see simulator/overnight.py)
    accrued: dict = field(default_factory=lambda: {"half_life": 0.0, "jackpots": 0.0})
    accrued_drops: dict = field(default_factory=dict)
    accrued_fills: float = 0.0
    buckets: list = field(default_factory=list)
    batches: list = field(default_factory=list)   # per-batch {"spins": n, component: won}
    _batch: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.buckets:
            self.buckets = [0] * len(self.bucket_edges)
        if not self._batch:
            self._new_batch()

    def _new_batch(self):
        self._batch = {"spins": 0, **{c: 0.0 for c in COMPONENTS}}

    def close_batch(self) -> None:
        if self._batch["spins"]:
            self.batches.append(self._batch)
        self._new_batch()

    def _fan_bin(self, i: int, k: int) -> int:
        edges = self.__dict__.setdefault("_fan_edges", {})
        if i not in edges:
            edges[i] = fan_edges(k, 1.0 - self.ahead_thr)
        t = round(self.ahead_sum[i] * 10)
        return bisect.bisect_right(edges[i], t) - 1

    def _record_sequence(self, r: RoundResult, reels: float) -> None:
        """Base-game spins in order: blocks for 'ahead', losing streaks, lag-1 pairs, reel stops."""
        for i, k in enumerate(AHEAD_K):
            self.ahead_sum[i] += reels
            self.ahead_cnt[i] += 1
            if self.ahead_cnt[i] == k:
                self.ahead_n[i] += 1
                self.ahead_up[i] += self.ahead_sum[i] >= self.ahead_thr * k
                if self.ahead_hist:
                    self.ahead_hist[i][self._fan_bin(i, k)] += 1
                self.ahead_sum[i], self.ahead_cnt[i] = 0.0, 0
        hit = int(reels > 0)
        if hit:
            self.dry_hist[min(self.dry_cur, DRY_MAX)] += 1
            self.dry_cur = 0
        else:
            self.dry_cur += 1
        if self.last_hit >= 0:
            self.lag_n += 1
            self.lag_11 += self.last_hit & hit
        self.last_hit = hit
        if r.base is not None and r.base.reveal is not None:
            self.reveals[r.base.reveal] = self.reveals.get(r.base.reveal, 0) + 1
        if self.stops and r.base is not None:
            for reel, p in enumerate(r.base.stops):
                self.stops[reel][p] += 1

    def record_decay(self, t_over_tau: float, cap_half_lives: int) -> None:
        """Half-Life: the nucleus' decay time in half-lives (the lab collects at once, so this is the
        only trace of the gamble; every strategy can be judged on it)."""
        nb = int(round(cap_half_lives / HL_BIN))
        if not self.hl_T:
            self.hl_T = [0] * (nb + 1)
        self.hl_T[min(int(t_over_tau / HL_BIN), nb)] += 1

    def record_pots(self, cfg, before: dict, adds: list, dropped: dict) -> None:
        """Jackpots, one spin: the pot level before the contribution (as a fraction f of the way from
        seed to cap), the exact drop chance add / (C - J) given that level (the compensator), and the
        drops with their amounts on the same scale."""
        for jp, add in zip(cfg.jackpots, adds):
            J = before[jp.name]
            S, C = jp.seed_micro, jp.cap_micro
            d = self.jp.setdefault(jp.name, {"w": [0.0] * JP_FBINS, "e": [0.0] * JP_FBINS,
                                             "d": [0] * JP_FBINS, "u": [0] * JP_UBINS})
            f = min(max((J - S) / (C - S), 0.0), 1 - 1e-12)
            i = int(f * JP_FBINS)
            d["w"][i] += add / (C - S)
            d["e"][i] += min(1.0, add / (C - J)) if J < C else 1.0
            if jp.name in dropped:
                d["d"][i] += 1
                u = (dropped[jp.name] * 10_000 - S) / (C - S)
                d["u"][min(max(int(u * JP_UBINS), 0), JP_UBINS - 1)] += 1

    def _bucket(self, x: float) -> int:
        for i, (lo, hi) in enumerate(self.bucket_edges):
            if lo == 0 and hi == 0:
                if x == 0:
                    return i
                continue
            above = x > lo if lo == 0 else x >= lo
            if above and (hi is None or x < hi):
                return i
        raise ValueError(f"win {x} outside the buckets")

    def add_accrual(self, values: dict, drops: dict, fills: float) -> None:
        """Credit the change in accrued (earned, unpaid) value since the last call."""
        for c, v in values.items():
            self.accrued[c] += v
            self._batch[c] += v
        for t, d in drops.items():
            self.accrued_drops[t] = self.accrued_drops.get(t, 0.0) + d
        self.accrued_fills += fills

    def record(self, r: RoundResult, hl: HalfLifeResult | None = None) -> None:
        bet = r.bet_cents
        if self.spins == 0 and not self.bet_cents:
            self.bet_cents = bet
        elif self.bet_cents != bet:
            self.bet_cents = 0
        reels = r.reels_win_cents / bet
        base = min(r.base.win_cents, r.reels_win_cents) / bet if r.base else 0.0
        feat = reels - base
        jp = r.jackpot_win_cents / bet
        hlw = hl.win_cents / bet if hl else 0.0
        parts = {"reels": reels, "base": base, "nine_lives": feat if r.bonus_choice == "alive" else 0.0,
                 "hold_win": feat if r.bonus_choice == "dead" else 0.0, "half_life": hlw, "jackpots": jp}
        self.spins += 1
        self.staked += r.cost_cents / bet
        self._batch["spins"] += 1
        for c, v in parts.items():
            self.won[c] += v
            self._batch[c] += v
        self.reels_sq += reels * reels
        self.hits += reels > 0
        self.below_stake += 0 < reels < 1
        self.max_wins += r.reels_win_cents >= self.max_win_x * bet
        b = self._bucket(min(reels, self.max_win_x))
        self.buckets[b] += 1
        if not self.bucket_won:
            self.bucket_won = [0.0] * len(self.bucket_edges)
        self.bucket_won[b] += reels
        if r.kind == "spin":
            self._record_sequence(r, reels)
        if r.kind == "spin":
            self.since_trigger += 1
        if r.bonus_choice is not None and r.kind == "spin":
            k = min(self.since_trigger.bit_length() - 1, GAP_BINS - 1)
            self.gap_hist[k] += 1
            self.since_trigger = 0
        if r.bonus_choice is not None:
            self.triggers += 1
            f = r.feature
            if r.bonus_choice == "alive":
                self.alive += 1
                self.nl_spins += len(f.spins)
                self.nl_spins_sq += len(f.spins) ** 2
                self.nl_len[min(len(f.spins), NL_LEN_MAX)] += 1
                lives = [self.nl_start] + [s.lives_after for s in f.spins]
                for t in range(NL_T + 1):          # after the end (or a capped stop) the walk sits at 0
                    self.nl_occ[t * NL_LIVES + (min(lives[t], NL_LIVES - 1) if t < len(lives) else 0)] += 1
                w = f.win_cents / bet
                self.nl_win += w
                self.nl_win_sq += w * w
            else:
                self.hw_count += 1
                w = sum(f.coins.values()) + (self.grand_x if f.grand else 0)
                self.hw_win += w
                self.hw_win_sq += w * w
                self.grands += f.grand
                self.hw_final[min(len(f.coins), 15)] += 1
        for d in r.jackpots:
            self.jackpot_drops[d.tier] = self.jackpot_drops.get(d.tier, 0) + 1
        if hl is not None:
            self.hl_fills += 1

    def record_half_life(self, hl: HalfLifeResult, bet_cents: float) -> None:
        """A Half-Life round played on its own (in the game it follows the spin that
        filled the meter, possibly much later). Counted in bets of `bet_cents`."""
        w = hl.win_cents / bet_cents
        self.won["half_life"] += w
        self._batch["half_life"] += w
        self.hl_fills += 1

    def merge(self, other: "SimStats") -> None:
        other.close_batch()
        if self.spins == 0:
            self.bet_cents = other.bet_cents
        elif other.bet_cents != self.bet_cents:
            self.bet_cents = 0
        for k in ("spins", "staked", "reels_sq", "hits", "below_stake", "max_wins", "triggers", "alive",
                  "nl_spins", "nl_spins_sq", "nl_win", "nl_win_sq", "hw_count", "hw_win", "hw_win_sq", "grands", "hl_fills"):
            setattr(self, k, getattr(self, k) + getattr(other, k))
        for c in COMPONENTS:
            self.won[c] += other.won[c]
        for t, n in other.jackpot_drops.items():
            self.jackpot_drops[t] = self.jackpot_drops.get(t, 0) + n
        for c, v in other.accrued.items():
            self.accrued[c] += v
        for t, d in other.accrued_drops.items():
            self.accrued_drops[t] = self.accrued_drops.get(t, 0.0) + d
        self.accrued_fills += other.accrued_fills
        self.buckets = [a + b for a, b in zip(self.buckets, other.buckets)]
        self.hw_final = [a + b for a, b in zip(self.hw_final, other.hw_final)]
        self.nl_len = [a + b for a, b in zip(self.nl_len, other.nl_len)]
        self.gap_hist = [a + b for a, b in zip(self.gap_hist, other.gap_hist)]
        self.nl_occ = [a + b for a, b in zip(self.nl_occ, other.nl_occ)]
        self.batches.extend(other.batches)
        # lab-panel fields: an old save may have them empty, so add element-wise where sized
        add = lambda a, b: [x + y for x, y in zip(a, b)] if a and b else list(a or b)
        self.bucket_won = add(self.bucket_won, other.bucket_won)
        self.ahead_n = add(self.ahead_n, other.ahead_n)
        self.ahead_up = add(self.ahead_up, other.ahead_up)
        self.ahead_hist = [add(a, b) for a, b in zip(self.ahead_hist, other.ahead_hist)] \
            if self.ahead_hist and other.ahead_hist else [list(r) for r in (self.ahead_hist or other.ahead_hist)]
        self.dry_hist = add(self.dry_hist, other.dry_hist)
        self.lag_n += other.lag_n
        self.lag_11 += other.lag_11
        self.stops = [add(a, b) for a, b in zip(self.stops, other.stops)] if self.stops and other.stops \
            else [list(r) for r in (self.stops or other.stops)]
        self.hl_T = add(self.hl_T, other.hl_T)
        for s, c in other.reveals.items():
            self.reveals[s] = self.reveals.get(s, 0) + c
        for t, d in other.jp.items():
            mine = self.jp.get(t)
            self.jp[t] = {k: add(mine[k], v) for k, v in d.items()} if mine else {k: list(v) for k, v in d.items()}

    # ---------------------------------------------------------------- views
    def rtp(self, component: str = "total", accrued: bool = True) -> float:
        """Return to player of one component, or of everything ("total" = reels + Half-Life + jackpots).

        accrued=True adds the value earned but not yet paid (partly filled meter, money
        in the pots), which removes the finite-horizon bias of the persistent features.
        ("reels" already contains "base", "nine_lives" and "hold_win".)"""
        comps = ("reels", "half_life", "jackpots") if component == "total" else (component,)
        won = sum(self.won[c] + (self.accrued.get(c, 0.0) if accrued else 0.0) for c in comps)
        return won / self.staked

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("_batch", None)
        d.pop("_fan_edges", None)
        if not self.staked:                       # nothing recorded yet: no RTP to report
            return d
        d["rtp"] = {c: self.rtp(c) for c in COMPONENTS}
        d["rtp"]["total"] = self.rtp("total")
        d["rtp_paid_only"] = {c: self.rtp(c, accrued=False) for c in COMPONENTS + ("total",)}
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "SimStats":
        d = {k: v for k, v in d.items() if k not in ("rtp", "rtp_paid_only")}
        d["bucket_edges"] = [tuple(e) for e in d["bucket_edges"]]
        return cls(**d)
