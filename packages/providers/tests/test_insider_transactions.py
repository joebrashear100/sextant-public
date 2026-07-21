"""insider_transactions connector: Form 4 parsing, code mapping, fail-soft (T9).

The load-bearing behavior is that recent Form 4 open-market buys become
``InsiderTransaction`` facts with ``transaction_type == "buy"`` — that is exactly
what ``discovery_v2._derive_from_facts`` sums into ``has_alignment_signal`` to
earn criterion 9 from hard data. Fixtures are recorded from a real EDGAR Form 4
(OXY, Richard A. Jackson, President & CEO, code P); no test hits the network.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from finforge_core.enums import FactKind
from finforge_core.models.facts import InsiderTransaction
from finforge_core.protocols import Provider
from finforge_providers.insider_transactions import InsiderTransactionsProvider
from finforge_providers.insider_transactions import client as itc
from finforge_providers.insider_transactions.client import (
    _reporting_owner,
    _safe_fromstring,
    _to_date,
    _to_decimal_str,
    _to_int,
)

# Pin the client clock so the 180-day filing-date window is deterministic and the
# shipped fixture filings (dated 2026-06-24/25) always fall inside it, regardless
# of the real calendar date the suite runs on.
_PINNED_NOW = datetime(2026, 7, 2, 12, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _pin_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(itc, "utcnow", lambda: _PINNED_NOW)


def _by_type(facts: list[InsiderTransaction]) -> dict[str, InsiderTransaction]:
    # The OXY fixture has one transaction per mapped code, so first-wins is unique.
    out: dict[str, InsiderTransaction] = {}
    for f in facts:
        out.setdefault(f.transaction_type, f)
    return out


def test_protocol_compliance() -> None:
    p: Provider = InsiderTransactionsProvider()
    assert p.name == "insider_transactions"


def test_fetch_parses_and_maps_transaction_codes() -> None:
    facts = InsiderTransactionsProvider().fetch("OXY")
    # P/S/A/M each map to one fact; F (tax withholding) and the holding row are
    # skipped — so exactly four transactions survive.
    assert len(facts) == 4
    assert {f.transaction_type for f in facts} == {"buy", "sell", "grant", "exercise"}
    assert all(f.kind == FactKind.INSIDER_TRANSACTION for f in facts)
    assert all(f.ticker == "OXY" for f in facts)
    assert all(f.source == "insider_transactions:sec_form4" for f in facts)


def test_buy_fields_parsed_from_real_structure() -> None:
    buy = _by_type(InsiderTransactionsProvider().fetch("OXY"))["buy"]
    # Values taken verbatim from the recorded OXY code-P filing.
    assert buy.insider_name == "Jackson Richard A."
    assert buy.insider_title == "President and CEO"
    assert buy.shares == 4770
    assert buy.price_per_share is not None
    assert float(buy.price_per_share) == pytest.approx(52.38)
    assert buy.transaction_date == date(2026, 6, 23)


def test_sell_and_exercise_values() -> None:
    by = _by_type(InsiderTransactionsProvider().fetch("OXY"))
    assert by["sell"].shares == 1200
    assert by["sell"].price_per_share is not None
    assert float(by["sell"].price_per_share) == pytest.approx(52.90)
    assert by["exercise"].shares == 2500
    assert by["exercise"].transaction_date == date(2026, 6, 21)


def test_grant_without_price_is_none_not_fatal() -> None:
    # The A (grant) row has a "0" price-per-share; it parses as a fact and the
    # zero price is preserved (not dropped), proving price parsing is tolerant.
    grant = _by_type(InsiderTransactionsProvider().fetch("OXY"))["grant"]
    assert grant.shares == 3000
    assert grant.price_per_share is not None
    assert float(grant.price_per_share) == pytest.approx(0.0)


def test_observed_at_is_trade_date_so_reingestion_is_idempotent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # content_hash includes observed_at but excludes fetched_at. Stamping
    # observed_at from the stable trade date (not utcnow()) keeps the hash
    # identical across daily re-ingestion, so write_fact dedups it instead of
    # re-inserting the same buy and double-counting criterion 9's insider_buy_usd.
    day1 = _by_type(InsiderTransactionsProvider().fetch("OXY"))["buy"]
    assert day1.observed_at == datetime(2026, 6, 23, tzinfo=UTC)  # the trade date
    assert day1.fetched_at == _PINNED_NOW  # ingestion time (excluded from the hash)
    # Re-ingest "the next day": fetched_at moves, content_hash must not.
    monkeypatch.setattr(itc, "utcnow", lambda: datetime(2026, 7, 3, 9, 0, tzinfo=UTC))
    day2 = _by_type(InsiderTransactionsProvider().fetch("OXY"))["buy"]
    assert day2.fetched_at != day1.fetched_at
    assert day2.content_hash == day1.content_hash


def test_malformed_filing_is_skipped_not_fatal() -> None:
    # OXY's submissions reference two Form 4s: the good multi-transaction doc and
    # a deliberately malformed one. The bad filing is skipped fail-soft; the good
    # filing's four transactions still land.
    facts = InsiderTransactionsProvider().fetch("OXY")
    assert len(facts) == 4  # the malformed second filing contributed nothing


def test_unknown_ticker_returns_empty() -> None:
    # No fixture for NOPE -> the submissions lookup raises inside the provider and
    # is swallowed fail-soft, yielding [] rather than an exception.
    assert InsiderTransactionsProvider().fetch("NOPE") == []


# -- pure-parser unit coverage (no fixtures) --------------------------------

_MINIMAL_XML = """<?xml version="1.0"?>
<ownershipDocument>
  <reportingOwner>
    <reportingOwnerId><rptOwnerName>Doe Jane</rptOwnerName></reportingOwnerId>
    <reportingOwnerRelationship>
      <isDirector>1</isDirector>
      <isOfficer>0</isOfficer>
      <officerTitle></officerTitle>
    </reportingOwnerRelationship>
  </reportingOwner>
  <nonDerivativeTable>
    <nonDerivativeTransaction>
      <transactionDate><value>2026-06-01</value></transactionDate>
      <transactionCoding><transactionCode>P</transactionCode></transactionCoding>
      <transactionAmounts>
        <transactionShares><value>100</value></transactionShares>
        <transactionPricePerShare><value>10.5</value></transactionPricePerShare>
      </transactionAmounts>
    </nonDerivativeTransaction>
  </nonDerivativeTable>
</ownershipDocument>
"""


def test_parse_filing_derives_director_title_when_no_officer_title() -> None:
    facts = InsiderTransactionsProvider()._parse_filing("aaa", _MINIMAL_XML)
    assert len(facts) == 1
    fact = facts[0]
    assert fact.ticker == "AAA"  # provider upper-cases the ticker
    assert fact.insider_name == "Doe Jane"
    assert fact.insider_title == "Director"  # from isDirector flag, no officerTitle
    assert fact.transaction_type == "buy"
    assert fact.shares == 100
    assert fact.price_per_share is not None and float(fact.price_per_share) == pytest.approx(10.5)


def test_parse_filing_skips_transaction_missing_shares() -> None:
    bad = _MINIMAL_XML.replace("<value>100</value>", "")  # blank shares -> skipped
    assert InsiderTransactionsProvider()._parse_filing("AAA", bad) == []


def test_parse_filing_rejects_doctype_xxe_guard() -> None:
    # A DOCTYPE/ENTITY declaration is refused up front (XXE / billion-laughs
    # guard). fetch() treats the ValueError as a bad filing and skips it, so at
    # the parse layer the raise is what we assert.
    malicious = (
        '<?xml version="1.0"?>\n'
        '<!DOCTYPE ownershipDocument [ <!ENTITY x "boom"> ]>\n'
        "<ownershipDocument></ownershipDocument>"
    )
    with pytest.raises(ValueError, match="DTD/entity"):
        InsiderTransactionsProvider()._parse_filing("AAA", malicious)


def test_parse_filing_skips_unmapped_code() -> None:
    # Code G (gift) is not in the map -> no fact emitted.
    gift = _MINIMAL_XML.replace(
        "<transactionCode>P</transactionCode>", "<transactionCode>G</transactionCode>"
    )
    assert InsiderTransactionsProvider()._parse_filing("AAA", gift) == []


def test_scalar_parsers_tolerate_junk() -> None:
    # The pure field parsers return None on blanks/junk rather than raising, so a
    # single bad field degrades one fact's attribute instead of the whole filing.
    assert _to_int(None) is None
    assert _to_int("not-a-number") is None
    assert _to_int("4770.0") == 4770  # decimal-string shares tolerated
    assert _to_date(None) is None
    assert _to_date("2026-13-99") is None  # impossible date
    assert _to_date("2026-06-23") == date(2026, 6, 23)
    assert _to_decimal_str(None) is None
    assert _to_decimal_str("") is None
    assert _to_decimal_str("n/a") is None
    assert _to_decimal_str("52.38") == "52.38"


def test_missing_transaction_date_is_skipped() -> None:
    # A transaction with no transactionDate is skipped (derivation needs the date).
    no_date = _MINIMAL_XML.replace(
        "<transactionDate><value>2026-06-01</value></transactionDate>", ""
    )
    assert InsiderTransactionsProvider()._parse_filing("AAA", no_date) == []


def test_reporting_owner_role_fallbacks() -> None:
    # No officerTitle -> a role label is built from the boolean relationship flags.
    xml = _safe_fromstring(
        "<ownershipDocument><reportingOwner>"
        "<reportingOwnerId><rptOwnerName>Fund LP</rptOwnerName></reportingOwnerId>"
        "<reportingOwnerRelationship>"
        "<isDirector>0</isDirector><isOfficer>1</isOfficer>"
        "<isTenPercentOwner>1</isTenPercentOwner><officerTitle></officerTitle>"
        "</reportingOwnerRelationship>"
        "</reportingOwner></ownershipDocument>"
    )
    name, title = _reporting_owner(xml)
    assert name == "Fund LP"
    assert title == "Officer, 10% Owner"


def test_reporting_owner_missing_name_falls_back() -> None:
    # A filing with no rptOwnerName still yields a valid (placeholder) name.
    xml = _safe_fromstring(
        "<ownershipDocument><reportingOwner></reportingOwner></ownershipDocument>"
    )
    name, title = _reporting_owner(xml)
    assert name == "Unknown"
    assert title is None


# -- live path (monkeypatched transport; still no real network) -------------


def _fake_json(submissions: dict[str, object]):  # type: ignore[no-untyped-def]
    def get(url: str, *, params=None, headers=None, timeout: float = 10.0):  # type: ignore[no-untyped-def]
        if "company_tickers" in url:
            return {"0": {"cik_str": 797468, "ticker": "OXY", "title": "Occidental"}}
        return submissions

    return get


def test_live_path_resolves_and_parses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    submissions = {
        "filings": {
            "recent": {
                "form": ["4", "10-Q"],
                "accessionNumber": ["0001628280-26-045313", "x"],
                "primaryDocument": ["xslF345X06/wk-form4_1.xml", "y.htm"],
                "filingDate": ["2026-06-24", "2026-05-01"],
            }
        }
    }
    monkeypatch.setattr(itc, "http_get_json", _fake_json(submissions))
    # The document fetch returns our minimal ownership XML; assert the raw-XML URL
    # (viewer dir stripped) is what gets requested.
    seen: dict[str, str] = {}

    def fake_text(url: str, *, params=None, headers=None, timeout: float = 10.0) -> str:  # type: ignore[no-untyped-def]
        seen["url"] = url
        return _MINIMAL_XML

    monkeypatch.setattr(itc, "http_get_text", fake_text)
    monkeypatch.setattr(itc.time, "sleep", lambda _s: None)  # no real delay in tests

    facts = InsiderTransactionsProvider().fetch("OXY")
    assert len(facts) == 1
    assert facts[0].transaction_type == "buy"
    # CIK 797468, accession dashes stripped, viewer dir dropped from the document.
    assert seen["url"] == (
        "https://www.sec.gov/Archives/edgar/data/797468/000162828026045313/wk-form4_1.xml"
    )


def test_live_unknown_ticker_is_failsoft(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    # Ticker map has no match -> _resolve_cik raises -> fetch swallows it -> [].
    monkeypatch.setattr(
        itc,
        "http_get_json",
        lambda url, **kw: {"0": {"cik_str": 1, "ticker": "AAA", "title": "A"}},
    )
    assert InsiderTransactionsProvider().fetch("ZZZZ") == []


def test_live_bad_document_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    submissions = {
        "filings": {
            "recent": {
                "form": ["4"],
                "accessionNumber": ["0001628280-26-045313"],
                "primaryDocument": ["xslF345X06/wk-form4_1.xml"],
                "filingDate": ["2026-06-24"],
            }
        }
    }
    monkeypatch.setattr(itc, "http_get_json", _fake_json(submissions))
    monkeypatch.setattr(itc.time, "sleep", lambda _s: None)

    def boom(url: str, **kw: object) -> str:
        raise RuntimeError("502 from EDGAR")

    monkeypatch.setattr(itc, "http_get_text", boom)
    # The one filing's document fetch fails; it's skipped and fetch returns [].
    assert InsiderTransactionsProvider().fetch("OXY") == []
