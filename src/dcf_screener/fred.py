"""Risk-free rate from FRED (10Y US Treasury, series DGS10).

Fallback chain:
  1. FRED API (requires FRED_API_KEY in the environment / .env)
  2. Yahoo Finance ^TNX quote (10Y yield * 10 in index points)
  3. Static default from Settings

For point-in-time use (backtest) pass ``as_of``: the latest observation at or
before that date is returned, so no future yield leaks into the past.
"""

from __future__ import annotations

import logging
from datetime import date

import requests

from .config import Settings

log = logging.getLogger(__name__)

FRED_URL = "https://api.stlouisfed.org/fred/series/observations"


def risk_free_from_fred(settings: Settings, as_of: date | None = None) -> float | None:
    if not settings.fred_api_key:
        return None
    params = {
        "series_id": "DGS10",
        "api_key": settings.fred_api_key,
        "file_type": "json",
        "sort_order": "desc",
        "limit": 20,
    }
    if as_of is not None:
        params["observation_end"] = as_of.isoformat()
    try:
        resp = requests.get(FRED_URL, params=params, timeout=15)
        resp.raise_for_status()
        for obs in resp.json().get("observations", []):
            if obs.get("value") not in (".", "", None):
                return float(obs["value"]) / 100.0
    except (requests.RequestException, ValueError, KeyError) as exc:
        log.warning("FRED lookup failed: %s", exc)
    return None


def risk_free_from_yahoo(as_of: date | None = None) -> float | None:
    """^TNX quotes the 10Y yield in percent (e.g. 4.25). Only for live use;
    for historical as-of dates we use the truncated ^TNX history."""
    try:
        import yfinance as yf

        hist = yf.Ticker("^TNX").history(period="3mo")
        if hist.empty:
            return None
        if as_of is not None:
            hist = hist[hist.index.date <= as_of]
            if hist.empty:
                return None
        return float(hist["Close"].iloc[-1]) / 100.0
    except Exception as exc:  # yfinance raises many different things
        log.warning("Yahoo ^TNX lookup failed: %s", exc)
        return None


def get_risk_free_rate(settings: Settings, as_of: date | None = None) -> float:
    for source in (
        lambda: risk_free_from_fred(settings, as_of),
        lambda: risk_free_from_yahoo(as_of),
    ):
        rate = source()
        if rate is not None and 0.0 < rate < 0.20:
            return rate
    log.warning("Falling back to static risk-free rate %.2f%%", settings.default_risk_free * 100)
    return settings.default_risk_free
