"""Ticker universes for the screener.

``sp500`` is loaded live from Wikipedia ("List of S&P 500 companies").
If that fails (offline, blocked network) we fall back to a bundled static
snapshot (assets/sp500_snapshot.csv).

IMPORTANT LIMITATION — survivorship bias: both sources reflect the *current*
index membership. Companies that were removed (bankruptcy, takeover, decline)
are missing, which flatters any backtest built on this list. This is called
out prominently in the README and the PDF documentation.
"""

from __future__ import annotations

import csv
import logging
from importlib import resources
from pathlib import Path

log = logging.getLogger(__name__)

WIKI_SP500_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"


def _normalize(symbol: str) -> str:
    """Wikipedia lists class shares as BRK.B; Yahoo Finance wants BRK-B."""
    return symbol.strip().upper().replace(".", "-")


def sp500_from_wikipedia() -> list[str] | None:
    try:
        import pandas as pd

        tables = pd.read_html(WIKI_SP500_URL)
        for table in tables:
            if "Symbol" in table.columns:
                symbols = [_normalize(s) for s in table["Symbol"].astype(str)]
                if len(symbols) > 400:
                    return symbols
    except Exception as exc:
        log.warning("Wikipedia S&P 500 fetch failed: %s", exc)
    return None


def sp500_snapshot() -> list[str]:
    with resources.files("dcf_screener.assets").joinpath("sp500_snapshot.csv").open() as fh:
        return [_normalize(row["Symbol"]) for row in csv.DictReader(fh)]


def load_universe(name_or_path: str, offline: bool = False) -> list[str]:
    """Resolve a universe spec: 'sp500', 'demo', a comma list, or a file path."""
    spec = name_or_path.strip()
    if spec.lower() == "sp500":
        if not offline:
            live = sp500_from_wikipedia()
            if live:
                return live
            log.warning("Falling back to bundled S&P 500 snapshot (static, survivorship-biased).")
        return sp500_snapshot()
    if spec.lower() == "demo":
        from .providers import DEMO_TICKERS

        return list(DEMO_TICKERS)
    path = Path(spec)
    if path.exists():
        return [_normalize(line) for line in path.read_text().split() if line.strip()]
    if "," in spec:
        return [_normalize(t) for t in spec.split(",") if t.strip()]
    raise ValueError(f"Unknown universe: {name_or_path!r}")
