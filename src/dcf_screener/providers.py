"""Data providers.

Two implementations of the same interface:

* ``YFinanceProvider`` — live data from Yahoo Finance (fundamentals, prices,
  beta) for real screening and backtesting.
* ``DemoProvider`` — a fully deterministic synthetic dataset (seeded per
  ticker). It exists so the CLI, the tests and the backtest pipeline can run
  end-to-end in environments without market-data access, and so results are
  reproducible. Demo output is clearly labeled and must never be mistaken
  for real market data.

POINT-IN-TIME CONTRACT (look-ahead-bias avoidance):
``fundamentals(ticker, as_of=D)`` must only include fiscal years whose
statements were *published* by D. Since exact filing dates are not available
from Yahoo, we approximate publication as fiscal-year end +
``publication_lag_days`` (default 90). ``price_history(...)`` is truncated to
dates <= D by the caller (backtest) or via the ``end`` argument.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import date, timedelta

import numpy as np
import pandas as pd

from .config import Settings
from .models import Fundamentals

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Live provider (Yahoo Finance)
# ---------------------------------------------------------------------------

class YFinanceProvider:
    """Fetches fundamentals and prices from Yahoo Finance via yfinance.

    Note: Yahoo only serves ~4-5 annual statements. A "5-10 year" FCF history
    is therefore only partially reachable through this free source; the
    screener's ``min_fcf_years`` filter works on whatever is available. This
    is documented as a limitation in the README.
    """

    name = "yfinance"

    def __init__(self, settings: Settings):
        self.settings = settings
        self._price_cache: dict[str, pd.Series] = {}

    # -- helpers -----------------------------------------------------------

    @staticmethod
    def _row(frame: pd.DataFrame, *names: str) -> pd.Series | None:
        if frame is None or frame.empty:
            return None
        for name in names:
            if name in frame.index:
                return frame.loc[name]
        return None

    def _annual_series(self, frame_row: pd.Series | None) -> dict[date, float]:
        out: dict[date, float] = {}
        if frame_row is None:
            return out
        for col, val in frame_row.items():
            if pd.isna(val):
                continue
            d = pd.Timestamp(col).date()
            out[d] = float(val)
        return dict(sorted(out.items()))

    def _apply_pit(self, series: dict[date, float], as_of: date | None) -> dict[date, float]:
        """Drop fiscal years not yet published at ``as_of`` (see module docstring)."""
        if as_of is None:
            return series
        lag = timedelta(days=self.settings.publication_lag_days)
        return {d: v for d, v in series.items() if d + lag <= as_of}

    # -- interface -----------------------------------------------------------

    def fundamentals(self, ticker: str, as_of: date | None = None) -> Fundamentals | None:
        import yfinance as yf

        try:
            t = yf.Ticker(ticker)
            cashflow = t.cash_flow
            income = t.income_stmt
            balance = t.balance_sheet
            info = t.info or {}
        except Exception as exc:
            log.warning("%s: yfinance fetch failed: %s", ticker, exc)
            return None

        fcf_row = self._row(cashflow, "Free Cash Flow")
        if fcf_row is None:
            ocf = self._row(cashflow, "Operating Cash Flow", "Cash Flow From Continuing Operating Activities")
            capex = self._row(cashflow, "Capital Expenditure", "Purchase Of PPE")
            if ocf is not None and capex is not None:
                fcf_row = ocf + capex  # capex is negative in Yahoo statements
        fcf = self._apply_pit(self._annual_series(fcf_row), as_of)
        revenue = self._apply_pit(
            self._annual_series(self._row(income, "Total Revenue", "Operating Revenue")), as_of
        )
        if not fcf:
            return None

        # Effective tax rate from the most recent published income statement.
        tax_rate = None
        pretax = self._annual_series(self._row(income, "Pretax Income"))
        tax_prov = self._annual_series(self._row(income, "Tax Provision"))
        pretax = self._apply_pit(pretax, as_of)
        tax_prov = self._apply_pit(tax_prov, as_of)
        common = sorted(set(pretax) & set(tax_prov))
        if common and pretax[common[-1]] > 0:
            tax_rate = min(max(tax_prov[common[-1]] / pretax[common[-1]], 0.0), 0.40)

        interest = self._apply_pit(
            self._annual_series(self._row(income, "Interest Expense")), as_of
        )
        debt_series = self._apply_pit(
            self._annual_series(self._row(balance, "Total Debt")), as_of
        )
        cash_series = self._apply_pit(
            self._annual_series(
                self._row(
                    balance,
                    "Cash Cash Equivalents And Short Term Investments",
                    "Cash And Cash Equivalents",
                )
            ),
            as_of,
        )
        total_debt = debt_series[max(debt_series)] if debt_series else float(info.get("totalDebt") or 0.0)
        cash = cash_series[max(cash_series)] if cash_series else float(info.get("totalCash") or 0.0)

        price = self.spot_price(ticker, as_of)
        if price is None or price <= 0:
            return None
        shares = float(info.get("sharesOutstanding") or 0.0)
        if shares <= 0:
            return None
        # Point-in-time market cap: shares are current (minor inconsistency,
        # documented), but the price is the as-of price.
        market_cap = shares * price

        return Fundamentals(
            ticker=ticker,
            name=str(info.get("shortName") or ticker),
            currency=str(info.get("currency") or "USD"),
            as_of=as_of,
            fcf_history=fcf,
            revenue_history=revenue,
            shares_outstanding=shares,
            total_debt=total_debt,
            cash=cash,
            beta=(float(info["beta"]) if info.get("beta") is not None else None),
            market_cap=market_cap,
            price=price,
            tax_rate=tax_rate,
            interest_expense=(interest[max(interest)] if interest else None),
        )

    def price_history(self, ticker: str, start: date, end: date) -> pd.Series:
        import yfinance as yf

        key = ticker
        if key not in self._price_cache:
            hist = yf.Ticker(ticker).history(start="2015-01-01", auto_adjust=True)
            if hist.empty:
                return pd.Series(dtype=float)
            closes = hist["Close"]
            closes.index = pd.to_datetime(closes.index).tz_localize(None)
            self._price_cache[key] = closes
        closes = self._price_cache[key]
        return closes[(closes.index.date >= start) & (closes.index.date <= end)]

    def spot_price(self, ticker: str, as_of: date | None = None) -> float | None:
        end = as_of or date.today()
        series = self.price_history(ticker, end - timedelta(days=14), end)
        if series.empty:
            return None
        return float(series.iloc[-1])

    def risk_free_rate(self, as_of: date | None = None) -> float:
        from .fred import get_risk_free_rate

        return get_risk_free_rate(self.settings, as_of)


# ---------------------------------------------------------------------------
# Offline demo provider (deterministic synthetic data)
# ---------------------------------------------------------------------------

DEMO_TICKERS: tuple[str, ...] = (
    "AAPL", "MSFT", "GOOGL", "AMZN", "META", "NVDA", "JPM", "V", "MA", "PG",
    "JNJ", "UNH", "HD", "KO", "PEP", "MRK", "ABBV", "CVX", "XOM", "WMT",
    "CSCO", "ORCL", "ADBE", "CRM", "INTC", "TXN", "QCOM", "MCD", "NKE", "DIS",
    "IBM", "CAT", "DE", "MMM", "GE", "HON", "UNP", "UPS", "LMT", "T",
)

_DEMO_START = date(2018, 1, 1)
_DEMO_END = date(2026, 7, 1)


def _seed(ticker: str, salt: str = "") -> int:
    return int.from_bytes(hashlib.sha256(f"{ticker}|{salt}".encode()).digest()[:8], "big")


class DemoProvider:
    """Deterministic synthetic market data (NOT real market data).

    Every ticker gets its own RNG seeded from its symbol, so all numbers are
    stable across runs and machines. Fundamentals follow simple growth
    processes; prices follow a geometric random walk whose drift is loosely
    tied to the fundamental growth so that the whole pipeline (screener,
    backtest, reports) produces coherent, reproducible output offline.
    """

    name = "demo"

    def __init__(self, settings: Settings):
        self.settings = settings
        self._price_cache: dict[str, pd.Series] = {}

    # -- synthetic generators ------------------------------------------------

    def _profile(self, ticker: str) -> dict:
        rng = np.random.default_rng(_seed(ticker, "profile"))
        revenue0 = float(rng.uniform(20e9, 350e9))
        growth = float(rng.uniform(0.02, 0.14))
        margin = float(rng.uniform(0.08, 0.28))
        beta = float(rng.uniform(0.7, 1.6))
        shares = float(rng.uniform(0.8e9, 8e9))
        debt_ratio = float(rng.uniform(0.05, 0.5))
        cash_ratio = float(rng.uniform(0.02, 0.25))
        # Fiscal years end in September or December, staggered per ticker.
        fy_month = 9 if rng.random() < 0.3 else 12
        return {
            "revenue0": revenue0,
            "growth": growth,
            "margin": margin,
            "beta": beta,
            "shares": shares,
            "debt_ratio": debt_ratio,
            "cash_ratio": cash_ratio,
            "fy_month": fy_month,
        }

    def fundamentals(self, ticker: str, as_of: date | None = None) -> Fundamentals | None:
        if ticker == "SPY":
            return None
        p = self._profile(ticker)
        rng = np.random.default_rng(_seed(ticker, "fundamentals"))
        fcf: dict[date, float] = {}
        revenue: dict[date, float] = {}
        rev = p["revenue0"]
        for year in range(_DEMO_START.year, _DEMO_END.year):
            fy_end = date(year, p["fy_month"], 30 if p["fy_month"] == 9 else 31)
            rev *= 1.0 + p["growth"] + rng.normal(0, 0.03)
            margin = max(p["margin"] + rng.normal(0, 0.025), 0.01)
            revenue[fy_end] = rev
            fcf[fy_end] = rev * margin

        # POINT-IN-TIME: identical rule to the live provider — a fiscal year is
        # only visible `publication_lag_days` after its end. This is what the
        # backtest relies on to avoid look-ahead bias.
        if as_of is not None:
            lag = timedelta(days=self.settings.publication_lag_days)
            fcf = {d: v for d, v in fcf.items() if d + lag <= as_of}
            revenue = {d: v for d, v in revenue.items() if d + lag <= as_of}
        if not fcf:
            return None

        price = self.spot_price(ticker, as_of)
        if price is None:
            return None
        last_rev = revenue[max(revenue)]
        return Fundamentals(
            ticker=ticker,
            name=f"{ticker} (synthetic demo)",
            as_of=as_of,
            fcf_history=fcf,
            revenue_history=revenue,
            shares_outstanding=p["shares"],
            total_debt=last_rev * p["debt_ratio"],
            cash=last_rev * p["cash_ratio"],
            beta=p["beta"],
            market_cap=p["shares"] * price,
            price=price,
            tax_rate=0.21,
            interest_expense=None,
        )

    def _full_prices(self, ticker: str) -> pd.Series:
        if ticker in self._price_cache:
            return self._price_cache[ticker]
        p = self._profile(ticker) if ticker != "SPY" else None
        rng = np.random.default_rng(_seed(ticker, "prices"))
        idx = pd.bdate_range(_DEMO_START, _DEMO_END)
        n = len(idx)
        if ticker == "SPY":
            drift, vol, start_price = 0.09, 0.17, 400.0
        else:
            drift = 0.02 + 0.9 * p["growth"] + rng.normal(0, 0.02)
            vol = 0.18 + 0.15 * (p["beta"] - 1.0)
            # Anchor the price to a crude per-share value (15x FCF) times a
            # random mispricing factor, so demo margins of safety span a
            # plausible under-/overvalued range instead of being arbitrary.
            value_anchor = p["revenue0"] * p["margin"] * 15.0 / p["shares"]
            start_price = value_anchor * float(rng.uniform(0.6, 1.8))
        dt = 1 / 252
        rets = rng.normal((drift - 0.5 * vol**2) * dt, vol * np.sqrt(dt), n)
        series = pd.Series(start_price * np.exp(np.cumsum(rets)), index=idx)
        self._price_cache[ticker] = series
        return series

    def price_history(self, ticker: str, start: date, end: date) -> pd.Series:
        s = self._full_prices(ticker)
        return s[(s.index.date >= start) & (s.index.date <= end)]

    def spot_price(self, ticker: str, as_of: date | None = None) -> float | None:
        end = as_of or _DEMO_END
        s = self.price_history(ticker, end - timedelta(days=14), end)
        return float(s.iloc[-1]) if not s.empty else None

    def risk_free_rate(self, as_of: date | None = None) -> float:
        # Smooth synthetic 10Y yield around 3-4.5 % depending on the year.
        d = as_of or _DEMO_END
        t = (d.year - 2018) + d.month / 12
        return float(0.025 + 0.01 * np.sin(t / 2.5) + 0.0015 * t)


def get_provider(offline: bool, settings: Settings):
    return DemoProvider(settings) if offline else YFinanceProvider(settings)
