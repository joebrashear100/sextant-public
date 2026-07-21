"""SEC Form 4 insider-transaction connector — the management-alignment feed (T9).

Criterion 9 (management alignment) had no live feed: nothing ingested
:class:`InsiderTransaction` facts, so ``discovery_v2._derive_from_facts`` could
only ever earn ``has_alignment_signal`` from an LLM-judge assertion. This
provider closes that gap with the free, authoritative source — SEC Form 4
ownership filings — so the signal fires from filed insider buys instead.

``fetch(ticker)`` resolves the issuer's CIK, pulls its recent submissions, and
for each recent ``form == "4"`` filing downloads the primary ownership XML and
parses every ``nonDerivativeTransaction`` into an :class:`InsiderTransaction`.
Transaction codes map ``P`` -> ``buy`` / ``S`` -> ``sell`` / ``A`` -> ``grant`` /
``M`` -> ``exercise``; other codes (``F`` tax withholding, ``G`` gift, ...) are
skipped. ``observed_at`` is stamped from the trade date (not ingestion time) so
re-ingestion is idempotent: ``content_hash`` includes ``observed_at`` but excludes
``fetched_at``, so a ``utcnow()`` stamp would re-insert the same buy every cron
cycle and inflate criterion 9's ``insider_buy_usd`` sum. ``transaction_date``
carries the same trade date.

SEC access mirrors ``edgar_events`` (same ``company_tickers.json`` /
``submissions`` endpoints, same ``SEC_USER_AGENT`` header, same CIK resolver),
but the helpers are **duplicated here on purpose**: the import-linter
"providers do not import each other" contract (ADR-0001) forbids importing
``edgar_events``. XML parsing is stdlib ``xml.etree.ElementTree`` — no new
runtime dependency. Fixture-replay-first (``FINFORGE_FIXTURE_MODE=1``) exactly
like ``edgar_events`` so CI never touches the network.

Fail-soft throughout: an unknown ticker or a dead network call logs a warning
and returns ``[]``; one malformed filing/parse is logged and skipped, never
aborting the ticker — and one bad ticker never aborts a sweep.
"""

from __future__ import annotations

import json
import os
import time
from datetime import UTC, date, datetime, timedelta
from importlib.resources import files
from pathlib import Path
from typing import Any, Literal
from xml.etree import ElementTree as ET  # nosec B405 — parsed via _safe_fromstring (DTD-guarded)

from finforge_core.logging import get_logger
from finforge_core.models.facts import InsiderTransaction, utcnow

from finforge_providers._common import fixture_mode_active, http_get_json, http_get_text

logger = get_logger("providers.insider_transactions")

# SEC endpoints + UA — duplicated from edgar_events (independence contract forbids
# importing it). Kept byte-identical so both connectors resolve CIKs the same way.
_TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"
_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
_ARCHIVES_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{document}"
_DEFAULT_UA = "finforge/0.1 (contact: ops@finforge.local)"

_SOURCE = "insider_transactions:sec_form4"

# How far back (by filing date) to consider Form 4s, and a hard cap on how many
# to fetch per ticker so one heavy filer cannot fan out into hundreds of
# document downloads in a single sweep.
_LOOKBACK_DAYS = 180
_MAX_FILINGS = 30

# Politeness delay between SEC document fetches (fair-use ~10 req/s); short and
# only applied on the live path, never under fixture replay.
_FETCH_DELAY_SEC = 0.12

# Form 4 transaction-code -> our transaction_type. Only these four map; every
# other code (F tax-withhold, G gift, C conversion, ...) is intentionally skipped.
# Values are typed as the InsiderTransaction literal so mypy proves the mapping
# can only ever yield a valid transaction_type.
_TxnType = Literal["buy", "sell", "grant", "exercise"]
_CODE_MAP: dict[str, _TxnType] = {
    "P": "buy",
    "S": "sell",
    "A": "grant",
    "M": "exercise",
}


def _fixture_path(name: str) -> Path:
    base = files("finforge_providers").joinpath("insider_transactions").joinpath("fixtures")
    return Path(str(base.joinpath(name)))


def _headers() -> dict[str, str]:
    return {"User-Agent": os.environ.get("SEC_USER_AGENT", _DEFAULT_UA)}


def _safe_fromstring(xml: str) -> ET.Element:
    """Parse SEC XML with entity/DTD expansion structurally disabled.

    Form 4 ownership documents are plain, DTD-less XML (verified against real
    EDGAR filings). We nonetheless reject any ``DOCTYPE``/``ENTITY`` declaration
    up front so neither external-entity (XXE) nor internal-entity ("billion
    laughs") expansion is possible — the concrete mitigation for bandit B313/B314
    without pulling in ``defusedxml`` (no new runtime dependency; stdlib only).
    """
    lowered = xml.lstrip()[:512].lower()
    if "<!doctype" in lowered or "<!entity" in lowered:
        raise ValueError("XML declares a DTD/entity; refusing to parse Form 4 with a DOCTYPE")
    return ET.fromstring(xml)  # noqa: S314  # nosec B314 — DTD/entity-guarded above; plain XML


def _text(node: ET.Element | None, path: str) -> str | None:
    """Value of a nested element, or ``None`` if absent/blank."""
    if node is None:
        return None
    found = node.find(path)
    if found is None or found.text is None:
        return None
    text = found.text.strip()
    return text or None


def _reporting_owner(root: ET.Element) -> tuple[str, str | None]:
    """Extract (name, title) from the filing's reporting owner block.

    Title is derived from the relationship flags exactly as the Form 4 renders
    them: an explicit ``officerTitle`` wins, else a role label built from
    ``isDirector`` / ``isOfficer`` / ``isTenPercentOwner``. A missing name falls
    back to a stable placeholder so the fact still validates.
    """
    owner = root.find("reportingOwner")
    name = _text(owner, "reportingOwnerId/rptOwnerName") or "Unknown"
    rel = owner.find("reportingOwnerRelationship") if owner is not None else None

    officer_title = _text(rel, "officerTitle")
    if officer_title:
        return name, officer_title

    roles: list[str] = []
    if _text(rel, "isDirector") == "1":
        roles.append("Director")
    if _text(rel, "isOfficer") == "1":
        roles.append("Officer")
    if _text(rel, "isTenPercentOwner") == "1":
        roles.append("10% Owner")
    return name, ", ".join(roles) if roles else None


class InsiderTransactionsProvider:
    """Implements core.protocols.Provider; emits ``InsiderTransaction`` facts."""

    name = "insider_transactions"

    def fetch(self, ticker: str) -> list[InsiderTransaction]:
        """Parse a single issuer's recent Form 4 filings into insider buys/sells.

        Fail-soft: an unknown ticker or a dead submissions call yields ``[]``;
        each unreadable/unparseable filing is skipped-and-logged so the good
        filings still land.
        """
        try:
            filings, cik = self._recent_form4s(ticker)
        except Exception as exc:  # unknown ticker / network — never abort a sweep
            logger.warning("insider_submissions_failed", ticker=ticker.upper(), error=str(exc))
            return []

        out: list[InsiderTransaction] = []
        for filing in filings:
            try:
                xml = self._filing_xml(ticker, filing, cik=cik)
                out.extend(self._parse_filing(ticker, xml))
            except Exception as exc:  # one bad filing never aborts the ticker
                logger.warning(
                    "insider_filing_skipped",
                    ticker=ticker.upper(),
                    accession=filing.get("accession_number"),
                    error=str(exc),
                )
                continue
        logger.info("insider_transactions", ticker=ticker.upper(), facts=len(out))
        return out

    # -- filing selection --------------------------------------------------

    def _recent_form4s(self, ticker: str) -> tuple[list[dict[str, str]], int]:
        """Recent ``form == "4"`` filings plus the resolved CIK.

        Windowed to the last ``_LOOKBACK_DAYS`` by filing date and capped at
        ``_MAX_FILINGS`` (most recent first) to bound the per-ticker cost. The
        CIK is returned so the live document URLs need no second resolve (it is
        ``0`` under fixture replay, where document paths are keyed by ticker).
        """
        payload, cik = self._call_submissions(ticker)
        recent = payload["filings"]["recent"]
        forms = recent["form"]
        accessions = recent["accessionNumber"]
        documents = recent["primaryDocument"]
        dates = recent["filingDate"]
        cutoff = utcnow().date() - timedelta(days=_LOOKBACK_DAYS)

        selected: list[dict[str, str]] = []
        for i, form in enumerate(forms):
            if form != "4":
                continue
            if _as_date(dates[i]) < cutoff:
                continue
            selected.append(
                {
                    "accession_number": accessions[i],
                    "primary_document": documents[i],
                    "filing_date": dates[i],
                }
            )
            if len(selected) >= _MAX_FILINGS:
                break
        return selected, cik

    def _parse_filing(self, ticker: str, xml: str) -> list[InsiderTransaction]:
        """Parse one ownership XML into zero or more ``InsiderTransaction`` facts."""
        root = _safe_fromstring(xml)
        insider_name, insider_title = _reporting_owner(root)

        facts: list[InsiderTransaction] = []
        # Only real transactions carry a coding/date; nonDerivativeHolding rows
        # (siblings in the same table) have neither and are skipped by iterfind().
        for txn in root.iterfind("nonDerivativeTable/nonDerivativeTransaction"):
            code = _text(txn, "transactionCoding/transactionCode")
            ttype = _CODE_MAP.get(code) if code else None
            if ttype is None:  # F/G/C/... — not an alignment-relevant open transaction
                continue
            shares = _to_int(_text(txn, "transactionAmounts/transactionShares/value"))
            if shares is None:
                continue
            txn_date = _to_date(_text(txn, "transactionDate/value"))
            if txn_date is None:
                continue
            facts.append(
                InsiderTransaction(
                    ticker=ticker.upper(),
                    source=_SOURCE,
                    fetched_at=utcnow(),
                    # observed_at is the trade date (midnight UTC), NOT ingestion
                    # time: content_hash includes observed_at but excludes
                    # fetched_at, so a now() stamp would change the hash every
                    # cron cycle, re-inserting the same buy and inflating
                    # criterion 9's insider_buy_usd sum. A stable trade date keeps
                    # re-ingestion idempotent and lets derivation's alignment
                    # window cut by real trade recency.
                    observed_at=datetime(txn_date.year, txn_date.month, txn_date.day, tzinfo=UTC),
                    insider_name=insider_name,
                    insider_title=insider_title,
                    transaction_type=ttype,
                    shares=shares,
                    price_per_share=_to_decimal_str(
                        _text(txn, "transactionAmounts/transactionPricePerShare/value")
                    ),
                    transaction_date=txn_date,
                )
            )
        return facts

    # -- transport (fixture-first; live mirrors edgar_events) ---------------

    def _call_submissions(self, ticker: str) -> tuple[dict[str, Any], int]:
        if fixture_mode_active():
            path = _fixture_path(f"{ticker.upper()}_submissions.json")
            if not path.exists():
                raise FileNotFoundError(f"Fixture missing for {ticker} submissions: {path}.")
            payload: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
            return payload, 0
        return self._live_submissions(ticker)

    def _filing_xml(self, ticker: str, filing: dict[str, str], *, cik: int) -> str:
        if fixture_mode_active():
            accession = filing["accession_number"].replace("-", "")
            path = _fixture_path(f"{ticker.upper()}_form4_{accession}.xml")
            if not path.exists():
                raise FileNotFoundError(f"Fixture missing for {ticker} filing {accession}: {path}.")
            return path.read_text(encoding="utf-8")
        return self._live_filing_xml(filing, cik=cik)

    def _live_submissions(self, ticker: str) -> tuple[dict[str, Any], int]:
        headers = _headers()
        cik = self._resolve_cik(ticker, headers)
        raw: dict[str, Any] = http_get_json(_SUBMISSIONS_URL.format(cik=cik), headers=headers)
        logger.info("insider_submissions", ticker=ticker.upper(), cik=cik)
        return raw, cik

    def _live_filing_xml(self, filing: dict[str, str], *, cik: int) -> str:
        accession = filing["accession_number"].replace("-", "")
        # primaryDocument is the XSL *viewer* path (xslF345X06/...); the raw
        # ownership XML is the same basename without that viewer directory.
        document = filing["primary_document"].rsplit("/", 1)[-1]
        url = _ARCHIVES_URL.format(cik=cik, accession=accession, document=document)
        time.sleep(_FETCH_DELAY_SEC)  # fair-use pacing; live path only
        return http_get_text(url, headers=_headers())

    @staticmethod
    def _resolve_cik(ticker: str, headers: dict[str, str]) -> int:
        raw = http_get_json(_TICKER_MAP_URL, headers=headers)
        for entry in raw.values():
            if str(entry["ticker"]).upper() == ticker.upper():
                return int(entry["cik_str"])
        raise RuntimeError(f"no CIK found for ticker {ticker.upper()}")


# -- small pure parsers (module-level; trivially unit-testable) -------------


def _as_date(value: str) -> date:
    return date.fromisoformat(value[:10])


def _to_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _to_int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        # Shares are whole units; tolerate a decimal string like "4770.0".
        return round(float(value))
    except (TypeError, ValueError):
        return None


def _to_decimal_str(value: str | None) -> str | None:
    """Pass a numeric price through as a string (pydantic coerces to Decimal).

    A blank or non-numeric price (e.g. an ``A`` grant with no stated price)
    becomes ``None`` rather than a parse error.
    """
    if not value:
        return None
    try:
        float(value)  # validate; keep the original string for exact Decimal
    except ValueError:
        return None
    return value.strip()
