"""alpaca_quotes connector: snapshot -> Quote, trade-day idempotence, fail-soft.

The load-bearing behavior is that a per-ticker Alpaca snapshot becomes a single
``Quote`` fact (price from ``latestTrade.p``, volume from ``dailyBar.v``) whose
``observed_at`` is the *trade day* — so a daily re-ingest dedups instead of
re-inserting the same quote (``content_hash`` includes ``observed_at`` but
excludes ``fetched_at``). Fixtures are recorded from a real live IEX snapshot
(AAPL); no test hits the network.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from finforge_core.enums import FactKind
from finforge_core.protocols import Provider
from finforge_providers.alpaca_quotes import AlpacaQuotesProvider
from finforge_providers.alpaca_quotes import client as aqc

# Pin the client clock so the utcnow() fallback (used only when a timestamp is
# missing) and fetched_at are deterministic regardless of when the suite runs.
_PINNED_NOW = datetime(2026, 7, 3, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _pin_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(aqc, "utcnow", lambda: _PINNED_NOW)


def test_protocol_compliance() -> None:
    p: Provider = AlpacaQuotesProvider()
    assert p.name == "alpaca_quotes"


def test_fetch_returns_single_quote_with_price_and_volume() -> None:
    facts = AlpacaQuotesProvider().fetch("MNKD")
    assert len(facts) == 1
    q = facts[0]
    assert q.kind == FactKind.QUOTE
    assert q.ticker == "MNKD"
    assert q.source == "alpaca_quotes:iex"
    # price from latestTrade.p, volume from dailyBar.v (the shipped MNKD fixture).
    assert q.price == Decimal("5.26")
    assert q.volume == 1_480_000
    assert q.currency == "USD"


def test_fetch_uppercases_ticker() -> None:
    q = AlpacaQuotesProvider().fetch("mnkd")[0]
    assert q.ticker == "MNKD"


def test_price_is_decimal_not_float() -> None:
    # Quote.price is Decimal; the provider must build it via str() so 308.43 does
    # not carry binary-float noise. AAPL fixture recorded from a real live snapshot.
    q = AlpacaQuotesProvider().fetch("AAPL")[0]
    assert isinstance(q.price, Decimal)
    assert q.price == Decimal("308.43")
    assert q.volume == 3_813_037


def test_observed_at_is_trade_day_so_reingestion_is_idempotent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # content_hash includes observed_at but excludes fetched_at. Stamping
    # observed_at from the *trade day* (latestTrade.t truncated to midnight UTC),
    # not utcnow() and not the sub-second trade time, keeps the hash identical
    # across daily re-ingestion so write_fact dedups it. The AAPL fixture's
    # latestTrade.t is 2026-07-02T20:08:05...Z -> observed_at 2026-07-02 00:00 UTC.
    day1 = AlpacaQuotesProvider().fetch("AAPL")[0]
    assert day1.observed_at == datetime(2026, 7, 2, tzinfo=UTC)  # the trade DAY
    assert day1.fetched_at == _PINNED_NOW  # ingestion time (excluded from the hash)

    # Re-ingest "the next day": fetched_at moves, content_hash must not.
    monkeypatch.setattr(aqc, "utcnow", lambda: datetime(2026, 7, 4, 11, 30, tzinfo=UTC))
    day2 = AlpacaQuotesProvider().fetch("AAPL")[0]
    assert day2.fetched_at != day1.fetched_at
    assert day2.content_hash == day1.content_hash


def test_unknown_symbol_no_trade_is_failsoft() -> None:
    # The NOTRADE fixture has latestTrade == null (Alpaca's shape for an unknown /
    # never-traded symbol) -> no price -> [] rather than a crash or a bogus fact.
    assert AlpacaQuotesProvider().fetch("NOTRADE") == []


def test_missing_fixture_is_failsoft() -> None:
    # No fixture for ZZZZ -> the loader raises FileNotFoundError inside the provider
    # and fetch swallows it fail-soft, yielding [] rather than an exception.
    assert AlpacaQuotesProvider().fetch("ZZZZ") == []


# -- pure trade-day parser (no fixtures) ------------------------------------


def test_trade_day_truncates_nanosecond_timestamp() -> None:
    got = aqc._trade_day({"t": "2026-07-02T20:08:05.786110004Z"})
    assert got == datetime(2026, 7, 2, tzinfo=UTC)


def test_trade_day_falls_back_to_today_when_timestamp_missing() -> None:
    # Missing/blank/garbage timestamp -> today's UTC date (pinned), so the fact
    # still validates instead of raising. Value is derived, not asserted upstream.
    assert aqc._trade_day({}) == datetime(2026, 7, 3, tzinfo=UTC)
    assert aqc._trade_day({"t": "not-a-timestamp"}) == datetime(2026, 7, 3, tzinfo=UTC)
    assert aqc._trade_day({"t": ""}) == datetime(2026, 7, 3, tzinfo=UTC)


def test_volume_absent_yields_none_not_zero() -> None:
    # A snapshot with a trade but no dailyBar volume -> volume=None (unknown), never
    # a fabricated 0. Exercised at the parse layer via a hand-built snapshot.
    provider = AlpacaQuotesProvider()
    snap = {"latestTrade": {"t": "2026-07-02T20:00:00Z", "p": 12.5}, "dailyBar": None}
    quote = provider._quote_from_snapshot("XYZ", snap)
    assert quote is not None
    assert quote.price == Decimal("12.5")
    assert quote.volume is None


def test_non_numeric_volume_degrades_to_none() -> None:
    # A junk dailyBar.v (non-numeric) is tolerated: volume becomes None rather than
    # raising, so one bad field degrades the volume attribute, not the whole quote.
    provider = AlpacaQuotesProvider()
    snap = {
        "latestTrade": {"t": "2026-07-02T20:00:00Z", "p": 12.5},
        "dailyBar": {"v": "not-a-number"},
    }
    quote = provider._quote_from_snapshot("XYZ", snap)
    assert quote is not None
    assert quote.price == Decimal("12.5")
    assert quote.volume is None


# -- live path (monkeypatched transport; still no real network) -------------


def test_live_path_hits_snapshot_endpoint_with_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    monkeypatch.setenv("ALPACA_API_KEY", "test-key")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "test-secret")
    seen: dict[str, object] = {}

    def fake_get(url: str, *, params=None, headers=None, timeout: float = 10.0):  # type: ignore[no-untyped-def]
        seen["url"] = url
        seen["params"] = params
        seen["headers"] = headers
        return {
            "symbol": "AAPL",
            "latestTrade": {"t": "2026-07-02T20:08:05.786110004Z", "p": 308.43},
            "dailyBar": {"t": "2026-07-02T04:00:00Z", "v": 3813037},
        }

    monkeypatch.setattr(aqc, "http_get_json", fake_get)
    facts = AlpacaQuotesProvider().fetch("AAPL")

    assert len(facts) == 1
    assert facts[0].price == Decimal("308.43")
    assert facts[0].volume == 3_813_037
    # Correct data-API endpoint, IEX feed, and APCA auth headers threaded through.
    assert seen["url"] == "https://data.alpaca.markets/v2/stocks/AAPL/snapshot"
    assert seen["params"] == {"feed": "iex"}
    assert seen["headers"] == {
        "APCA-API-KEY-ID": "test-key",
        "APCA-API-SECRET-KEY": "test-secret",
    }


def test_live_missing_keys_is_failsoft(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    monkeypatch.delenv("ALPACA_API_KEY", raising=False)
    monkeypatch.delenv("ALPACA_SECRET_KEY", raising=False)
    # _headers() raises for missing keys; fetch swallows it -> [] (never a crash).
    assert AlpacaQuotesProvider().fetch("AAPL") == []


def test_live_network_error_is_failsoft(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    monkeypatch.setenv("ALPACA_API_KEY", "k")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "s")

    def boom(url: str, **kw: object):  # type: ignore[no-untyped-def]
        raise ConnectionError("data API down")

    monkeypatch.setattr(aqc, "http_get_json", boom)
    assert AlpacaQuotesProvider().fetch("AAPL") == []


def test_live_non_dict_payload_is_failsoft(monkeypatch: pytest.MonkeyPatch) -> None:
    # A malformed payload that isn't a JSON object -> RuntimeError inside _snapshot,
    # swallowed by fetch -> [] (never a crash on an unexpected upstream shape).
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    monkeypatch.setenv("ALPACA_API_KEY", "k")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "s")
    monkeypatch.setattr(aqc, "http_get_json", lambda url, **kw: ["unexpected", "list"])
    assert AlpacaQuotesProvider().fetch("AAPL") == []
