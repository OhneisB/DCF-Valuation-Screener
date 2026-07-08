"""WACC / CAPM against hand-computed values."""

import pytest

from dcf_screener.config import Settings
from dcf_screener.models import Fundamentals
from dcf_screener.wacc import compute_wacc, cost_of_debt, cost_of_equity


def test_capm():
    # k_e = 4 % + 1.2 * 5 % = 10 %
    assert cost_of_equity(0.04, 1.2, 0.05) == pytest.approx(0.10)


def test_wacc_hand_computed():
    """E=750, D=250, k_e=10 %, k_d=6 %, tax 25 %
    WACC = 0.75*0.10 + 0.25*0.06*0.75 = 0.08625
    """
    settings = Settings(equity_risk_premium=0.05)
    f = Fundamentals(
        ticker="X", market_cap=750.0, total_debt=250.0, beta=1.2,
        tax_rate=0.25, interest_expense=15.0,  # 15/250 = 6 % effective rate
        shares_outstanding=1.0,
    )
    wacc, ke, kd_at = compute_wacc(f, risk_free=0.04, settings=settings)
    assert ke == pytest.approx(0.10)
    assert kd_at == pytest.approx(0.06 * 0.75)
    assert wacc == pytest.approx(0.08625)


def test_beta_clamped(settings):
    f = Fundamentals(ticker="X", market_cap=100.0, beta=9.9, shares_outstanding=1.0)
    _, ke, _ = compute_wacc(f, risk_free=0.04, settings=settings)
    assert ke == pytest.approx(0.04 + settings.beta_cap * settings.equity_risk_premium)


def test_missing_beta_defaults_to_one(settings):
    f = Fundamentals(ticker="X", market_cap=100.0, beta=None, shares_outstanding=1.0)
    _, ke, _ = compute_wacc(f, risk_free=0.04, settings=settings)
    assert ke == pytest.approx(0.04 + 1.0 * settings.equity_risk_premium)


def test_cost_of_debt_fallback_and_clamp(settings):
    # no interest expense -> risk-free + spread
    assert cost_of_debt(0.04, None, 100.0, settings) == pytest.approx(0.04 + settings.debt_spread)
    # implausibly high effective rate is clamped to r_f + 8 pp
    assert cost_of_debt(0.04, 50.0, 100.0, settings) == pytest.approx(0.12)
    # effective rate below risk-free is floored at risk-free
    assert cost_of_debt(0.04, 1.0, 100.0, settings) == pytest.approx(0.04)


def test_all_equity_firm(settings):
    f = Fundamentals(ticker="X", market_cap=100.0, total_debt=0.0, beta=1.0, shares_outstanding=1.0)
    wacc, ke, _ = compute_wacc(f, risk_free=0.04, settings=settings)
    assert wacc == pytest.approx(ke)
