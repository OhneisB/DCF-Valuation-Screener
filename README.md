# DCF Valuation Screener

A stock screener built on **discounted-cash-flow (DCF) valuation**: a two-stage
FCFF model values every stock in a universe (default: S&P 500), ranks by
**margin of safety**, and ships with a sensitivity matrix, a Monte Carlo mode
and a **point-in-time backtest**.

> ⚠️ **Disclaimer — no investment advice.** This is an educational open-source
> project. DCF models are extremely sensitive to their assumptions; nothing in
> this repository is a recommendation to buy or sell any security. Do your own
> research.

📄 Deutsche Dokumentation: [`docs/dokumentation.pdf`](docs/dokumentation.pdf)

---

## Features

- **Two-stage FCFF DCF engine** — inputs pulled automatically per ticker via
  `yfinance`: free-cash-flow history, revenue growth, margins, net debt,
  shares outstanding.
- **WACC from live data** — risk-free rate from FRED (10Y Treasury, `DGS10`),
  configurable equity risk premium (default 4.5 %), beta from Yahoo Finance,
  capital structure from the balance sheet.
- **Disciplined terminal value** — Gordon growth with the terminal growth rate
  **hard-capped at the risk-free rate** (and kept below WACC).
- **Sensitivity matrix** — fair value across WACC ± 1.5 pp × terminal growth ± 1.0 pp.
- **Monte Carlo mode** — 10,000 runs over growth and margin distributions,
  reported as fair-value percentiles and P(undervalued).
- **Screener** — any ticker list (default: S&P 500 constituents loaded live
  from Wikipedia), filters for FCF-history length, positive-FCF years and
  market cap, ranked by margin of safety.
- **Point-in-time backtest** — 8 semiannual rebalances over 4 years, top-20 by
  margin of safety, equal weight, 6-month holding period, benchmarked
  against SPY.
- Output as console tables (rich), CSV and Markdown reports.

## Installation

Requires Python ≥ 3.11 and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/OhneisB/DCF-Valuation-Screener.git
cd DCF-Valuation-Screener
uv sync --all-extras

# secrets: never committed — copy the template and add your own key
cp .env.example .env         # add FRED_API_KEY (free: fred.stlouisfed.org)
```

Without a FRED key the screener falls back to the ^TNX quote from Yahoo
Finance, then to a static default (4.2 %).

## Usage

```bash
# Single valuation with sensitivity matrix + Monte Carlo percentiles
uv run dcf AAPL

# Screen the S&P 500, require a margin of safety of at least 25 %
uv run dcf screen --universe sp500 --min-mos 0.25 --csv screen.csv --md screen.md

# Point-in-time backtest (8 semiannual periods, top 20, 6-month holds)
uv run dcf backtest --universe sp500 --periods 8 --top 20 --out backtest

# No market-data access? Everything also runs on a deterministic,
# clearly-labeled synthetic demo dataset:
uv run dcf AAPL --offline
uv run dcf screen --universe demo --offline
uv run dcf backtest --universe demo --offline --end 2026-06-01
```

Useful flags: `--erp 0.05` (equity risk premium), `--terminal-growth 0.02`,
`--years 7` (explicit projection horizon), `--min-fcf-years`, `--min-mcap`.

## Methodology

### 1. Free cash flow to the firm (FCFF)

Per ticker the engine pulls up to ~5 annual statements (a Yahoo limitation,
see [Limitations](#limitations)) and derives:

- **Base FCF** = median of the last three fiscal years (robust to one-off swings),
- **Initial growth g₁** = mean of FCF CAGR and revenue CAGR, clamped to [−5 %, +25 %],
- growth **fades linearly** from g₁ to the terminal growth g_T over N = 5 years:

```text
FCFF_t = FCFF_base · Π_{i=1..t} (1 + g_i),   g_i = linspace(g₁, g_T, N)
```

### 2. Discount rate (WACC)

```text
k_e  = r_f + β · ERP                      (CAPM; β clamped to [0.4, 2.5])
k_d  = interest expense / total debt      (clamped to [r_f, r_f + 8pp])
WACC = E/(D+E) · k_e + D/(D+E) · k_d · (1 − τ)
```

with `r_f` = 10Y US Treasury yield (FRED `DGS10`, live), `ERP` = 4.5 % by
default, `E` = market cap, `D` = total debt, `τ` = effective tax rate from the
income statement.

### 3. Terminal value (Gordon growth, hard-capped)

```text
g_T  = min(g_config, r_f, WACC − 0.5pp)          ← hard cap: no firm outgrows
TV_N = FCFF_N · (1 + g_T) / (WACC − g_T)            the economy forever
```

### 4. Fair value & margin of safety

```text
EV         = Σ_t FCFF_t/(1+WACC)^t + TV_N/(1+WACC)^N
Equity     = EV − net debt
Fair value = Equity / shares outstanding
MoS        = 1 − price / fair value
```

### Reading the sensitivity matrix

Rows vary WACC ± 1.5 pp, columns vary terminal growth ± 1.0 pp. Green cells
are above the current price. If a valuation is only green in the
cheap-discount/high-growth corner, the margin of safety is fragile; a robust
candidate is green across most of the grid.

### Reading the Monte Carlo percentiles

10,000 draws over the initial growth (`N(g₁, 3pp)`), the sustainable FCF
margin (`N(1, 15 %)` scaling factor) and terminal growth (`N(g_T, 0.5pp)`,
still hard-capped at r_f). P5/P25/median/P75/P95 of the fair value plus
**P(undervalued)** = share of draws with fair value above the current price.
The interquartile range is a direct read on how assumption-sensitive the
valuation is.

## Backtest

Simulated strategy: at each of **8 semiannual rebalancing dates** (last 4
years), run the screener **using only data available on that date**, buy the
**top 20 by margin of safety**, equal-weighted, hold **6 months**, repeat.
Benchmark: SPY.

Look-ahead bias is explicitly avoided (see `src/dcf_screener/backtest.py`):

1. **Fundamentals**: a fiscal year is only visible 90 days after period end
   (publication lag) — an annual report dated 2023-12-31 is invisible to the
   screener on 2024-01-15.
2. **Prices**: the screener sees prices only up to the as-of date; entries use
   the first close *on or after* the rebalancing date.
3. **Risk-free rate**: taken as of each rebalancing date.

### Results (⚠️ synthetic demo data)

This repository was built in an environment **without market-data network
access**, so the committed results in [`backtest/results.json`](backtest/results.json)
come from the deterministic **synthetic demo dataset** — they demonstrate the
pipeline, **not** the real-world performance of the strategy. Reproduce them
with `uv run dcf backtest --universe demo --offline --end 2026-06-01`, or run
`uv run dcf backtest` on a machine with network access for real data.

| Metric (2022-06 → 2026-06, demo data) | Strategy | SPY |
|---|---:|---:|
| Total return | +71.2 % | +48.4 % |
| CAGR | +14.4 % | +10.4 % |
| Max drawdown | −4.1 % | −23.6 % |
| Sharpe ratio | 1.92 | 0.41 |
| Hit rate vs SPY | 48 % | — |

![Equity curve](backtest/equity_curve.png)

Note the implausibly small strategy drawdown: demo price paths are
*independent* random walks, so a 20-stock average diversifies away almost all
volatility. Real stocks share a market factor; expect materially larger
drawdowns with live data.

## Limitations

Honesty section — read before using any output:

- **Survivorship bias (major!)**: the universe is **today's** S&P 500
  membership (live from Wikipedia, or the bundled static snapshot). Companies
  that were delisted, acquired or dropped after poor performance are missing
  at *past* rebalancing dates, which systematically **inflates backtest
  results**. A clean study needs point-in-time constituent lists (commercial
  data).
- **Short statement history**: Yahoo serves only ~4–5 annual statements, so
  "5–10 years of FCF" is aspirational for the free data source and early
  backtest dates see even less. The `min_fcf_years` filter works on whatever
  is available.
- **Stale shares/beta in the backtest**: historical shares outstanding and
  betas aren't available from Yahoo, so current values are used at past dates.
- **Committed backtest results are synthetic** (see above) because this repo
  was built without market-data access.
- **Model simplifications**: constant WACC across the projection, no
  mid-year convention, no dilution/SBC adjustment, net debt at book value,
  no scenario-dependent capital structure. DCF fair values are *estimates
  with wide error bars* — that is exactly what the sensitivity matrix and
  Monte Carlo percentiles are for.
- Yahoo Finance data quality varies; some tickers fail to parse and are
  skipped (logged with `-v`).

## Development

```bash
uv run pytest          # 48 tests, offline, incl. hand-computed DCF fixtures
uv run ruff check src tests
```

The DCF math is verified against hand-computed reference cases, e.g. constant
growth collapsing to the Gordon perpetuity `EV = FCFF₁/(WACC − g) = 1275.00`.
CI (GitHub Actions) runs lint, tests and offline CLI smoke tests on
Python 3.11 and 3.12.

## License

MIT — see [LICENSE](LICENSE).
