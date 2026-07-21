# Contributing to finforge

## Workflow

1. **Story first.** Every change ties to an `FF-NNNN` story in `docs/backlog.md`. No story = no PR.
2. **Design before code.** If the change touches >1 package, public API, or schema — write a 1-page design and get Tech Lead approval first.
3. **Branch.** `feature/FF-NNNN-short-slug` from `main`.
4. **Code + tests together.** No PR without tests. Coverage must stay ≥85% (≥90% on `core/store/scorer/rules`).
5. **Self-review.** Walk your own diff before requesting review.
6. **PR template.** Fill out every section. Show test output.
7. **One reviewer minimum** (Tech Lead for architecture; Portfolio Architect for framework; Sr Architect for infra/security).
8. **No self-merge.**

## Quality gates

Every PR must pass:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy packages/
uv run pytest --cov
uv run import-linter
```

CI runs all of the above. PRs below the coverage floor fail.

## Code standards

- **Pydantic v2** for all I/O, all DB rows, all agent state. No untyped dicts.
- **mypy --strict** clean. No `# type: ignore` without an explanatory comment. No `Any` in public APIs.
- **structlog** for all logging. Never `print()`. Never log secrets.
- **No new dependencies** without Tech Lead approval (ADR required).
- **Cross-package sibling imports forbidden.** Every package depends on `core/` only.
- **Tests use fixtures, not mocks**, where the contract is an external API.
- **Idempotent writes.** Re-running a fetch/score/recommendation must be a no-op.

## Commits

- Imperative subject ("Add criterion 8 deterministic scoring", not "Added").
- Reference the story in the body: `Refs: FF-0012`.
- One story per PR. Squash on merge.

## ADRs

Architectural decisions go in `docs/adr/NNNN-short-title.md`. Numbered sequentially, never deleted, only superseded. Use `docs/adr/_template.md`.

## Subagent personas

The `.claude/agents/` directory defines six SDLC personas (Scrum Master, TPO, Tech Lead, Portfolio Architect, Sr Architect, Sr Developer). Use the appropriate persona for the work — scoping (TPO), design review (Tech Lead), framework decisions (Portfolio Architect), infra (Sr Architect), implementation (Sr Developer).

## Pre-commit

Install once:

```bash
uv run pre-commit install
```

Hooks: `detect-secrets`, `gitleaks`, `ruff`, `mypy`, `bandit`. Don't bypass with `--no-verify`.
