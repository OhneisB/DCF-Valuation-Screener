"""Two-stage FCFF discounted-cash-flow engine.

Stage 1: explicit projection over N years. The growth rate fades linearly
from the estimated initial growth g1 to the terminal growth g_T
(a standard "fade" that avoids extrapolating high growth forever).

Stage 2: Gordon-growth terminal value

    TV_N = FCFF_N * (1 + g_T) / (WACC - g_T)

Discipline on g_T: no company can outgrow the economy forever, so the
terminal growth is HARD-CAPPED at the risk-free rate (a common proxy for
long-run nominal GDP growth) and additionally kept below WACC so the
Gordon formula stays defined:

    g_T = min(g_T_config, r_f, WACC - 0.5 pp)

Equity value = Enterprise value - net debt; fair value = equity / shares.
"""

from __future__ import annotations

import math
import statistics

import numpy as np

from .config import Settings
from .models import DCFResult, Fundamentals
from .wacc import compute_wacc

# Minimum spread between WACC and terminal growth to keep TV finite and sane.
MIN_WACC_TG_SPREAD = 0.005


def cap_terminal_growth(terminal_growth: float, risk_free: float, wacc: float) -> float:
    """Enforce g_T <= min(risk-free, WACC - spread). See module docstring."""
    return min(terminal_growth, risk_free, wacc - MIN_WACC_TG_SPREAD)


def growth_path(g1: float, g_terminal: float, years: int) -> np.ndarray:
    """Linear fade from g1 (year 1) to g_terminal (year N)."""
    if years < 1:
        raise ValueError("projection_years must be >= 1")
    if years == 1:
        return np.array([g1])
    return np.linspace(g1, g_terminal, years)


def estimate_base_fcf(f: Fundamentals) -> float:
    """Normalized starting FCF: median of the last three fiscal years.

    The median damps one-off swings (working-capital noise, single bad year)
    without smoothing away a genuine trend as much as a long average would.
    """
    values = f.fcf_values
    if not values:
        raise ValueError(f"{f.ticker}: no FCF history")
    return statistics.median(values[-3:])


def estimate_initial_growth(f: Fundamentals, settings: Settings) -> float:
    """Estimate g1 by blending FCF CAGR and revenue CAGR, clamped to sane bounds.

    Revenue grows far more smoothly than FCF, so the blend (50/50 when both
    exist) anchors the noisy FCF trend. CAGRs need positive endpoints; when an
    endpoint is negative that series is skipped.
    """
    candidates: list[float] = []
    for series in (f.fcf_values, f.revenue_values):
        if len(series) >= 3 and series[0] > 0 and series[-1] > 0:
            n = len(series) - 1
            candidates.append((series[-1] / series[0]) ** (1 / n) - 1)
    g = statistics.mean(candidates) if candidates else settings.terminal_growth
    return min(max(g, settings.growth_floor), settings.growth_cap)


def dcf_fair_value(
    *,
    ticker: str,
    base_fcf: float,
    growth_initial: float,
    terminal_growth: float,
    wacc: float,
    risk_free: float,
    projection_years: int,
    net_debt: float,
    shares_outstanding: float,
    price: float = 0.0,
    cost_of_equity: float = float("nan"),
    cost_of_debt_after_tax: float = float("nan"),
) -> DCFResult:
    """Pure two-stage FCFF valuation from explicit inputs (fully testable)."""
    if shares_outstanding <= 0:
        raise ValueError(f"{ticker}: shares_outstanding must be > 0")
    if base_fcf <= 0:
        raise ValueError(f"{ticker}: base FCF must be > 0 for a DCF valuation")

    g_t = cap_terminal_growth(terminal_growth, risk_free, wacc)
    if wacc - g_t < MIN_WACC_TG_SPREAD - 1e-12:
        raise ValueError(f"{ticker}: WACC {wacc:.4f} too close to terminal growth {g_t:.4f}")

    growths = growth_path(growth_initial, g_t, projection_years)
    fcff = base_fcf * np.cumprod(1.0 + growths)
    discount = (1.0 + wacc) ** np.arange(1, projection_years + 1)
    pv_explicit = float(np.sum(fcff / discount))

    terminal_value = float(fcff[-1]) * (1.0 + g_t) / (wacc - g_t)
    pv_terminal = terminal_value / (1.0 + wacc) ** projection_years

    enterprise_value = pv_explicit + pv_terminal
    equity_value = enterprise_value - net_debt
    fair_value = equity_value / shares_outstanding

    return DCFResult(
        ticker=ticker,
        base_fcf=base_fcf,
        growth_initial=growth_initial,
        terminal_growth=g_t,
        wacc=wacc,
        risk_free=risk_free,
        cost_of_equity=cost_of_equity,
        cost_of_debt_after_tax=cost_of_debt_after_tax,
        projection_years=projection_years,
        fcff_path=[float(x) for x in fcff],
        pv_explicit=pv_explicit,
        terminal_value=terminal_value,
        pv_terminal=pv_terminal,
        enterprise_value=enterprise_value,
        net_debt=net_debt,
        equity_value=equity_value,
        shares_outstanding=shares_outstanding,
        fair_value=fair_value,
        price=price,
    )


def value_company(f: Fundamentals, risk_free: float, settings: Settings) -> DCFResult:
    """End-to-end valuation of one stock from its fundamentals."""
    wacc, ke, kd_at = compute_wacc(f, risk_free, settings)
    base_fcf = estimate_base_fcf(f)
    g1 = estimate_initial_growth(f, settings)
    result = dcf_fair_value(
        ticker=f.ticker,
        base_fcf=base_fcf,
        growth_initial=g1,
        terminal_growth=settings.terminal_growth,
        wacc=wacc,
        risk_free=risk_free,
        projection_years=settings.projection_years,
        net_debt=f.net_debt,
        shares_outstanding=f.shares_outstanding,
        price=f.price,
        cost_of_equity=ke,
        cost_of_debt_after_tax=kd_at,
    )
    if not math.isfinite(result.fair_value):
        raise ValueError(f"{f.ticker}: non-finite fair value")
    return result
