# Schrödinger's Cat: a slot game with its maths in the open

**[Play it in the browser](https://USERNAME.github.io/REPO/)**: play money only, no sign-up. The first visit downloads about 10 MB of Python.

![The game on the left, live statistics on the right](docs/img/game.png)

A complete 5×3, 243-ways video slot designed from the maths up. The left half is the game. The right half shows, while you play, how your results compare with the exact theory: RTP convergence with PAR-style confidence limits, a bankroll fan from 2,000 simulated players, the win distribution against the exact probabilities, and a z-score table.

**⚙ Developer menu** (under the game) gathers everything that is not the game itself: verification tools, the operator's settings, and shortcuts for trying every feature at once: fill the Geiger meter for Half-Life, demo rounds of Nine Lives and Hold & Win (not paid, not counted), the 30-minute reality check, turbo animations, the PAR workbook and the design notes. Its **Leave for the night** is a developer verification tool, themed to fit the game but not a player feature: the engine plays up to a million spins on the same jackpot pots, and the **Lab** tab compares only those spins with the exact maths, so you can watch the law of large numbers do its work.

## The game in numbers

| | |
|---|---|
| RTP | **96.00%**: base game 58.27%, bonuses 28.76% (after the max-win cap), Half-Life 3.01%, jackpots 5.95% |
| Volatility | σ = 9.94 bets per round, VI(90%) = 16.4; 13.1 bets at €1 with jackpots and Half-Life |
| Hit frequency | 1 in 3.99 |
| Bonus trigger | 1 in 186 spins; Bonus Buy at 55.8× (RTP 96.08%) |
| Max win | 5,000× the bet, hit 1 in 377,000 rounds |
| Jackpots | three must-drop-by pots (MINI, MINOR, MAJOR) |

**Three RTP versions: 96%, 94% and 92%.** An operator picks one in the developer menu (**RTP version**), marked as an operator setting; in a real deployment players would never see a choice. The versions differ only in which paying symbols sit on the base-game strips. The counts of scatters, wilds, boxes and meter symbols are the same on every reel, so the bonus trigger, every feature, the jackpots and the Half-Life meter are identical. Only the base-game return moves, and the Bonus Buy is re-priced to each target.

| Version | Exact RTP | Hit frequency | σ (bets) | Bonus Buy |
|---|---|---|---|---|
| 96% | 96.0001% | 25.05% | 9.94 | 55.8× |
| 94% | 94.0012% | 24.53% | 9.93 | 57.0× |
| 92% | 91.9996% | 26.32% | 9.90 | 58.3× |

Each lower version is a uniform downgrade of the one above it: a paying symbol is only ever replaced by a lower-paying one. The strips come from an annealing search on symbol counts with the RTP target, the hit frequency and this ladder as constraints ([`tools/build_variants.py`](tools/build_variants.py)). The menu's **PAR sheet** shows the running version's par figures and links the Excel workbook and the design notes. The game's **?** button opens the player rules: symbols, pays at the current bet, features and the RTP of the version being played.

**Features, and the maths behind each one**
- **Mystery box (superposition):** every BOX symbol collapses to the same paying symbol after the reels stop. This is a shared draw, so the wins are computed by conditioning on it.
- **The cat is alive or dead (p = ½):** the bonus is a mixture of two features.
  - *Nine Lives:* free spins as an absorbing random walk on the lives count. I solve its length with the fundamental matrix, its mean win with Wald's identity, and its full distribution with characteristic functions (FFT). The walk sits close to criticality, which makes the feature sensitive to tuning.
  - *Hold & Win:* a finite Markov chain on the number of coins. The win is a compound sum, and P(Grand) is very sensitive to the per-cell probability q.
- **Progressive jackpots:** a renewal process. The renewal–reward theorem gives each pot's RTP, and the chance of a drop is proportional to the bet.
- **Geiger meter → Half-Life:** a crash game whose prize doubles every 1.5 s until the nucleus decays at an exponential time with the same half-life. The prize is a martingale, so every collecting strategy has the same expected value. The meter pays at the average bet, so changing your bet cannot game it.

## How the numbers are checked

1. **An exact calculator** (`calculator/`) computes every figure above with no simulation: full enumeration of the reels, Markov chains for the features, and renewal theory for the pots. Every closed form is cross-checked against brute force.
2. **A Monte Carlo simulator** (`simulator/`) runs the real game engine for 10⁸ spins per version. It compares 29 statistics with the calculator, using batch means over independent renewal blocks. Results: max |z| = 2.44, 2.50 and 1.98 for the 96%, 94% and 92% versions, χ² p-values 0.80, 0.71 and 0.97.
3. **A PAR sheet** ([`docs/par/SchrodingersCat_PAR.xlsx`](docs/par/SchrodingersCat_PAR.xlsx)) is the industry-format summary: paytable, reel strips, RTP breakdown, hit rates, volatility and jackpot parameters. An *RTP version* dropdown switches the whole workbook between 96%, 94% and 92%, and a *Versions* tab compares them side by side. Every mean is a live Excel formula, so editing a pay or a strip symbol recomputes the game.
4. **Design notes** ([`docs/design_notes.pdf`](docs/design_notes.pdf)) walk through the game decision by decision, with the maths behind each one: the probability space, ways, reel strips, Markov chains, renewal processes, the martingale, calibration to an RTP and hit frequency, volatility, verification and every panel of the Lab tab. Each chapter also says what would change, and by how much, if a design choice were made differently.

## How it is built

- **One engine.** The game engine is plain Python (`engine/`). The browser runs this exact code through Pyodide (Python compiled to WebAssembly) in a Web Worker that acts as the game server. The game you play is the same code that was verified, not a JavaScript copy of it.
- **The server keeps the state.** The page only animates results it is sent. The random number generator, the balance, the jackpot pots and the Half-Life decay timer all live in the worker, as they would on a regulated game server.
- **Fair presentation.** The two-scatter "anticipation" lights up only when the second scatter has actually landed. Wins smaller than the stake get no fanfare, because they are losses. Bonus Buys are kept out of the per-spin statistics.
- **No front-end libraries:** hand-written SVG charts and art, and synthesized Web Audio sound.

## Run it locally

```bash
pip install -r requirements.txt
python -m pytest                  # 53 tests: engine, calculator, simulator, PAR sheet, session
python tools/serve.py 8765        # then open http://127.0.0.1:8765
```

To rebuild after changing the maths:
1. `python -m calculator --rtp all` computes the exact report of every version.
2. `python tools/build_sessions.py --rtp 96` runs the 2,000-player bankroll fan (repeat for 94 and 92); each takes about 20 minutes.
3. `python tools/build_web.py` bundles everything for the browser, and `python tools/build_par.py` regenerates the PAR sheet.

To verify a change, run `python -m simulator --spins 1e8 --rtp 96`; it takes about 25 minutes on 8 cores.

---
*Play money only. This is a portfolio piece on slot mathematics; it involves no real-money gambling.*
