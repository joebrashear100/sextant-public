"""Connector-driven derivation of v2.0 qualitative criteria (FF-0142).

Pure functions over a ticker's stored facts. They feed the mechanical defaults
that ``discovery_v2.derive_asymmetric_inputs`` would otherwise leave at "not
earned"; an explicit analyst ``overlay`` still overrides everything. None of
these invent a thesis — each returns a value only when the evidence supports it.
"""

from __future__ import annotations

import csv
from collections.abc import Sequence
from functools import cache
from importlib.resources import files

from finforge_core.enums import CatalystType
from finforge_core.models.facts import (
    Catalyst,
    Fact,
    Filing,
    FundamentalMetric,
    NewsItem,
    Quote,
    TrialUpdate,
)

# FundamentalMetric naming conventions the financial connectors emit.
_CASH_METRICS = frozenset({"cash", "cash_and_equivalents", "total_cash", "cash_st_investments"})
_SHARES_METRICS = frozenset({"shares_outstanding", "shares", "share_count"})

# Keywords that signal an institutional/regulatory tailwind (criterion 8).
_TAILWIND_KEYWORDS = (
    "breakthrough therapy",
    "btd",
    "priority review",
    "rtor",
    "fast track",
    "accelerated approval",
    "orphan drug",
)

_DEFAULT_P = 0.50
_DEFAULT_INDICATION = "default"


@cache
def load_base_rates() -> dict[tuple[str, str], float]:
    """Load the FDA base-rate table keyed by (phase, indication-lowercased)."""
    path = files("finforge_orchestration").joinpath("data/fda_base_rates.csv")
    table: dict[tuple[str, str], float] = {}
    for row in csv.DictReader(path.read_text(encoding="utf-8").splitlines()):
        table[(row["phase"], row["indication"].strip().lower())] = float(row["p_success"])
    return table


def p_prior_from_trials(facts: Sequence[Fact]) -> float | None:
    """FDA base-rate prior for the most recent Phase-3-ish TrialUpdate, else None."""
    trials = [f for f in facts if isinstance(f, TrialUpdate)]
    if not trials:
        return None
    trial = max(trials, key=lambda t: t.observed_at)
    table = load_base_rates()
    indication = trial.indication.strip().lower()
    return (
        table.get((trial.phase, indication))
        or table.get((trial.phase, _DEFAULT_INDICATION))
        or _DEFAULT_P
    )


def _latest_metric(facts: Sequence[Fact], names: frozenset[str]) -> float | None:
    candidates = [f for f in facts if isinstance(f, FundamentalMetric) and f.metric_name in names]
    if not candidates:
        return None
    latest = max(candidates, key=lambda f: f.observed_at)
    return float(latest.metric_value)


def structural_floor_pct(facts: Sequence[Fact]) -> float | None:
    """Cash-per-share over price as the structural downside floor, when derivable."""
    cash = _latest_metric(facts, _CASH_METRICS)
    shares = _latest_metric(facts, _SHARES_METRICS)
    quotes = [f for f in facts if isinstance(f, Quote)]
    if cash is None or not shares or not quotes:
        return None
    price = float(max(quotes, key=lambda q: q.observed_at).price)
    if price <= 0:
        return None
    floor_per_share = cash / shares
    return max(0.0, floor_per_share / price)


def _fact_texts(facts: Sequence[Fact]) -> str:
    """Concatenate the free-text fields across facts, lowercased, for keyword scans."""
    texts: list[str] = []
    for f in facts:
        if isinstance(f, Catalyst) and f.notes:
            texts.append(f.notes)
        elif isinstance(f, NewsItem):
            texts.append(f"{f.headline} {f.body or ''}")
        elif isinstance(f, Filing) and f.summary:
            texts.append(f.summary)
        elif isinstance(f, TrialUpdate) and f.update_summary:
            texts.append(f.update_summary)
    return " ".join(texts).lower()


def institutional_tailwind(
    facts: Sequence[Fact], keywords: Sequence[str] = _TAILWIND_KEYWORDS
) -> bool:
    """True when any fact's free text mentions a tailwind keyword.

    Defaults to the biotech designations (BTD/Priority Review/...); other tracks
    pass their own keyword set via ``TrackConfig.tailwind_keywords``.
    """
    blob = _fact_texts(facts)
    return any(kw in blob for kw in keywords)


def catalyst_upside_pct(facts: Sequence[Fact]) -> float | None:
    """Expected upside magnitude from the most recent binary catalyst, when stated."""
    catalysts = [
        f
        for f in facts
        if isinstance(f, Catalyst) and f.binary and f.expected_magnitude_pct is not None
    ]
    if not catalysts:
        return None
    nearest = max(catalysts, key=lambda c: c.observed_at)
    mag = nearest.expected_magnitude_pct
    return abs(float(mag)) if mag is not None else None


# ---------------------------------------------------------------------------
# Multi-track derivation (T1/T2). Non-biotech tracks key a coarse "posture" off
# the nearest binary catalyst's notes and look up a cited, EDITABLE, UNVALIDATED
# starting-prior table. The LLM judge overlay refines P from there; real
# calibration still needs closed trades (FF-0072). Biotech keeps its own
# phase/indication path (``p_prior_from_trials``) untouched.
# ---------------------------------------------------------------------------

# A posture rule is (posture_key, keyword tuple). First match wins; order them
# most-specific first. ``default`` is used when nothing matches.
_PostureRules = tuple[tuple[str, tuple[str, ...]], ...]


@cache
def load_rate_table(filename: str) -> dict[tuple[str, ...], float]:
    """Load a single- or multi-key base-rate CSV from ``orchestration/data``.

    Lines starting with ``#`` are citation/comment headers and skipped. The key
    is the tuple of every column except ``p_success`` (lowercased)."""
    path = files("finforge_orchestration").joinpath("data").joinpath(filename)
    rows = [
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    table: dict[tuple[str, ...], float] = {}
    for row in csv.DictReader(rows):
        data = dict(row)
        p = float(data.pop("p_success"))
        key = tuple(v.strip().lower() for v in data.values())
        table[key] = p
    return table


def _nearest_binary_catalyst(
    facts: Sequence[Fact], types: frozenset[CatalystType]
) -> Catalyst | None:
    cats = [f for f in facts if isinstance(f, Catalyst) and f.binary and f.catalyst_type in types]
    return max(cats, key=lambda c: c.observed_at) if cats else None


def nearest_binary_catalyst_type(facts: Sequence[Fact]) -> str | None:
    """Canonical type key of the nearest binary catalyst (any type), or None.

    Returns the ``CatalystType`` StrEnum ``.value`` string (e.g. ``"merger_close"``)
    so it matches exactly what ``order_outcomes.catalyst_type`` — and therefore
    the learned-prior cache — is keyed on. Latest-observed binary catalyst wins,
    mirroring ``_nearest_binary_catalyst`` but without a type filter, because the
    learned prior is looked up for whatever catalyst the trade is actually about.
    """
    cats = [f for f in facts if isinstance(f, Catalyst) and f.binary]
    if not cats:
        return None
    nearest = max(cats, key=lambda c: c.observed_at)
    return str(nearest.catalyst_type)


def _posture_of(notes: str | None, rules: _PostureRules) -> str:
    blob = (notes or "").lower()
    for posture, keywords in rules:
        if any(kw in blob for kw in keywords):
            return posture
    return "default"


def _prior_from_posture(
    facts: Sequence[Fact],
    *,
    types: frozenset[CatalystType],
    filename: str,
    rules: _PostureRules,
) -> float | None:
    """Starting prior: classify the nearest catalyst's posture, look it up."""
    cat = _nearest_binary_catalyst(facts, types)
    if cat is None:
        return None
    table = load_rate_table(filename)
    posture = _posture_of(cat.notes, rules)
    return table.get((posture,)) or table.get(("default",)) or _DEFAULT_P


def _keyword_evidence(facts: Sequence[Fact], keywords: Sequence[str]) -> bool:
    """Primary-evidence proxy for non-biotech tracks: a confirming keyword."""
    blob = _fact_texts(facts)
    return any(kw in blob for kw in keywords)


def biotech_primary_evidence(facts: Sequence[Fact]) -> bool:
    """A ``TrialUpdate`` whose primary endpoint was met (the biotech detector)."""
    return any(isinstance(f, TrialUpdate) and f.primary_endpoint_met is True for f in facts)


# -- Merger / tender (definitive-close arbitrage) ---------------------------
_MERGER_TYPES = frozenset({CatalystType.MERGER_CLOSE, CatalystType.TENDER_OFFER})
_MERGER_RULES: _PostureRules = (
    ("hostile", ("hostile", "unsolicited")),
    ("regulated_industry", ("antitrust", "hart-scott", "second request", "regulatory approval")),
    ("cross_border", ("cross-border", "cross border", "cfius", "foreign")),
    ("going_private", ("going private", "take-private", "take private", "lbo")),
    ("spac", ("spac", "de-spac", "business combination")),
    ("definitive_all_cash", ("all-cash", "all cash", "cash deal", "cash merger")),
    ("definitive_friendly", ("definitive", "merger agreement", "board approved", "agreed")),
)
_MERGER_EVIDENCE = ("definitive", "merger agreement", "signed", "tender offer commenced", "expires")


def p_prior_from_merger(facts: Sequence[Fact]) -> float | None:
    return _prior_from_posture(
        facts, types=_MERGER_TYPES, filename="merger_base_rates.csv", rules=_MERGER_RULES
    )


def merger_primary_evidence(facts: Sequence[Fact]) -> bool:
    return _keyword_evidence(facts, _MERGER_EVIDENCE)


# -- Antitrust / court rulings ----------------------------------------------
_LEGAL_TYPES = frozenset(
    {CatalystType.ANTITRUST_DECISION, CatalystType.FTC_DECISION, CatalystType.COURT_RULING}
)
_ANTITRUST_RULES: _PostureRules = (
    ("ftc_settlement", ("settlement", "consent decree", "consent order")),
    ("second_request", ("second request",)),
    ("doj_litigation", ("litigation", "sue to block", "lawsuit", "complaint")),
)
_COURT_RULES: _PostureRules = (
    ("supreme_court", ("supreme court", "scotus", "certiorari")),
    ("appellate", ("appeal", "appellate", "circuit", "affirm")),
    ("district_ruling", ("district court", "ruling", "verdict")),
)
_LEGAL_EVIDENCE = ("ruling", "decision", "opinion", "cleared", "approved", "settlement")


def p_prior_from_legal(facts: Sequence[Fact]) -> float | None:
    cat = _nearest_binary_catalyst(facts, _LEGAL_TYPES)
    if cat is None:
        return None
    if cat.catalyst_type is CatalystType.COURT_RULING:
        table = load_rate_table("court_base_rates.csv")
        posture = _posture_of(cat.notes, _COURT_RULES)
    else:
        table = load_rate_table("antitrust_base_rates.csv")
        posture = _posture_of(cat.notes, _ANTITRUST_RULES)
    return table.get((posture,)) or table.get(("default",)) or _DEFAULT_P


def legal_primary_evidence(facts: Sequence[Fact]) -> bool:
    return _keyword_evidence(facts, _LEGAL_EVIDENCE)


# -- Spin-off separations ----------------------------------------------------
_SPINOFF_TYPES = frozenset({CatalystType.SPINOFF})
_SPINOFF_RULES: _PostureRules = (
    ("record_date_set", ("record date", "when-issued", "when issued", "form 10 effective")),
    ("announced", ("announced", "intends to separate", "plan to spin", "form 10")),
    ("exploring", ("exploring", "considering", "strategic review")),
)
_SPINOFF_EVIDENCE = ("form 10", "record date", "when-issued", "separation", "distribution ratio")


def p_prior_from_spinoff(facts: Sequence[Fact]) -> float | None:
    return _prior_from_posture(
        facts, types=_SPINOFF_TYPES, filename="spinoff_base_rates.csv", rules=_SPINOFF_RULES
    )


def spinoff_primary_evidence(facts: Sequence[Fact]) -> bool:
    return _keyword_evidence(facts, _SPINOFF_EVIDENCE)


# -- Index inclusions / reconstitutions -------------------------------------
_INDEX_TYPES = frozenset({CatalystType.INDEX_INCLUSION})
_INDEX_RULES: _PostureRules = (
    ("confirmed_addition", ("confirmed", "will be added", "effective prior to")),
    ("expected_addition", ("expected", "eligible", "likely addition", "candidate")),
    ("reconstitution", ("reconstitution", "rebalance", "review")),
)
_INDEX_EVIDENCE = ("confirmed", "will be added", "effective", "index addition")


def p_prior_from_index(facts: Sequence[Fact]) -> float | None:
    return _prior_from_posture(
        facts, types=_INDEX_TYPES, filename="index_inclusion_base_rates.csv", rules=_INDEX_RULES
    )


def index_primary_evidence(facts: Sequence[Fact]) -> bool:
    return _keyword_evidence(facts, _INDEX_EVIDENCE)


# -- Special situations / post-bankruptcy emergence -------------------------
_BANKRUPTCY_TYPES = frozenset({CatalystType.BANKRUPTCY_EMERGENCE})
_BANKRUPTCY_RULES: _PostureRules = (
    ("plan_confirmed", ("plan confirmed", "confirmation order", "reorganization confirmed")),
    ("emergence_expected", ("emergence", "plan of reorganization", "disclosure statement")),
    ("distressed", ("chapter 11", "chapter 7", "bankruptcy petition", "receivership")),
)
_BANKRUPTCY_EVIDENCE = ("plan confirmed", "confirmation order", "emergence", "effective date")


def p_prior_from_bankruptcy(facts: Sequence[Fact]) -> float | None:
    return _prior_from_posture(
        facts,
        types=_BANKRUPTCY_TYPES,
        filename="bankruptcy_base_rates.csv",
        rules=_BANKRUPTCY_RULES,
    )


def bankruptcy_primary_evidence(facts: Sequence[Fact]) -> bool:
    return _keyword_evidence(facts, _BANKRUPTCY_EVIDENCE)


# -- Non-FDA regulatory binaries (FERC/FAA/NRC/EMA/MHLW) ---------------------
_REGULATORY_TYPES = frozenset({CatalystType.REGULATORY_DECISION})
_REGULATORY_RULES: _PostureRules = (
    ("ema_chmp_positive", ("chmp", "positive opinion", "ema")),
    ("ferc", ("ferc",)),
    ("nrc", ("nrc", "nuclear regulatory")),
    ("faa", ("faa", "type certificate", "airworthiness")),
    ("mhlw", ("mhlw", "pmda")),
)
_REGULATORY_EVIDENCE = ("approval", "positive opinion", "granted", "authorized", "certificate")


def p_prior_from_regulatory(facts: Sequence[Fact]) -> float | None:
    return _prior_from_posture(
        facts,
        types=_REGULATORY_TYPES,
        filename="regulatory_base_rates.csv",
        rules=_REGULATORY_RULES,
    )


def regulatory_primary_evidence(facts: Sequence[Fact]) -> bool:
    return _keyword_evidence(facts, _REGULATORY_EVIDENCE)
