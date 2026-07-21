# Runbook — <workflow name>

- **Owner:** <persona>
- **Schedule:** cron / on-demand / webhook
- **Last reviewed:** YYYY-MM-DD

## Purpose

What does this workflow accomplish? Who/what depends on it?

## Trigger

How does it run? (Github Actions cron, Prefect flow, manual CLI)

## Pre-conditions

- Secrets required: ...
- DB state assumed: ...
- Upstream dependencies: ...

## Procedure

Step-by-step what the workflow does:

1. ...
2. ...
3. ...

## Success criteria

How do we know it ran correctly?

## Failure modes

| Symptom | Likely cause | Fix |
|---|---|---|
| ... | ... | ... |

## Recovery

If this workflow fails, how do we recover? Include commands.

## Related

- Code: `packages/...`
- Tests: `packages/.../tests/test_...`
- ADRs: ADR-NNNN
