"""Weighted average cost of capital (WACC).

WACC = E/(D+E) * k_e  +  D/(D+E) * k_d * (1 - tax)

with the cost of equity from CAPM: k_e = r_f + beta * ERP.
The capital structure uses the market value of equity (market cap) and the
book value of total debt from the balance sheet — the standard practical
approximation.
"""

from __future__ import annotations

from .config import Settings
from .models import Fundamentals


def cost_of_equity(risk_free: float, beta: float, equity_risk_premium: float) -> float:
    return risk_free + beta * equity_risk_premium


def cost_of_debt(
    risk_free: float,
    interest_expense: float | None,
    total_debt: float,
    settings: Settings,
) -> float:
    """Pre-tax cost of debt.

    Preferred estimate: effective interest rate = interest expense / total debt.
    That ratio is noisy (debt levels change during the year), so it is clamped
    to a plausible band around the risk-free rate; if unavailable we fall back
    to risk-free + default spread.
    """
    fallback = risk_free + settings.debt_spread
    if interest_expense is None or total_debt <= 0:
        return fallback
    effective = abs(interest_expense) / total_debt
    return min(max(effective, risk_free), risk_free + 0.08)


def compute_wacc(f: Fundamentals, risk_free: float, settings: Settings) -> tuple[float, float, float]:
    """Return (wacc, cost_of_equity, after_tax_cost_of_debt) for one stock."""
    beta = f.beta if f.beta is not None else 1.0
    beta = min(max(beta, settings.beta_floor), settings.beta_cap)
    ke = cost_of_equity(risk_free, beta, settings.equity_risk_premium)

    tax = f.tax_rate if f.tax_rate is not None else settings.default_tax_rate
    tax = min(max(tax, 0.0), 0.40)
    kd_after_tax = cost_of_debt(risk_free, f.interest_expense, f.total_debt, settings) * (1 - tax)

    equity = max(f.market_cap, 0.0)
    debt = max(f.total_debt, 0.0)
    total = equity + debt
    if total <= 0:
        wacc = ke
    else:
        wacc = (equity / total) * ke + (debt / total) * kd_after_tax
    return max(wacc, settings.wacc_floor), ke, kd_after_tax
