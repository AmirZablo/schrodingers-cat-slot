"""Build the Excel PAR sheet: docs/par/SchrodingersCat_PAR.xlsx.

    python3 tools/build_par.py            # needs reports/calculator*.json (python -m calculator --rtp all)
                                          # and reports/simulation*.json (python -m simulator --rtp ...)

The game ships in three RTP versions (96%, 94%, 92%) that differ only in the paying symbols of
the base strips (config: rtp_variants). The workbook holds all three: the operator picks one on
the Inputs sheet (RTP version), the Reels sheet takes that version's base strips from the
Base strips sheet, every static value switches with CHOOSE(VerIdx, ...), and the Versions
sheet compares them side by side.

Every mean (RTP by component, trigger rate, feature EVs, jackpot and meter rates)
is a LIVE Excel formula of the inputs and reel strips, so editing a pay or a
strip symbol recomputes the game. Quantities that need a full distribution
(volatility, odds of big wins, the max-win cap effect) or a 136,000-combination
enumeration (the chance that a spin pays nothing) are pasted from the Python
calculator in grey and flagged when the strips no longer match.

Structure-defining sizes (reel lengths, max lives, respins, 15 cells) are fixed
when the workbook is generated: change them in the config and regenerate.
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
from openpyxl import Workbook
from openpyxl.chart import Reference, ScatterChart, Series
from openpyxl.chart.axis import ChartLines
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as col
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.formula import ArrayFormula

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from calculator.reels import _reveals, reel_states  # noqa: E402
from engine import load_config  # noqa: E402
from engine.config import report_file, rtp_versions  # noqa: E402

OUT = ROOT / "docs" / "par" / "SchrodingersCat_PAR.xlsx"
CHECKED = date(2026, 12, 8)

# ------------------------------------------------------------------ styles
FONT = "Arial"
NAVY, GOLD, GREY, INPUT = "1F2A44", "C9A227", "EDEDED", "FFF2CC"
F_BASE = Font(name=FONT, size=10)
F_BOLD = Font(name=FONT, size=10, bold=True)
F_TITLE = Font(name=FONT, size=16, bold=True, color=NAVY)
F_SUB = Font(name=FONT, size=10, italic=True, color="555555")
F_HDR = Font(name=FONT, size=10, bold=True, color="FFFFFF")
F_SEC = Font(name=FONT, size=12, bold=True, color=NAVY)
F_INPUT = Font(name=FONT, size=10, color="0000FF")
F_LINK = Font(name=FONT, size=10, color="008000")
F_STATIC = Font(name=FONT, size=10, italic=True, color="666666")
FILL_HDR = PatternFill("solid", fgColor=NAVY)
FILL_INPUT = PatternFill("solid", fgColor=INPUT)
FILL_STATIC = PatternFill("solid", fgColor=GREY)
FILL_KEY = PatternFill("solid", fgColor="F7EBC3")
THIN = Side(style="thin", color="BBBBBB")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")
CENTER = Alignment(horizontal="center", vertical="center")

PCT = "0.0000%"
PCT2 = "0.00%"
PROB = "0.000000"
NUM = "#,##0.0000"
NUM2 = "#,##0.00"
ONEIN = '"1 in "#,##0.0'
EUR = '€#,##0.00'


class Book:
    def __init__(self):
        self.wb = Workbook()
        self.wb.remove(self.wb.active)

    def sheet(self, title: str, widths: dict[str, float] | None = None, tab: str | None = None):
        ws = self.wb.create_sheet(title)
        ws.sheet_view.showGridLines = False
        if tab:
            ws.sheet_properties.tabColor = tab
        for c, w in (widths or {}).items():
            ws.column_dimensions[c].width = w
        return ws

    def name(self, name: str, ws, ref: str):
        sheet = f"'{ws.title}'" if not ws.title.replace("_", "").isalnum() else ws.title
        parts = ref.split(":")
        abs_ref = ":".join("$" + "".join(c for c in p if c.isalpha()) + "$" + "".join(c for c in p if c.isdigit())
                           for p in parts)
        self.wb.defined_names[name] = DefinedName(name, attr_text=f"{sheet}!{abs_ref}")


def put(ws, ref, value, font=F_BASE, fmt=None, fill=None, border=True, align=None):
    c = ws[ref]
    c.value = value
    c.font = font
    if fmt:
        c.number_format = fmt
    if fill:
        c.fill = fill
    if border:
        c.border = BOX
    if align:
        c.alignment = align
    return c


def inp(ws, ref, value, fmt=None):
    return put(ws, ref, value, F_INPUT, fmt, FILL_INPUT)


def static(ws, ref, value, fmt=None, note="Static value from the Python calculator (python -m calculator)."):
    c = put(ws, ref, value, F_STATIC, fmt, FILL_STATIC)
    c.comment = Comment(note, "build_par")
    return c


def lit(v) -> str:
    """A value as an Excel formula literal."""
    if isinstance(v, str):
        return '"' + v.replace('"', '""') + '"'
    return repr(float(v)).upper()


def chs(vals) -> str:
    """Formula expression picking the selected version's value (a plain literal if all agree)."""
    if all(v == vals[0] for v in vals):
        return lit(vals[0])
    return "CHOOSE(VerIdx," + ",".join(lit(v) for v in vals) + ")"


def vstatic(ws, ref, vals, fmt=None, note="Static value from the Python calculator (python -m calculator), "
                                          "per RTP version."):
    """A static value that depends on the RTP version: CHOOSE(VerIdx, v96, v94, v92)."""
    if all(v == vals[0] for v in vals):
        return static(ws, ref, vals[0], fmt, note)
    return static(ws, ref, "=" + chs(vals), fmt, note)


def header(ws, row, start_col, labels, height=None):
    for j, lab in enumerate(labels):
        c = put(ws, f"{col(start_col + j)}{row}", lab, F_HDR, fill=FILL_HDR, align=Alignment(
            horizontal="center", vertical="center", wrap_text=True))
    if height:
        ws.row_dimensions[row].height = height


def title(ws, text, sub=None):
    ws["A1"].value, ws["A1"].font = text, F_TITLE
    ws.row_dimensions[1].height = 24
    if sub:
        ws["A2"].value, ws["A2"].font = sub, F_SUB


def section(ws, ref, text):
    ws[ref].value, ws[ref].font = text, F_SEC


def note(ws, ref, text):
    ws[ref].value, ws[ref].font = text, F_SUB


def sq(ws) -> str:
    """Sheet name as used in a reference."""
    return f"'{ws.title}'" if any(ch in ws.title for ch in " &-") else ws.title


# ------------------------------------------------------------------ static inputs
def no_win_by_k123(cfg, mode: str) -> list[float]:
    """P(no ways win on reels 1-3, scatters on reels 1-3 = j), j = 0..3: exact enumeration."""
    strips = cfg.strips[mode]
    out = np.zeros(4)
    for r, wr, wtot in _reveals(cfg):
        S = [reel_states(cfg, s, r) for s in strips[:3]]
        anyw = ((S[0].c[:, None, None, :] > 0) & (S[1].c[None, :, None, :] > 0)
                & (S[2].c[None, None, :, :] > 0)).any(-1)
        sc = S[0].scat[:, None, None] + S[1].scat[None, :, None] + S[2].scat[None, None, :]
        w = (S[0].w[:, None, None] * S[1].w[None, :, None] * S[2].w[None, None, :]).astype(float)
        w /= w.sum()
        out += wr / wtot * np.bincount(sc[~anyw], weights=w[~anyw], minlength=4)[:4]
    return out.tolist()


# ------------------------------------------------------------------ build
def build(cfgs: dict, reps: dict, sims: dict) -> Book:
    """cfgs, reps, sims: per RTP version (default first), as returned by load_versions()."""
    B = Book()
    vers = list(cfgs)
    cfg, rep = cfgs[vers[0]], reps[vers[0]]
    R = [reps[v] for v in vers]
    S = [sims.get(v) for v in vers]
    vlab = [f"RTP {v}%" for v in vers]
    nv = len(vers)
    raw = cfg.raw
    names = [cfg.symbols[s] for s in cfg.pay_symbols]
    all_syms = list(cfg.symbols)
    n_pay = len(names)
    modes = [("base", "Base game", 1), ("free_spins", "Free spins", None)]
    Lmax = max(len(s) for m, _, _ in modes for s in cfg.strips[m])

    # ============================================================ Summary (filled last)
    summ = B.sheet("Summary", {"A": 44, "B": 16, "C": 16, "D": 13, "E": 16, "F": 9, "G": 60}, NAVY)

    # ============================================================ Inputs
    ws = B.sheet("Inputs", {"A": 30, "B": 12, "C": 12, "D": 12, "E": 12, "F": 14, "G": 14, "H": 70}, GOLD)
    title(ws, "Inputs", "Edit the blue cells on yellow; everything else in the workbook recalculates.")
    put(ws, "A3", "Editable input", F_INPUT, fill=FILL_INPUT)
    put(ws, "B3", "Formula", F_BASE)
    put(ws, "C3", "Static (Python)", F_STATIC, fill=FILL_STATIC)
    put(ws, "D3", "Link", F_LINK)
    put(ws, "F3", "RTP version (operator setting)", F_BOLD, border=False)
    inp(ws, "G3", vlab[0])
    ws["G3"].alignment = CENTER
    dv = DataValidation(type="list", formula1="VerLabels", allow_blank=False, showDropDown=False)
    dv.error, dv.errorTitle = "Choose one of the RTP versions listed on the Versions sheet.", "RTP version"
    ws.add_data_validation(dv)
    dv.add("G3")
    put(ws, "H3", "=MATCH(G3,VerLabels,0)", F_BOLD, "0", border=False)
    ws["H3"].number_format = '"version "0'
    B.name("Version", ws, "G3")
    B.name("VerIdx", ws, "H3")

    section(ws, "A5", "Paytable (pays per way, multiples of the total bet)")
    header(ws, 6, 1, ["Symbol", "Tier", "3 of a kind", "4 of a kind", "5 of a kind", "Box reveal weight",
                      "Box reveal prob."])
    r0 = 7
    for i, s in enumerate(names):
        r = r0 + i
        put(ws, f"A{r}", s, F_BOLD)
        put(ws, f"B{r}", raw["symbols"][s].get("tier", ""))
        for j, p in enumerate(raw["paytable"][s]):
            inp(ws, f"{col(3 + j)}{r}", p / 10, "0.0")
        inp(ws, f"F{r}", raw["box_reveal"]["weights"][s])
        put(ws, f"G{r}", f"=F{r}/SUM($F${r0}:$F${r0 + n_pay - 1})", fmt="0.0000")
    r1 = r0 + n_pay - 1
    B.name("PaySym", ws, f"A{r0}:A{r1}")
    for j, k in enumerate((3, 4, 5)):
        B.name(f"Pay_{k}oak", ws, f"{col(3 + j)}{r0}:{col(3 + j)}{r1}")
    B.name("BoxP", ws, f"G{r0}:G{r1}")
    note(ws, f"H{r0}", "Source: config/schrodinger.json (paytable is stored in tenths of the bet).")
    note(ws, f"H{r0 + 1}", "BOX: every box on the grid opens to the same paying symbol, drawn with these weights.")

    rs = r1 + 3
    section(ws, f"A{rs}", "Scatter pays (anywhere, multiples of the total bet)")
    header(ws, rs + 1, 1, ["Scatters", "Pays"])
    for j, k in enumerate((3, 4, 5)):
        put(ws, f"A{rs + 2 + j}", k, align=CENTER)
        inp(ws, f"B{rs + 2 + j}", raw["scatter_pays_x_bet"][str(k)], "0")
        B.name(f"Scat_{k}", ws, f"B{rs + 2 + j}")

    rp = rs + 7
    section(ws, f"A{rp}", "Game parameters")
    header(ws, rp + 1, 1, ["Parameter", "Value"])
    b, nl, hw, hl = raw["bonus"], raw["bonus"]["nine_lives"], raw["bonus"]["hold_and_win"], raw["half_life"]
    params = [
        ("P_alive", "Bonus: P(cat alive) -> Nine Lives", b["p_alive"], "0.00", True, ""),
        ("NL_start", "Nine Lives: starting lives", nl["start_lives"], "0", True, "1 to max lives"),
        ("NL_max", "Nine Lives: max lives", nl["max_lives"], "0", False, "structural: regenerate to change"),
        ("FS_mult", "Nine Lives: win multiplier", nl["multiplier"], "0", True, ""),
        ("HW_start", "Hold & Win: starting coins", hw["start_coins"], "0", True, "1 to 14"),
        ("HW_respins", "Hold & Win: respins (reset on a new coin)", hw["respins"], "0", False,
         "structural: regenerate to change"),
        ("HW_cells", "Hold & Win: cells", cfg.hw_cells, "0", False, "structural (5 x 3 grid)"),
        ("HW_q", "Hold & Win: coin chance per empty cell per respin", hw["p_coin_per_cell"], "0.0000", True, ""),
        ("Grand", "Hold & Win: Grand (x bet, all cells filled)", hw["grand_x_bet"], "#,##0", True, ""),
        ("MaxWin", "Max win per round (x bet)", raw["max_win_x_bet"], "#,##0", True,
         "affects only the static cap correction"),
        ("BuyTarget", "Bonus Buy target RTP", "=CHOOSE(VerIdx," + ",".join(
            f"Versions!{col(2 + j)}$6" for j in range(nv)) + ")", PCT2, "link", "the selected version's target "
         "(edit on Versions)"),
        ("Meter_N", "Geiger meter: clicks to fill", raw["meter"]["clicks_to_fill"], "0", True, ""),
        ("HL_base", "Half-Life: base prize (x average stored bet)", hl["base_prize_x_avg_bet"], "0", True, ""),
        ("HL_tau", "Half-Life: half-life (seconds)", hl["half_life_seconds"], "0.0", True, "display only"),
        ("HL_cap", "Half-Life: cap (half-lives; prize cap = 2^cap)", hl["cap_half_lives"], "0", True, ""),
    ]
    for j, (nm, lab, v, fmt, editable, nt) in enumerate(params):
        r = rp + 2 + j
        put(ws, f"A{r}", lab)
        if editable == "link":
            put(ws, f"B{r}", v, F_LINK, fmt)
        elif editable:
            inp(ws, f"B{r}", v, fmt)
        else:
            put(ws, f"B{r}", v, F_STATIC, fmt, FILL_STATIC)
        if nt:
            note(ws, f"C{r}", nt)
        B.name(nm, ws, f"B{r}")

    rc = rp + 3 + len(params)
    section(ws, f"A{rc}", "Hold & Win coin values")
    header(ws, rc + 1, 1, ["Value (x bet)", "Weight", "Probability"])
    coins = hw["coin_value_weights_x_bet"]
    for j, (v, w) in enumerate(coins.items()):
        r = rc + 2 + j
        inp(ws, f"A{r}", int(v), "0")
        inp(ws, f"B{r}", w, "0")
        put(ws, f"C{r}", f"=B{r}/SUM($B${rc + 2}:$B${rc + 1 + len(coins)})", fmt="0.0000")
    B.name("CoinV", ws, f"A{rc + 2}:A{rc + 1 + len(coins)}")
    B.name("CoinW", ws, f"B{rc + 2}:B{rc + 1 + len(coins)}")

    rj = rc + 3 + len(coins)
    section(ws, f"A{rj}", "Progressive jackpots (must drop by; shared by all players)")
    header(ws, rj + 1, 1, ["Tier", "Seed (€)", "Cap (€)", "Contribution"])
    tiers = [k for k in raw["jackpots"] if not k.startswith("_")]
    for j, t in enumerate(tiers):
        r = rj + 2 + j
        put(ws, f"A{r}", t, F_BOLD)
        inp(ws, f"B{r}", raw["jackpots"][t]["seed_eur"], EUR)
        inp(ws, f"C{r}", raw["jackpots"][t]["cap_eur"], EUR)
        inp(ws, f"D{r}", raw["jackpots"][t]["contribution"], "0.000%")
    jr0, jr1 = rj + 2, rj + 1 + len(tiers)
    for nm, c in (("JP_tier", "A"), ("JP_seed", "B"), ("JP_cap", "C"), ("JP_c", "D")):
        B.name(nm, ws, f"{c}{jr0}:{c}{jr1}")

    rb = jr1 + 3
    section(ws, f"A{rb}", "Bets offered (€)")
    for j, v in enumerate(raw["bets_eur"]):
        inp(ws, f"{col(1 + j)}{rb + 1}", v, EUR)
    bets_ref = (rb + 1, len(raw["bets_eur"]))
    inputs_ws = ws

    # ============================================================ Versions (filled at the end)
    vers_ws = B.sheet("Versions", {"A": 46, **{col(2 + j): 14 for j in range(nv)}, col(2 + nv): 16,
                                   col(3 + nv): 4}, GOLD)

    # ============================================================ Base strips, one block per version
    bs_ws = ws = B.sheet("Base strips", {c: 9 for c in (col(k) for k in range(1, 6 * nv))}, GOLD)
    title(ws, "Base-game reel strips of every RTP version", "Editable. The Reels sheet shows the version chosen on "
          "Inputs (RTP version). Versions differ only in paying symbols: keep SCAT, CLICK, BOX and WILD where "
          "they are.")
    bs_cols = []
    for j, v in enumerate(vers):
        cols = [col(1 + 6 * j + i) for i in range(5)]
        bs_cols.append(cols)
        put(ws, f"{cols[0]}3", vlab[j], F_BOLD, border=False)
        header(ws, 4, 1 + 6 * j, [f"Reel {i + 1}" for i in range(5)])
        if j:
            ws.column_dimensions[col(6 * j)].width = 3
        for i, strip in enumerate(cfgs[v].strips["base"]):
            for p, sid in enumerate(strip):
                inp(ws, f"{cols[i]}{5 + p}", cfgs[v].symbols[int(sid)])
    for v in vers[1:]:
        if [len(s) for s in cfgs[v].strips["base"]] != [len(s) for s in cfg.strips["base"]]:
            raise SystemExit(f"version {v}: base reel lengths differ from the default version")
    ws.freeze_panes = "A5"

    # ============================================================ Reels
    ws = B.sheet("Reels", {c: 10 for c in "ABCDEFGHIJKLMNOPQRSTUVWX"}, GOLD)
    title(ws, "Reel strips", "Free spins: editable. Base game (green): the selected RTP version's strips, from the "
                            "Base strips sheet. Lengths are fixed (regenerate to change).")
    ws.column_dimensions["F"].width = 3
    ws.column_dimensions["L"].width = 3
    put(ws, "A3", '="BASE GAME ("&Version&")"', F_BOLD, border=False)
    put(ws, "G3", "FREE SPINS (Nine Lives)", F_BOLD, border=False)
    strip_cols = {"base": "ABCDE", "free_spins": "GHIJK"}
    for mode, cols in strip_cols.items():
        header(ws, 4, ord(cols[0]) - 64, [f"Reel {i + 1}" for i in range(5)])
        for i, strip in enumerate(cfg.strips[mode]):
            for p, sid in enumerate(strip):
                if mode == "base":
                    refs = ",".join(f"'Base strips'!{bs_cols[j][i]}{5 + p}" for j in range(nv))
                    put(ws, f"{cols[i]}{5 + p}", f"=CHOOSE(VerIdx,{refs})", F_LINK)
                else:
                    inp(ws, f"{cols[i]}{5 + p}", cfg.symbols[int(sid)])
    srow0, srow1 = 5, 4 + Lmax
    # symbol counts
    put(ws, "M3", "SYMBOL COUNTS", F_BOLD, border=False)
    header(ws, 4, 13, ["Symbol"] + [f"B{i + 1}" for i in range(5)] + ["", ] + [f"F{i + 1}" for i in range(5)])
    for j, s in enumerate(all_syms):
        r = 5 + j
        put(ws, f"M{r}", s, F_BOLD)
        for i in range(5):
            put(ws, f"{col(14 + i)}{r}", f"=COUNTIF({strip_cols['base'][i]}${srow0}:{strip_cols['base'][i]}${srow1},$M{r})")
            put(ws, f"{col(20 + i)}{r}",
                f"=COUNTIF({strip_cols['free_spins'][i]}${srow0}:{strip_cols['free_spins'][i]}${srow1},$M{r})")
    rlen = 5 + len(all_syms)
    put(ws, f"M{rlen}", "Length", F_BOLD)
    for i in range(5):
        for off, mode in ((14, "base"), (20, "free_spins")):
            c = strip_cols[mode][i]
            put(ws, f"{col(off + i)}{rlen}", f"=COUNTA({c}${srow0}:{c}${srow1})", F_BOLD)
    ws.column_dimensions["S"].width = 3
    count_row = {s: 5 + j for j, s in enumerate(all_syms)}
    count_col = {"base": [col(14 + i) for i in range(5)], "free_spins": [col(20 + i) for i in range(5)]}
    reels_ws = ws

    # snapshot for the stale check
    snap = B.sheet("_strips_snapshot")
    snap.sheet_state = "hidden"
    for j, v in enumerate(vers):
        for i, strip in enumerate(cfgs[v].strips["base"]):
            for p, sid in enumerate(strip):
                snap[f"{bs_cols[j][i]}{5 + p}"] = cfgs[v].symbols[int(sid)]
    bs_last = bs_cols[-1][-1]
    fs_snap = [col(6 * nv + 1 + i) for i in range(5)]
    for i, strip in enumerate(cfg.strips["free_spins"]):
        for p, sid in enumerate(strip):
            snap[f"{fs_snap[i]}{5 + p}"] = cfg.symbols[int(sid)]
    stale = (f"(SUMPRODUCT(--('Base strips'!$A${srow0}:${bs_last}${srow1}<>_strips_snapshot!$A${srow0}:"
             f"${bs_last}${srow1}))+SUMPRODUCT(--(Reels!$G${srow0}:$K${srow1}<>_strips_snapshot!${fs_snap[0]}"
             f"${srow0}:${fs_snap[-1]}${srow1})))")

    # ============================================================ Windows
    ws = B.sheet("Windows", {"A": 7}, "888888")
    title(ws, "Reel windows", "The 3 symbols visible at each stop (top, middle, bottom), wrapping around the strip.")
    put(ws, "A4", "Stop", F_HDR, fill=FILL_HDR)
    win_cols: dict[str, list[tuple[str, str, str]]] = {}
    len_ref: dict[str, list[str]] = {}
    for m_i, (mode, label, _) in enumerate(modes):
        c0 = 2 + m_i * 16
        put(ws, f"{col(c0)}3", label.upper(), F_BOLD, border=False)
        win_cols[mode], len_ref[mode] = [], []
        for i in range(5):
            cs = [col(c0 + 3 * i + k) for k in range(3)]
            win_cols[mode].append(tuple(cs))
            src = strip_cols[mode][i]
            Lc = f"Windows!${cs[0]}$2"
            len_ref[mode].append(Lc)
            put(ws, f"{cs[0]}2", f"=COUNTA(Reels!{src}${srow0}:{src}${srow1})", F_BOLD, fmt='"L = "0')
            for k in range(3):
                put(ws, f"{cs[k]}4", f"R{i + 1}" + "tmb"[k], F_HDR, fill=FILL_HDR)
                ws.column_dimensions[cs[k]].width = 8
            for p in range(Lmax):
                r = 5 + p
                for k in range(3):
                    ws[f"{cs[k]}{r}"] = (f"=IF($A{r}<=${cs[0]}$2,INDEX(Reels!{src}${srow0}:{src}${srow1},"
                                         f"MOD($A{r}-1+{k},${cs[0]}$2)+1),\"\")")
                    ws[f"{cs[k]}{r}"].font = F_BASE
    for p in range(Lmax):
        put(ws, f"A{5 + p}", p + 1, F_BOLD)
    wrow0, wrow1 = 5, 4 + Lmax
    idx = f"Windows!$A${wrow0}:$A${wrow1}"
    ws.freeze_panes = "B5"

    def wrng(mode, i, k):
        c = win_cols[mode][i][k]
        return f"Windows!${c}${wrow0}:${c}${wrow1}"

    # ============================================================ Base game / Free spins
    spin_ev, trig, hit_name = {}, {}, {}
    fs_nowin = no_win_by_k123(cfg, "free_spins")   # free-spin strips are shared by all versions
    static_nowin = {"base": [no_win_by_k123(cfgs[v], "base") for v in vers], "free_spins": [fs_nowin] * nv}
    for mode, label, mult in modes:
        ws = B.sheet(label, {"A": 30, **{col(c): 12 for c in range(2, 14)}}, NAVY)
        pre = "B" if mode == "base" else "F"
        mult_ref = "1" if mult == 1 else "FS_mult"
        title(ws, f"{label}: one spin, exact", "243 ways, left to right; wilds substitute on reels 2-5; "
              "every BOX opens to the same symbol." + ("" if mode == "base" else " All wins x FS_mult."))
        cnt = lambda s, i: f"Reels!${count_col[mode][i]}${count_row[s]}"  # noqa: E731
        Ls = len_ref[mode]

        # --- expected counts
        r = 4
        section(ws, f"A{r}", "1. Expected count of a symbol in the window: E[c_i(s)] = 3 (n_s + n_WILD [+ n_BOX]) / L_i")
        note(ws, f"A{r + 1}", "Left: the box opened to s (BOX counts as s).  Right: the box opened to another symbol.")
        header(ws, r + 2, 1, ["Symbol"] + [f"Reel {i + 1}" for i in range(5)] + [""] +
               [f"Reel {i + 1}" for i in range(5)])
        ec = {}
        for j, s in enumerate(names):
            rr = r + 3 + j
            put(ws, f"A{rr}", s, F_BOLD)
            for i in range(5):
                put(ws, f"{col(2 + i)}{rr}", f"=3*({cnt(s, i)}+{cnt('WILD', i)}+{cnt('BOX', i)})/{Ls[i]}", fmt=NUM)
                put(ws, f"{col(8 + i)}{rr}", f"=3*({cnt(s, i)}+{cnt('WILD', i)})/{Ls[i]}", fmt=NUM)
            ec[s] = rr
        # --- P(c = 0)
        r = r + 4 + n_pay
        section(ws, f"A{r}", "2. Chance the symbol is absent from the window: P(c_i(s) = 0)")
        note(ws, f"A{r + 1}", "Counted over the stops on the Windows sheet (depends on the arrangement, "
                              "unlike the expected count).")
        header(ws, r + 2, 1, ["Symbol"] + [f"Reel {i + 1}" for i in range(5)] + [""] +
               [f"Reel {i + 1}" for i in range(5)])
        p0 = {}
        for j, s in enumerate(names):
            rr = r + 3 + j
            put(ws, f"A{rr}", s, F_BOLD)
            for i in range(5):
                terms = "*".join(f"({wrng(mode, i, k)}<>\"{s}\")*({wrng(mode, i, k)}<>\"WILD\")" for k in range(3))
                boxt = "*".join(f"({wrng(mode, i, k)}<>\"BOX\")" for k in range(3))
                put(ws, f"{col(2 + i)}{rr}", f"=SUMPRODUCT({terms}*{boxt}*({idx}<={Ls[i]}))/{Ls[i]}", fmt=NUM)
                put(ws, f"{col(8 + i)}{rr}", f"=SUMPRODUCT({terms}*({idx}<={Ls[i]}))/{Ls[i]}", fmt=NUM)
            p0[s] = rr
        # --- ways EV
        r = r + 4 + n_pay
        section(ws, f"A{r}", "3. Expected ways win per spin (x bet): "
                             "pay(s,k) x prod_{i<=k} E[c_i] x P(c_{k+1} = 0), mixed over the box reveal")
        header(ws, r + 1, 1, ["Symbol", "3 of a kind", "4 of a kind", "5 of a kind", "Total", "Share of ways"])
        ways_rows = []
        for j, s in enumerate(names):
            rr = r + 2 + j
            put(ws, f"A{rr}", s, F_BOLD)
            for kk, k in enumerate((3, 4, 5)):
                def term(c0):
                    prod = "*".join(f"{col(c0 + i)}{ec[s]}" for i in range(k))
                    tail = f"*{col(c0 + k)}{p0[s]}" if k < 5 else ""
                    return prod + tail
                pay = f"INDEX(Pay_{k}oak,{j + 1})"
                bp = f"INDEX(BoxP,{j + 1})"
                put(ws, f"{col(2 + kk)}{rr}",
                    f"={mult_ref}*{pay}*({bp}*{term(2)}+(1-{bp})*{term(8)})", fmt=NUM)
            put(ws, f"E{rr}", f"=SUM(B{rr}:D{rr})", F_BOLD, NUM)
            ways_rows.append(rr)
        rt = r + 2 + n_pay
        put(ws, f"A{rt}", "Total ways", F_BOLD)
        for c in "BCDE":
            put(ws, f"{c}{rt}", f"=SUM({c}{ways_rows[0]}:{c}{ways_rows[-1]})", F_BOLD, NUM, FILL_KEY)
        for rr in ways_rows:
            put(ws, f"F{rr}", f"=E{rr}/$E${rt}", fmt=PCT2)
        B.name(f"{pre}_ways", ws, f"E{rt}")

        # --- scatters
        r = rt + 3
        section(ws, f"A{r}", "4. Scatters: K = number of scatters on screen (one reel shows at most one)")
        put(ws, f"A{r + 1}", "P(scatter visible on reel i)")
        put(ws, f"A{r + 2}", "Windows with 2+ scatters (must be 0)")
        for i in range(5):
            any_s = "+".join(f"({wrng(mode, i, k)}=\"SCAT\")" for k in range(3))
            put(ws, f"{col(2 + i)}{r + 1}", f"=SUMPRODUCT((({any_s})>0)*({idx}<={Ls[i]}))/{Ls[i]}", fmt=NUM)
            put(ws, f"{col(2 + i)}{r + 2}", f"=SUMPRODUCT((({any_s})>1)*1)", fmt="0")
        qrow = r + 1
        header(ws, r + 4, 1, ["P(K = k) after reel", "Reel 1", "Reel 2", "Reel 3", "Reel 4", "Reel 5", "",
                              "Reels 4-5 only"])
        for k in range(6):
            rr = r + 5 + k
            put(ws, f"A{rr}", f"k = {k}", F_BOLD)
            for i in range(5):
                c, q = col(2 + i), f"{col(2 + i)}${qrow}"
                if i == 0:
                    f = f"=1-{q}" if k == 0 else (f"={q}" if k == 1 else "=0")
                else:
                    prev = col(1 + i)
                    f = f"={prev}{rr}*(1-{q})" + (f"+{prev}{rr - 1}*{q}" if k > 0 else "")
                put(ws, f"{c}{rr}", f, fmt=PROB)
            # reels 4-5 only
            q4, q5 = f"E${qrow}", f"F${qrow}"
            f45 = {0: f"=(1-{q4})*(1-{q5})", 1: f"={q4}*(1-{q5})+(1-{q4})*{q5}", 2: f"={q4}*{q5}"}.get(k, "=0")
            put(ws, f"H{rr}", f45, fmt=PROB)
        kr = r + 5                         # row of k = 0
        rr = kr + 7
        put(ws, f"A{rr}", "Scatter pays per spin (x bet)", F_BOLD)
        put(ws, f"B{rr}", f"={mult_ref}*(F{kr + 3}*Scat_3+F{kr + 4}*Scat_4+F{kr + 5}*Scat_5)", F_BOLD, NUM, FILL_KEY)
        B.name(f"{pre}_scat", ws, f"B{rr}")
        put(ws, f"A{rr + 1}", "P(3+ scatters)", F_BOLD)
        put(ws, f"B{rr + 1}", f"=SUM(F{kr + 3}:F{kr + 5})", F_BOLD, PROB, FILL_KEY)
        put(ws, f"C{rr + 1}", f'=IF(B{rr + 1}>0,1/B{rr + 1},"never")', fmt=ONEIN)
        B.name(f"{pre}_trig", ws, f"B{rr + 1}")
        B.name(f"{pre}_K", ws, f"F{kr}:F{kr + 5}")

        # --- no-win (static enumeration on reels 1-3) and hit frequency
        r = rr + 4
        section(ws, f"A{r}", "5. Chance a spin pays nothing")
        note(ws, f"A{r + 1}", "No ways win depends on all symbols of reels 1-3 jointly: exact enumeration of "
                              f"{' x '.join(str(len(s)) for s in cfg.strips[mode][:3])} stops x 8 reveals in Python "
                              "(grey). Reels 4-5 enter through their scatters, live.")
        header(ws, r + 2, 1, ["Scatters on reels 1-3 (j)", "P(no ways win, j)"])
        for j in range(4):
            put(ws, f"A{r + 3 + j}", j, align=CENTER)
            vstatic(ws, f"B{r + 3 + j}", [nw[j] for nw in static_nowin[mode]], PROB,
                    "Static: exact enumeration of reels 1-3 (tools/build_par.py, no_win_by_k123), per RTP "
                    "version. Depends only on the strips, not on the pays.")
        a0 = r + 3
        put(ws, f"D{r + 2}", "Strips edited since generation?", F_BOLD)
        put(ws, f"D{r + 3}", f'=IF({stale}=0,"no: static values valid","YES: rerun tools/build_par.py")')
        header(ws, r + 2, 6, ["Total scatters k", "P(no win, K = k)"])
        for k in range(3):
            terms = "+".join(f"B{a0 + j}*H{kr + k - j}" for j in range(0, min(k, 3) + 1))
            put(ws, f"F{r + 3 + k}", k, align=CENTER)
            put(ws, f"G{r + 3 + k}", f"={terms}", fmt=PROB)
        put(ws, f"F{r + 6}", "Hit frequency", F_BOLD)
        put(ws, f"G{r + 6}", f"=1-SUM(G{r + 3}:G{r + 5})", F_BOLD, PROB, FILL_KEY)
        B.name(f"{pre}_hit", ws, f"G{r + 6}")
        B.name(f"{pre}_nowin", ws, f"G{r + 3}:G{r + 5}")

        r = r + 9
        put(ws, f"A{r}", "Expected win per spin (x bet)", F_BOLD)
        put(ws, f"B{r}", f"={pre}_ways+{pre}_scat", F_BOLD, NUM, FILL_KEY)
        B.name(f"{pre}_ev", ws, f"B{r}")
        if mode == "base":
            put(ws, f"A{r + 1}", "Expected Geiger clicks per spin", F_BOLD)
            put(ws, f"B{r + 1}", "=" + "+".join(f"3*{cnt('CLICK', i)}/{Ls[i]}" for i in range(5)), F_BOLD, NUM,
                FILL_KEY)
            B.name("Clicks", ws, f"B{r + 1}")
        ws.freeze_panes = "B4"

    # ============================================================ Nine Lives
    ws = B.sheet("Nine Lives", {"A": 26, **{col(c): 10 for c in range(2, 14)}}, NAVY)
    title(ws, "Nine Lives: an absorbing random walk", "Lives change per free spin: +1 per scatter, -1 if the spin "
          "pays nothing; capped at the max; ends at 0.")
    section(ws, "A4", "1. Change in lives per spin, D = K - [spin pays nothing]")
    header(ws, 5, 1, ["D", "P(D)"])
    for j, d in enumerate(range(-1, 6)):
        rr = 6 + j
        put(ws, f"A{rr}", d, align=CENTER)
        pk = f"INDEX(F_K,{d + 1})" if d >= 0 else "0"
        nw_d = f"-INDEX(F_nowin,{d + 1})" if 0 <= d <= 2 else ""
        nw_d1 = f"+INDEX(F_nowin,{d + 2})" if 0 <= d + 1 <= 2 else ""
        put(ws, f"B{rr}", f"={pk}{nw_d}{nw_d1}", fmt=PROB)
    put(ws, "A13", "Sum (must be 1)")
    put(ws, "B13", "=SUM(B6:B12)", fmt=PROB)
    put(ws, "A14", "Drift E[D] per spin", F_BOLD)
    put(ws, "B14", "=SUMPRODUCT(A6:A12,B6:B12)", F_BOLD, NUM)
    put(ws, "A15", "P(free spin pays)", F_BOLD)
    put(ws, "B15", "=1-SUM(F_nowin)", F_BOLD, NUM)
    B.name("NL_drift", ws, "B14")
    B.name("NL_ppay", ws, "B15")

    Lm = cfg.nl_max_lives
    section(ws, "D4", f"2. Transition matrix Q between live states 1..{Lm} (row: from, column: to)")
    qr0, qc0 = 6, 5
    for l in range(1, Lm + 1):
        put(ws, f"{col(qc0 - 1)}{qr0 + l - 1}", l, F_HDR, fill=FILL_HDR, align=CENTER)
        put(ws, f"{col(qc0 + l - 1)}{qr0 - 1}", l, F_HDR, fill=FILL_HDR, align=CENTER)
        for m in range(1, Lm + 1):
            d = m - l
            if m < Lm:
                f = f"=B{6 + d + 1}" if -1 <= d <= 5 else "=0"
            else:
                lo = max(d, -1)
                f = f"=SUM(B{6 + lo + 1}:B12)" if lo <= 5 else "=0"
            put(ws, f"{col(qc0 + m - 1)}{qr0 + l - 1}", f, fmt="0.0000")
    qref = f"{col(qc0)}{qr0}:{col(qc0 + Lm - 1)}{qr0 + Lm - 1}"
    ir0 = qr0 + Lm + 2
    section(ws, f"D{ir0 - 1}", "3. I - Q")
    for l in range(Lm):
        for m in range(Lm):
            put(ws, f"{col(qc0 + m)}{ir0 + l}",
                f"={int(l == m)}-{col(qc0 + m)}{qr0 + l}", fmt="0.0000")
    iref = f"{col(qc0)}{ir0}:{col(qc0 + Lm - 1)}{ir0 + Lm - 1}"
    nr0 = ir0 + Lm + 2
    section(ws, f"D{nr0 - 1}", "4. Fundamental matrix N = (I - Q)^-1: expected visits to each state")
    nref = f"{col(qc0)}{nr0}:{col(qc0 + Lm - 1)}{nr0 + Lm - 1}"
    ws[f"{col(qc0)}{nr0}"] = ArrayFormula(nref, f"=MINVERSE({iref})")
    for l in range(Lm):
        put(ws, f"{col(qc0 - 1)}{nr0 + l}", l + 1, F_HDR, fill=FILL_HDR, align=CENTER)
        for m in range(Lm):
            c = ws[f"{col(qc0 + m)}{nr0 + l}"]
            c.number_format, c.font, c.border = "0.000", F_BASE, BOX
        put(ws, f"{col(qc0 + Lm)}{nr0 + l}", f"=SUM({col(qc0)}{nr0 + l}:{col(qc0 + Lm - 1)}{nr0 + l})", F_BOLD,
            "0.0000")
    put(ws, f"{col(qc0 + Lm)}{nr0 - 1}", "E[spins]", F_HDR, fill=FILL_HDR)
    es_ref = f"{col(qc0 + Lm)}{nr0}:{col(qc0 + Lm)}{nr0 + Lm - 1}"

    put(ws, "A18", "Expected free spins", F_BOLD)
    put(ws, "B18", f"=INDEX({es_ref},NL_start)", F_BOLD, NUM, FILL_KEY)
    put(ws, "A19", "Win per free spin (x bet)", F_BOLD)
    put(ws, "B19", "=F_ev", F_LINK, NUM)
    put(ws, "A20", "Expected Nine Lives win (x bet)", F_BOLD)
    put(ws, "B20", "=B18*B19", F_BOLD, NUM, FILL_KEY)
    note(ws, "A21", "Wald's identity: E[sum of N wins] = E[N] x E[win],")
    note(ws, "A22", "because N is a stopping time of i.i.d. spins.")
    note(ws, "A23", "Before the max-win cap (see Summary).")
    B.name("NL_spins", ws, "B18")
    B.name("NL_ev", ws, "B20")

    # ============================================================ Hold & Win
    ws = B.sheet("Hold & Win", {"A": 30, **{col(c): 13 for c in range(2, 10)}}, NAVY)
    title(ws, "Hold & Win: a finite Markov chain", "State (coins on the grid f, respins left r). "
          "Each respin every empty cell gets a coin with chance q; a new coin resets r.")
    put(ws, "A4", "Mean coin value (x bet)", F_BOLD)
    put(ws, "B4", "=SUMPRODUCT(CoinV,CoinW)/SUM(CoinW)", F_BOLD, NUM)
    B.name("HW_mu", ws, "B4")
    section(ws, "A6", "Expected visits to each state, starting at (HW_start, 3). "
                      "Visits(f, 3) = [f = start] + sum_{f'<f} visits(f', r>=1) x Binom(15-f', q)(f-f')")
    header(ws, 7, 1, ["Coins f", "r = 3", "r = 2", "r = 1", "End (r = 0)", "P(final = f)", "f x P"])
    if cfg.hw_respins != 3:
        raise SystemExit("the Hold & Win sheet is laid out for 3 respins")
    n_cells = cfg.hw_cells
    h0 = 8
    for f in range(1, n_cells + 1):
        rr = h0 + f - 1
        put(ws, f"A{rr}", f, F_BOLD, align=CENTER)
        terms = [f"(B{h0 + g - 1}+C{h0 + g - 1}+D{h0 + g - 1})*COMBIN({n_cells - g},{f - g})*HW_q^{f - g}"
                 f"*(1-HW_q)^{n_cells - f}" for g in range(1, f)]
        put(ws, f"B{rr}", f"=IF(A{rr}=HW_start,1,0)" + "".join("+" + t for t in terms), fmt=PROB)
        if f < n_cells:
            stay = f"(1-HW_q)^{n_cells - f}"
            put(ws, f"C{rr}", f"=B{rr}*{stay}", fmt=PROB)
            put(ws, f"D{rr}", f"=C{rr}*{stay}", fmt=PROB)
            put(ws, f"E{rr}", f"=D{rr}*{stay}", fmt=PROB)
            put(ws, f"F{rr}", f"=E{rr}", fmt=PROB)
        else:
            for c in "CDE":
                put(ws, f"{c}{rr}", 0, fmt=PROB)
            put(ws, f"F{rr}", f"=B{rr}", fmt=PROB)
        put(ws, f"G{rr}", f"=A{rr}*F{rr}", fmt=NUM)
    hl_ = h0 + n_cells - 1
    r = hl_ + 2
    rows = [
        ("Sum of P(final) (must be 1)", f"=SUM(F{h0}:F{hl_})", PROB, None),
        ("Expected respins", f"=SUM(B{h0}:D{hl_ - 1})", NUM, "HW_respins_e"),
        ("Expected final coins", f"=SUM(G{h0}:G{hl_})", NUM, "HW_coins"),
        ("P(Grand: all cells filled)", f"=F{hl_}", PROB, "HW_pgrand"),
        ("Grand odds", f"=1/F{hl_}", ONEIN, None),
        ("Expected Hold & Win win (x bet)", "=HW_coins*HW_mu+HW_pgrand*Grand", NUM, "HW_ev"),
    ]
    for j, (lab, f, fmt, nm) in enumerate(rows):
        put(ws, f"A{r + j}", lab, F_BOLD)
        put(ws, f"B{r + j}", f, F_BOLD, fmt, FILL_KEY if nm in ("HW_ev", "HW_pgrand") else None)
        if nm:
            B.name(nm, ws, f"B{r + j}")
    note(ws, f"A{r + len(rows)}", "Coin values are independent of the chain: E[win] = E[coins] x E[value] "
                                  "+ P(Grand) x Grand (before the max-win cap).")

    # ============================================================ Jackpots
    ws = B.sheet("Jackpots", {"A": 34, **{col(c): 14 for c in range(2, 12)}}, NAVY)
    title(ws, "Progressive jackpots: a renewal process", "Must drop by: hidden threshold T ~ Uniform[seed, cap]; "
          "each spin adds c x bet; the spin that crosses T wins the pot.")
    header(ws, 4, 1, ["Quantity"] + tiers + ["Total"])
    jrows = [
        ("RTP = c (S + C) / (C - S)", lambda t: f"=INDEX(JP_c,{t})*(INDEX(JP_seed,{t})+INDEX(JP_cap,{t}))"
                                                f"/(INDEX(JP_cap,{t})-INDEX(JP_seed,{t}))", PCT, True),
        ("Mean pot when won (€) = (S + C) / 2", lambda t: f"=(INDEX(JP_seed,{t})+INDEX(JP_cap,{t}))/2", EUR, False),
        ("€ staked between drops = (C - S) / (2c)", lambda t: f"=(INDEX(JP_cap,{t})-INDEX(JP_seed,{t}))"
                                                              f"/(2*INDEX(JP_c,{t}))", "#,##0", False),
        ("Operator funding per drop (€) = S", lambda t: f"=INDEX(JP_seed,{t})", EUR, False),
    ]
    for j, (lab, fn, fmt, tot) in enumerate(jrows):
        rr = 5 + j
        put(ws, f"A{rr}", lab, F_BOLD)
        for t in range(len(tiers)):
            put(ws, f"{col(2 + t)}{rr}", fn(t + 1), fmt=fmt)
        if tot:
            put(ws, f"{col(2 + len(tiers))}{rr}", f"=SUM(B{rr}:{col(1 + len(tiers))}{rr})", F_BOLD, fmt, FILL_KEY)
            B.name("JP_rtp", ws, f"{col(2 + len(tiers))}{rr}")
    r = 11
    section(ws, f"A{r}", "Mean spins between drops, by bet (a drop's chance is proportional to the bet)")
    header(ws, r + 1, 1, ["Bet (€)"] + tiers)
    for j in range(bets_ref[1]):
        rr = r + 2 + j
        put(ws, f"A{rr}", f"=Inputs!{col(1 + j)}{bets_ref[0]}", F_LINK, EUR)
        for t in range(len(tiers)):
            put(ws, f"{col(2 + t)}{rr}", f"={col(2 + t)}$7/A{rr}", fmt="#,##0")
    r = r + 3 + bets_ref[1]
    section(ws, f"A{r}", "What-if: RTP of the next spin given the current pot level J (state dependence)")
    header(ws, r + 1, 1, ["Tier", "Current level J (€)", "Instantaneous RTP = c J / (C - J)"])
    for t in range(len(tiers)):
        rr = r + 2 + t
        put(ws, f"A{rr}", tiers[t], F_BOLD)
        inp(ws, f"B{rr}", float(raw["jackpots"][tiers[t]]["seed_eur"]) * 1.5, EUR)
        put(ws, f"C{rr}", f"=INDEX(JP_c,{t + 1})*B{rr}/(INDEX(JP_cap,{t + 1})-B{rr})", fmt=PCT)
    note(ws, f"A{r + 3 + len(tiers)}", "Averaged over the stationary pot level this returns the long-run RTP above: "
                                       "players who join near the cap get more, but no strategy changes the average "
                                       "paid per € staked by everyone.")

    # ============================================================ Half-Life
    ws = B.sheet("Half-Life", {"A": 40, **{col(c): 14 for c in range(2, 9)}}, NAVY)
    title(ws, "Geiger meter and Half-Life: a martingale", "Each CLICK stores its bet; when the meter is full, "
          "Half-Life starts at base x (average stored bet). The prize doubles every half-life; the nucleus decays "
          "with the same half-life.")
    hrows = [
        ("Geiger clicks per base spin", "=Clicks", NUM),
        ("Meter fills per spin", "=Clicks/Meter_N", PROB),
        ("Spins per fill (mean)", "=Meter_N/Clicks", "#,##0.0"),
        ("Half-Life RTP = clicks x base / N", "=Clicks*HL_base/Meter_N", PCT),
        ("Prize cap (x base)", "=2^HL_cap", "#,##0"),
    ]
    for j, (lab, f, fmt) in enumerate(hrows):
        put(ws, f"A{4 + j}", lab, F_BOLD)
        put(ws, f"B{4 + j}", f, F_BOLD, fmt, FILL_KEY if j == 3 else None)
    B.name("HL_rtp", ws, "B7")
    section(ws, "A11", "Any collect strategy pays the same on average: Z_t = base x 2^(t/tau) x 1{nucleus intact} "
                       "is a martingale")
    header(ws, 12, 1, ["Collect at m x base", "Seconds", "P(reach m) = 1/m", "Expected prize (x base)",
                       "SD of prize (x base)"])
    for j in range(cfg.hl_cap_half_lives + 1):
        rr = 13 + j
        put(ws, f"A{rr}", f"=2^{j}", fmt="0")
        put(ws, f"B{rr}", f"={j}*HL_tau", fmt="0.0")
        put(ws, f"C{rr}", f"=1/A{rr}", fmt="0.0000")
        put(ws, f"D{rr}", f"=A{rr}*C{rr}", fmt="0.0000")
        put(ws, f"E{rr}", f"=SQRT(A{rr}-1)", fmt="0.00")
    note(ws, f"A{14 + cfg.hl_cap_half_lives}", "Strategy changes the variance (last column), never the mean: "
                                               "the RTP is independent of how players play. The cap makes every "
                                               "stopping time bounded, which optional stopping needs.")

    # ============================================================ Distribution (static)
    ws = B.sheet("Distribution", {"A": 26, "B": 16, "C": 16, "D": 4, "E": 14, "F": 18}, "888888")
    title(ws, "Win distribution of a base-game round (reels + bonus, capped)",
          "Static: needs the full distribution (FFT and exact enumeration in Python). Excludes jackpots "
          "and Half-Life, which are paid on top.")
    st = rep["stats"]
    stv = lambda k: [r_["stats"][k] for r_ in R]  # noqa: E731
    vol = [
        ("Standard deviation (x bet)", "sd_round_bets", NUM2),
        ("Volatility index (90%, 1.645 sd)", "volatility_index_90", NUM2),
        ("SD excluding wins of 1000x+ (felt volatility)", "sd_excluding_1000x_plus", NUM2),
        ("P(win of 1000x or more)", "p_1000x_plus", "0.000E+00"),
        ("Max win odds", "max_win_1_in", ONEIN),
        ("P(win below stake), not celebrated in GB", "p_win_below_stake", PCT2),
    ]
    for j, (lab, k, fmt) in enumerate(vol):
        put(ws, f"A{4 + j}", lab, F_BOLD)
        vstatic(ws, f"B{4 + j}", stv(k), fmt)
    r = 5 + len(vol)
    section(ws, f"A{r}", "Win buckets")
    header(ws, r + 1, 1, ["Win (x bet)", "Probability", "1 in"])
    if any([b_["range"] for b_ in r_["buckets"]] != [b_["range"] for b_ in rep["buckets"]] for r_ in R):
        raise SystemExit("win buckets differ between RTP versions")
    for j, bkt in enumerate(rep["buckets"]):
        rr = r + 2 + j
        put(ws, f"A{rr}", bkt["range"])
        vstatic(ws, f"B{rr}", [r_["buckets"][j]["p"] for r_ in R], "0.000000000")
        put(ws, f"C{rr}", f'=IF(B{rr}>0,1/B{rr},"")', fmt="#,##0.0")
    header(ws, 3, 5, ["Win x (bet)", "P(round win >= x)"])
    cc = sorted((float(k), k) for k in rep["ccdf"])
    if any(set(r_["ccdf"]) != set(rep["ccdf"]) for r_ in R):
        raise SystemExit("ccdf grids differ between RTP versions")
    for j, (x, k) in enumerate(cc):
        static(ws, f"E{4 + j}", x, "#,##0.0")
        vstatic(ws, f"F{4 + j}", [r_["ccdf"][k] for r_ in R], "0.000E+00")
    ch = ScatterChart()
    ch.title = "Odds of winning at least x times the bet"
    ch.style = 13
    ch.x_axis.title, ch.y_axis.title = "Win (x bet)", "P(win >= x)"
    ch.x_axis.scaling.logBase = 10
    ch.y_axis.scaling.logBase = 10
    ch.x_axis.scaling.min, ch.x_axis.scaling.max = 0.1, 10000
    ch.y_axis.scaling.min, ch.y_axis.scaling.max = 1e-6, 1
    ch.y_axis.majorGridlines = ChartLines()
    ch.x_axis.number_format = "General"
    ch.y_axis.number_format = "0.0E+0"
    s = Series(Reference(ws, min_col=6, min_row=4, max_row=3 + len(cc)),
               Reference(ws, min_col=5, min_row=4, max_row=3 + len(cc)), title="P(win >= x)")
    s.graphicalProperties.line.solidFill = NAVY
    s.graphicalProperties.line.width = 28000
    s.marker.symbol = "none"
    s.smooth = False
    ch.series.append(s)
    ch.legend = None
    ch.roundedCorners = False
    ch.x_axis.delete = False
    ch.y_axis.delete = False
    ch.height, ch.width = 9, 16
    ws.add_chart(ch, "H3")

    # ============================================================ Simulation
    ws = B.sheet("Simulation", {"A": 40, "B": 14, "C": 14, "D": 12, "E": 9, "F": 24}, "888888")
    title(ws, "Independent check: Monte Carlo simulation of the game engine",
          "The simulator plays the real engine (python -m simulator) and compares with the exact values: "
          "z = (simulated - exact) / standard error.")
    sim = S[0]
    sim_note = "Static: reports/simulation*.json, per RTP version"
    if all(S):
        if any([x["name"] for x in s_["comparison"]] != [x["name"] for x in sim["comparison"]] for s_ in S):
            raise SystemExit("simulation reports compare different statistics in different versions")
        sm = lambda f: [f(s_["meta"], s_["verdict"]) for s_ in S]  # noqa: E731
        meta = [("Spins", sm(lambda m, v: m["spins"]), "#,##0"),
                ("Bet (€)", sm(lambda m, v: float(m["bet_eur"])), EUR), ("Seed", sm(lambda m, v: m["seed"]), "0"),
                ("Parallel tasks", sm(lambda m, v: m["tasks"]), "0"),
                ("Statistics compared", sm(lambda m, v: v["tests"]), "0"),
                ("Max |z|", sm(lambda m, v: v["max_abs_z"]), "0.00"), ("Chi-square", sm(lambda m, v: v["chi2"]), "0.0"),
                ("Chi-square p-value", sm(lambda m, v: v["chi2_p_value"]), "0.000"),
                ("Verdict (all |z| < 4 and chi-square p > 0.001)",
                 sm(lambda m, v: "PASS" if v["pass"] else "FAIL"), None)]
        for j, (lab, vals, fmt) in enumerate(meta):
            put(ws, f"A{4 + j}", lab, F_BOLD)
            vstatic(ws, f"B{4 + j}", vals, fmt, sim_note)
        r = 5 + len(meta)
        header(ws, r, 1, ["Statistic", "Exact", "Simulated", "Std error", "z", "Error estimate"])
        for j, row in enumerate(sim["comparison"]):
            rr = r + 1 + j
            put(ws, f"A{rr}", row["name"])
            for c, k, fmt in (("B", "exact", "0.000000000"), ("C", "simulated", "0.000000000"), ("D", "se", "0.0E+00")):
                vstatic(ws, f"{c}{rr}", [s_["comparison"][j][k] for s_ in S], fmt, sim_note)
            put(ws, f"E{rr}", f"=(C{rr}-B{rr})/D{rr}", fmt="+0.00;-0.00")
            put(ws, f"F{rr}", row["method"])
        ws.freeze_panes = f"A{r + 1}"
    else:
        note(ws, "A4", "Simulation reports missing for some RTP versions: run python3 -m simulator --spins 1e8 "
                       "--rtp <version> for each, then regenerate.")

    # ============================================================ Market
    build_market(B, cfg)
    # ============================================================ Methods
    build_methods(B)

    build_versions(vers_ws, vers, vlab, cfgs, R, bs_cols, srow0, srow1, all_syms, names)
    B.name("VerLabels", vers_ws, f"B5:{col(1 + nv)}5")

    # ============================================================ Summary
    ws = summ
    title(ws, f"Schrödinger's Cat: PAR sheet (v{raw['version']})",
          f"5x3, 243 ways, medium-high volatility. Generated {date.today().isoformat()} by tools/build_par.py. "
          "Live formulas recompute from the Inputs and Reels sheets.")
    put(ws, "A3", '="Showing the "&Version&" version (choose on Inputs; compare all on Versions)"', F_BOLD,
        border=False)
    section(ws, "A4", "Return to player by component (per € staked, at any bet)")
    header(ws, 5, 1, ["Component", "Exact (live)", "Python calculator", "Agreement", "Simulated", "z",
                      "How it is computed"])
    simrows = [{r_["name"]: r_ for r_ in s_["comparison"]} for s_ in S] if all(S) else None
    rtpv = lambda k: [r_["rtp"][k] for r_ in R]  # noqa: E731
    comp = [
        ("Base game: ways", "=B_ways", "base game ways", None, "Base game sheet, section 3"),
        ("Base game: scatter pays", "=B_scat", "base game scatter pays", None, "Base game sheet, section 4"),
        ("Nine Lives (cat alive)", "=B_trig*P_alive*NL_ev", "Nine Lives", None,
         "P(trigger) x P(alive) x E[Nine Lives win]"),
        ("Hold & Win (cat dead)", "=B_trig*(1-P_alive)*HW_ev", "Hold & Win", None,
         "P(trigger) x P(dead) x E[Hold & Win win]"),
        ("Max-win cap (5000x)", None, "max-win cap effect", None,
         "Static: E[min(round, cap)] - E[round] from the full distribution"),
        ("Half-Life (Geiger meter)", "=HL_rtp", "Half-Life", "RTP: Half-Life", "Half-Life sheet"),
        ("Progressive jackpots", "=JP_rtp", "jackpots", "RTP: jackpots", "Jackpots sheet"),
    ]

    def sim_cells(rr, simname):
        if simrows and all(simname in sr for sr in simrows):
            vstatic(ws, f"E{rr}", [sr[simname]["simulated"] for sr in simrows], PCT, sim_note)
            put(ws, f"F{rr}", f"=(E{rr}-C{rr})/" + chs([sr[simname]["se"] for sr in simrows]), fmt="+0.00;-0.00")

    for j, (lab, f, key, simname, how) in enumerate(comp):
        rr = 6 + j
        put(ws, f"A{rr}", lab, F_BOLD)
        if f:
            put(ws, f"B{rr}", f, fmt=PCT)
        else:
            vstatic(ws, f"B{rr}", rtpv(key), PCT)
        vstatic(ws, f"C{rr}", rtpv(key), PCT)
        put(ws, f"D{rr}", f'=IF(ABS(B{rr}-C{rr})<1E-9,"match","differs")', align=CENTER)
        if simname:
            sim_cells(rr, simname)
        put(ws, f"G{rr}", how, F_SUB)
    rt = 6 + len(comp)
    put(ws, f"A{rt}", "TOTAL RTP", F_BOLD, fill=FILL_KEY)
    put(ws, f"B{rt}", f"=SUM(B6:B{rt - 1})", F_BOLD, PCT, FILL_KEY)
    vstatic(ws, f"C{rt}", rtpv("TOTAL"), PCT)
    put(ws, f"D{rt}", f'=IF(ABS(B{rt}-C{rt})<1E-9,"match","differs")', F_BOLD, align=CENTER)
    sim_cells(rt, "RTP: total")
    B.name("RTP_total", ws, f"B{rt}")
    rr = rt + 1
    put(ws, f"A{rr}", "Live formulas reproduce the Python calculator?", F_BOLD)
    put(ws, f"B{rr}", f'=IF(COUNTIF(D6:D{rt},"match")={rt - 5},"YES","NO (inputs edited)")', F_BOLD)
    put(ws, f"A{rr + 1}", "Static values still valid (strips unchanged)?", F_BOLD)
    put(ws, f"B{rr + 1}", f'=IF({stale}=0,"YES","NO: rerun tools/build_par.py")', F_BOLD)

    r = rr + 3
    section(ws, f"A{r}", "Key figures")
    header(ws, r + 1, 1, ["Figure", "Exact (live)", "Python calculator", "Agreement", "", "", "Notes"])
    kf = [
        ("Hit frequency (base spin pays)", "=B_hit", lambda q: q["stats"]["hit_frequency"], PCT2, ""),
        ("Bonus trigger", "=1/B_trig", lambda q: q["stats"]["bonus_trigger_1_in"], ONEIN,
         "3+ scatters, then 50/50 alive or dead"),
        ("Nine Lives: expected free spins", "=NL_spins", lambda q: q["features"]["nine_lives"]["expected_spins"],
         NUM2, ""),
        ("Nine Lives: expected win (x bet)", "=NL_ev", lambda q: q["features"]["nine_lives"]["ev_bets"], NUM2,
         "before the cap"),
        ("Hold & Win: expected win (x bet)", "=HW_ev", lambda q: q["features"]["hold_and_win"]["ev_bets"], NUM2,
         "before the cap"),
        ("Hold & Win: Grand odds per feature", "=1/HW_pgrand",
         lambda q: q["features"]["hold_and_win"]["grand_1_in_features"], ONEIN, ""),
        ("Meter fills (Half-Life rounds)", "=Meter_N/Clicks", lambda q: q["half_life"]["spins_per_fill"], ONEIN,
         "spins per fill"),
        ("Bonus: max-win cap correction (x bet)", None,
         lambda q: q["bonus_buy"]["bonus_ev_bets"] - q["features"]["bonus_ev_bets"],
         NUM, "static: E[min(bonus, cap)] - E[bonus]"),
        ("Bonus Buy price (x bet)", "=ROUND((P_alive*NL_ev+(1-P_alive)*HW_ev+B{prev})/BuyTarget,1)",
         lambda q: q["bonus_buy"]["price_x_bet"], "0.0", "capped bonus EV / target RTP, rounded to 0.1x"),
        ("Standard deviation per round (x bet)", None, lambda q: q["stats"]["sd_round_bets"], NUM2,
         "static (full distribution)"),
        ("Volatility index (90%)", None, lambda q: q["stats"]["volatility_index_90"], NUM2, "static"),
        ("Max win (5000x) odds", None, lambda q: q["stats"]["max_win_1_in"], ONEIN, "static"),
    ]
    for j, (lab, f, get, fmt, nt) in enumerate(kf):
        rr = r + 2 + j
        py = [get(q) for q in R]
        put(ws, f"A{rr}", lab, F_BOLD)
        if f:
            put(ws, f"B{rr}", f.replace("{prev}", str(rr - 1)), fmt=fmt)
            put(ws, f"D{rr}", f'=IF(ABS(B{rr}-C{rr})<1E-6*MAX(1,ABS(C{rr})),"match","differs")', align=CENTER)
        else:
            vstatic(ws, f"B{rr}", py, fmt)
        vstatic(ws, f"C{rr}", py, fmt)
        put(ws, f"G{rr}", nt, F_SUB)
    r = r + 3 + len(kf)
    section(ws, f"A{r}", "Sheets")
    guide = [
        ("Inputs", "RTP version; paytable, box weights, bonus, meter, jackpot and bet parameters (editable)"),
        ("Versions", "the 96%, 94% and 92% versions side by side, and how their strips differ"),
        ("Base strips", "base-game strips of every version (editable)"),
        ("Reels", "the selected version's base strips, free-spin strips (editable) and symbol counts"),
        ("Windows", "the 3 visible symbols at every stop"),
        ("Base game / Free spins", "one spin, exact: ways, scatters, trigger, hit frequency"),
        ("Nine Lives", "absorbing Markov chain, fundamental matrix, Wald's identity"),
        ("Hold & Win", "Markov chain on (coins, respins), Grand odds"),
        ("Jackpots", "must-drop-by renewal process; state dependence"),
        ("Half-Life", "meter rate and the martingale crash round"),
        ("Distribution", "win buckets, tail odds, volatility (static)"),
        ("Simulation", "z-scores of the simulated engine against the exact values"),
        ("Market", "MGA / GB / Germany rules and what this game must change"),
        ("Methods", "every formula, where it lives, and the section of the design notes that derives it"),
    ]
    for j, (s, d) in enumerate(guide):
        put(ws, f"A{r + 1 + j}", s, F_BOLD, border=False)
        put(ws, f"B{r + 1 + j}", d, border=False)
    ws.freeze_panes = "A6"
    for wsx in B.wb.worksheets:
        wsx.sheet_view.zoomScale = 100
    B.wb.calculation.fullCalcOnLoad = True
    return B


# ------------------------------------------------------------------ market rules
SOURCES = {
    "MGA-RTP": ("MGA, 'The MGA streamlines the Return to Player percentage' (2021); Directive 2 of 2018, art. 22",
                "https://www.mga.org.mt/the-mga-streamlines-the-return-to-player-percentage-applicable-to-both-"
                "remote-and-land-based-sectors/"),
    "MGA-PPD": ("MGA Player Protection Directive (Directive 2 of 2018)",
                "https://www.mga.org.mt/app/uploads/Directive-2-of-2018-Player-Protection-Directive.pdf"),
    "UK-RTS14": ("UKGC Remote Technical Standards, RTS 14 responsible product design",
                 "https://www.gamblingcommission.gov.uk/standards/remote-gambling-and-software-technical-standards/"
                 "rts-14-responsible-product-design"),
    "UK-GD": ("UKGC, online games design consultation response (2021): autoplay, spin speed, losses disguised as "
              "wins", "https://www.gamblingcommission.gov.uk/consultation-response/online-games-design-and-reverse-"
              "withdrawals/summary-of-responses-prohibiting-effects-that-give-the-illusion-of-false"),
    "UK-BUY": ("UKGC, 'Games warning for online operators' (Jan 2020): feature buy-ins breach RTS 3A and 14A",
               "https://www.gamblingcommission.gov.uk/news/article/games-warning-for-online-operators"),
    "UK-STAKE": ("Secondary: stake limits £5 (25+) from 9 Apr 2025, £2 (18-24) from 21 May 2025",
                 "https://www.on-magazine.co.uk/stuff/gaming/what-the-ukgcs-2025-reforms-actually-changed-about-"
                 "online-casino-gameplay/"),
    "DE-22a": ("GlüStV 2021, § 22a Virtuelle Automatenspiele (paras 5-8)",
               "https://www.gesetze-bayern.de/Content/Pdf/StVGlueStV2021-22a?all=False"),
    "DE-STAKE": ("GGL FAQ 'Einzahlungslimit und Höchsteinsatz': €1 default, tiered up to €5 from 1 Jul 2026",
                 "https://www.gluecksspiel-behoerde.de/de/fuer-spielende/informationen-fuer-spielende-faqs/"
                 "faq-einzahlungslimit-und-hoechsteinsatz"),
    "DE-SEC": ("Secondary: autoplay and feature buy not offered under GGL licences (legal basis cited inconsistently)",
               "https://ohnelimitguide.com/autoplay-jackpot-bonus-buy"),
}


def build_market(B: Book, cfg):
    ws = B.sheet("Market", {"A": 26, "B": 36, "C": 36, "D": 36, "E": 40, "F": 16}, GOLD)
    title(ws, "Market configuration: Malta (MGA), Great Britain (UKGC), Germany (GGL)",
          f"Rules checked {CHECKED.isoformat()} from the sources listed below. Not legal advice: confirm with a "
          "compliance team before release. 'Not found' means our check found no such rule.")
    header(ws, 4, 1, ["Rule", "Malta (MGA)", "Great Britain (UKGC)", "Germany (GGL)", "This game", "Sources"],
           height=20)
    rows = [
        ("Minimum RTP", "85% (lowered from 92% in 2021)", "No statutory minimum found",
         "No statutory minimum found", "96%, 94% or 92% (operator's choice of version, Inputs); every "
         "version clears the 85% MGA floor", "MGA-RTP"),
        ("Maximum stake per game", "None found", "£5 per game cycle (age 25+); £2 (age 18-24)",
         "€1 by default; tiered up to €5 with GGL approval since 1 Jul 2026", "Bets €0.10-€5: cap at £2/£5 by "
         "age in GB, €1 in Germany unless approved", "UK-STAKE, DE-STAKE, DE-22a"),
        ("Game speed", "None found", "At least 2.5 s between slot spins; no turbo or slam stop",
         "Average game length at least 5 s", "UI enforces the market's minimum", "UK-GD, DE-22a"),
        ("Autoplay", "Allowed (not used)", "Prohibited for slots", "Not permitted (secondary sources)",
         "No autoplay in any market", "UK-GD, DE-SEC"),
        ("Bonus Buy", "No prohibition found", "Not permitted: UKGC told operators to remove feature buy-ins (2020)",
         "Not offered under GGL licences", "Enabled for MGA only (config: bonus.bonus_buy.enabled)",
         "UK-BUY, DE-SEC"),
        ("Progressive jackpots", "Allowed", "Allowed", "Prohibited: no accumulation of stakes or wins for future "
         "games (§ 22a(8))", "German variant must remove the three pots", "DE-22a"),
        ("Geiger meter (value carried to a later game)", "No specific rule found", "No specific rule found",
         "Likely caught by § 22a(8) (stakes stored for a future game)", "German variant must remove the meter "
         "and Half-Life", "DE-22a"),
        ("Wins below the stake", "No rule found", "Must not be celebrated as wins (losses disguised as wins)",
         "No rule found", "10.2% of base spins win less than the stake: the UI stays quiet for them in GB",
         "UK-GD"),
        ("Session information", "No rule found", "Show net position and elapsed time in the session",
         "No rule found", "UI shows net position and time in every market", "UK-GD"),
        ("Crash-style round (Half-Life)", "No specific rule found", "No specific rule found",
         "See Geiger meter", "Strategy-independent RTP (martingale); confirm with compliance", ""),
        ("Demo play", "Demo RTP must equal the real-money RTP", "No rule found", "No rule found",
         "Demo uses the same config", "MGA-PPD"),
    ]
    for j, row in enumerate(rows):
        rr = 5 + j
        for k, v in enumerate(row):
            put(ws, f"{col(1 + k)}{rr}", v, F_BOLD if k == 0 else F_BASE, align=WRAP)
        ws.row_dimensions[rr].height = 42
    r = 6 + len(rows)
    section(ws, f"A{r}", "Market variants (live): what each configuration returns")
    header(ws, r + 1, 1, ["Variant", "Features removed", "RTP (live)", "Status"])
    variants = [
        ("Malta (MGA)", "none", "=RTP_total", '=IF(C{r}>=0.85,"OK (>= 85%)","below minimum")'),
        ("Great Britain", "Bonus Buy (does not change the RTP of a spin)", "=RTP_total", '="OK"'),
        ("Germany (as is)", "jackpots, Geiger meter / Half-Life, Bonus Buy", "=RTP_total-JP_rtp-HL_rtp",
         '="needs retuning: raise base or bonus pays to restore the target"'),
    ]
    for j, (a, b_, c, d) in enumerate(variants):
        rr = r + 2 + j
        put(ws, f"A{rr}", a, F_BOLD)
        put(ws, f"B{rr}", b_, align=WRAP)
        put(ws, f"C{rr}", c, F_BOLD, PCT2)
        put(ws, f"D{rr}", d.format(r=rr), align=WRAP)
        ws.row_dimensions[rr].height = 28
    r = r + 3 + len(variants)
    section(ws, f"A{r}", "Sources")
    for j, (k, (desc, url)) in enumerate(SOURCES.items()):
        rr = r + 1 + j
        put(ws, f"A{rr}", k, F_BOLD)
        put(ws, f"B{rr}", desc, align=WRAP)
        ws.merge_cells(f"B{rr}:D{rr}")
        c = put(ws, f"E{rr}", url, Font(name=FONT, size=9, color="0563C1", underline="single"))
        c.hyperlink = url
        ws.row_dimensions[rr].height = 28
    ws.freeze_panes = "B5"


# ------------------------------------------------------------------ methods
METHODS = [
    ("Expected count in a window", "E[c_i(s)] = 3 (n_s + n_WILD + [r = s] n_BOX) / L_i",
     "Base game / Free spins, section 1",
     "Each of the 3 rows shows a uniformly random strip position, so by linearity the mean count is 3 n / L "
     "whatever the arrangement.", "2.2"),
    ("Absence probability", "P(c_i(s) = 0) = #{stops whose window has no s, WILD (or BOX)} / L_i",
     "Base game / Free spins, section 2",
     "Depends on the arrangement: stacking a symbol at fixed count makes it absent more often (fewer, bigger hits).",
     "4.2"),
    ("Ways win", "E[W_s] = sum_k pay(s,k) prod_{i<=k} E[c_i(s)] P(c_{k+1}(s) = 0)",
     "Base game / Free spins, section 3",
     "The win is pay x c_1 ... c_k on the event c_{k+1} = 0; reels are independent, so the expectation "
     "factorises.", "3.3"),
    ("Mystery box", "E[W] = sum_r w_r E[W | reveal r]", "Base game / Free spins, section 3 (BoxP)",
     "Condition on the shared reveal: given r the reels are independent again. If no box shows, the reveal does "
     "not matter, so it can always be drawn.", "5.2"),
    ("Scatter count", "P(K = k): convolution of one Bernoulli per reel", "Base game / Free spins, section 4",
     "Scatters are at least 3 apart on a strip, so a window shows at most one (checked).", "6.2"),
    ("Hit frequency", "1 - sum_{k<=2} sum_j P(no ways win, j on reels 1-3) P(K_45 = k - j)",
     "Base game / Free spins, section 5",
     "A win needs reels 1-3; the joint no-win table of reels 1-3 is an exact enumeration (static).", "3.6"),
    ("Nine Lives length", "E[N] = [(I - Q)^-1 1]_start", "Nine Lives",
     "Lives perform a random walk with drift E[D] < 0, capped at 9 and absorbed at 0; the fundamental matrix "
     "gives expected visits.", "7.3"),
    ("Nine Lives win", "E[sum_{t<=N} W_t] = E[N] E[W]", "Nine Lives", "Wald's identity (N is a stopping time).",
     "7.4"),
    ("Nine Lives criticality", "E[N] ~ lives / |E[D]|", "Nine Lives (drift)",
     "Near zero drift the feature length explodes: the hit rate of free spins is a sensitive lever.", "7.5"),
    ("Hold & Win chain", "visits(f,3) = [f = start] + sum_{f'<f} visits(f', r>=1) Binom(15-f', q)(f - f')",
     "Hold & Win", "State (coins, respins left); coins only increase, so the chain is acyclic and solved forward.",
     "8.2"),
    ("Hold & Win win", "E[win] = E[F] E[coin] + P(F = 15) Grand", "Hold & Win",
     "Coin values are i.i.d. and independent of the number of coins (compound sum).", "8.3"),
    ("Bonus", "E[bonus] = p E[NL] + (1 - p) E[HW]", "Summary",
     "A 50/50 mixture; its variance adds the spread between the two means (law of total variance).", "9.2"),
    ("Max-win cap", "E[min(X, 5000)] - E[X]", "Summary (static)", "Needs the full round distribution (FFT).", "13.1"),
    ("Volatility index", "VI = 1.645 sd", "Distribution (static)",
     "90% one-sided normal quantile; the felt volatility excludes the 1000x+ tail.", "13.2"),
    ("Jackpot RTP", "RTP = c (S + C) / (C - S)", "Jackpots",
     "Renewal-reward: per cycle the pot pays (S + C)/2 on average, and players fund (C - S)/2 of it; the operator "
     "funds the seed.", "10.3"),
    ("Jackpot drop chance", "P(drop | level J) = c b / (C - J)", "Jackpots (what-if)",
     "The threshold is uniform on [S, C] and has not been passed yet: proportional to the bet b.", "10.2"),
    ("Half-Life RTP", "RTP = (clicks per spin) x base / N", "Half-Life",
     "Each click stores its bet; the prize is base x average stored bet, so the RTP does not depend on how bets "
     "vary.", "11.3"),
    ("Half-Life fairness", "E[Z_T] = Z_0 for every collect time T <= cap", "Half-Life",
     "Z_t = base 2^{t/tau} 1{T_decay > t} is a martingale; the cap makes stopping times bounded (optional "
     "stopping).", "11.4"),
    ("Bonus Buy price", "price = E[capped bonus] / target RTP, rounded to 0.1", "Summary", "", "9.3"),
    ("Simulation check", "z = (simulated - exact) / SE; pass if all |z| < 4 and the chi-square p > 0.001",
     "Simulation", "SE from the exact sd, binomial with exact p, or batch means for persistent-state parts; "
                   "unfinished meter and pot cycles are credited by a relative value function.", "14.2"),
]


METHODS.append(("RTP versions", "same game, base paying symbols swapped down the paytable: 96% > 94% > 92%",
                "Versions, Base strips",
                "Counts of SCAT, CLICK, BOX and WILD are kept on every reel, so the trigger, meter, scatter pays, "
                "bonus and jackpots are identical; only the base ways RTP moves. The Bonus Buy is re-priced to the "
                "version's target.", "12.3"))


def build_versions(ws, vers, vlab, cfgs, R, bs_cols, srow0, srow1, all_syms, names):
    nv = len(vers)
    title(ws, "RTP versions: one game, three returns",
          "An operator chooses the version (Inputs, RTP version). Versions differ only in which paying symbols sit on "
          "the base strips; every feature, the trigger and the jackpots are shared. The Bonus Buy price follows the "
          "target.")
    vcols = [col(2 + j) for j in range(nv)]
    live = col(2 + nv)
    header(ws, 5, 1, ["Version"] + vlab + ["Selected (live)"])
    for j, c in enumerate(vcols):       # header cells double as the dropdown list (VerLabels)
        ws[f"{c}5"].value = vlab[j]
    put(ws, "A6", "Target RTP (and Bonus Buy target)", F_BOLD)
    for j, v in enumerate(vers):
        inp(ws, f"{vcols[j]}6", cfgs[v].raw["bonus"]["bonus_buy"]["target_rtp"], PCT2)
    put(ws, f"{live}6", "=BuyTarget", F_LINK, PCT2)
    put(ws, "A7", "Selected on Inputs", F_BOLD)
    for j, c in enumerate(vcols):
        put(ws, f"{c}7", f'=IF(VerIdx={j + 1},"selected","")', F_BOLD, align=CENTER)

    section(ws, "A9", "Par figures (exact, Python calculator; the live column recomputes the selected version)")
    header(ws, 10, 1, ["Figure"] + vlab + ["Selected (live)"])
    rows = [
        ("Total RTP", lambda q: q["rtp"]["TOTAL"], PCT, "=RTP_total"),
        ("  Base game: ways", lambda q: q["rtp"]["base game ways"], PCT, "=B_ways"),
        ("  Base game: scatter pays", lambda q: q["rtp"]["base game scatter pays"], PCT, "=B_scat"),
        ("  Nine Lives", lambda q: q["rtp"]["Nine Lives"], PCT, "=B_trig*P_alive*NL_ev"),
        ("  Hold & Win", lambda q: q["rtp"]["Hold & Win"], PCT, "=B_trig*(1-P_alive)*HW_ev"),
        ("  Max-win cap", lambda q: q["rtp"]["max-win cap effect"], PCT, None),
        ("  Half-Life", lambda q: q["rtp"]["Half-Life"], PCT, "=HL_rtp"),
        ("  Progressive jackpots", lambda q: q["rtp"]["jackpots"], PCT, "=JP_rtp"),
        ("Hit frequency", lambda q: q["stats"]["hit_frequency"], PCT2, "=B_hit"),
        ("Bonus trigger", lambda q: q["stats"]["bonus_trigger_1_in"], ONEIN, "=1/B_trig"),
        ("Bonus Buy price (x bet)", lambda q: q["bonus_buy"]["price_x_bet"], "0.0", None),
        ("Standard deviation per round (x bet)", lambda q: q["stats"]["sd_round_bets"], NUM2, None),
        ("Volatility index (90%)", lambda q: q["stats"]["volatility_index_90"], NUM2, None),
        ("P(win of 1000x or more)", lambda q: q["stats"]["p_1000x_plus"], "0.000E+00", None),
        ("Max win (5000x) odds", lambda q: q["stats"]["max_win_1_in"], ONEIN, None),
        ("P(win below stake)", lambda q: q["stats"]["p_win_below_stake"], PCT2, None),
    ]
    for j, (lab, get, fmt, f) in enumerate(rows):
        rr = 11 + j
        put(ws, f"A{rr}", lab, F_BOLD if not lab.startswith(" ") else F_BASE)
        for k, q in enumerate(R):
            static(ws, f"{vcols[k]}{rr}", get(q), fmt, "Static: reports/calculator*.json")
        if f:
            put(ws, f"{live}{rr}", f, F_BOLD, fmt)
    r = 12 + len(rows)
    note(ws, f"A{r}", "Only the base ways RTP and the hit frequency move between versions; the features are "
                      "untouched. Their pays are shared with free spins, so the paytable could not be scaled instead "
                      "without changing Nine Lives.")

    r += 2
    section(ws, f"A{r}", "Paying symbols on each base reel (live counts from the Base strips sheet)")
    hdr = ["Symbol"]
    for j in range(nv):
        hdr += [f"{vlab[j]}: R{i + 1}" for i in range(5)]
    header(ws, r + 1, 1, hdr + [f"Change {vers[-1]} vs {vers[0]}"], height=30)
    for c in range(2 + nv, 2 + 5 * nv + 1):
        ws.column_dimensions[col(c)].width = 9
    for c in vcols:
        ws.column_dimensions[c].width = 14
    for k, s in enumerate(all_syms):
        rr = r + 2 + k
        put(ws, f"A{rr}", s, F_BOLD)
        for j in range(nv):
            for i in range(5):
                c = bs_cols[j][i]
                put(ws, f"{col(2 + 5 * j + i)}{rr}",
                    f"=COUNTIF('Base strips'!{c}${srow0}:{c}${srow1},$A{rr})", fmt="0")
        first, last = col(2), col(2 + 5 * (nv - 1))
        put(ws, f"{col(2 + 5 * nv)}{rr}",
            f"=SUM({last}{rr}:{col(1 + 5 * nv)}{rr})-SUM({first}{rr}:{col(6)}{rr})", F_BOLD, '+0;-0;0')
    r_end = r + 1 + len(all_syms)
    fixed = [s for s in all_syms if s not in names]
    rr = r_end + 1
    put(ws, f"A{rr}", "SCAT, CLICK, BOX, WILD identical in every version?", F_BOLD)
    checks = []
    for s in fixed:
        srow = r + 2 + all_syms.index(s)
        for j in range(1, nv):
            checks.append(f"SUMPRODUCT(ABS({col(2 + 5 * j)}{srow}:{col(6 + 5 * j)}{srow}-B{srow}:F{srow}))")
    put(ws, f"B{rr}", '=IF(' + "+".join(checks) + '=0,"YES","NO: features no longer shared")', F_BOLD)
    note(ws, f"A{rr + 2}", "Downgrade ladder: going 96 -> 94 -> 92 a paying symbol is only ever replaced by a "
                           "lower-paying one (on every reel, the count among the top-k paying symbols never "
                           "increases), so each version is a uniform downgrade of the one above it.")
    note(ws, f"A{rr + 3}", "Regenerate the strips: python3 tools/build_variants.py (annealing on the counts with "
                           "the RTP target, hit frequency and the ladder as constraints), then rerun the calculator "
                           "and this script.")
    ws.freeze_panes = "B6"


def build_methods(B: Book):
    ws = B.sheet("Methods", {"A": 24, "B": 52, "C": 30, "D": 70, "E": 10}, GOLD)
    title(ws, "Methods", "Every formula in this workbook, where it lives, and the section of the design notes "
          "(docs/design_notes.pdf) that derives it.")
    header(ws, 4, 1, ["Quantity", "Formula", "Sheet", "Why it holds", "Guide §"])
    for j, row in enumerate(METHODS):
        rr = 5 + j
        for k, v in enumerate(row):
            put(ws, f"{col(1 + k)}{rr}", v, F_BOLD if k == 0 else F_BASE, align=WRAP)
        ws.row_dimensions[rr].height = 40
    ws.freeze_panes = "A5"


def load_versions():
    """Config, calculator report and simulation report (or None) of every RTP version, default first."""
    raw = json.loads((ROOT / "config" / "schrodinger.json").read_text())
    cfgs, reps, sims = {}, {}, {}
    for v in rtp_versions(raw):
        cfgs[v] = load_config(rtp=v)
        cp = ROOT / "reports" / report_file("calculator", v)
        if not cp.exists():
            raise SystemExit(f"missing {cp.relative_to(ROOT)}: run python3 -m calculator --rtp all")
        reps[v] = json.loads(cp.read_text())
        sp = ROOT / "reports" / report_file("simulation", v)
        sims[v] = json.loads(sp.read_text()) if sp.exists() else None
    return cfgs, reps, sims


def main():
    cfgs, reps, sims = load_versions()
    missing = [v for v, s in sims.items() if s is None]
    if missing:
        print(f"warning: no simulation report for version(s) {', '.join(missing)}: Simulation sheet left empty")
    B = build(cfgs, reps, sims)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    B.wb.save(OUT)
    print(f"written {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
