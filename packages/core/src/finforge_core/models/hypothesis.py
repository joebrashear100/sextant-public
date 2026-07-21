"""Hypothesis — the atom of the meta strategy generator (Levels 1-3).

A :class:`Hypothesis` is a *structured, executable strategy spec*: not code, but a
tuple of ``(edge source, universe filter, gates, holding window)`` that the rest
of the system can compile, place, grade, and — critically — meta-learn over. It is
the unit the generator invents, mutates, and retires.

Three properties make it work as the meta atom:

- ``hypothesis_id`` is a **deterministic hash of the STRUCTURAL fields only**
  (edge source, catalyst types, gates, holding window) — not the free-text
  ``name``/``thesis`` and not the provenance. So two proposals that rediscover the
  same structure collapse to one id, which is what lets the generator dedupe and
  the meta-learner accumulate evidence across rediscoveries.
- ``structure_features`` decomposes the hypothesis into the tag set the Level-3
  meta-learner scores (``floor_gated``, ``insider_confirmed``,
  ``edge:mispricing_connected``, ``catalyst:merger_close`` ...). The learner keeps
  a posterior per *feature*, so it learns which STRUCTURES pay, not just which
  catalyst types — the lift from parameter-level self-tuning to structure-level.
- ``provenance`` (``origin``/``generation``/``parent_id``) records where a
  hypothesis came from so an evolutionary loop can trace lineage.

The model is ``frozen`` (a hypothesis is an immutable spec once minted) and imports
only :mod:`finforge_core.enums`, so it stays a dependency-clean leaf usable by
agents (proposer), orchestration (space + compiler), store, and views alike.
"""

from __future__ import annotations

import hashlib
import json

from pydantic import BaseModel, ConfigDict, Field

from finforge_core.enums import CatalystType, EdgeSource, HypothesisOrigin


class Hypothesis(BaseModel):
    """One structured, executable strategy spec the generator can test and grade."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    # -- descriptive (NOT part of identity) -----------------------------------
    name: str = Field(min_length=1, max_length=120)
    thesis: str = Field(
        min_length=1,
        description="Plain-language claim: why this structure should be mispriced.",
    )

    # -- structural (defines identity + what the meta-learner scores) ---------
    edge_source: EdgeSource
    catalyst_gated: bool = Field(
        description="True if the trade only fires around a named binary catalyst."
    )
    catalyst_types: tuple[CatalystType, ...] = Field(
        default=(),
        description="Catalyst types in scope; must be non-empty when catalyst_gated.",
    )
    min_adv_usd: float = Field(
        default=5_000_000.0,
        ge=0.0,
        description="Minimum average dollar volume for the universe filter.",
    )
    require_structural_floor: bool = Field(
        default=False, description="Only deploy when a downside floor is present."
    )
    require_insider_cluster: bool = Field(
        default=False, description="Only deploy on a confirming insider-buy cluster."
    )
    require_primary_evidence: bool = Field(
        default=False, description="Only deploy when primary evidence backs the thesis."
    )
    require_iv_rank_extreme: bool = Field(
        default=False,
        description="Only deploy when options IV percentile is at a historical extreme.",
    )
    require_unusual_options_volume: bool = Field(
        default=False,
        description="Only deploy on an options volume/OI spike signaling fresh positioning.",
    )
    hold_days_min: int = Field(default=1, ge=0, description="Minimum holding window (days).")
    hold_days_max: int = Field(default=180, ge=1, description="Maximum holding window (days).")

    # -- provenance (NOT part of identity) ------------------------------------
    origin: HypothesisOrigin = HypothesisOrigin.SEED
    generation: int = Field(default=0, ge=0, description="Breeding generation; 0 == seed.")
    parent_id: str | None = Field(
        default=None, description="hypothesis_id this was mutated from, if any."
    )

    def _structural_key(self) -> dict[str, object]:
        """Canonical dict of the identity-bearing fields (order-insensitive)."""
        return {
            "edge_source": self.edge_source.value,
            "catalyst_gated": self.catalyst_gated,
            # sorted so catalyst-type ordering never changes identity
            "catalyst_types": sorted(c.value for c in self.catalyst_types),
            "min_adv_usd": self.min_adv_usd,
            "require_structural_floor": self.require_structural_floor,
            "require_insider_cluster": self.require_insider_cluster,
            "require_primary_evidence": self.require_primary_evidence,
            "require_iv_rank_extreme": self.require_iv_rank_extreme,
            "require_unusual_options_volume": self.require_unusual_options_volume,
            "hold_days_min": self.hold_days_min,
            "hold_days_max": self.hold_days_max,
        }

    @property
    def hypothesis_id(self) -> str:
        """SHA-256 over the STRUCTURAL fields — stable identity across rediscoveries.

        Excludes ``name``/``thesis`` (descriptive) and provenance, so an LLM
        proposal that reinvents an existing structure hashes to the same id and
        the meta-learner keeps pooling evidence rather than fragmenting it.
        """
        canonical = json.dumps(self._structural_key(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]

    @property
    def structure_features(self) -> tuple[str, ...]:
        """Feature tags the Level-3 meta-learner keeps a per-feature posterior over.

        A hypothesis's realized edge is credited to every feature it carries, so
        the learner can answer "do floor-gated + insider-confirmed structures pay
        more than bare catalyst bets?" rather than only "what is P(merger_close)".
        Deterministic and sorted so persisted joins are stable.
        """
        feats: set[str] = {f"edge:{self.edge_source.value}"}
        if self.catalyst_gated:
            feats.add("catalyst_gated")
            feats.update(f"catalyst:{c.value}" for c in self.catalyst_types)
        else:
            feats.add("mechanical")
        if self.require_structural_floor:
            feats.add("floor_gated")
        if self.require_insider_cluster:
            feats.add("insider_confirmed")
        if self.require_primary_evidence:
            feats.add("evidence_gated")
        if self.require_iv_rank_extreme:
            feats.add("iv_rank_gated")
        if self.require_unusual_options_volume:
            feats.add("unusual_volume_gated")
        return tuple(sorted(feats))
