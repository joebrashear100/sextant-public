## Story

FF-NNNN — <link to docs/backlog.md anchor>

## Summary

<one paragraph: what changed and why>

## How to test

- [ ] `uv run pytest packages/<pkg>/tests/`
- [ ] `uv run mypy packages/<pkg>/`
- [ ] `uv run ruff check packages/<pkg>/`
- [ ] Manual: <if applicable>

## Acceptance criteria

- [ ] Criterion 1 (link to test)
- [ ] Criterion 2 (link to test)

## Architecture

- [ ] No new dependencies (or: ADR linked: `docs/adr/NNNN-...md`)
- [ ] No public-API changes (or: changes documented + tested)
- [ ] No schema changes (or: alembic migration included)
- [ ] No cross-package sibling imports
- [ ] `import-linter` clean

## Persona sign-off (check all that apply)

- [ ] Tech Lead — approved design
- [ ] Portfolio Architect — framework fidelity verified
- [ ] Sr Architect — schema/security/observability verified

## Notes

- Any non-obvious decisions
- Any followups filed as new stories
