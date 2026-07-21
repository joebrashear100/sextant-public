# Migrated framework documents

This directory holds the **source-of-truth financial framework** that finforge implements. The documents below originated as living markdown in CopilotFin and are the spec the Portfolio Architect persona consults when designing scorecard criteria, rules, and agent prompts.

| File | Source | Used by |
|---|---|---|
| `scorecard.md` | CopilotFin `investments/scorecard.md` | `scorer/` — every criterion implementation |
| `rules.md` | CopilotFin `investments/rules.md` | `rules/predicates/` — every typed predicate |
| `philosophy.md` | CopilotFin `investments/philosophy.md` | All agents (system-level guidance, no code) |
| `lessons-learned.md` | CopilotFin `investments/lessons-learned.md` | `agents/`, `behavior/` (Phase 3) |
| `positions.md` | CopilotFin `investments/positions.md` | Migration into `positions_snapshots` table; re-entry triggers → typed thresholds |

## Migration discipline

When CopilotFin's prose is migrated:

1. The original document is preserved verbatim here as the **spec source**.
2. The implementation in `packages/scorer/` (or `rules/`, etc.) cites the section it implements.
3. If the prose is ambiguous, the Portfolio Architect resolves it and files an ADR documenting the resolution. The prose document is NOT modified — the ADR supersedes the ambiguity.
4. After Phase 2 cutover, these documents become read-only. Future framework changes flow through ADRs and code, not by editing the prose.

## Status (Phase 0)

The CopilotFin source files have not yet been imported into this repo. Phase 0 deliverable 0.12 calls for them to be copied here verbatim before Phase 1 sprint planning. Until that import happens, the per-criterion specs in `packages/scorer/` rely on inline framework quotes captured at the time of implementation.

When importing, preserve filename, structure, and markdown formatting exactly. Do not reformat. Do not summarize.
