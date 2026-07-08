"""DCF math against hand-computed reference values."""

import math

import pytest

from dcf_screener.dcf import (
    cap_terminal_growth,
    dcf_fair_value,
    estimate_base_fcf,
    estimate_initial_growth,
    growth_path,
    value_company,
)


class TestKnownExamples:
    def test_constant_growth_collapses_to_gordon(self):
        """With g1 == g_T == g the two-stage model must equal the simple
        growing perpetuity EV = FCFF1 / (WACC - g).

        base FCF 100, g = 2 %, WACC = 10 %  =>  EV = 102 / 0.08 = 1275 exactly.
        """
        r = dcf_fair_value(
            ticker="X", base_fcf=100.0, growth_initial=0.02, terminal_growth=0.02,
            wacc=0.10, risk_free=0.05, projection_years=3,
            net_debt=0.0, shares_outstanding=10.0,
        )
        assert r.enterprise_value == pytest.approx(1275.0, rel=1e-9)
        assert r.fair_value == pytest.approx(127.50, rel=1e-9)

    def test_two_stage_hand_computed(self):
        """Fully hand-computed 2-year example.

        base = 100, g path linspace(0.10, 0.02, 2) = [0.10, 0.02]
        FCFF1 = 110, FCFF2 = 112.2
        WACC 8 %: PV = 110/1.08 + 112.2/1.1664 = 101.851852 + 96.193416 = 198.045268
        TV2 = 112.2*1.02/0.06 = 1907.4;  PV(TV) = 1907.4/1.1664 = 1635.288066
        EV = 1833.333334;  equity = EV - 100 = 1733.333334;  FV = 173.3333334
        """
        r = dcf_fair_value(
            ticker="X", base_fcf=100.0, growth_initial=0.10, terminal_growth=0.02,
            wacc=0.08, risk_free=0.04, projection_years=2,
            net_debt=100.0, shares_outstanding=10.0,
        )
        assert r.fcff_path == pytest.approx([110.0, 112.2])
        assert r.pv_explicit == pytest.approx(198.045268, abs=1e-4)
        assert r.terminal_value == pytest.approx(1907.4, abs=1e-6)
        assert r.pv_terminal == pytest.approx(1635.288066, abs=1e-4)
        assert r.enterprise_value == pytest.approx(1833.333334, abs=1e-4)
        assert r.equity_value == pytest.approx(1733.333334, abs=1e-4)
        assert r.fair_value == pytest.approx(173.3333334, abs=1e-5)

    def test_margin_of_safety(self):
        r = dcf_fair_value(
            ticker="X", base_fcf=100.0, growth_initial=0.02, terminal_growth=0.02,
            wacc=0.10, risk_free=0.05, projection_years=3,
            net_debt=0.0, shares_outstanding=10.0, price=102.0,
        )
        # fair value 127.5, price 102 -> MoS = 1 - 102/127.5 = 0.2
        assert r.margin_of_safety == pytest.approx(0.20, abs=1e-9)


class TestTerminalGrowthCap:
    def test_hard_cap_at_risk_free(self):
        # requested g_T of 5 % must be capped at r_f = 3 %
        assert cap_terminal_growth(0.05, risk_free=0.03, wacc=0.09) == pytest.approx(0.03)

    def test_cap_below_wacc(self):
        # g_T must also stay 50 bps below WACC even if r_f is high
        assert cap_terminal_growth(0.05, risk_free=0.06, wacc=0.045) == pytest.approx(0.04)

    def test_cap_applied_in_valuation(self):
        r = dcf_fair_value(
            ticker="X", base_fcf=100.0, growth_initial=0.02, terminal_growth=0.99,
            wacc=0.10, risk_free=0.03, projection_years=5,
            net_debt=0.0, shares_outstanding=10.0,
        )
        assert r.terminal_growth == pytest.approx(0.03)
        assert math.isfinite(r.fair_value)

    def test_cap_keeps_gordon_defined_even_for_absurd_inputs(self):
        """Even when requested g_T exceeds WACC, the cap forces
        g_T = WACC - 0.5 pp so the terminal value stays finite and positive."""
        r = dcf_fair_value(
            ticker="X", base_fcf=100.0, growth_initial=0.02, terminal_growth=0.10,
            wacc=0.045, risk_free=0.10, projection_years=5,
            net_debt=0.0, shares_outstanding=10.0,
        )
        assert r.terminal_growth == pytest.approx(0.04)
        assert math.isfinite(r.fair_value) and r.fair_value > 0

    def test_invalid_inputs_raise(self):
        with pytest.raises(ValueError, match="base FCF"):
            dcf_fair_value(
                ticker="X", base_fcf=-5.0, growth_initial=0.02, terminal_growth=0.02,
                wacc=0.10, risk_free=0.05, projection_years=3,
                net_debt=0.0, shares_outstanding=10.0,
            )
        with pytest.raises(ValueError, match="shares"):
            dcf_fair_value(
                ticker="X", base_fcf=100.0, growth_initial=0.02, terminal_growth=0.02,
                wacc=0.10, risk_free=0.05, projection_years=3,
                net_debt=0.0, shares_outstanding=0.0,
            )


class TestGrowthPath:
    def test_linear_fade(self):
        path = growth_path(0.10, 0.02, 5)
        assert path[0] == pytest.approx(0.10)
        assert path[-1] == pytest.approx(0.02)
        assert list(path) == sorted(path, reverse=True)

    def test_single_year(self):
        assert list(growth_path(0.07, 0.02, 1)) == [0.07]


class TestInputEstimation:
    def test_base_fcf_is_median_of_last_three(self, sample_fundamentals):
        vals = sample_fundamentals.fcf_values
        assert estimate_base_fcf(sample_fundamentals) == pytest.approx(sorted(vals[-3:])[1])

    def test_initial_growth_blends_cagrs(self, sample_fundamentals, settings):
        # both series grow exactly 8 %/yr -> estimate must be ~8 %
        g = estimate_initial_growth(sample_fundamentals, settings)
        assert g == pytest.approx(0.08, abs=1e-9)

    def test_negative_base_fcf_rejected(self, sample_fundamentals, settings):
        for d in sample_fundamentals.fcf_history:
            sample_fundamentals.fcf_history[d] = -1e9
        with pytest.raises(ValueError, match="base FCF"):
            value_company(sample_fundamentals, 0.04, settings)


class TestEndToEnd:
    def test_value_company_sane(self, sample_fundamentals, settings):
        r = value_company(sample_fundamentals, risk_free=0.04, settings=settings)
        assert r.terminal_growth <= 0.04 + 1e-12          # hard cap
        assert r.wacc > r.terminal_growth
        assert r.fair_value > 0
        assert r.equity_value == pytest.approx(r.enterprise_value - 10e9)
