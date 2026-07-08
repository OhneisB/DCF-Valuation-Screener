"""Backtest metrics and point-in-time (look-ahead) guarantees."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from dcf_screener.backtest import (
    _shift_months,
    max_drawdown,
    rebalance_dates,
    run_backtest,
    sharpe_ratio,
)
from dcf_screener.providers import DemoProvider


@pytest.fixture
def provider(settings):
    return DemoProvider(settings)


class TestMetrics:
    def test_max_drawdown_known_series(self):
        # 100 -> 120 -> 60 -> 90: worst peak-to-trough = 60/120 - 1 = -50 %
        curve = pd.Series([100.0, 120.0, 60.0, 90.0])
        assert max_drawdown(curve) == pytest.approx(-0.5)

    def test_max_drawdown_monotonic_rise_is_zero(self):
        assert max_drawdown(pd.Series([1.0, 2.0, 3.0])) == pytest.approx(0.0)

    def test_sharpe_known_value(self):
        # constant daily return has zero std -> handled as 0
        assert sharpe_ratio(pd.Series([0.01, 0.01, 0.01]), rf_annual=0.0) == 0.0
        rng = np.random.default_rng(0)
        daily = pd.Series(rng.normal(0.001, 0.01, 5000))
        s = sharpe_ratio(daily, rf_annual=0.0)
        # E[r]/sigma * sqrt(252) ~ 0.1 * 15.87 ~ 1.59
        assert s == pytest.approx(0.001 / 0.01 * np.sqrt(252), rel=0.15)


class TestDates:
    def test_rebalance_dates_semiannual(self):
        dates = rebalance_dates(8, end=date(2026, 7, 1), months=6)
        assert len(dates) == 8
        assert dates[0] == date(2022, 7, 1)
        assert dates[-1] == date(2026, 1, 1)

    def test_shift_months_year_wrap(self):
        assert _shift_months(date(2026, 1, 15), -6) == date(2025, 7, 15)


class TestPointInTime:
    """The core anti-look-ahead guarantees."""

    def test_fundamentals_respect_publication_lag(self, provider, settings):
        as_of = date(2024, 1, 15)
        f = provider.fundamentals("AAPL", as_of=as_of)
        lag = timedelta(days=settings.publication_lag_days)
        assert f is not None and f.fcf_history
        for fy_end in f.fcf_history:
            # every visible statement was published (fy_end + lag) before as_of
            assert fy_end + lag <= as_of

    def test_statement_becomes_visible_only_after_lag(self, provider, settings):
        """A fiscal year must NOT be visible the day before its publication
        date (fy end + lag) and MUST be visible from that day on."""
        full = provider.fundamentals("JPM")  # no as_of -> full history
        fy_end = sorted(full.fcf_history)[-2]  # a past fiscal year end
        lag = timedelta(days=settings.publication_lag_days)
        before = provider.fundamentals("JPM", as_of=fy_end + lag - timedelta(days=1))
        after = provider.fundamentals("JPM", as_of=fy_end + lag)
        assert fy_end not in before.fcf_history
        assert fy_end in after.fcf_history

    def test_price_history_truncated(self, provider):
        as_of = date(2023, 6, 1)
        series = provider.price_history("MSFT", date(2023, 1, 1), as_of)
        assert (series.index.date <= as_of).all()

    def test_spot_price_uses_as_of(self, provider):
        p_past = provider.spot_price("MSFT", as_of=date(2022, 6, 1))
        p_now = provider.spot_price("MSFT")
        assert p_past is not None and p_now is not None
        assert p_past != p_now


class TestEndToEnd:
    def test_backtest_runs_and_is_reproducible(self, provider, settings):
        universe = ["AAPL", "MSFT", "GOOGL", "AMZN", "META", "NVDA", "JPM", "V", "MA", "PG"]
        result, equity, bench = run_backtest(
            universe, provider, settings,
            universe_name="demo", n_periods=4, top_n=5,
            end=date(2026, 6, 1),
        )
        assert len(result.periods) == 4
        assert result.strategy.max_drawdown <= 0
        assert 0.0 <= result.hit_rate <= 1.0
        assert equity.iloc[0] == pytest.approx(1.0, abs=0.05)
        # deterministic demo data -> identical second run
        result2, equity2, _ = run_backtest(
            universe, provider, settings,
            universe_name="demo", n_periods=4, top_n=5,
            end=date(2026, 6, 1),
        )
        assert result2.strategy.total_return == pytest.approx(result.strategy.total_return)
        pd.testing.assert_series_equal(equity, equity2)
