"""Seed the evidence store from live MCP-connector data, then run discovery.

This is a one-shot bridge: the data below was pulled live (2026-06-30) from
ClinicalTrials.gov (binary catalysts), Robinhood (valuation/volume), Alpaca
(price/volume), and Financial_Hub/Finnhub (insider transactions). Each record
is mapped into a finforge typed Fact and written to a fresh store, then
``discover_binary_trades`` runs the real 12-criterion scorecard over it.

Month-only catalyst dates from ClinicalTrials are estimated to mid-month and
flagged with ``~`` in the notes; this only matters for criterion 2's 90-day
window. Run:  uv run python scripts/seed_connector_universe.py
"""

from __future__ import annotations

import os
import tempfile
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import httpx
from finforge_core.enums import CatalystType
from finforge_core.models.facts import Catalyst, FundamentalMetric, InsiderTransaction, Quote
from finforge_orchestration.discovery import discover_binary_trades, render_discovery_report
from finforge_store.db import EvidenceStore
from finforge_store.writers.facts import write_fact

TODAY = datetime(2026, 6, 30, tzinfo=UTC)
DB_PATH = Path(tempfile.gettempdir()) / "biotech_universe.db"

CRITERION_NAMES = {
    1: "p_favorable",
    2: "payoff_asymmetry",
    3: "position_sizing",
    4: "invalidation_clarity",
    5: "thesis_specificity",
    6: "diversification_fit",
    7: "macro_alignment",
    8: "catalyst_rich",
    9: "liquidity",
    10: "management_quality",
    11: "valuation_check",
    12: "not_chasing",
}

# ticker -> live-pulled fields.
#   catalyst:  (readout_date, label, date_estimated)
#   pe:        Robinhood pe_ratio (None -> scorer uses conservative default)
#   volume:    Robinhood avg_volume_30_days (else 2-week avg / Alpaca daily)
#   insiders:  list of (transaction_type, shares, iso_date) for P/S Form-4 codes
UNIVERSE: dict[str, dict[str, object]] = {
    "LLY": {
        "catalyst": ("2026-09-15", "Lebrikizumab Ph3 (allergic rhinitis)", True),
        "pe": 43.49,
        "volume": 3_392_647,
        "insiders": [],
    },
    "BMY": {
        "catalyst": ("2026-10-19", "Deucravacitinib SLE POETYK", False),
        "pe": 16.15,
        "volume": 14_166_409,
        "insiders": [],
    },
    "PFE": {
        "catalyst": ("2026-12-02", "Mevrometostat MEVPRO-2 (mCRPC)", False),
        "pe": 18.62,
        "volume": 46_815_393,
        "insiders": [],
    },
    "AMGN": {
        "catalyst": ("2026-08-06", "Apremilast pediatric psoriasis", False),
        "pe": 24.92,
        "volume": 3_190_156,
        "insiders": [],
    },
    "GILD": {
        "catalyst": ("2026-12-15", "Sacituzumab govitecan Asian Ph3", True),
        "pe": 17.40,
        "volume": 9_417_902,
        "insiders": [],
    },
    "ABBV": {
        "catalyst": ("2026-08-15", "ABBV-444 dry eye Ph3", True),
        "pe": 124.96,
        "volume": 8_757_025,
        "insiders": [],
    },
    "SUPN": {
        "catalyst": ("2026-09-15", "SPN-812 pediatric ADHD extension", True),
        "pe": -91.42,
        "volume": 796_316,
        "insiders": [
            ("sell", 6838, "2026-03-18"),
            ("sell", 22290, "2026-03-17"),
            ("sell", 5369, "2026-03-12"),
            ("sell", 4439, "2026-03-10"),
        ],
    },
    "BNTX": {
        "catalyst": ("2026-07-23", "BNT162b2 pediatric vaccine Ph3", True),
        "pe": -16.05,
        "volume": 1_062_409,
        "insiders": [("sell", 50000, "2026-04-22")],
    },
    "ATXS": {
        "catalyst": ("2026-12-15", "Navenibart HAE Ph3 (ALPHA-ORBIT)", True),
        "pe": None,
        "volume": 84_045,
        "insiders": [],
    },
    "ACHV": {
        "catalyst": ("2026-11-15", "Cytisinicline vaping cessation Ph3", True),
        "pe": -5.59,
        "volume": 2_561_171,
        "insiders": [],
    },
    "PBLA": {
        "catalyst": ("2026-08-29", "SBP-101 metastatic pancreatic Ph3", True),
        "pe": None,
        "volume": 15_785,
        "insiders": [],
    },
}

# Last close (Alpaca/Robinhood, 2026-06-29). Needed so dollar-volume = price x volume
# is real — the Stage-4 ADV >= $5M filter depends on it.
PRICES: dict[str, float] = {
    "LLY": 1229.06,
    "BMY": 58.54,
    "PFE": 24.39,
    "AMGN": 360.50,
    "GILD": 126.31,
    "ABBV": 254.14,
    "SUPN": 46.81,
    "BNTX": 94.31,
    "ATXS": 12.56,
    "ACHV": 6.24,
    "PBLA": 1.10,
}


def _fetch_dgs10() -> float:
    """Live 10-year Treasury yield from FRED; conservative fallback if offline."""
    key = os.environ.get("FRED_API_KEY")
    if not key:
        return 4.2
    try:
        resp = httpx.get(
            "https://api.stlouisfed.org/fred/series/observations",
            params={
                "series_id": "DGS10",
                "api_key": key,
                "file_type": "json",
                "sort_order": "desc",
                "limit": "1",
            },
            timeout=15,
        )
        resp.raise_for_status()
        return float(resp.json()["observations"][0]["value"])
    except Exception:
        return 4.2


def seed(store: EvidenceStore, dgs10: float) -> None:
    for ticker, row in UNIVERSE.items():
        cat_date_s, label, estimated = row["catalyst"]  # type: ignore[misc]
        cat_date = date.fromisoformat(cat_date_s)
        write_fact(
            store,
            Catalyst(
                ticker=ticker,
                source="clinicaltrials:gov",
                fetched_at=TODAY,
                observed_at=TODAY,
                catalyst_type=CatalystType.TRIAL_READOUT,
                expected_date=cat_date,
                binary=True,
                notes=("~" if estimated else "") + label,
            ),
        )
        write_fact(
            store,
            Quote(
                ticker=ticker,
                source="robinhood:fundamentals",
                fetched_at=TODAY,
                observed_at=TODAY,
                price=Decimal(str(PRICES[ticker])),
                volume=int(row["volume"]),  # type: ignore[arg-type]
            ),
        )
        # Macro: shared FRED 10y yield (criterion 7 reads any positive fred: metric).
        write_fact(
            store,
            FundamentalMetric(
                ticker=ticker,
                source="fred:series",
                fetched_at=TODAY,
                observed_at=TODAY,
                metric_name="fred:DGS10",
                metric_value=Decimal(str(dgs10)),
                period="2026-06",
            ),
        )
        pe = row["pe"]
        if pe is not None:
            write_fact(
                store,
                FundamentalMetric(
                    ticker=ticker,
                    source="robinhood:fundamentals",
                    fetched_at=TODAY,
                    observed_at=TODAY,
                    metric_name="PE_ratio",
                    metric_value=Decimal(str(pe)),
                    period="TTM",
                ),
            )
        for txn_type, shares, iso in row["insiders"]:  # type: ignore[misc]
            txn_date = date.fromisoformat(iso)
            write_fact(
                store,
                InsiderTransaction(
                    ticker=ticker,
                    source="finnhub:insider",
                    fetched_at=TODAY,
                    observed_at=datetime.combine(txn_date, datetime.min.time(), tzinfo=UTC),
                    insider_name="insider",
                    transaction_type=txn_type,
                    shares=shares,
                    transaction_date=txn_date,
                ),
            )


def main() -> None:
    if DB_PATH.exists():
        DB_PATH.unlink()
    store = EvidenceStore(DB_PATH)
    dgs10 = _fetch_dgs10()
    seed(store, dgs10)

    report = discover_binary_trades(
        store, today=TODAY, days_ahead=180, min_criteria_passed=7, persist=True
    )
    print(render_discovery_report(report))
    print(f"(macro fact seeded: fred:DGS10 = {dgs10})\n")

    print("Per-criterion breakdown (✓ = score ≥ 0.5):")
    header = "ticker  " + " ".join(f"{i:>2}" for i in range(1, 13)) + "   passed"
    print(header)
    for c in report.candidates:
        passed = set(c.passed_criteria_ids)
        marks = " ".join(" ✓" if i in passed else " ·" for i in range(1, 13))
        print(f"{c.ticker:<7} {marks}   {c.criteria_passed}/12")
    print("\nlegend: " + "  ".join(f"{i}={CRITERION_NAMES[i]}" for i in range(1, 13)))
    store.close()


if __name__ == "__main__":
    main()
