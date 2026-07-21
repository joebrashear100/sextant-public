"""Discovery under the canonical v2.0 Asymmetric Trade Scorecard.

Where ``discovery.py`` screens against the legacy 12-criterion mean, this path
applies the *real* rubric (``finforge_scorer.asymmetric``): Stage-4 operational
filters (US-listed, ADV >= $5M), the 0-3/1-each point system, and the Stage-3
disqualifiers.

It bridges stored evidence into the engine's typed inputs:

* **Mechanical** fields are derived from facts — catalyst window (from the
  binary catalyst), average dollar volume (latest ``Quote`` price x volume),
  alignment signal (insider buying > $1M in 6mo), primary evidence (a
  ``TrialUpdate`` whose primary endpoint was met).
* **Qualitative / judgment** fields (P(favorable), structural floor, mispricing
  source, precedent, tailwind, Kelly) cannot be invented from market data, so
  they default to *not earned* (P defaults to 0.50 → 0 pts) unless supplied via
  an analyst ``overlay``.

The consequence is honest and deliberate: with only mechanical data, almost
nothing clears the bar — most names trip the "no floor AND P<90%" disqualifier,
exactly as the framework predicts ("most score 3-5 and don't qualify"). Supply a
real thesis via the overlay and a genuine setup becomes deployable.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from finforge_core.enums import CatalystType, Track
from finforge_core.models.facts import InsiderTransaction, Quote
from finforge_scorer.asymmetric import AsymmetricInputs, AsymmetricScorecard, score_asymmetric
from finforge_store.db import EvidenceStore
from finforge_store.queries.facts import find_facts_by_ticker
from finforge_store.queries.learned_priors import learned_prior_for
from pydantic import BaseModel, ConfigDict, Field

from finforge_orchestration.derivation import (
    catalyst_upside_pct,
    institutional_tailwind,
    nearest_binary_catalyst_type,
    structural_floor_pct,
)
from finforge_orchestration.discovery import (
    DEFAULT_DAYS_AHEAD,
    BinaryCatalyst,
    _binary_universe,
    _existing_tickers,
)
from finforge_orchestration.tracks import (
    TRACK_CONFIGS,
    TrackConfig,
    track_for_catalyst_type,
)

ALIGNMENT_BUY_USD = 1_000_000.0  # criterion 9: insider buying > $1M from a named officer
ALIGNMENT_WINDOW_DAYS = 180  # "in the last 6 months"
TICKER_CATALYST_LOOKAHEAD_DAYS = 365  # how far out to look for a ticker's nearest binary catalyst


def _track_of(catalyst: BinaryCatalyst) -> Track:
    """Infer the owning track from a candidate's catalyst type (biotech default)."""
    try:
        ctype = CatalystType(catalyst.catalyst_type)
    except ValueError:
        return Track.BIOTECH
    return track_for_catalyst_type(ctype) or Track.BIOTECH


Overlay = dict[str, dict[str, Any]]


class AsymmetricCandidate(BaseModel):
    """One candidate scored under the v2.0 asymmetric scorecard."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ticker: str
    catalyst: BinaryCatalyst
    scorecard: AsymmetricScorecard


class DiscoveryV2Report(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    generated_at: datetime
    days_ahead: int
    universe_size: int
    excluded_existing: list[str] = Field(default_factory=list)
    candidates: list[AsymmetricCandidate] = Field(default_factory=list)

    @property
    def deployable(self) -> list[AsymmetricCandidate]:
        return [c for c in self.candidates if c.scorecard.deployable]


def _derive_from_facts(
    store: EvidenceStore,
    ticker: str,
    *,
    catalyst_days_out: int | None,
    today: datetime,
    overlay: Overlay | None = None,
    track: Track = Track.BIOTECH,
) -> AsymmetricInputs:
    """Build engine inputs for one ticker from its facts; default the rest.

    Mechanical fields are derived from evidence; qualitative fields default to
    *not earned* (P=0.50 -> 0 pts) and are supplied via ``overlay``. The
    ``track`` selects per-domain derivation (prior, tailwind keywords,
    primary-evidence detector, alignment thresholds); ``BIOTECH`` reproduces the
    original behavior exactly.
    """
    cfg: TrackConfig = TRACK_CONFIGS[track]
    facts = find_facts_by_ticker(store, ticker, limit=500)

    quotes = [f for f in facts if isinstance(f, Quote) and f.volume is not None]
    avg_dollar_volume: float | None = None
    if quotes:
        latest = max(quotes, key=lambda q: q.observed_at)
        assert latest.volume is not None
        avg_dollar_volume = float(latest.price) * latest.volume

    cutoff = today - timedelta(days=cfg.alignment_window_days)
    insider_buy_usd = sum(
        float(f.price_per_share) * f.shares
        for f in facts
        if isinstance(f, InsiderTransaction)
        and f.transaction_type == "buy"
        and f.price_per_share is not None
        and f.observed_at >= cutoff
    )
    has_primary_evidence = cfg.primary_evidence_detector(facts)

    # Connector-driven derivations (FF-0142): supplied only when evidence backs
    # them, never invented. P defaults to the track's base-rate prior when the
    # evidence supports one, else 0.50 ("when in doubt score 0").
    p_prior = cfg.prior_loader(facts)
    floor_pct = structural_floor_pct(facts)
    upside = catalyst_upside_pct(facts)

    # Self-tuned prior (FF-0072): once the framework has graded enough outcomes of
    # this catalyst type, its Bayesian-shrunk win rate is a better BASE than the
    # static literature prior. Prefer it when present; else fall back to the
    # literature prior, else 0.50. The judge overlay below can still override P
    # per-situation — the learned value only sets a smarter starting point.
    catalyst_type = nearest_binary_catalyst_type(facts)
    learned_prior = (
        learned_prior_for(store, catalyst_type) if catalyst_type is not None else None
    )

    data: dict[str, Any] = {
        "ticker": ticker,
        "p_favorable": (
            learned_prior
            if learned_prior is not None
            else (p_prior if p_prior is not None else 0.50)
        ),
        "catalyst_days_out": catalyst_days_out,
        "avg_dollar_volume": avg_dollar_volume,
        "has_alignment_signal": insider_buy_usd >= cfg.alignment_buy_usd,
        "has_primary_evidence": has_primary_evidence,
        "has_institutional_tailwind": institutional_tailwind(facts, cfg.tailwind_keywords),
    }
    if floor_pct is not None:
        data["structural_floor_pct"] = floor_pct  # provisional; re-asserted post-merge
    if upside is not None:
        data["upside_to_target_pct"] = upside
    if overlay and ticker in overlay:
        data.update(overlay[ticker])
    # Floor authority: hard data (cash/share over price) wins whenever it is
    # derivable, so scoring and sizing read the same floor; the judge's estimate
    # is honored only where hard data is silent. Then derive the downside leg from
    # whichever floor wins - the overlay can supply a floor and an upside but not
    # the downside a floor implies, so a judge-only floor (an M&A deal price, a
    # pipeline-priced biotech) still feeds Kelly sizing, the MC gate, and EV.
    if floor_pct is not None:
        data["structural_floor_pct"] = floor_pct
    final_floor = data.get("structural_floor_pct")
    if (
        final_floor is not None
        and 0.0 <= final_floor < 1.0
        and data.get("downside_to_floor_pct") is None
    ):
        data["downside_to_floor_pct"] = 1.0 - final_floor
    return AsymmetricInputs(**data)


def derive_asymmetric_inputs(
    store: EvidenceStore,
    catalyst: BinaryCatalyst,
    *,
    today: datetime,
    overlay: Overlay | None = None,
    track: Track | None = None,
) -> AsymmetricInputs:
    """Build engine inputs for a discovery candidate keyed by its binary catalyst.

    When ``track`` is omitted it is inferred from the catalyst's type (biotech
    catalysts → biotech, exactly as before).
    """
    resolved = track if track is not None else _track_of(catalyst)
    return _derive_from_facts(
        store,
        catalyst.ticker,
        catalyst_days_out=catalyst.days_out,
        today=today,
        overlay=overlay,
        track=resolved,
    )


def derive_inputs_for_ticker(
    store: EvidenceStore,
    ticker: str,
    *,
    today: datetime,
    overlay: Overlay | None = None,
    track: Track | None = None,
) -> AsymmetricInputs:
    """Build engine inputs for an arbitrary ticker (e.g. the MVP graph).

    Finds the ticker's nearest upcoming binary catalyst for ``catalyst_days_out``;
    when none exists the field is left undefined (which fires the Stage-3
    "catalyst undefined/past" disqualifier, as the rubric intends). The track is
    inferred from that catalyst unless given (biotech when none is found).
    """
    universe = _binary_universe(
        store, today=today.date(), days_ahead=TICKER_CATALYST_LOOKAHEAD_DAYS
    )
    catalyst = universe.get(ticker)
    days_out = catalyst.days_out if catalyst is not None else None
    if track is not None:
        resolved = track
    elif catalyst is not None:
        resolved = _track_of(catalyst)
    else:
        resolved = Track.BIOTECH
    return _derive_from_facts(
        store, ticker, catalyst_days_out=days_out, today=today, overlay=overlay, track=resolved
    )


def discover_binary_trades_v2(
    store: EvidenceStore,
    *,
    today: datetime | None = None,
    days_ahead: int = DEFAULT_DAYS_AHEAD,
    exclude_existing: bool = True,
    overlay: Overlay | None = None,
    tracks: set[Track] | None = None,
) -> DiscoveryV2Report:
    """Screen the binary-catalyst universe under the v2.0 asymmetric scorecard.

    ``tracks`` optionally restricts the screen to candidates whose catalyst type
    belongs to one of those tracks; ``None`` screens every binary catalyst (the
    original behavior). Each candidate is derived under its own track.
    """
    now = today or datetime.now(tz=UTC)
    universe = _binary_universe(store, today=now.date(), days_ahead=days_ahead)
    existing = _existing_tickers(store) if exclude_existing else set()
    excluded = sorted(t for t in universe if t in existing)

    candidates = [
        AsymmetricCandidate(
            ticker=ticker,
            catalyst=catalyst,
            scorecard=score_asymmetric(
                derive_asymmetric_inputs(store, catalyst, today=now, overlay=overlay)
            ),
        )
        for ticker, catalyst in sorted(universe.items())
        if ticker not in existing and (tracks is None or _track_of(catalyst) in tracks)
    ]
    candidates.sort(
        key=lambda c: (
            c.scorecard.deployable,
            c.scorecard.total_points,
            c.scorecard.filters_passed,
        ),
        reverse=True,
    )
    return DiscoveryV2Report(
        generated_at=now,
        days_ahead=days_ahead,
        universe_size=len(universe),
        excluded_existing=excluded,
        candidates=candidates,
    )


def _status(card: AsymmetricScorecard) -> str:
    if not card.filters_passed:
        return "filtered: " + ", ".join(f.name for f in card.failed_filters)
    if card.disqualified:
        return "DQ: " + ", ".join(d.name for d in card.fired_disqualifiers)
    if card.deployable:
        return f"deployable @ {card.deploy_band} (${card.size_low_usd:,}-${card.size_high_usd:,})"
    return "below 7/12 bar"


def render_v2_report(report: DiscoveryV2Report) -> str:
    """Render a v2.0 discovery report as operator-facing markdown."""
    lines: list[str] = [
        "# Discovery - v2.0 Asymmetric Scorecard",
        "",
        f"> Generated {report.generated_at.isoformat()} - window {report.days_ahead}d - "
        "rubric scorecard.md v2.0 (Stage-4 filters + Stage-3 disqualifiers applied)",
        "",
        f"Universe: {report.universe_size} binary-catalyst ticker(s); "
        f"{len(report.excluded_existing)} already on book; "
        f"{len(report.candidates)} net-new screened; "
        f"**{len(report.deployable)} deployable**.",
        "",
        "| Ticker | Catalyst | T- | Points | Status |",
        "|---|---|---|---|---|",
    ]
    for c in report.candidates:
        lines.append(
            f"| {c.ticker} | {c.catalyst.event_date} | T-{c.catalyst.days_out} "
            f"| {c.scorecard.total_points}/12 | {_status(c.scorecard)} |"
        )
    lines.append("")
    if not report.deployable:
        lines.append(
            "_No net-new name is deployable on mechanical data alone — supply a thesis "
            "(P, structural floor, evidence) via an analyst overlay to clear the bar._"
        )
        lines.append("")
    if report.excluded_existing:
        lines.append("_Excluded (already on book): " + ", ".join(report.excluded_existing) + "._")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
