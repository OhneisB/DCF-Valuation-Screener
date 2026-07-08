"""Command-line interface.

Usage:
    dcf AAPL                                  # single valuation (short form)
    dcf value AAPL --mc --csv out.csv
    dcf screen --universe sp500 --min-mos 0.25
    dcf backtest --periods 8 --top 20

``dcf TICKER`` is sugar for ``dcf value TICKER``.
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date
from pathlib import Path

from rich.console import Console

from .config import load_settings

console = Console(stderr=True)

SUBCOMMANDS = {"value", "screen", "backtest"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dcf",
        description="DCF valuation screener (not investment advice).",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--offline", action="store_true",
                        help="use the deterministic synthetic demo dataset (no network)")
    common.add_argument("--erp", type=float, default=None, help="equity risk premium (default 0.045)")
    common.add_argument("--terminal-growth", type=float, default=None,
                        help="terminal growth before the risk-free hard cap (default 0.025)")
    common.add_argument("--years", type=int, default=None, help="explicit projection years (default 5)")
    common.add_argument("--csv", type=Path, default=None, help="write results to CSV")
    common.add_argument("--md", type=Path, default=None, help="write a Markdown report")

    p_value = sub.add_parser("value", parents=[common], help="value a single stock")
    p_value.add_argument("ticker")
    p_value.add_argument("--no-mc", action="store_true", help="skip the Monte Carlo simulation")
    p_value.add_argument("--mc-runs", type=int, default=None, help="Monte Carlo runs (default 10000)")

    p_screen = sub.add_parser("screen", parents=[common], help="screen a ticker universe")
    p_screen.add_argument("--universe", default="sp500",
                          help="'sp500', 'demo', a file with tickers, or a comma list")
    p_screen.add_argument("--min-mos", type=float, default=None,
                          help="minimum margin of safety, e.g. 0.25")
    p_screen.add_argument("--min-fcf-years", type=int, default=None)
    p_screen.add_argument("--min-positive-fcf", type=int, default=None)
    p_screen.add_argument("--min-mcap", type=float, default=None, help="minimum market cap in USD")
    p_screen.add_argument("--limit", type=int, default=30, help="rows to display")

    p_bt = sub.add_parser("backtest", parents=[common], help="run the point-in-time backtest")
    p_bt.add_argument("--universe", default="sp500")
    p_bt.add_argument("--periods", type=int, default=8, help="number of semiannual rebalances")
    p_bt.add_argument("--top", type=int, default=20, help="portfolio size")
    p_bt.add_argument("--holding-months", type=int, default=6)
    p_bt.add_argument("--end", type=date.fromisoformat, default=None,
                      help="end date YYYY-MM-DD (default: today / demo data end)")
    p_bt.add_argument("--out", type=Path, default=Path("backtest"), help="output directory")
    return parser


def _settings_from_args(args) -> tuple:
    settings = load_settings().with_overrides(
        equity_risk_premium=getattr(args, "erp", None),
        terminal_growth=getattr(args, "terminal_growth", None),
        projection_years=getattr(args, "years", None),
        mc_runs=getattr(args, "mc_runs", None),
        min_fcf_years=getattr(args, "min_fcf_years", None),
        min_positive_fcf_years=getattr(args, "min_positive_fcf", None),
        min_market_cap=getattr(args, "min_mcap", None),
    )
    from .providers import get_provider

    return settings, get_provider(args.offline, settings)


def cmd_value(args) -> int:
    from .report import print_valuation, write_csv, write_markdown
    from .screener import value_single

    settings, provider = _settings_from_args(args)
    f, result, matrix, mc = value_single(
        args.ticker.upper(), provider, settings, with_mc=not args.no_mc
    )
    print_valuation(f, result, matrix, mc)
    if args.csv or args.md:
        from .models import ScreenRow

        row = ScreenRow(
            ticker=f.ticker, name=f.name, price=result.price, fair_value=result.fair_value,
            margin_of_safety=result.margin_of_safety, wacc=result.wacc,
            growth_initial=result.growth_initial, base_fcf=result.base_fcf,
            market_cap=f.market_cap, fcf_years=len(f.fcf_history),
            positive_fcf_years=f.positive_fcf_years,
        )
        if args.csv:
            console.print(f"CSV written: {write_csv([row], args.csv)}")
        if args.md:
            console.print(f"Markdown written: {write_markdown([row], args.md, f'DCF valuation {f.ticker}', demo=provider.name == 'demo')}")
    return 0


def cmd_screen(args) -> int:
    from .report import print_screen, write_csv, write_markdown
    from .screener import screen
    from .universe import load_universe

    settings, provider = _settings_from_args(args)
    tickers = load_universe(args.universe, offline=args.offline)
    console.print(f"Screening {len(tickers)} tickers ({provider.name})…")

    with console.status("valuing…") as status:
        rows = screen(
            tickers, provider, settings,
            min_mos=args.min_mos,
            progress=lambda t: status.update(f"valuing {t}…"),
        )
    print_screen(rows, limit=args.limit, demo=provider.name == "demo")
    if args.csv:
        console.print(f"CSV written: {write_csv(rows, args.csv)}")
    if args.md:
        console.print(f"Markdown written: {write_markdown(rows, args.md, f'DCF screen ({args.universe})', demo=provider.name == 'demo')}")
    return 0


def cmd_backtest(args) -> int:
    from .backtest import run_backtest, save_results
    from .universe import load_universe

    settings, provider = _settings_from_args(args)
    tickers = load_universe(args.universe, offline=args.offline)
    console.print(f"Backtesting {len(tickers)} tickers over {args.periods} semiannual periods ({provider.name})…")

    with console.status("running…") as status:
        result, equity, bench = run_backtest(
            tickers, provider, settings,
            universe_name=args.universe,
            n_periods=args.periods,
            top_n=args.top,
            holding_months=args.holding_months,
            end=args.end,
            progress=lambda m: status.update(m),
        )
    json_path, png_path = save_results(result, equity, bench, args.out)

    from rich.table import Table

    t = Table(title=f"Backtest {result.start} → {result.end} ({result.data_source})")
    t.add_column("")
    t.add_column("Strategy", justify="right")
    t.add_column("SPY", justify="right")
    s, b = result.strategy, result.benchmark
    t.add_row("Total return", f"{s.total_return:+.1%}", f"{b.total_return:+.1%}")
    t.add_row("CAGR", f"{s.cagr:+.1%}", f"{b.cagr:+.1%}")
    t.add_row("Max drawdown", f"{s.max_drawdown:.1%}", f"{b.max_drawdown:.1%}")
    t.add_row("Sharpe", f"{s.sharpe:.2f}", f"{b.sharpe:.2f}")
    t.add_row("Hit rate vs SPY", f"{result.hit_rate:.0%}", "—")
    Console().print(t)
    console.print(f"Results: {json_path}\nChart:   {png_path}")
    if result.data_source == "demo":
        console.print("[bold yellow]⚠ synthetic demo data — see README for how to run with live data[/bold yellow]")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # `dcf AAPL` sugar: first positional that is no subcommand -> `value`.
    if argv and not argv[0].startswith("-") and argv[0] not in SUBCOMMANDS:
        argv.insert(0, "value")
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    try:
        return {"value": cmd_value, "screen": cmd_screen, "backtest": cmd_backtest}[args.command](args)
    except (ValueError, RuntimeError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
