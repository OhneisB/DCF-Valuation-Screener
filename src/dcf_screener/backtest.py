"""Point-in-time backtest of the DCF screener.

Strategy simulated:
  * 8 semiannual rebalancing dates (default: last 4 years).
  * On each date, run the screener with ONLY data available at that date
    (point-in-time fundamentals + truncated price history — see the
    look-ahead notes below), buy the top 20 by margin of safety,
    equal-weighted, hold 6 months, then rebalance into the next selection.
  * Benchmark: SPY over the same dates.

LOOK-AHEAD-BIAS AVOIDANCE — the three rules this module enforces:
  1. Fundamentals: ``provider.fundamentals(t, as_of=D)`` only returns fiscal
     years whose statements were published by D (fiscal year end +
     ``publication_lag_days``). An annual report dated 2023-12-31 is NOT
     visible to the screener on 2024-01-01; it becomes visible ~2024-03-31.
  2. Prices: the entry price is the first close ON OR AFTER the as-of date;
     the screener itself only sees prices up to the as-of date.
  3. Risk-free rate: taken as of the rebalancing date, never today's rate.

KNOWN, UNAVOIDABLE BIASES (documented in README + PDF):
  * Survivorship bias: the universe is TODAY'S S&P 500 membership; delisted
    losers are absent, which inflates results.
  * Yahoo serves only ~4-5 annual statements, so early rebalancing dates see
    a short FCF history; current shares outstanding and betas are used for
    past dates because historical values are not available from this source.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from .config import Settings
from .screener import screen

log = logging.getLogger(__name__)

TRADING_DAYS = 252


@dataclass
class Position:
    ticker: str
    entry_date: str
    exit_date: str
    entry_price: float
    exit_price: float
    ret: float
    benchmark_ret: float
    margin_of_safety: float


@dataclass
class PeriodResult:
    as_of: str
    n_positions: int
    portfolio_return: float
    benchmark_return: float
    positions: list[Position] = field(default_factory=list)


@dataclass
class BacktestMetrics:
    total_return: float
    cagr: float
    max_drawdown: float
    sharpe: float
    volatility: float


@dataclass
class BacktestResult:
    data_source: str
    universe: str
    start: str
    end: str
    top_n: int
    holding_months: int
    strategy: BacktestMetrics
    benchmark: BacktestMetrics
    hit_rate: float                     # share of positions beating SPY
    periods: list[PeriodResult] = field(default_factory=list)


def rebalance_dates(n_periods: int, end: date, months: int = 6) -> list[date]:
    """n semiannual as-of dates; the last holding period ends at ``end``."""
    dates = []
    d = end
    for _ in range(n_periods):
        d = _shift_months(d, -months)
        dates.append(d)
    return sorted(dates)


def _shift_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    year = d.year + m // 12
    month = m % 12 + 1
    day = min(d.day, 28)
    return date(year, month, day)


def _entry_exit(series: pd.Series, start: date, end: date) -> tuple[float, float] | None:
    """First close on/after start, last close on/before end (no look-ahead:
    the entry uses the next available trading day, never an earlier one)."""
    if series.empty:
        return None
    after = series[series.index.date >= start]
    upto = series[series.index.date <= end]
    if after.empty or upto.empty:
        return None
    entry, exit_ = float(after.iloc[0]), float(upto.iloc[-1])
    if entry <= 0:
        return None
    return entry, exit_


def max_drawdown(curve: pd.Series) -> float:
    peak = curve.cummax()
    return float((curve / peak - 1.0).min())


def sharpe_ratio(daily_returns: pd.Series, rf_annual: float) -> float:
    if daily_returns.std() == 0 or daily_returns.empty:
        return 0.0
    excess = daily_returns - rf_annual / TRADING_DAYS
    return float(excess.mean() / daily_returns.std() * np.sqrt(TRADING_DAYS))


def _metrics(curve: pd.Series, rf_annual: float) -> BacktestMetrics:
    total = float(curve.iloc[-1] / curve.iloc[0] - 1.0)
    years = max((curve.index[-1] - curve.index[0]).days / 365.25, 1e-9)
    daily = curve.pct_change().dropna()
    return BacktestMetrics(
        total_return=total,
        cagr=float((1 + total) ** (1 / years) - 1),
        max_drawdown=max_drawdown(curve),
        sharpe=sharpe_ratio(daily, rf_annual),
        volatility=float(daily.std() * np.sqrt(TRADING_DAYS)),
    )


def run_backtest(
    universe: list[str],
    provider,
    settings: Settings,
    *,
    universe_name: str = "sp500",
    n_periods: int = 8,
    top_n: int = 20,
    holding_months: int = 6,
    end: date | None = None,
    progress=None,
) -> tuple[BacktestResult, pd.Series, pd.Series]:
    """Run the backtest; returns (result, strategy_curve, benchmark_curve)."""
    end = end or date.today()
    dates = rebalance_dates(n_periods, end, holding_months)

    periods: list[PeriodResult] = []
    strategy_curves: list[pd.Series] = []
    rf_rates: list[float] = []

    for as_of in dates:
        hold_end = min(_shift_months(as_of, holding_months), end)
        if progress:
            progress(f"rebalance {as_of.isoformat()}")
        rf_rates.append(provider.risk_free_rate(as_of))

        # The screener sees ONLY point-in-time data (rule 1-3 above).
        rows = screen(universe, provider, settings, as_of=as_of)[:top_n]
        if not rows:
            log.warning("%s: screener produced no candidates, skipping period", as_of)
            continue

        spy = provider.price_history("SPY", as_of, hold_end)
        spy_pair = _entry_exit(spy, as_of, hold_end)
        spy_ret = spy_pair[1] / spy_pair[0] - 1.0 if spy_pair else 0.0

        positions: list[Position] = []
        normalized: list[pd.Series] = []
        for row in rows:
            series = provider.price_history(row.ticker, as_of, hold_end)
            pair = _entry_exit(series, as_of, hold_end)
            if pair is None:
                continue
            entry, exit_ = pair
            positions.append(
                Position(
                    ticker=row.ticker,
                    entry_date=as_of.isoformat(),
                    exit_date=hold_end.isoformat(),
                    entry_price=entry,
                    exit_price=exit_,
                    ret=exit_ / entry - 1.0,
                    benchmark_ret=spy_ret,
                    margin_of_safety=row.margin_of_safety,
                )
            )
            normalized.append(series / entry)
        if not positions:
            continue

        # Equal-weighted daily curve for this holding period.
        period_curve = pd.concat(normalized, axis=1).ffill().mean(axis=1)
        strategy_curves.append(period_curve)
        periods.append(
            PeriodResult(
                as_of=as_of.isoformat(),
                n_positions=len(positions),
                portfolio_return=float(np.mean([p.ret for p in positions])),
                benchmark_return=spy_ret,
                positions=positions,
            )
        )

    if not periods:
        raise RuntimeError("Backtest produced no valid periods")

    # Chain period curves into one equity curve (rebalancing = reinvest 100%).
    equity = pd.Series(dtype=float)
    level = 1.0
    for curve in strategy_curves:
        scaled = curve * level
        equity = pd.concat([equity, scaled[~scaled.index.isin(equity.index)]])
        level = float(scaled.iloc[-1])
    equity = equity.sort_index()

    bench_start = date.fromisoformat(periods[0].as_of)
    spy_full = provider.price_history("SPY", bench_start, end)
    spy_curve = spy_full / float(spy_full.iloc[0])
    spy_curve = spy_curve[spy_curve.index.isin(equity.index)]

    avg_rf = float(np.mean(rf_rates)) if rf_rates else settings.default_risk_free
    all_positions = [p for pr in periods for p in pr.positions]
    hit_rate = float(np.mean([p.ret > p.benchmark_ret for p in all_positions]))

    result = BacktestResult(
        data_source=provider.name,
        universe=universe_name,
        start=periods[0].as_of,
        end=end.isoformat(),
        top_n=top_n,
        holding_months=holding_months,
        strategy=_metrics(equity, avg_rf),
        benchmark=_metrics(spy_curve, avg_rf),
        hit_rate=hit_rate,
        periods=periods,
    )
    return result, equity, spy_curve


def save_results(
    result: BacktestResult,
    equity: pd.Series,
    benchmark: pd.Series,
    out_dir: Path,
) -> tuple[Path, Path]:
    """Write results.json and the equity-curve PNG."""
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "results.json"
    json_path.write_text(json.dumps(asdict(result), indent=2))

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, (ax, ax_dd) = plt.subplots(
        2, 1, figsize=(10, 6.5), sharex=True, height_ratios=[3, 1],
        gridspec_kw={"hspace": 0.08},
    )
    ax.plot(equity.index, equity.values, label="DCF Top-20 (equal weight)", color="#4053d3", lw=1.8)
    ax.plot(benchmark.index, benchmark.values, label="SPY", color="#a0a0a0", lw=1.5)
    ax.set_ylabel("Growth of $1")
    source_note = "SYNTHETIC DEMO DATA" if result.data_source == "demo" else "Yahoo Finance data"
    ax.set_title(f"DCF screener backtest vs. SPY  ({result.start} → {result.end}, {source_note})")
    ax.legend(frameon=False)
    ax.grid(alpha=0.25)

    dd = equity / equity.cummax() - 1.0
    ax_dd.fill_between(dd.index, dd.values, 0, color="#4053d3", alpha=0.35)
    ax_dd.set_ylabel("Drawdown")
    ax_dd.grid(alpha=0.25)

    png_path = out_dir / "equity_curve.png"
    fig.savefig(png_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return json_path, png_path
