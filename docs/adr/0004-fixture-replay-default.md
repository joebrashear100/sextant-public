# 0004 — Providers default to fixture-replay; live calls are opt-in

- **Status:** Accepted
- **Date:** 2026-05-15
- **Decider(s):** sr-architect, tech-lead

## Context

Every provider in finforge is an adapter over a remote service that costs (rate limits, API key spend, occasional outage). Tests must run deterministically in CI, locally, and on every developer machine — and they must run thousands of times per day without consuming API quota.

Two patterns considered:

1. **Mocks per test** — every test stubs the provider with a `MagicMock`.
2. **Fixture-replay** — each provider has a captured-response file at `<provider>/fixtures/<TICKER>_<endpoint>.json`. In test mode the provider reads the fixture instead of hitting the network. The fixture format mirrors what the upstream API returns.

Mocks decay because they encode our *belief* about what the API returns — not the actual contract. Fixture replay encodes the actual contract; if the upstream API changes shape, recapture and the test catches the change.

## Decision

**Every provider implements fixture-replay first.** The `FINFORGE_FIXTURE_MODE=1` environment variable (auto-set in test conftests) routes all provider calls through `fixtures/`. Live calls require both an unset fixture-mode AND an API key; otherwise they raise.

In CI:
- Unit + integration tests: fixture mode (no network).
- Nightly e2e: live mode against real APIs (gated by secrets).

## Options considered

1. **Fixture replay (selected).** Captures the actual API contract. Works without keys. Fast.
2. **MagicMock per test.** Decays. Encodes belief, not contract.
3. **Recording proxies (vcrpy).** Considered for HTTP-only providers (saved as a future option). Doesn't help for non-HTTP providers like a Python SDK.

## Consequences

- Positive:
  - Zero network in CI = no flakes, no quota, no cost.
  - Fixtures are diff-able, reviewable artifacts.
  - Onboarding: `git clone && uv sync && pytest` works without secrets.
  - LLM tests use the same pattern via `FixtureLLMClient` in `agents/_llm.py`.
- Negative:
  - Fixtures must be refreshed when upstream API changes. Mitigated: nightly e2e catches drift.
  - Fixture files live in the repo; data must be PII/key-scrubbed at capture time.
- Neutral:
  - Fixtures are committed; the repo carries them as test data.

## Follow-ups

- Phase 3: nightly e2e job that captures fresh fixtures and opens a PR if any diff > tolerance.
- Phase 4: secret scanning across fixture files (defense in depth).

## References

- Pattern modeled on `pytest-recording` / vcrpy but bespoke to allow non-HTTP providers.
- Implemented in `packages/providers/src/finforge_providers/_common.py::fixture_mode_active`.
