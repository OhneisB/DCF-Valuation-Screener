from datetime import date

import pytest

from dcf_screener.config import Settings
from dcf_screener.models import Fundamentals


@pytest.fixture
def settings() -> Settings:
    return Settings()


@pytest.fixture
def sample_fundamentals() -> Fundamentals:
    """A hand-built company with a clean 6-year history.

    Revenue grows 8 %/yr from 100B; FCF margin is a steady 15 %,
    so FCF also grows ~8 %/yr. Values in USD.
    """
    years = [date(2019 + i, 12, 31) for i in range(6)]
    revenue = {d: 100e9 * 1.08**i for i, d in enumerate(years)}
    fcf = {d: v * 0.15 for d, v in revenue.items()}
    return Fundamentals(
        ticker="TEST",
        name="Test Corp",
        fcf_history=fcf,
        revenue_history=revenue,
        shares_outstanding=1e9,
        total_debt=20e9,
        cash=10e9,
        beta=1.0,
        market_cap=300e9,
        price=300.0,
        tax_rate=0.21,
        interest_expense=1e9,
    )
