"""Track framework: registry integrity, biotech regression-safety, per-track priors (T1/T2)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from importlib.resources import files

from finforge_core.enums import CatalystType, Track
from finforge_core.models.facts import Catalyst
from finforge_orchestration import derivation as d
from finforge_orchestration.tracks import (
    TRACK_CONFIGS,
    config_for_catalyst_type,
    get_track_config,
    track_for_catalyst_type,
)

TODAY = datetime(2026, 6, 30, 12, tzinfo=UTC)


def _catalyst(ctype: CatalystType, notes: str = "") -> Catalyst:
    return Catalyst(
        ticker="AAA",
        source="edgar:events",
        fetched_at=TODAY,
        observed_at=TODAY,
        catalyst_type=ctype,
        expected_date=date(2026, 9, 1),
        binary=True,
        notes=notes,
    )


# --- registry integrity ----------------------------------------------------


def test_every_track_has_a_config() -> None:
    for track in Track:
        cfg = get_track_config(track)
        assert cfg.track is track
        assert cfg.catalyst_types
        assert callable(cfg.prior_loader)
        assert callable(cfg.primary_evidence_detector)


def test_every_base_rates_file_loads() -> None:
    for cfg in TRACK_CONFIGS.values():
        if cfg.base_rates_file == "fda_base_rates.csv":
            assert d.load_base_rates()  # biotech uses its own 2-key loader
        else:
            table = d.load_rate_table(cfg.base_rates_file)
            assert table
            assert ("default",) in table


def test_no_catalyst_type_owned_by_two_tracks() -> None:
    owned = [ct for cfg in TRACK_CONFIGS.values() for ct in cfg.catalyst_types]
    assert len(owned) == len(set(owned))


def test_every_track_judge_prompt_exists() -> None:
    # The registry's judge_prompt_file must point at a real agents prompt (no drift).
    base = files("finforge_agents").joinpath("prompts")
    for cfg in TRACK_CONFIGS.values():
        assert base.joinpath(cfg.judge_prompt_file).is_file()


def test_track_for_catalyst_type_mapping() -> None:
    assert track_for_catalyst_type(CatalystType.TRIAL_READOUT) is Track.BIOTECH
    assert track_for_catalyst_type(CatalystType.MERGER_CLOSE) is Track.M_AND_A
    assert track_for_catalyst_type(CatalystType.TENDER_OFFER) is Track.TENDER_OFFER
    assert track_for_catalyst_type(CatalystType.COURT_RULING) is Track.ANTITRUST_COURT
    assert track_for_catalyst_type(CatalystType.FTC_DECISION) is Track.ANTITRUST_COURT
    assert track_for_catalyst_type(CatalystType.SPINOFF) is Track.SPINOFF
    assert track_for_catalyst_type(CatalystType.INDEX_INCLUSION) is Track.INDEX_INCLUSION
    assert track_for_catalyst_type(CatalystType.BANKRUPTCY_EMERGENCE) is Track.SPECIAL_SITUATION
    assert track_for_catalyst_type(CatalystType.REGULATORY_DECISION) is Track.REGULATORY_NONFDA
    # Non-event catalyst types belong to no track.
    assert track_for_catalyst_type(CatalystType.EARNINGS) is None
    assert config_for_catalyst_type(CatalystType.EARNINGS).track is Track.BIOTECH


# --- biotech regression-safety ---------------------------------------------


def test_biotech_config_reuses_original_functions() -> None:
    cfg = get_track_config(Track.BIOTECH)
    assert cfg.prior_loader is d.p_prior_from_trials
    assert cfg.tailwind_keywords == d._TAILWIND_KEYWORDS
    assert cfg.alignment_buy_usd == 1_000_000.0
    assert cfg.alignment_window_days == 180


# --- per-track priors -------------------------------------------------------


def test_merger_prior_classifies_posture() -> None:
    assert d.p_prior_from_merger([_catalyst(CatalystType.MERGER_CLOSE, "all-cash merger")]) == 0.93
    assert d.p_prior_from_merger([_catalyst(CatalystType.MERGER_CLOSE, "hostile bid")]) == 0.45
    # Unknown posture falls back to the table default.
    assert d.p_prior_from_merger([_catalyst(CatalystType.MERGER_CLOSE, "deal pending")]) == 0.85
    # No merger catalyst -> no prior (engine then defaults P to 0.50).
    assert d.p_prior_from_merger([_catalyst(CatalystType.TRIAL_READOUT)]) is None


def test_legal_prior_routes_court_vs_antitrust() -> None:
    court = d.p_prior_from_legal([_catalyst(CatalystType.COURT_RULING, "appellate affirmance")])
    assert court == 0.70
    anti = d.p_prior_from_legal([_catalyst(CatalystType.FTC_DECISION, "consent decree expected")])
    assert anti == 0.80


def test_regulatory_prior_by_agency() -> None:
    ema = d.p_prior_from_regulatory(
        [_catalyst(CatalystType.REGULATORY_DECISION, "CHMP positive opinion expected")]
    )
    assert ema == 0.90
    ferc = d.p_prior_from_regulatory([_catalyst(CatalystType.REGULATORY_DECISION, "FERC order")])
    assert ferc == 0.70


def test_remaining_track_priors() -> None:
    spin = d.p_prior_from_spinoff([_catalyst(CatalystType.SPINOFF, "record date set; when-issued")])
    assert spin == 0.95
    idx = d.p_prior_from_index(
        [_catalyst(CatalystType.INDEX_INCLUSION, "confirmed addition; effective prior to open")]
    )
    assert idx == 0.97
    bk = d.p_prior_from_bankruptcy(
        [_catalyst(CatalystType.BANKRUPTCY_EMERGENCE, "plan confirmed; confirmation order")]
    )
    assert bk == 0.85
    # Antitrust + court posture branches.
    assert (
        d.p_prior_from_legal([_catalyst(CatalystType.ANTITRUST_DECISION, "second request issued")])
        == 0.55
    )
    assert (
        d.p_prior_from_legal([_catalyst(CatalystType.COURT_RULING, "district court verdict")])
        == 0.55
    )


def test_primary_evidence_detectors() -> None:
    yes = _catalyst(CatalystType.MERGER_CLOSE, "definitive agreement")
    no = _catalyst(CatalystType.MERGER_CLOSE, "rumored talks")
    assert d.merger_primary_evidence([yes])
    assert not d.merger_primary_evidence([no])
    assert d.spinoff_primary_evidence(
        [_catalyst(CatalystType.SPINOFF, "Form 10 filed; record date")]
    )
    assert d.legal_primary_evidence([_catalyst(CatalystType.COURT_RULING, "ruling issued")])
    assert d.index_primary_evidence([_catalyst(CatalystType.INDEX_INCLUSION, "will be added")])
    assert d.bankruptcy_primary_evidence(
        [_catalyst(CatalystType.BANKRUPTCY_EMERGENCE, "plan confirmed")]
    )
    assert d.regulatory_primary_evidence(
        [_catalyst(CatalystType.REGULATORY_DECISION, "approval granted")]
    )


def test_every_track_loader_and_detector_callable() -> None:
    # Smoke-exercise each registered track's loader + detector via a matching catalyst.
    for cfg in TRACK_CONFIGS.values():
        ctype = next(iter(cfg.catalyst_types))
        cat = _catalyst(ctype, "definitive plan confirmed approval ruling added record date")
        prior = cfg.prior_loader([cat])
        assert prior is None or 0.0 <= prior <= 1.0
        assert isinstance(cfg.primary_evidence_detector([cat]), bool)
