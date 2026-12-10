# Schrödinger's Cat

A 5×3, 243-ways video slot with its mathematics computed exactly, verified by simulation and displayed beside the game while it is played. Play money only.

**[Play in the browser](https://amirzablo.github.io/schrodingers-cat-slot/)** · [Design notes (PDF)](docs/design_notes.pdf) · [PAR workbook (.xlsx)](docs/par/SchrodingersCat_PAR.xlsx)

![The game on the left, live statistics on the right](docs/img/game.png)

## Contents

1. [The game](#1-the-game)
2. [Mathematical model](#2-mathematical-model)
3. [Verification](#3-verification)
4. [Developer mode](#4-developer-mode)
5. [Architecture](#5-architecture)
6. [Running and rebuilding](#6-running-and-rebuilding)

## 1. The game

The theme is Schrödinger's thought experiment: a cat in a sealed box with a Geiger counter, a hammer, a vial of poison and a radioactive atom. Each element maps onto a mechanic whose mathematics follows the physics.

| Element | Mechanic |
|---|---|
| Wave function ψ | Wild on reels 2–5; substitutes for every paying symbol |
| The closed box | Mystery symbol in stacks of 3; all boxes on the grid collapse to one paying symbol after the stop |
| Observer's eye | Scatter; 3 or more open the box and start the bonus |
| Alive / dead | The bonus is a fair coin between two features |
| Nine lives | **Nine Lives**: free spins played until the lives run out |
| The dead cat | **Hold & Win**: coins lock in place on a 15-cell grid |
| Geiger counter | Meter symbol; a full meter starts **Half-Life** |
| Radioactive decay | **Half-Life**: the prize doubles every half-life until the nucleus decays |
| — | Three shared must-drop-by jackpots: MINI, MINOR, MAJOR |

The screen is split in two. The left half is the game; it adapts to phone screens. The right half is a statistics panel with two tabs: **You** compares the current session with the exact theory, and **Lab** compares long simulated runs with it ([§4](#4-developer-mode)).

Regulatory conventions implemented: wins below the stake are not celebrated (no losses disguised as wins); a bought bonus is celebrated only above its price, with the tier set by the net result; the scatter anticipation effect fires only after the second scatter has landed; a reality check is shown every 30 minutes.

## 2. Mathematical model

All figures are exact (no simulation) and refer to the 96% version. The model is a single file, [`config/schrodinger.json`](config/schrodinger.json), read by the engine, the calculator and the simulator.

### Headline figures

| Quantity | Value |
|---|---|
| RTP | 96.00% |
| Hit frequency | 25.05% (1 in 3.99) |
| Wins below the stake | 10.22% of spins |
| σ per round (reels + bonus) | 9.94 bets; VI(90%) = 16.3 |
| Bonus trigger | 1 in 186 spins |
| Max win | 5,000× the bet, 1 in 376,946 rounds |
| Bets | €0.10 – €5.00 |

### RTP budget

| Component | RTP |
|---|---|
| Base game: ways | 57.02% |
| Base game: scatter pays | 1.26% |
| Nine Lives | 14.75% |
| Hold & Win | 14.04% |
| Max-win cap | −0.03% |
| Half-Life | 3.01% |
| Jackpots (MINI 3.00%, MINOR 1.00%, MAJOR 1.95%) | 5.95% |
| **Total** | **96.00%** |

### Base game

- **Ways.** Wins pay left to right on adjacent reels, any row; the number of ways is the product of matching positions per reel (up to 3⁵ = 243). Pays per way, in multiples of the bet for 3/4/5 of a kind: CAT 1/4/10, VIAL 0.8/2.5/6, HAMMER 0.6/1.5/5, ATOM 0.5/1/3, BEAKER 0.3/0.8/2, MAGNET 0.3/0.6/1.5, PRISM 0.2/0.4/1, COIL 0.1/0.2/0.5. Scatters pay 2/10/50× anywhere.
- **Reel strips.** Base strips of 47–61 stops; low symbols are stacked in threes, which controls the hit frequency at fixed symbol counts. Reels are independent, so the expected win factorises per reel and is enumerated exactly.
- **Mystery box.** One draw for the whole grid, with weights CAT 1, VIAL 2, HAMMER 3, ATOM 4, BEAKER 6, MAGNET 6, PRISM 7, COIL 7. The round is a mixture of eight independent-reel games, computed by conditioning on the reveal.

### Bonus (3+ scatters)

The cat is alive with probability ½.

- **Nine Lives** (alive). Free spins on dedicated strips with a 2× multiplier. Start with 9 lives (maximum 9); a losing spin costs a life, each scatter returns one. The lives count is an absorbing random walk with drift −0.45 per spin. Length from the fundamental matrix (mean 19.9 spins), mean win by Wald's identity (55.0 bets, σ = 44.5), full distribution by FFT of the characteristic function.
- **Hold & Win** (dead). 5 coins on a 15-cell grid and 3 respins; each empty cell catches a coin with p = 0.0475 per respin, and a new coin resets the respins. Coin values 1–50× the bet. Filling all 15 cells pays the Grand, 5,000× (1 in 1,011 features). A finite Markov chain on (coins, respins); mean win 52.3 bets, σ = 161.5, almost all of it from the Grand.
- **Bonus Buy.** 55.8× the bet, priced as E[capped bonus] / 96%; RTP 96.08%. Bought bonuses add nothing to the jackpots or the meter and are excluded from the per-spin statistics.

### Persistent features

- **Jackpots.** Must-drop-by pots: the drop point T ~ U[seed, cap] is drawn at each reset, and the pot drops on the spin that crosses it. Seed/cap: MINI €20/€60, MINOR €100/€400, MAJOR €1,000/€5,000. RTP per pot from renewal–reward: c(S + C)/(C − S). Given that the pot has not dropped at level J, a spin adding a drops it with probability a/(C − J), so the drop chance per spin is proportional to the bet.
- **Geiger meter → Half-Life.** 93 meter symbols (one fill every 332 spins on average) start Half-Life, played at the average bet stored by those symbols, so the meter cannot be filled at a low bet and played at a high one. The prize starts at 10× and doubles every 1.5 s; the nucleus decays at an exponential time with the same half-life; collection is automatic at 256×. The collectable prize is a martingale: every stopping strategy has the same expectation, and collecting at 2ᵏ has variance B²(2ᵏ − 1).

### RTP versions

The three versions differ only in the paying symbols on the base strips. Scatter, wild, box and meter counts are identical on every reel, so the trigger rate, the features, the jackpots and the meter are the same; each lower version is a symbol-by-symbol downgrade of the one above. Strips come from an annealing search with the RTP target, the hit frequency and the downgrade ladder as constraints ([`tools/build_variants.py`](tools/build_variants.py)).

| Version | Exact RTP | Hit frequency | σ (bets) | Bonus Buy |
|---|---|---|---|---|
| 96% | 96.0001% | 25.05% | 9.94 | 55.8× |
| 94% | 94.0012% | 24.53% | 9.93 | 57.0× |
| 92% | 91.9996% | 26.32% | 9.90 | 58.3× |

## 3. Verification

| Layer | What it does |
|---|---|
| Exact calculator ([`calculator/`](calculator)) | Full enumeration of the reels, Markov chains for the features, renewal theory for the pots, FFT for distributions. Every closed form is cross-checked against brute force. |
| Monte Carlo ([`simulator/`](simulator)) | Runs the game engine for 10⁸ spins per version and compares 29 statistics with the calculator. Standard errors from batch means over independent renewal blocks, or from the exact σ where the calculator provides it. Max \|z\| = 2.44, 2.50, 1.98 (96/94/92%); χ² p = 0.80, 0.71, 0.97. |
| PAR workbook ([`docs/par/`](docs/par/SchrodingersCat_PAR.xlsx)) | Industry-format report: paytable, strips, RTP breakdown, hit rates, volatility, jackpot parameters. A version selector switches every sheet; every mean is a live formula, so editing a pay or a strip recomputes the game. |
| Tests ([`tests/`](tests)) | 92 tests: engine rules, calculator, simulator, PAR workbook, session and saves, Lab statistics; 2 more in headless Chrome. |
| Design notes ([`docs/design_notes.pdf`](docs/design_notes.pdf)) | Derivation of every figure, decision by decision, with the effect of changing each parameter. |

## 4. Developer mode

A **developer menu** under the game holds everything that is not part of the player experience.

| Group | Tools |
|---|---|
| Verify | **Leave for the night**: the engine plays 10⁴, 10⁵ or 10⁶ spins on the shared pots and fills the Lab tab. **Engine self-check**: runs the engine's checks in the browser ([`web/check.html`](web/check.html)). |
| Operator | **RTP version** selector (96/94/92%). **PAR sheet**: exact figures of the version being played, with links to the workbook and the design notes. |
| Demos | Fill the Geiger meter; play Nine Lives or Hold & Win at the current bet; show the reality check; turbo animations. |
| Documents | PAR workbook, design notes. |

Demo rounds use their own random stream and are never paid or counted: balance, RTP, statistics and badges only reflect paid rounds.

### Lab tab

The Lab compares the simulated nights, and only those, with the exact model. Every panel carries a test: Pearson χ² with bins pooled to an expectation of at least 5, or z against the exact standard error.

![The Lab tab after a night of 100,000 spins](docs/img/lab.png)

| Section | Panels |
|---|---|
| 1. Is the RTP right? | RTP convergence within its confidence funnel (accrued jackpot and meter value included); RTP by component; z-table of the 29 statistics; log of nights |
| 2. Why does it converge slowly? | Win distribution; share of the return paid by wins ≥ x (half comes from wins ≥ 19×); P(ahead after n spins), ahead by ≥ 10% and ≥ 50%, from φⁿ by FFT; exact law of a batch's RTP (skewness γ/√B) |
| 3. Does each feature follow its law? | Waits between triggers (geometric); Nine Lives trajectories (forward equation, quasi-stationary law) and length (empirical survival against exact counting bands); Hold & Win final boards; Half-Life decay times and the payout of every collecting strategy on the same nuclei; jackpot hazard 1/(1 − f) via the compensator, and uniform drop amounts |
| 4. Is the RNG fair? | Uniformity of every reel stop (χ² per reel); losing streaks (geometric) and lag-1 correlation of wins; box reveals against their weights; the alive/dead coin |

### You tab

Session RTP against PAR-style confidence limits (RTP ± VI/√n), a bankroll fan of 2,000 simulated players, the win distribution against the exact probabilities, a z-table with the exact standard error of each statistic, and badges for rare events with their exact odds.

## 5. Architecture

```
config/       game model (single source of truth)
engine/       game rules, RNG, money, state: plain Python
calculator/   exact report per RTP version
simulator/    Monte Carlo, Lab statistics, verification table
app/          session: accounts, saves, tracker, badges
web/          front end (JS/SVG), Pyodide worker, bundle
tools/        strip search, tuning, PAR workbook, session fan, bundler, dev server
tests/        pytest suite
docs/         design notes, PAR workbook, screenshots
```

- **Python in the browser.** The engine runs in a Web Worker through Pyodide (CPython compiled to WebAssembly). The worker acts as the game server; the page only renders the results it receives.
- **Server-side state.** RNG, balances, jackpot pots and the Half-Life decay time live in the worker. The decay time is never sent to the page.
- **RNG.** NumPy PCG64; uniform integers by Lemire's multiply-shift method with rejection (no modulo bias). The generator state is part of the save.
- **Money.** Balances in integer cents; jackpot pots in integer micro-euros, paid rounded down to the cent.
- **Saves.** Session, meter, pots, statistics and RNG state are stored in the browser and can be exported and imported as JSON. A damaged save starts a fresh session.
- **Front end.** No framework; SVG symbols and charts, Web Audio sound. Deployed to GitHub Pages by [`.github/workflows/pages.yml`](.github/workflows/pages.yml).

## 6. Running and rebuilding

```bash
pip install -r requirements.txt
python -m pytest                                        # 92 tests
RUN_BROWSER_TESTS=1 python -m pytest tests/test_web.py  # headless Chrome
python tools/serve.py 8765                              # http://127.0.0.1:8765
```

After a change to the model:

```bash
python -m calculator --rtp all              # exact reports, all versions
python tools/build_sessions.py --rtp 96     # 2,000-player fan (~20 min per version)
python tools/build_par.py                   # PAR workbook
python tools/build_web.py                   # browser bundle; copies documents to web/docs/
python -m simulator --spins 1e8 --rtp 96    # full verification (~25 min on 8 cores)
```

The design notes PDF is committed prebuilt.

---

*Play money only. A portfolio piece on slot mathematics; no real-money gambling.*
