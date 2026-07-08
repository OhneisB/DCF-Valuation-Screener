"""Screener filters and ranking (offline demo provider)."""

from dataclasses import replace
from datetime import date

import pytest

from dcf_screener.config import Settings
from dcf_screener.providers import DEMO_TICKERS, DemoProvider
from dcf_screener.screener import passes_filters, screen
from dcf_screener.universe import load_universe, sp500_snapshot


@pytest.fixture
def provider(settings):
    return DemoProvider(settings)


def test_filters_reject_short_history(sample_fundamentals, settings):
    keep = dict(list(sorted(sample_fundamentals.fcf_history.items()))[-2:])
    f = replace(sample_fundamentals, fcf_history=keep) if hasattr(sample_fundamentals, "__dataclass_fields__") else sample_fundamentals
    f.fcf_history = keep
    assert "FCF history" in passes_filters(f, settings)


def test_filters_reject_negative_years(sample_fundamentals, settings):
    hist = dict(sample_fundamentals.fcf_history)
    for d in list(hist)[:4]:
        hist[d] = -1.0
    sample_fundamentals.fcf_history = hist
    assert "positive FCF" in passes_filters(sample_fundamentals, settings)


def test_filters_reject_small_caps(sample_fundamentals, settings):
    sample_fundamentals.market_cap = 1e8
    assert "market cap" in passes_filters(sample_fundamentals, settings)


def test_filters_pass(sample_fundamentals, settings):
    assert passes_filters(sample_fundamentals, settings) is None


def test_screen_sorted_by_mos(provider, settings):
    rows = screen(list(DEMO_TICKERS[:12]), provider, settings)
    assert len(rows) > 0
    mos = [r.margin_of_safety for r in rows]
    assert mos == sorted(mos, reverse=True)


def test_screen_min_mos_filter(provider, settings):
    rows = screen(list(DEMO_TICKERS[:12]), provider, settings, min_mos=0.10)
    assert all(r.margin_of_safety >= 0.10 for r in rows)


def test_screen_point_in_time(provider, settings):
    rows = screen(list(DEMO_TICKERS[:8]), provider, settings, as_of=date(2023, 6, 1))
    rows_now = screen(list(DEMO_TICKERS[:8]), provider, settings)
    assert rows and rows_now
    # different as-of dates must produce different prices
    r0 = {r.ticker: r.price for r in rows}
    r1 = {r.ticker: r.price for r in rows_now}
    common = set(r0) & set(r1)
    assert common and any(abs(r0[t] - r1[t]) > 1e-9 for t in common)


def test_universe_snapshot_loads():
    symbols = sp500_snapshot()
    assert len(symbols) > 400
    assert "AAPL" in symbols and "BRK-B" in symbols  # dot->dash normalization


def test_universe_comma_list():
    assert load_universe("aapl, msft") == ["AAPL", "MSFT"]


def test_universe_demo():
    assert load_universe("demo") == list(DEMO_TICKERS)


def test_universe_unknown_raises():
    with pytest.raises(ValueError):
        load_universe("does-not-exist")


def test_settings_overrides():
    s = Settings().with_overrides(min_market_cap=5e9, equity_risk_premium=None)
    assert s.min_market_cap == 5e9
    assert s.equity_risk_premium == 0.045  # None ignored
