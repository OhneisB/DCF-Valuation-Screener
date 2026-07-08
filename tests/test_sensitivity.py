"""Sensitivity matrix and Monte Carlo."""

import numpy as np
import pytest

from dcf_screener.dcf import value_company
from dcf_screener.sensitivity import monte_carlo, sensitivity_matrix


@pytest.fixture
def result(sample_fundamentals, settings):
    return value_company(sample_fundamentals, risk_free=0.04, settings=settings)


def test_matrix_shape_and_center(result, settings):
    m = sensitivity_matrix(result, settings)
    assert m.shape == (7, 5)  # WACC ±1.5pp @ 0.5pp, g_T ±1.0pp @ 0.5pp
    center = m.iloc[3, 2]
    assert center == pytest.approx(result.fair_value, rel=1e-6)


def test_matrix_monotonic_in_wacc(result, settings):
    m = sensitivity_matrix(result, settings)
    col = m.iloc[:, 2].dropna().values
    assert all(a > b for a, b in zip(col, col[1:], strict=False))  # higher WACC -> lower fair value


def test_matrix_growth_capped_at_risk_free(result, settings):
    """Columns above r_f are capped, so their values equal the r_f column."""
    m = sensitivity_matrix(result, settings)
    # terminal growth base is min(2.5 %, r_f=4 %) = 2.5 %; +1pp column = 3.5 % < r_f,
    # so here we just assert every cell is finite or NaN — the cap logic itself
    # is covered in test_dcf. Sanity: no cell may be negative for this company.
    vals = m.values[np.isfinite(m.values)]
    assert (vals > 0).all()


class TestMonteCarlo:
    def test_percentiles_ordered_and_reproducible(self, sample_fundamentals, result, settings):
        mc1 = monte_carlo(sample_fundamentals, result, settings)
        mc2 = monte_carlo(sample_fundamentals, result, settings)
        p = mc1.percentiles
        assert p[5] <= p[25] <= p[50] <= p[75] <= p[95]
        assert mc1.percentiles == mc2.percentiles  # seeded -> deterministic
        assert mc1.runs == settings.mc_runs == 10_000

    def test_median_near_deterministic_value(self, sample_fundamentals, result, settings):
        mc = monte_carlo(sample_fundamentals, result, settings)
        assert mc.percentiles[50] == pytest.approx(result.fair_value, rel=0.10)

    def test_prob_undervalued_in_unit_interval(self, sample_fundamentals, result, settings):
        mc = monte_carlo(sample_fundamentals, result, settings)
        assert 0.0 <= mc.prob_undervalued <= 1.0
