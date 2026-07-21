"""Enumerations shared across packages. Stable wire format."""

from __future__ import annotations

from enum import StrEnum


class FactKind(StrEnum):
    QUOTE = "quote"
    FILING = "filing"
    EARNINGS_EVENT = "earnings_event"
    TRIAL_UPDATE = "trial_update"
    INSIDER_TRANSACTION = "insider_transaction"
    ANALYST_ACTION = "analyst_action"
    NEWS_ITEM = "news_item"
    FUNDAMENTAL_METRIC = "fundamental_metric"
    CATALYST = "catalyst"
    OPTIONS_CHAIN = "options_chain"
    HOLDING_13F = "holding_13f"
    TRANSCRIPT = "transcript"
    ECONOMIC_INDICATOR = "economic_indicator"


class Side(StrEnum):
    BUY = "buy"
    SELL = "sell"
    HOLD = "hold"
    SHORT = "short"
    COVER = "cover"


class CatalystType(StrEnum):
    EARNINGS = "earnings"
    PDUFA = "pdufa"
    TRIAL_READOUT = "trial_readout"
    ANALYST_DAY = "analyst_day"
    INVESTOR_DAY = "investor_day"
    FDA_ADVCOM = "fda_advcom"
    FTC_DECISION = "ftc_decision"
    PRODUCT_LAUNCH = "product_launch"
    GUIDANCE = "guidance"
    # Multi-track asymmetric events (the scorecard is domain-agnostic; see
    # docs/migrated/scorecard.md "Domain (track-agnostic)").
    MERGER_CLOSE = "merger_close"
    TENDER_OFFER = "tender_offer"
    ANTITRUST_DECISION = "antitrust_decision"
    COURT_RULING = "court_ruling"
    SPINOFF = "spinoff"
    INDEX_INCLUSION = "index_inclusion"
    BANKRUPTCY_EMERGENCE = "bankruptcy_emergence"
    REGULATORY_DECISION = "regulatory_decision"  # non-FDA: FERC/FAA/NRC/EMA/MHLW (agency in notes)
    OTHER = "other"


class EdgeSource(StrEnum):
    """Where a hypothesis claims its edge comes from (see models.hypothesis).

    The meta strategy generator scores structures partly by edge source, so this
    is a stable wire value keyed into ``learned_structure_edge`` as ``edge:<value>``.
    """

    CATALYST_BASE_RATE = "catalyst_base_rate"  # deploy on a mispriced binary base rate
    STRUCTURAL_FLOOR = "structural_floor"  # cash/asset floor caps the downside
    MISPRICING_UNRELATED = "mispricing_unrelated"  # crowd mispriced for an unrelated reason
    MISPRICING_CONNECTED = "mispricing_connected"  # crowd mispriced the catalyst itself
    INSIDER_CLUSTER = "insider_cluster"  # clustered insider buying leads the move
    INSTITUTIONAL_TAILWIND = "institutional_tailwind"  # forced/mandated buying (index, 13F)
    TECHNICAL_REVERSION = "technical_reversion"  # mechanical dislocation reverts
    OPTIONS_POSITIONING = "options_positioning"  # informed options flow (IV/volume) leads the move


class HypothesisOrigin(StrEnum):
    """How a hypothesis entered the population (provenance for the breeding loop)."""

    SEED = "seed"  # enumerated/sampled from the parameterized space (Level 1)
    LLM = "llm"  # proposed by the language model (Level 2)
    MUTATION = "mutation"  # bred from a parent hypothesis (evolutionary)


class Track(StrEnum):
    """An asymmetric-event domain the discovery pipeline can screen.

    Each track maps to one or more ``CatalystType`` values and a ``TrackConfig``
    (see ``finforge_orchestration.tracks``) that supplies its priors, tailwind
    keywords, evidence detector, and LLM judge prompt. The v2.0 scorecard itself
    is track-agnostic — only discovery/derivation differ per track.
    """

    BIOTECH = "biotech"
    M_AND_A = "m_and_a"
    TENDER_OFFER = "tender_offer"
    ANTITRUST_COURT = "antitrust_court"
    SPINOFF = "spinoff"
    INDEX_INCLUSION = "index_inclusion"
    SPECIAL_SITUATION = "special_situation"
    REGULATORY_NONFDA = "regulatory_nonfda"


class RuleSeverity(StrEnum):
    BLOCK = "block"
    WARN = "warn"
    ADVISORY = "advisory"


class AlertSeverity(StrEnum):
    P0 = "p0"
    P1 = "p1"
    P2 = "p2"


class OverrideAuthority(StrEnum):
    USER = "user"
    SYSTEM = "system"
    NONE = "none"


class Recommendation(StrEnum):
    """Trader composer's final decision token."""

    STRONG_BUY = "strong_buy"
    BUY = "buy"
    HOLD = "hold"
    TRIM = "trim"
    SELL = "sell"
    AVOID = "avoid"
