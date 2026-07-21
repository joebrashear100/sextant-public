# 0001 — Monorepo with uv workspaces

- **Status:** Accepted
- **Date:** 2026-05-15
- **Decider(s):** tech-lead, sr-architect

## Context

finforge has many cohesive but distinct concerns: data ingestion (one adapter per source), evidence storage, scoring, rule evaluation, agent runtime, orchestration, alerts, view generation, CLI. Each has its own dependency profile (e.g., yfinance vs SEC parsers vs LangGraph). At the same time, they share a typed core (Pydantic models, Protocols) and must obey strict dependency direction (every package depends on `core/` only).

Two structural questions:

1. **One repo or many?** The framework, the data layer, the agents, and the views are all coupled to the same evolving Pydantic model set. Splitting them into separate repos would force constant version pinning across them. Solo dev with no consumers outside the repo.
2. **One package or many?** A single package risks the chokepoint problem we just escaped from in CopilotFin (`alert_check.py`, 2,713 LOC touching every workstream). Many packages let us enforce dependency direction in CI via `import-linter`.

## Decision

**One repo, many packages, managed via `uv` workspaces.** Each package is a directory under `packages/` with its own `pyproject.toml`. The workspace root `pyproject.toml` declares them as members and resolves them locally via `uv` source-workspace pinning.

## Options considered

1. **uv workspaces (selected).** Modern, fast, lockfile-correct. Native monorepo support. Single `uv sync` brings up all packages. `import-linter` enforces direction.
2. **Poetry monorepo with path dependencies.** Works but slower and Poetry's path-dep ergonomics are clunky compared to first-class workspace support.
3. **Single flat package.** Rejected — the chokepoint problem we built this rebuild to escape.
4. **Separate repos with package publishing.** Rejected — forces version pinning gymnastics on a solo dev with one consumer (this codebase).

## Consequences

- Positive:
  - Strict dependency direction enforced via `import-linter` contracts in workspace root.
  - One `uv sync` for the whole codebase.
  - Each package can have its own dependency profile without polluting siblings.
  - One CI pipeline; no cross-repo coordination.
- Negative:
  - Workspaces are still a relatively new uv feature; future breaking changes possible (mitigated: pin uv version in CI).
  - `mypy --strict` across the workspace requires consistent typing config — easy via root `pyproject.toml` but strictly enforced.
- Neutral:
  - PR scope is per-story, but might touch multiple packages — Tech Lead reviews boundary discipline.

## Follow-ups

- ADR-0002: Pydantic models locked.
- ADR-0003: Evidence store schema rationale.
- Story FF-0001: Create `core/` package.
- Story FF-0005: `cli/` package stub.

## References

- uv workspaces docs: https://docs.astral.sh/uv/concepts/projects/workspaces/
- import-linter docs: https://import-linter.readthedocs.io/
