"""The screener: value a ticker universe and rank by margin of safety."""

from __future__ import annotations

import logging
from datetime import date

from .config import Settings
from .dcf import value_company
from .models import ScreenRow
from .sensitivity import monte_carlo, sensitivity_matrix

log = logging.getLogger(__name__)


def passes_filters(f, settings: Settings) -> str | None:
    """Return a rejection reason, or None if the stock passes all filters."""
    if len(f.fcf_history) < settings.min_fcf_years:
        return f"FCF history {len(f.fcf_history)} < {settings.min_fcf_years} years"
    if f.positive_fcf_years < settings.min_positive_fcf_years:
        return f"only {f.positive_fcf_years} positive FCF years"
    if f.market_cap < settings.min_market_cap:
        return f"market cap {f.market_cap / 1e9:.1f}B below minimum"
    return None


def screen(
    tickers: list[str],
    provider,
    settings: Settings,
    as_of: date | None = None,
    min_mos: float | None = None,
    progress=None,
) -> list[ScreenRow]:
    """Value every ticker; return rows sorted by margin of safety (desc)."""
    risk_free = provider.risk_free_rate(as_of)
    rows: list[ScreenRow] = []
    for ticker in tickers:
        if progress:
            progress(ticker)
        try:
            f = provider.fundamentals(ticker, as_of=as_of)
        except Exception as exc:
            log.warning("%s: data error: %s", ticker, exc)
            continue
        if f is None:
            log.debug("%s: no data", ticker)
            continue
        reason = passes_filters(f, settings)
        if reason:
            log.debug("%s filtered out: %s", ticker, reason)
            continue
        try:
            r = value_company(f, risk_free, settings)
        except ValueError as exc:
            log.debug("%s not valuable via DCF: %s", ticker, exc)
            continue
        rows.append(
            ScreenRow(
                ticker=ticker,
                name=f.name,
                price=r.price,
                fair_value=r.fair_value,
                margin_of_safety=r.margin_of_safety,
                wacc=r.wacc,
                growth_initial=r.growth_initial,
                base_fcf=r.base_fcf,
                market_cap=f.market_cap,
                fcf_years=len(f.fcf_history),
                positive_fcf_years=f.positive_fcf_years,
            )
        )
    rows.sort(key=lambda r: r.margin_of_safety, reverse=True)
    if min_mos is not None:
        rows = [r for r in rows if r.margin_of_safety >= min_mos]
    return rows


def value_single(ticker: str, provider, settings: Settings, with_mc: bool = True):
    """Full single-stock valuation: DCF result, sensitivity matrix, Monte Carlo."""
    f = provider.fundamentals(ticker)
    if f is None:
        raise ValueError(f"No usable data for {ticker} (provider: {provider.name})")
    risk_free = provider.risk_free_rate()
    result = value_company(f, risk_free, settings)
    matrix = sensitivity_matrix(result, settings)
    mc = monte_carlo(f, result, settings) if with_mc else None
    return f, result, matrix, mc
