"""SEC EDGAR adapter. POC: 8-K filings count.

MVP expands to full EDGAR-CRAWLER integration with 10-K / 10-Q item extraction.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path
from typing import Any

from finforge_core.logging import get_logger
from finforge_core.models.facts import Filing, utcnow

from finforge_providers._common import fixture_mode_active, http_get_json

logger = get_logger("providers.sec")

_TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"
_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
# SEC requires a descriptive User-Agent; override via SEC_USER_AGENT env.
_DEFAULT_UA = "finforge/0.1 (contact: ops@finforge.local)"


def _fixture_path(ticker: str, endpoint: str) -> Path:
    base = files("finforge_providers").joinpath("sec").joinpath("fixtures")
    return Path(str(base.joinpath(f"{ticker.upper()}_{endpoint}.json")))


class SECProvider:
    """Implements core.protocols.Provider."""

    name = "sec"

    def fetch(self, ticker: str) -> list[Filing]:
        return self._fetch_recent_8ks(ticker)

    def _fetch_recent_8ks(self, ticker: str) -> list[Filing]:
        payload = self._call("8k", ticker)
        out: list[Filing] = []
        for entry in payload["filings"]:
            filed = datetime.fromisoformat(entry["filed_at"])
            if filed.tzinfo is None:
                filed = filed.replace(tzinfo=UTC)
            out.append(
                Filing(
                    ticker=ticker.upper(),
                    source=f"{self.name}:edgar",
                    fetched_at=utcnow(),
                    observed_at=filed,
                    form_type=entry["form_type"],
                    accession_number=entry["accession_number"],
                    filed_at=filed,
                    item_codes=entry.get("item_codes", []),
                    summary=entry.get("summary"),
                    url=entry.get("url"),
                )
            )
        return out

    def _call(self, endpoint: str, ticker: str) -> dict[str, Any]:
        if fixture_mode_active():
            path = _fixture_path(ticker, endpoint)
            if not path.exists():
                raise FileNotFoundError(
                    f"Fixture missing for {ticker} {endpoint}: expected {path}."
                )
            return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]
        return self._live_8ks(ticker)

    def _live_8ks(self, ticker: str) -> dict[str, Any]:
        """Live EDGAR 8-K listing (FF-0025). Normalizes to the fixture shape."""
        headers = {"User-Agent": os.environ.get("SEC_USER_AGENT", _DEFAULT_UA)}
        cik = self._resolve_cik(ticker, headers)
        raw = http_get_json(_SUBMISSIONS_URL.format(cik=cik), headers=headers)
        recent = raw["filings"]["recent"]
        forms = recent["form"]
        accessions = recent["accessionNumber"]
        dates = recent["filingDate"]
        primaries = recent.get("primaryDocument", [""] * len(forms))
        items = recent.get("items", [""] * len(forms))
        filings: list[dict[str, Any]] = []
        for i, form in enumerate(forms):
            if form != "8-K":
                continue
            acc = accessions[i]
            acc_nodash = acc.replace("-", "")
            doc = primaries[i] if i < len(primaries) else ""
            item_codes = [c.strip() for c in (items[i] or "").split(",") if c.strip()]
            filings.append(
                {
                    "form_type": form,
                    "accession_number": acc,
                    "filed_at": dates[i],
                    "item_codes": item_codes,
                    "url": (
                        f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/{doc}"
                        if doc
                        else None
                    ),
                }
            )
        logger.info("sec_call", ticker=ticker.upper(), cik=cik, n_8k=len(filings))
        return {"filings": filings}

    @staticmethod
    def _resolve_cik(ticker: str, headers: dict[str, str]) -> int:
        raw = http_get_json(_TICKER_MAP_URL, headers=headers)
        for entry in raw.values():
            if str(entry["ticker"]).upper() == ticker.upper():
                return int(entry["cik_str"])
        raise RuntimeError(f"no CIK found for ticker {ticker.upper()}")
