"""Sensitivity analysis: fair-value matrix and Monte Carlo simulation."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .config import Settings
from .dcf import MIN_WACC_TG_SPREAD, cap_terminal_growth, dcf_fair_value
from .models import DCFResult, Fundamentals, MonteCarloResult


def sensitivity_matrix(result: DCFResult, settings: Settings) -> pd.DataFrame:
    """Fair value over a WACC x terminal-growth grid.

    Rows: WACC from base - 1.5 pp to base + 1.5 pp.
    Columns: terminal growth from base - 1.0 pp to base + 1.0 pp.
    Cells where WACC gets too close to g_T (Gordon breaks down) are NaN.
    Note: the g_T hard cap (<= risk-free) applies inside each cell too, so
    raising the column label above r_f simply saturates at the cap.
    """
    waccs = np.arange(
        result.wacc - settings.wacc_span,
        result.wacc + settings.wacc_span + 1e-9,
        settings.wacc_step,
    )
    tgs = np.arange(
        result.terminal_growth - settings.tg_span,
        result.terminal_growth + settings.tg_span + 1e-9,
        settings.tg_step,
    )
    grid = np.full((len(waccs), len(tgs)), np.nan)
    for i, w in enumerate(waccs):
        for j, g in enumerate(tgs):
            g_eff = cap_terminal_growth(g, result.risk_free, w)
            if w - g_eff < MIN_WACC_TG_SPREAD:
                continue
            r = dcf_fair_value(
                ticker=result.ticker,
                base_fcf=result.base_fcf,
                growth_initial=result.growth_initial,
                terminal_growth=g,
                wacc=w,
                risk_free=result.risk_free,
                projection_years=result.projection_years,
                net_debt=result.net_debt,
                shares_outstanding=result.shares_outstanding,
                price=result.price,
            )
            grid[i, j] = r.fair_value
    return pd.DataFrame(
        grid,
        index=pd.Index([f"{w:.2%}" for w in waccs], name="WACC"),
        columns=pd.Index([f"{g:.2%}" for g in tgs], name="terminal g"),
    )


def monte_carlo(
    f: Fundamentals,
    result: DCFResult,
    settings: Settings,
    runs: int | None = None,
) -> MonteCarloResult:
    """Monte Carlo fair-value distribution (vectorized, default 10,000 runs).

    Sampled inputs:
      * initial growth  g1 ~ N(g1_base, mc_growth_sigma), clamped to model bounds
      * FCF margin factor m ~ N(1, mc_margin_sigma), truncated at 0.1 — scales
        the base FCF, i.e. models uncertainty in the sustainable FCF margin
      * terminal growth g_T ~ N(g_T_base, mc_tg_sigma), hard-capped at r_f and
        below WACC exactly like the deterministic model

    WACC is held at its point estimate so the distribution isolates
    business-model uncertainty (growth & margin), as documented in the README.
    """
    n = runs or settings.mc_runs
    rng = np.random.default_rng(settings.mc_seed)

    g1 = np.clip(
        rng.normal(result.growth_initial, settings.mc_growth_sigma, n),
        settings.growth_floor,
        settings.growth_cap,
    )
    margin_factor = np.maximum(rng.normal(1.0, settings.mc_margin_sigma, n), 0.1)
    base_fcf = result.base_fcf * margin_factor
    g_t = np.minimum(
        rng.normal(result.terminal_growth, settings.mc_tg_sigma, n),
        np.minimum(result.risk_free, result.wacc - MIN_WACC_TG_SPREAD),
    )

    years = result.projection_years
    # growth fade per sample: (n, years) matrix, linear from g1 to g_t
    steps = np.linspace(0.0, 1.0, years)[None, :]
    growths = g1[:, None] * (1 - steps) + g_t[:, None] * steps
    fcff = base_fcf[:, None] * np.cumprod(1.0 + growths, axis=1)

    discount = (1.0 + result.wacc) ** np.arange(1, years + 1)
    pv_explicit = np.sum(fcff / discount[None, :], axis=1)
    tv = fcff[:, -1] * (1.0 + g_t) / (result.wacc - g_t)
    pv_tv = tv / (1.0 + result.wacc) ** years

    equity = pv_explicit + pv_tv - result.net_debt
    fair = equity / result.shares_outstanding

    pct = {p: float(np.percentile(fair, p)) for p in (5, 25, 50, 75, 95)}
    prob_under = float(np.mean(fair > result.price)) if result.price > 0 else float("nan")
    return MonteCarloResult(
        ticker=f.ticker,
        runs=n,
        percentiles=pct,
        prob_undervalued=prob_under,
        mean=float(np.mean(fair)),
        price=result.price,
    )
