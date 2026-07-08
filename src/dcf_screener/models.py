"""Shared dataclasses passed between data layer, DCF engine and screener."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass
class Fundamentals:
    """Point-in-time snapshot of everything the DCF engine needs for one stock.

    ``fcf_history`` / ``revenue_history`` map fiscal-year end dates to values,
    oldest first. In point-in-time mode (backtest) the data layer guarantees
    that only statements published *before* the as-of date are included.
    """

    ticker: str
    name: str = ""
    currency: str = "USD"
    as_of: date | None = None

    fcf_history: dict[date, float] = field(default_factory=dict)
    revenue_history: dict[date, float] = field(default_factory=dict)

    shares_outstanding: float = 0.0
    total_debt: float = 0.0
    cash: float = 0.0
    beta: float | None = None
    market_cap: float = 0.0
    price: float = 0.0
    tax_rate: float | None = None
    interest_expense: float | None = None

    @property
    def net_debt(self) -> float:
        return self.total_debt - self.cash

    @property
    def fcf_values(self) -> list[float]:
        return [v for _, v in sorted(self.fcf_history.items())]

    @property
    def revenue_values(self) -> list[float]:
        return [v for _, v in sorted(self.revenue_history.items())]

    @property
    def positive_fcf_years(self) -> int:
        return sum(1 for v in self.fcf_history.values() if v > 0)


@dataclass
class DCFResult:
    """Output of a single deterministic DCF valuation."""

    ticker: str
    base_fcf: float
    growth_initial: float
    terminal_growth: float          # after the hard cap was applied
    wacc: float
    risk_free: float
    cost_of_equity: float
    cost_of_debt_after_tax: float
    projection_years: int
    fcff_path: list[float]
    pv_explicit: float
    terminal_value: float
    pv_terminal: float
    enterprise_value: float
    net_debt: float
    equity_value: float
    shares_outstanding: float
    fair_value: float
    price: float

    @property
    def margin_of_safety(self) -> float:
        """1 - price/fair_value. Positive = potentially undervalued."""
        if self.fair_value <= 0:
            return float("-inf")
        return 1.0 - self.price / self.fair_value

    @property
    def upside(self) -> float:
        if self.price <= 0:
            return float("nan")
        return self.fair_value / self.price - 1.0


@dataclass
class MonteCarloResult:
    ticker: str
    runs: int
    percentiles: dict[int, float]       # e.g. {5: ..., 25: ..., 50: ..., 75: ..., 95: ...}
    prob_undervalued: float             # P(fair value > current price)
    mean: float
    price: float


@dataclass
class ScreenRow:
    ticker: str
    name: str
    price: float
    fair_value: float
    margin_of_safety: float
    wacc: float
    growth_initial: float
    base_fcf: float
    market_cap: float
    fcf_years: int
    positive_fcf_years: int
