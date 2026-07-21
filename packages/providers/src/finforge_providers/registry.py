"""Lightweight provider registry — used by the CLI / orchestration to discover providers.

Per ADR-0001 each provider is independent. The registry sits *above* providers
in the dependency graph, never *between* them.
"""

from __future__ import annotations

from collections.abc import Callable

from finforge_core.protocols import Provider

from finforge_providers.alpaca_quotes import AlpacaQuotesProvider
from finforge_providers.analyst_actions import AnalystActionsProvider
from finforge_providers.biotech_events import BiotechEventsProvider
from finforge_providers.copilot import CopilotProvider
from finforge_providers.courtlistener import CourtListenerProvider
from finforge_providers.ctgov import CTGovProvider
from finforge_providers.earnings_transcripts import EarningsTranscriptsProvider
from finforge_providers.edgar_events import EdgarEventsProvider
from finforge_providers.finance_toolkit import FinanceToolkitProvider
from finforge_providers.finnhub import FinnhubProvider
from finforge_providers.fred import FREDProvider
from finforge_providers.fundamentals import FundamentalsProvider
from finforge_providers.holdings_13f import Holdings13FProvider
from finforge_providers.index_events import IndexEventsProvider
from finforge_providers.insider_transactions import InsiderTransactionsProvider
from finforge_providers.news_sentiment import NewsSentimentProvider
from finforge_providers.openbb import OpenBBProvider
from finforge_providers.openfda import OpenFDAProvider
from finforge_providers.regulatory_events import RegulatoryEventsProvider
from finforge_providers.sec import SECProvider
from finforge_providers.snaptrade import SnapTradeProvider
from finforge_providers.tradier import TradierProvider
from finforge_providers.yfinance import YFinanceProvider

_REGISTRY: dict[str, Callable[[], Provider]] = {
    "finnhub": FinnhubProvider,
    "yfinance": YFinanceProvider,
    "sec": SECProvider,
    "openbb": OpenBBProvider,
    "fred": FREDProvider,
    "courtlistener": CourtListenerProvider,
    "ctgov": CTGovProvider,
    "edgar_events": EdgarEventsProvider,
    "index_events": IndexEventsProvider,
    "regulatory_events": RegulatoryEventsProvider,
    "openfda": OpenFDAProvider,
    "snaptrade": SnapTradeProvider,
    "copilot": CopilotProvider,
    "finance_toolkit": FinanceToolkitProvider,
    "tradier": TradierProvider,
    "fundamentals": FundamentalsProvider,
    "biotech_events": BiotechEventsProvider,
    "insider_transactions": InsiderTransactionsProvider,
    "alpaca_quotes": AlpacaQuotesProvider,
    "news_sentiment": NewsSentimentProvider,
    "analyst_actions": AnalystActionsProvider,
    "holdings_13f": Holdings13FProvider,
    "earnings_transcripts": EarningsTranscriptsProvider,
}


def list_providers() -> list[str]:
    return sorted(_REGISTRY)


def get_provider(name: str) -> Provider:
    if name not in _REGISTRY:
        raise KeyError(f"Unknown provider: {name}. Available: {list_providers()}")
    return _REGISTRY[name]()
