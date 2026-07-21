"""EDGAR event connector — multi-track catalyst discovery from SEC filings (T3).

One free spine for four asymmetric-event tracks, all disclosed on EDGAR:

* **merger** — 8-K Item 1.01 (material definitive agreement) / DEFM14A
* **tender** — SC TO-T / SC 14D9
* **spinoff** — Form 10 / 10-12B (registration of a spun entity)
* **bankruptcy** — 8-K Item 1.03 (bankruptcy / receivership)

``fetch(ticker)`` classifies a single issuer's recent filings into ``Catalyst``
facts (per-ticker, via the submissions endpoint, mirroring ``sec``).
``discover(endpoint)`` runs EDGAR full-text search (``efts.sec.gov``) to surface
filers across the whole market for one event type, resolving each hit's CIK back
to a ticker.

Catalyst dates are rarely stated in the triggering filing, so ``expected_date``
is an **estimate** (filed date + a track-typical horizon) and the note is
prefixed ``~`` to mark it — the LLM judge / analyst overlay refines it. Nothing
is invented beyond that clearly-marked horizon.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, date, datetime, timedelta
from importlib.resources import files
from pathlib import Path
from typing import Any

from finforge_core.enums import CatalystType
from finforge_core.logging import get_logger
from finforge_core.models.facts import Catalyst, utcnow

from finforge_providers._common import fixture_mode_active, http_get_json

logger = get_logger("providers.edgar_events")

_TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"
_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
_FTS_URL = "https://efts.sec.gov/LATEST/search-index"
_DEFAULT_UA = "finforge/0.1 (contact: ops@finforge.local)"

# endpoint -> (catalyst type, estimated-horizon days, FTS phrase, FTS forms)
_ENDPOINTS: dict[str, tuple[CatalystType, int, str, str]] = {
    "merger": (CatalystType.MERGER_CLOSE, 120, '"merger agreement"', "8-K"),
    "tender": (CatalystType.TENDER_OFFER, 45, '"tender offer"', "SC TO-T,SC 14D9"),
    "spinoff": (CatalystType.SPINOFF, 90, '"information statement"', "10-12B"),
    "bankruptcy": (CatalystType.BANKRUPTCY_EMERGENCE, 270, '"plan of reorganization"', "8-K"),
}


def _classify(form: str, item_codes: list[str]) -> tuple[str, CatalystType, int] | None:
    """Map a (form, items) filing to its (endpoint, catalyst type, horizon)."""
    items = {c.replace("Item ", "").strip() for c in item_codes}
    form_u = form.upper()
    if form_u == "DEFM14A" or (form_u == "8-K" and "1.01" in items):
        return "merger", *_ENDPOINTS["merger"][:2]
    if form_u in {"SC TO-T", "SC TO-I", "SC 14D9"}:
        return "tender", *_ENDPOINTS["tender"][:2]
    if form_u in {"10-12B", "10-12B/A", "10-12G", "10"}:
        return "spinoff", *_ENDPOINTS["spinoff"][:2]
    if form_u == "8-K" and "1.03" in items:
        return "bankruptcy", *_ENDPOINTS["bankruptcy"][:2]
    return None


def _fixture_path(name: str) -> Path:
    base = files("finforge_providers").joinpath("edgar_events").joinpath("fixtures")
    return Path(str(base.joinpath(f"{name}.json")))


def _headers() -> dict[str, str]:
    return {"User-Agent": os.environ.get("SEC_USER_AGENT", _DEFAULT_UA)}


class EdgarEventsProvider:
    """Implements core.protocols.Provider; emits ``Catalyst`` facts."""

    name = "edgar_events"

    def fetch(self, ticker: str) -> list[Catalyst]:
        """Classify one issuer's recent filings into event catalysts."""
        payload = self._call_submissions(ticker)
        out: list[Catalyst] = []
        for entry in payload["filings"]:
            classified = _classify(entry["form_type"], entry.get("item_codes", []))
            if classified is None:
                continue
            _endpoint, ctype, horizon = classified
            filed = _as_date(entry["filed_at"])
            out.append(
                Catalyst(
                    ticker=ticker.upper(),
                    source=f"{self.name}:submissions",
                    fetched_at=utcnow(),
                    observed_at=datetime.combine(filed, datetime.min.time(), tzinfo=UTC),
                    catalyst_type=ctype,
                    expected_date=filed + timedelta(days=horizon),
                    binary=True,
                    notes=f"~ {entry['form_type']} {entry.get('accession_number', '')}".strip(),
                )
            )
        return out

    def discover(self, endpoint: str, *, limit: int = 50) -> list[Catalyst]:
        """Cross-issuer discovery for one event type via EDGAR full-text search."""
        if endpoint not in _ENDPOINTS:
            raise KeyError(f"Unknown endpoint {endpoint!r}; choose from {sorted(_ENDPOINTS)}.")
        ctype, horizon, _q, _forms = _ENDPOINTS[endpoint]
        hits = self._call_fts(endpoint, limit=limit)
        cik_to_ticker = self._cik_to_ticker()
        out: list[Catalyst] = []
        for hit in hits:
            ticker = cik_to_ticker.get(int(hit["cik"]))
            if ticker is None:  # unresolved filer (fund, foreign, non-equity) — skip, logged
                logger.info("edgar_fts_unresolved", endpoint=endpoint, cik=hit["cik"])
                continue
            filed = _as_date(hit["filed_at"])
            out.append(
                Catalyst(
                    ticker=ticker,
                    source=f"{self.name}:fts",
                    fetched_at=utcnow(),
                    observed_at=datetime.combine(filed, datetime.min.time(), tzinfo=UTC),
                    catalyst_type=ctype,
                    expected_date=filed + timedelta(days=horizon),
                    binary=True,
                    notes=f"~ {hit.get('form', endpoint)}: {hit.get('display', '')}".strip(),
                )
            )
        return out

    # -- transport (fixture-first; live mirrors the sec provider) -----------

    def _call_submissions(self, ticker: str) -> dict[str, Any]:
        if fixture_mode_active():
            path = _fixture_path(f"{ticker.upper()}_submissions")
            if not path.exists():
                raise FileNotFoundError(f"Fixture missing for {ticker} submissions: {path}.")
            return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]
        return self._live_submissions(ticker)

    def _call_fts(self, endpoint: str, *, limit: int) -> list[dict[str, Any]]:
        if fixture_mode_active():
            path = _fixture_path(f"_fts_{endpoint}")
            if not path.exists():
                raise FileNotFoundError(f"Fixture missing for FTS {endpoint}: {path}.")
            return json.loads(path.read_text(encoding="utf-8"))["hits"]  # type: ignore[no-any-return]
        return self._live_fts(endpoint, limit=limit)

    def _live_submissions(self, ticker: str) -> dict[str, Any]:
        headers = _headers()
        cik = self._resolve_cik(ticker, headers)
        raw = http_get_json(_SUBMISSIONS_URL.format(cik=cik), headers=headers)
        recent = raw["filings"]["recent"]
        forms = recent["form"]
        accessions = recent["accessionNumber"]
        dates = recent["filingDate"]
        items = recent.get("items", [""] * len(forms))
        filings = [
            {
                "form_type": form,
                "accession_number": accessions[i],
                "filed_at": dates[i],
                "item_codes": [c.strip() for c in (items[i] or "").split(",") if c.strip()],
            }
            for i, form in enumerate(forms)
        ]
        logger.info("edgar_submissions", ticker=ticker.upper(), cik=cik, n=len(filings))
        return {"filings": filings}

    def _live_fts(self, endpoint: str, *, limit: int) -> list[dict[str, Any]]:
        _ctype, _horizon, query, forms = _ENDPOINTS[endpoint]
        raw = http_get_json(
            _FTS_URL,
            params={"q": query, "forms": forms},
            headers=_headers(),
        )
        hits: list[dict[str, Any]] = []
        for h in raw.get("hits", {}).get("hits", [])[:limit]:
            src = h.get("_source", {})
            ciks = src.get("ciks") or []
            names = src.get("display_names") or []
            if not ciks:
                continue
            hits.append(
                {
                    "cik": str(ciks[0]).lstrip("0") or "0",
                    "filed_at": src.get("file_date", ""),
                    "form": src.get("file_type", ""),
                    "display": names[0] if names else "",
                }
            )
        logger.info("edgar_fts", endpoint=endpoint, n=len(hits))
        return hits

    @staticmethod
    def _resolve_cik(ticker: str, headers: dict[str, str]) -> int:
        raw = http_get_json(_TICKER_MAP_URL, headers=headers)
        for entry in raw.values():
            if str(entry["ticker"]).upper() == ticker.upper():
                return int(entry["cik_str"])
        raise RuntimeError(f"no CIK found for ticker {ticker.upper()}")

    @staticmethod
    def _cik_to_ticker() -> dict[int, str]:
        raw = http_get_json(_TICKER_MAP_URL, headers=_headers())
        return {int(e["cik_str"]): str(e["ticker"]).upper() for e in raw.values()}


def _as_date(value: str) -> date:
    return date.fromisoformat(value[:10])
