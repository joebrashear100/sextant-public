"""Learned-priors view renderer."""

from __future__ import annotations

from finforge_store.db import EvidenceStore
from finforge_store.writers.learned_priors import upsert_learned_prior
from finforge_views.priors import render_priors

NOW = "2026-07-01T10:00:00+00:00"


def _store(tmp_path):  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def test_render_priors_empty(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    text = render_priors(store)
    assert "# Learned priors" in text
    assert "No learned priors yet" in text
    store.close()


def test_render_priors_rows(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    upsert_learned_prior(
        store,
        catalyst_type="merger_close",
        n_resolved=12,
        n_favorable=9,
        prior_mean=0.85,
        posterior_p=0.734,
        updated_at=NOW,
    )
    text = render_priors(store)
    assert "merger_close" in text
    assert "| 12 |" in text  # resolved count
    assert "| 9 |" in text  # favorable count
    assert "75%" in text  # 9/12 win rate
    assert "0.734" in text  # posterior
    store.close()
