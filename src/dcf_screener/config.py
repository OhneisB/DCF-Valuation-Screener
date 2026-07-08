"""Central configuration.

All economically meaningful assumptions live here so they are visible,
overridable (CLI flags / environment variables) and testable. Secrets
(FRED API key) are only ever read from the environment / .env file —
never hardcoded.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path

from dotenv import load_dotenv


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "")
    try:
        return float(raw) if raw else default
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Model assumptions and screener defaults."""

    # --- discount rate ---------------------------------------------------
    equity_risk_premium: float = 0.045  # configurable, default 4.5 %
    default_risk_free: float = 0.042    # last-resort fallback if FRED & Yahoo fail
    debt_spread: float = 0.015          # spread over risk-free for cost of debt fallback
    default_tax_rate: float = 0.21      # US statutory fallback
    beta_floor: float = 0.4
    beta_cap: float = 2.5
    wacc_floor: float = 0.05            # never discount below 5 %

    # --- two-stage FCFF model --------------------------------------------
    projection_years: int = 5
    terminal_growth: float = 0.025      # hard-capped at the risk-free rate (see dcf.py)
    growth_floor: float = -0.05
    growth_cap: float = 0.25

    # --- sensitivity / Monte Carlo ---------------------------------------
    wacc_span: float = 0.015            # +/- 1.5 pp around WACC
    wacc_step: float = 0.005
    tg_span: float = 0.01               # +/- 1.0 pp around terminal growth
    tg_step: float = 0.005
    mc_runs: int = 10_000
    mc_growth_sigma: float = 0.03       # stdev of initial growth
    mc_margin_sigma: float = 0.15       # relative stdev of the FCF margin
    mc_tg_sigma: float = 0.005          # stdev of terminal growth
    mc_seed: int | None = 42

    # --- screener filters -------------------------------------------------
    min_fcf_years: int = 4              # minimum length of FCF history
    min_positive_fcf_years: int = 3     # minimum number of positive-FCF years
    min_market_cap: float = 2e9

    # --- point-in-time handling -------------------------------------------
    # Annual reports are not public on the fiscal-year end date. We assume a
    # statement only becomes usable `publication_lag_days` after period end;
    # the backtest relies on this to avoid look-ahead bias.
    publication_lag_days: int = 90

    # --- infrastructure ----------------------------------------------------
    fred_api_key: str = ""
    cache_dir: Path = field(default_factory=lambda: Path(".dcf_cache"))

    def with_overrides(self, **kwargs) -> Settings:
        kwargs = {k: v for k, v in kwargs.items() if v is not None}
        return replace(self, **kwargs) if kwargs else self


def load_settings() -> Settings:
    """Build settings from defaults, .env file and environment variables."""
    load_dotenv()
    return Settings(
        equity_risk_premium=_env_float("DCF_EQUITY_RISK_PREMIUM", 0.045),
        terminal_growth=_env_float("DCF_TERMINAL_GROWTH", 0.025),
        default_risk_free=_env_float("DCF_DEFAULT_RISK_FREE", 0.042),
        fred_api_key=os.environ.get("FRED_API_KEY", ""),
    )
