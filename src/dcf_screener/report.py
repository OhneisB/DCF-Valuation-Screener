"""Output: rich console tables, CSV export and Markdown reports."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from rich.console import Console
from rich.table import Table

from .models import DCFResult, Fundamentals, MonteCarloResult, ScreenRow

console = Console()


def _fmt_money(x: float) -> str:
    for unit, div in (("T", 1e12), ("B", 1e9), ("M", 1e6)):
        if abs(x) >= div:
            return f"{x / div:,.1f}{unit}"
    return f"{x:,.0f}"


# ---------------------------------------------------------------------------
# Single valuation
# ---------------------------------------------------------------------------

def print_valuation(f: Fundamentals, r: DCFResult, matrix: pd.DataFrame, mc: MonteCarloResult | None):
    if getattr(f, "name", "") and "demo" in f.name:
        console.print("[bold yellow]⚠ synthetic demo data — not real market data[/bold yellow]")
    t = Table(title=f"DCF valuation — {f.ticker} ({f.name})", show_header=False)
    t.add_column(style="bold")
    t.add_column(justify="right")
    t.add_row("Price", f"{r.price:,.2f} {f.currency}")
    fv_style = "green" if r.fair_value > r.price else "red"
    t.add_row("Fair value / share", f"[{fv_style}]{r.fair_value:,.2f} {f.currency}[/{fv_style}]")
    t.add_row("Margin of safety", f"[{fv_style}]{r.margin_of_safety:+.1%}[/{fv_style}]")
    t.add_row("", "")
    t.add_row("Base FCF (median 3y)", _fmt_money(r.base_fcf))
    t.add_row("Initial growth g₁", f"{r.growth_initial:.1%}")
    t.add_row("Terminal growth g_T (capped ≤ r_f)", f"{r.terminal_growth:.2%}")
    t.add_row("Risk-free rate (10Y)", f"{r.risk_free:.2%}")
    t.add_row("Cost of equity", f"{r.cost_of_equity:.2%}")
    t.add_row("WACC", f"{r.wacc:.2%}")
    t.add_row("", "")
    t.add_row(f"PV explicit FCFF (1–{r.projection_years}y)", _fmt_money(r.pv_explicit))
    t.add_row("PV terminal value", _fmt_money(r.pv_terminal))
    t.add_row("Enterprise value", _fmt_money(r.enterprise_value))
    t.add_row("− Net debt", _fmt_money(r.net_debt))
    t.add_row("Equity value", _fmt_money(r.equity_value))
    t.add_row("Shares outstanding", _fmt_money(r.shares_outstanding))
    console.print(t)

    mt = Table(title="Sensitivity: fair value over WACC × terminal growth")
    mt.add_column("WACC \\ g_T", style="bold")
    for col in matrix.columns:
        mt.add_column(col, justify="right")
    for idx, row in matrix.iterrows():
        cells = []
        for v in row:
            if pd.isna(v):
                cells.append("[dim]—[/dim]")
            else:
                style = "green" if v > r.price else "red"
                cells.append(f"[{style}]{v:,.0f}[/{style}]")
        mt.add_row(str(idx), *cells)
    console.print(mt)
    console.print("[dim]green = above current price, red = below, — = WACC too close to g_T[/dim]")

    if mc:
        mct = Table(title=f"Monte Carlo ({mc.runs:,} runs)")
        mct.add_column("P5", justify="right")
        mct.add_column("P25", justify="right")
        mct.add_column("Median", justify="right")
        mct.add_column("P75", justify="right")
        mct.add_column("P95", justify="right")
        mct.add_column("P(undervalued)", justify="right")
        mct.add_row(
            *(f"{mc.percentiles[p]:,.2f}" for p in (5, 25, 50, 75, 95)),
            f"{mc.prob_undervalued:.0%}",
        )
        console.print(mct)


# ---------------------------------------------------------------------------
# Screener
# ---------------------------------------------------------------------------

def rows_to_frame(rows: list[ScreenRow]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "ticker": r.ticker,
                "name": r.name,
                "price": round(r.price, 2),
                "fair_value": round(r.fair_value, 2),
                "margin_of_safety": round(r.margin_of_safety, 4),
                "wacc": round(r.wacc, 4),
                "growth_initial": round(r.growth_initial, 4),
                "market_cap": round(r.market_cap),
                "fcf_years": r.fcf_years,
                "positive_fcf_years": r.positive_fcf_years,
            }
            for r in rows
        ]
    )


def print_screen(rows: list[ScreenRow], limit: int = 30, demo: bool = False):
    if demo:
        console.print("[bold yellow]⚠ synthetic demo data — not real market data[/bold yellow]")
    t = Table(title=f"DCF screen — top {min(limit, len(rows))} by margin of safety")
    for col, justify in (
        ("#", "right"), ("Ticker", "left"), ("Price", "right"), ("Fair value", "right"),
        ("MoS", "right"), ("WACC", "right"), ("g₁", "right"), ("Mkt cap", "right"), ("FCF yrs", "right"),
    ):
        t.add_column(col, justify=justify)
    for i, r in enumerate(rows[:limit], 1):
        style = "green" if r.margin_of_safety > 0 else "red"
        t.add_row(
            str(i), r.ticker, f"{r.price:,.2f}", f"{r.fair_value:,.2f}",
            f"[{style}]{r.margin_of_safety:+.1%}[/{style}]",
            f"{r.wacc:.1%}", f"{r.growth_initial:.1%}", _fmt_money(r.market_cap), str(r.fcf_years),
        )
    console.print(t)


def write_csv(rows: list[ScreenRow], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows_to_frame(rows).to_csv(path, index=False)
    return path


def write_markdown(rows: list[ScreenRow], path: Path, title: str, demo: bool = False) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    df = rows_to_frame(rows)
    lines = [f"# {title}", ""]
    if demo:
        lines += ["> ⚠️ **Synthetic demo data** — not real market data.", ""]
    lines += [
        "| # | Ticker | Price | Fair value | Margin of safety | WACC | g₁ | Market cap |",
        "|--:|--------|------:|-----------:|-----------------:|-----:|----:|-----------:|",
    ]
    for i, row in enumerate(df.itertuples(), 1):
        lines.append(
            f"| {i} | {row.ticker} | {row.price:,.2f} | {row.fair_value:,.2f} "
            f"| {row.margin_of_safety:+.1%} | {row.wacc:.1%} | {row.growth_initial:.1%} "
            f"| {_fmt_money(row.market_cap)} |"
        )
    lines += ["", "*Not investment advice. See README for methodology and limitations.*", ""]
    path.write_text("\n".join(lines))
    return path
