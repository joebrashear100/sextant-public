"""Per-track discovery/derivation configuration (T1).

The v2.0 Asymmetric Trade Scorecard is **domain-agnostic** (see
``docs/migrated/scorecard.md`` — "Domain (track-agnostic)"). Only *discovery* and
*derivation* differ per asymmetric-event track. A :class:`TrackConfig` bundles
everything track-specific — the catalyst types it owns, its tailwind keywords,
its starting-prior loader, its primary-evidence detector, alignment thresholds,
and its LLM judge prompt. :data:`TRACK_CONFIGS` is the single source of truth and
``Track.BIOTECH`` reproduces today's behavior exactly (same constants, same
functions), so the existing biotech path is unchanged.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from finforge_core.enums import CatalystType, Track
from finforge_core.models.facts import Fact

from finforge_orchestration import derivation as d

PriorLoader = Callable[[Sequence[Fact]], float | None]
EvidenceDetector = Callable[[Sequence[Fact]], bool]

# Per-track criterion-8 keyword sets (the biotech set lives in ``derivation``).
_MERGER_TAILWINDS = (
    "committed financing",
    "fully financed",
    "no financing condition",
    "hsr cleared",
    "antitrust cleared",
    "regulatory approval",
    "fairness opinion",
)
_LEGAL_TAILWINDS = (
    "consent decree",
    "settlement reached",
    "favorable precedent",
    "summary judgment",
    "injunction lifted",
)
_SPINOFF_TAILWINDS = (
    "form 10 effective",
    "record date set",
    "tax-free",
    "private letter ruling",
)
_INDEX_TAILWINDS = (
    "index committee",
    "confirmed addition",
    "float-adjusted eligible",
)
_BANKRUPTCY_TAILWINDS = (
    "plan confirmed",
    "exit financing",
    "rights offering backstopped",
    "creditor support",
)
_REGULATORY_TAILWINDS = (
    "positive opinion",
    "chmp recommends",
    "staff recommendation",
    "draft approval",
)


@dataclass(frozen=True)
class TrackConfig:
    """Everything discovery/derivation needs to screen one asymmetric-event track."""

    track: Track
    catalyst_types: frozenset[CatalystType]
    tailwind_keywords: tuple[str, ...]
    prior_loader: PriorLoader
    primary_evidence_detector: EvidenceDetector
    base_rates_file: str
    judge_prompt_file: str = "judge_v1.md"
    alignment_buy_usd: float = 1_000_000.0
    alignment_window_days: int = 180
    days_ahead_default: int = 180


TRACK_CONFIGS: dict[Track, TrackConfig] = {
    Track.BIOTECH: TrackConfig(
        track=Track.BIOTECH,
        catalyst_types=frozenset(
            {CatalystType.PDUFA, CatalystType.TRIAL_READOUT, CatalystType.FDA_ADVCOM}
        ),
        tailwind_keywords=d._TAILWIND_KEYWORDS,
        prior_loader=d.p_prior_from_trials,
        primary_evidence_detector=d.biotech_primary_evidence,
        base_rates_file="fda_base_rates.csv",
        judge_prompt_file="judge_v1.md",
        days_ahead_default=180,
    ),
    Track.M_AND_A: TrackConfig(
        track=Track.M_AND_A,
        catalyst_types=frozenset({CatalystType.MERGER_CLOSE}),
        tailwind_keywords=_MERGER_TAILWINDS,
        prior_loader=d.p_prior_from_merger,
        primary_evidence_detector=d.merger_primary_evidence,
        base_rates_file="merger_base_rates.csv",
        judge_prompt_file="judge_m_and_a_v1.md",
        days_ahead_default=180,
    ),
    Track.TENDER_OFFER: TrackConfig(
        track=Track.TENDER_OFFER,
        catalyst_types=frozenset({CatalystType.TENDER_OFFER}),
        tailwind_keywords=_MERGER_TAILWINDS,
        prior_loader=d.p_prior_from_merger,
        primary_evidence_detector=d.merger_primary_evidence,
        base_rates_file="merger_base_rates.csv",
        judge_prompt_file="judge_m_and_a_v1.md",
        days_ahead_default=120,
    ),
    Track.ANTITRUST_COURT: TrackConfig(
        track=Track.ANTITRUST_COURT,
        catalyst_types=frozenset(
            {
                CatalystType.ANTITRUST_DECISION,
                CatalystType.COURT_RULING,
                CatalystType.FTC_DECISION,
            }
        ),
        tailwind_keywords=_LEGAL_TAILWINDS,
        prior_loader=d.p_prior_from_legal,
        primary_evidence_detector=d.legal_primary_evidence,
        base_rates_file="antitrust_base_rates.csv",
        judge_prompt_file="judge_antitrust_v1.md",
        days_ahead_default=270,
    ),
    Track.SPINOFF: TrackConfig(
        track=Track.SPINOFF,
        catalyst_types=frozenset({CatalystType.SPINOFF}),
        tailwind_keywords=_SPINOFF_TAILWINDS,
        prior_loader=d.p_prior_from_spinoff,
        primary_evidence_detector=d.spinoff_primary_evidence,
        base_rates_file="spinoff_base_rates.csv",
        judge_prompt_file="judge_spinoff_v1.md",
        days_ahead_default=270,
    ),
    Track.INDEX_INCLUSION: TrackConfig(
        track=Track.INDEX_INCLUSION,
        catalyst_types=frozenset({CatalystType.INDEX_INCLUSION}),
        tailwind_keywords=_INDEX_TAILWINDS,
        prior_loader=d.p_prior_from_index,
        primary_evidence_detector=d.index_primary_evidence,
        base_rates_file="index_inclusion_base_rates.csv",
        judge_prompt_file="judge_index_v1.md",
        days_ahead_default=90,
    ),
    Track.SPECIAL_SITUATION: TrackConfig(
        track=Track.SPECIAL_SITUATION,
        catalyst_types=frozenset({CatalystType.BANKRUPTCY_EMERGENCE}),
        tailwind_keywords=_BANKRUPTCY_TAILWINDS,
        prior_loader=d.p_prior_from_bankruptcy,
        primary_evidence_detector=d.bankruptcy_primary_evidence,
        base_rates_file="bankruptcy_base_rates.csv",
        judge_prompt_file="judge_special_situation_v1.md",
        days_ahead_default=365,
    ),
    Track.REGULATORY_NONFDA: TrackConfig(
        track=Track.REGULATORY_NONFDA,
        catalyst_types=frozenset({CatalystType.REGULATORY_DECISION}),
        tailwind_keywords=_REGULATORY_TAILWINDS,
        prior_loader=d.p_prior_from_regulatory,
        primary_evidence_detector=d.regulatory_primary_evidence,
        base_rates_file="regulatory_base_rates.csv",
        judge_prompt_file="judge_regulatory_v1.md",
        days_ahead_default=270,
    ),
}

# Reverse lookup: which track owns a given catalyst type. Built once; every
# track-owned catalyst type maps to exactly one track.
_TYPE_TO_TRACK: dict[CatalystType, Track] = {
    ct: cfg.track for cfg in TRACK_CONFIGS.values() for ct in cfg.catalyst_types
}


def get_track_config(track: Track) -> TrackConfig:
    """Return the config for a track (raises ``KeyError`` if unknown)."""
    return TRACK_CONFIGS[track]


def track_for_catalyst_type(catalyst_type: CatalystType) -> Track | None:
    """Map a catalyst type to its owning track, or ``None`` for non-event types.

    Non-binary catalyst types (earnings, guidance, analyst/investor day, product
    launch, other) belong to no track and are not screened by discovery.
    """
    return _TYPE_TO_TRACK.get(catalyst_type)


def config_for_catalyst_type(catalyst_type: CatalystType) -> TrackConfig:
    """Config for a catalyst type, defaulting to BIOTECH for unmapped types."""
    track = _TYPE_TO_TRACK.get(catalyst_type, Track.BIOTECH)
    return TRACK_CONFIGS[track]
