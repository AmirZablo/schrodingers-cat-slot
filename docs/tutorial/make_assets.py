"""Generate the numbers, tables and figures used by the maths tutorial.

    python docs/tutorial/make_assets.py      (after: python -m calculator)

Everything quoted in the PDF comes from config/schrodinger.json and
reports/calculator.json, so the document always describes the current game.
Outputs go to docs/tutorial/generated/.
"""
from __future__ import annotations

import copy
import json
import re
import math
import sys
from fractions import Fraction
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from calculator.features import hold_win  # noqa: E402
from engine.config import load_config  # noqa: E402

OUT = Path(__file__).resolve().parent / "generated"
OUT.mkdir(exist_ok=True)

plt.rcParams.update({"font.size": 9, "font.family": "serif", "axes.spines.top": False,
                     "axes.spines.right": False, "figure.dpi": 150})
INK, ACCENT, MUTED = "#1f2a44", "#b5651d", "#8a8f98"


def pct(x, d=2):
    return f"{100 * x:.{d}f}\\%"


def one_in(x):
    if x >= 1e6:
        e = int(math.floor(math.log10(x)))
        return f"$1$ in ${x / 10 ** e:.2f}\\times 10^{{{e}}}$"
    return f"1 in {x:,.0f}".replace(",", "{,}")


def _decimal(frac: str, digits: int) -> str:
    """Exact fraction 'p/q' -> decimal string with `digits` decimals (exact long division)."""
    p, q = (int(x) for x in frac.split("/"))
    whole, rem = divmod(p, q)
    out = []
    for _ in range(digits):
        d, rem = divmod(rem * 10, q)
        out.append(str(d))
    return f"{whole}.{''.join(out)}\\ldots"


def main() -> None:
    cfg = load_config()
    raw = cfg.raw
    rep = json.loads((ROOT / "reports" / "calculator.json").read_text())
    r, s, f = rep["rtp"], rep["stats"], rep["features"]
    nl, hw = f["nine_lives"], f["hold_and_win"]

    # ------------------------------------------------------------ macros
    mac = {
        "GameVersion": raw["version"],
        "RTPtotal": pct(r["TOTAL"]), "RTPbaseWays": pct(r["base game ways"]),
        "RTPscatter": pct(r["base game scatter pays"]), "RTPnineLives": pct(r["Nine Lives"]),
        "RTPholdWin": pct(r["Hold & Win"]), "RTPcap": pct(r["max-win cap effect"], 4),
        "RTPhalfLife": pct(r["Half-Life"]), "RTPjackpots": pct(r["jackpots"]),
        "HitFreq": f"{s['hit_frequency']:.4f}", "HitOneIn": f"{s['hit_1_in']:.2f}",
        "BelowStake": pct(s["p_win_below_stake"], 1),
        "TriggerOneIn": f"{s['bonus_trigger_1_in']:.1f}",
        "SigmaRound": f"{s['sd_round_bets']:.2f}", "VI": f"{s['volatility_index_90']:.2f}",
        "SigmaBody": f"{s['sd_excluding_1000x_plus']:.2f}",
        "TopOneIn": f"{1 / s['p_1000x_plus']:,.0f}".replace(",", "{,}"),
        "TopVarShare": f"{100 * (1 - s['sd_excluding_1000x_plus'] ** 2 / s['sd_round_bets'] ** 2):.0f}\\%",
        "MaxWinX": f"{raw['max_win_x_bet']:,}".replace(",", "{,}"),
        "MaxWinOdds": one_in(s["max_win_1_in"]),
        "NLev": f"{nl['ev_bets']:.2f}", "NLspins": f"{nl['expected_spins']:.2f}",
        "NLpwin": f"{nl['p_free_spin_wins']:.4f}", "NLdrift": f"{nl['lives_drift_per_spin']:+.4f}",
        "NLuncapped": f"{cfg.nl_start_lives / abs(nl['lives_drift_per_spin']):.2f}",
        "HWev": f"{hw['ev_bets']:.2f}", "HWcoins": f"{hw['expected_final_coins']:.3f}",
        "HWrespins": f"{hw['expected_respins']:.3f}", "HWgrandOneIn": f"{hw['grand_1_in_features']:,.0f}".replace(",", "{,}"),
        "HWq": str(raw["bonus"]["hold_and_win"]["p_coin_per_cell"]),
        "BonusEV": f"{f['bonus_ev_bets']:.2f}",
        "BuyPrice": f"{rep['bonus_buy']['price_x_bet']}", "BuyRTP": pct(rep["bonus_buy"]["buy_rtp_at_price"]),
        "HLfill": f"{rep['half_life']['spins_per_fill']:.1f}",
        "HLclicks": f"{rep['half_life']['clicks_per_spin']:.4f}",
        "MeterN": str(cfg.meter_clicks), "HLbase": str(cfg.hl_base_x),
        "HLcap": str(cfg.hl_cap_multiplier), "HLcapHalfLives": str(cfg.hl_cap_half_lives),
        "HLtau": f"{cfg.hl_half_life_s:g}",
        "Palive": str(raw["bonus"]["p_alive"]),
        "StartLives": str(cfg.nl_start_lives), "MaxLives": str(cfg.nl_max_lives),
        "FSmult": str(cfg.nl_multiplier), "HWstart": str(cfg.hw_start_coins),
        "HWrespinsRule": str(cfg.hw_respins), "Grand": f"{cfg.hw_grand_x:,}".replace(",", "{,}"),
        "ReelLengths": ", ".join(str(len(x)) for x in cfg.strips["base"]),
        "FSReelLengths": ", ".join(str(len(x)) for x in cfg.strips["free_spins"]),
        "NumCombos": f"{np.prod([len(x) for x in cfg.strips['base']]) * int(cfg.box_reveal_weights.sum()):,}".replace(",", "{,}"),
        "ExactRTPdigits": str(len(rep["exact"]["total RTP, uncapped (exact)"].split("/")[-1])),
        "ExactRTP": _decimal(rep["exact"]["total RTP, uncapped (exact)"], 15),
    }
    lines = [f"\\newcommand{{\\{k}}}{{{v}}}" for k, v in mac.items()]
    (OUT / "numbers.tex").write_text("\n".join(lines) + "\n")

    # ------------------------------------------------------------ tables
    pay = raw["paytable"]
    rows = []
    for sym in [k for k in pay if not k.startswith("_")]:
        p = [v / 10 for v in pay[sym]]
        rows.append(f"{raw['symbols'][sym]['name']} & {p[0]:g} & {p[1]:g} & {p[2]:g} \\\\")
    (OUT / "paytable.tex").write_text("\n".join(rows) + "\n")

    def design_table(mode):
        reels = raw["strip_design"][mode]
        syms = [k for k in raw["symbols"] if any(k in r for r in reels)]
        out = []
        for sym in syms:
            cells = []
            for reel in reels:
                v = reel.get(sym, 0)
                if isinstance(v, dict):
                    cells.append(f"{v['n']} ({v['stack']}s)" if v["n"] else "--")
                else:
                    cells.append(str(v) if v else "--")
            out.append(f"{sym} & " + " & ".join(cells) + " \\\\")
        lens = [len(x) for x in cfg.strips[mode]]
        out.append("\\midrule Length & " + " & ".join(map(str, lens)) + " \\\\")
        return "\n".join(out) + "\n"

    (OUT / "strips_base.tex").write_text(design_table("base"))
    (OUT / "strips_fs.tex").write_text(design_table("free_spins"))

    rtp_rows = [f"{k.replace('&', chr(92) + '&')} & {pct(v, 3)} \\\\" for k, v in r.items() if k != "TOTAL"]
    rtp_rows.append(f"\\midrule \\textbf{{Total}} & \\textbf{{{pct(r['TOTAL'], 3)}}} \\\\")
    (OUT / "rtp_table.tex").write_text("\n".join(rtp_rows) + "\n")

    b_rows = []
    for b in rep["buckets"]:
        rng = re.sub(r"(\d)x", r"\1$\\times$", b["range"]).replace(" - ", "--")
        oi = f"{b['one_in']:,.1f}".replace(",", "{,}") if b.get("one_in") else "--"
        share = pct(b["rtp_share"], 2) if "rtp_share" in b else "--"
        b_rows.append(f"{rng} & {b['p']:.3e} & {oi} & {share} \\\\")
    (OUT / "buckets.tex").write_text("\n".join(b_rows) + "\n")

    jp_rows = []
    for name, j in rep["jackpots"].items():
        jp_rows.append(f"{name.title()} & \\euro{{}}{j['seed_eur']:,.0f} & \\euro{{}}{j['cap_eur']:,.0f} & "
                       f"{100 * j['contribution']:.1f}\\% & {pct(j['rtp'], 2)} & "
                       f"\\euro{{}}{j['mean_eur_staked_between_drops']:,.0f} \\\\".replace(",", "{,}"))
    (OUT / "jackpots.tex").write_text("\n".join(jp_rows) + "\n")

    # ------------------------------------------------------------ figures
    # 1. Grand probability vs coin chance q
    c2 = copy.copy(cfg)
    qs = np.linspace(0.02, 0.08, 25)
    pg = []
    for q in qs:
        c2.hw_p_coin = Fraction(str(round(q, 5)))
        pg.append(float(hold_win(c2, 1 << 17).p_grand))
    pg = np.array(pg)
    slope = np.gradient(np.log(pg), np.log(qs))
    fig, ax = plt.subplots(1, 2, figsize=(6.3, 2.4))
    ax[0].semilogy(qs, 1 / pg, color=INK)
    ax[0].axvline(float(cfg.hw_p_coin), color=ACCENT, ls="--", lw=1)
    ax[0].set_xlabel("coin chance per cell $q$"); ax[0].set_ylabel("Hold \\& Win bonuses per Grand")
    ax[1].plot(qs, slope, color=INK)
    ax[1].axvline(float(cfg.hw_p_coin), color=ACCENT, ls="--", lw=1)
    ax[1].set_xlabel("$q$"); ax[1].set_ylabel(r"local exponent $d\log P_{\rm full}/d\log q$")
    fig.tight_layout(); fig.savefig(OUT / "fig_grand.pdf"); plt.close(fig)

    # 2. Nine Lives: expected spins vs drift, varying the free-spin hit rate
    pdel = {int(k): v for k, v in nl["p_lives_change"].items()}
    up = {k: v for k, v in pdel.items() if k >= 1}          # scatter-driven gains, kept fixed
    L, l0 = cfg.nl_max_lives, cfg.nl_start_lives
    xs, capped, uncapped = [], [], []
    for p_lose in np.linspace(0.97 - sum(up.values()), 0.02, 160):
        pd = dict(up); pd[-1] = p_lose; pd[0] = 1 - sum(up.values()) - p_lose
        mu = sum(k * v for k, v in pd.items())
        A = np.eye(L)
        for l in range(1, L + 1):
            for d, p in pd.items():
                nxt = min(L, l + d)
                if nxt > 0:
                    A[l - 1, nxt - 1] -= p
        xs.append(mu); capped.append(np.linalg.solve(A, np.ones(L))[l0 - 1])
        uncapped.append(l0 / -mu if mu < -1e-9 else np.nan)
    fig, ax = plt.subplots(figsize=(4.4, 2.7))
    ax.plot(xs, uncapped, color=MUTED, ls="--", label=r"no cap: $\ell_0/|\mu|$")
    ax.plot(xs, capped, color=INK, label=f"cap at {L} lives (exact)")
    ax.plot([nl["lives_drift_per_spin"]], [nl["expected_spins"]], "o", color=ACCENT, label="this game")
    ax.axvline(0, color=MUTED, lw=0.6)
    ax.set_yscale("log"); ax.set_ylim(8, 2e3)
    ax.set_xlabel(r"drift $\mu=E[\Delta]$ (lives per spin)")
    ax.set_ylabel("expected free spins"); ax.legend(frameon=False, fontsize=7)
    fig.tight_layout(); fig.savefig(OUT / "fig_ninelives.pdf"); plt.close(fig)

    # 3. Half-Life martingale
    t = np.linspace(0, cfg.hl_cap_half_lives, 300)
    fig, ax = plt.subplots(figsize=(4.2, 2.5))
    ax.semilogy(t, 2 ** t, color=ACCENT, label=r"prize $2^{t/\tau}$ (in units of $B$)")
    ax.semilogy(t, 2.0 ** -t, color=MUTED, label=r"survival $P(T>t)=2^{-t/\tau}$")
    ax.semilogy(t, np.ones_like(t), color=INK, lw=2, label="expected payout = $B$")
    ax.set_xlabel(r"time $t/\tau$ (half-lives)"); ax.legend(frameon=False, fontsize=7)
    fig.tight_layout(); fig.savefig(OUT / "fig_halflife.pdf"); plt.close(fig)

    # 4. CCDF of the round win
    xc = np.array([float(k) for k in rep["ccdf"]]); yc = np.array(list(rep["ccdf"].values()))
    keep = yc > 0
    fig, ax = plt.subplots(figsize=(4.2, 2.6))
    ax.loglog(xc[keep], yc[keep], color=INK)
    ax.set_xlabel("round win $x$ (multiples of the bet)"); ax.set_ylabel(r"$P(X\geq x)$")
    fig.tight_layout(); fig.savefig(OUT / "fig_ccdf.pdf"); plt.close(fig)
    print("assets written to", OUT)


if __name__ == "__main__":
    main()
