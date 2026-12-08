# Schrödinger's Cat: a slot game with its maths in the open

**[Play it in the browser](https://USERNAME.github.io/REPO/)**: play money only, no sign-up. The first visit downloads about 10 MB of Python.

![The game on the left, live statistics on the right](docs/img/game.png)

A complete 5×3, 243-ways video slot designed from the maths up. The left half is the game. The right half shows, while you play, how your results compare with the exact theory: RTP convergence with PAR-style confidence limits, a bankroll fan from 2,000 simulated players, the win distribution against the exact probabilities, and a z-score table. **Leave for the night** lets a simulated lab play up to a million spins on the same jackpot pots, so you can watch the law of large numbers do its work.

## The game in numbers

| | |
|---|---|
| RTP | **96.00%**: base game 58.27%, bonuses 28.76% (after the max-win cap), Half-Life 3.01%, jackpots 5.95% |
| Volatility | σ = 9.94 bets per round, VI(90%) = 16.4; 13.1 bets at €1 with jackpots and Half-Life |
| Hit frequency | 1 in 3.99 |
| Bonus trigger | 1 in 186 spins; Bonus Buy at 55.8× (RTP 96.08%) |
| Max win | 5,000× the bet, hit 1 in 377,000 rounds |
| Jackpots | three must-drop-by pots (MINI, MINOR, MAJOR) |

**Features, and the maths behind each one**
- **Mystery box (superposition):** every BOX symbol collapses to the same paying symbol after the reels stop. This is a shared draw, so the wins are computed by conditioning on it.
- **The cat is alive or dead (p = ½):** the bonus is a mixture of two features.
  - *Nine Lives:* free spins as an absorbing random walk on the lives count. I solve its length with the fundamental matrix, its mean win with Wald's identity, and its full distribution with characteristic functions (FFT). The walk sits close to criticality, which makes the feature sensitive to tuning.
  - *Hold & Win:* a finite Markov chain on the number of coins. The win is a compound sum, and P(Grand) is very sensitive to the per-cell probability q.
- **Progressive jackpots:** a renewal process. The renewal–reward theorem gives each pot's RTP, and the chance of a drop is proportional to the bet.
- **Geiger meter → Half-Life:** a crash game whose prize doubles every 1.5 s until the nucleus decays at an exponential time with the same half-life. The prize is a martingale, so every collecting strategy has the same expected value. The meter pays at the average bet, so changing your bet cannot game it.

## How the numbers are checked

1. **An exact calculator** (`calculator/`) computes every figure above with no simulation: full enumeration of the reels, Markov chains for the features, and renewal theory for the pots. Every closed form is cross-checked against brute force.
2. **A Monte Carlo simulator** (`simulator/`) runs the real game engine for 10⁸ spins. It compares 29 statistics with the calculator, using batch means over independent renewal blocks. Result: max |z| = 2.44, χ² p-value = 0.80.
3. **A PAR sheet** ([`docs/par/SchrodingersCat_PAR.xlsx`](docs/par/SchrodingersCat_PAR.xlsx)) is the industry-format summary: paytable, reel strips, RTP breakdown, hit rates, volatility and jackpot parameters.
4. **A 15-page maths write-up** ([`docs/tutorial/maths_tutorial.pdf`](docs/tutorial/maths_tutorial.pdf)) derives all of it step by step.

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
1. `python -m calculator` computes the exact report.
2. `python tools/build_sessions.py` runs the 2,000-player bankroll fan; it takes about 20 minutes.
3. `python tools/build_web.py` bundles everything for the browser.

To verify a change, run `python -m simulator --spins 1e8`; it takes about 25 minutes on 8 cores. Add `?debug` to the URL to show a button that fills the Geiger meter.

---
*Play money only. This is a portfolio piece on slot mathematics; it involves no real-money gambling.*
