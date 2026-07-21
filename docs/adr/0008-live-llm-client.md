# 0008 — Live LLM client via Anthropic + instructor behind the `complete_typed` seam

- **Status:** Accepted
- **Date:** 2026-06-30
- **Decider(s):** tech-lead, portfolio-architect

## Context

The agent layer (4 analysts + bull/bear + trader + risk + judge) was built behind
a `complete_typed(system, user, agent_name, ticker, schema) -> (response, usage)`
seam (`agents/_llm.py`), but `LiveLLMClient.complete_typed` raised
`NotImplementedError` (FF-0014). Every agent ran fixture-replay only, so the
pipeline could not run live.

## Decision

Implement `LiveLLMClient` with the **Anthropic SDK + `instructor`** for typed
Pydantic output: `instructor.from_anthropic(Anthropic(...)).messages.create_with_completion(..., response_model=schema)`, returning the validated model plus a
`usage` dict (input/output tokens, model, latency) matching the contract the
agents already consume.

- **Lazy import** of `anthropic`/`instructor` inside `_ensure_client`, so fixture/
  CI runs never need them installed and the module type-checks via the mypy
  `ignore_missing_imports` override.
- **Model is environment-configurable** via `FINFORGE_LLM_MODEL` (no model id is
  hard-coded in the repo); the key comes from `ANTHROPIC_API_KEY`.

## Consequences

- Positive: agents can run live; the fixture path (and all CI tests) is unchanged;
  the live method is covered by a mocked-SDK test, with the real call exercised
  only under nightly e2e.
- Negative: a live run requires `anthropic` + `instructor` installed. These are
  **not** added to the default `uv sync` to keep the lockfile/CI install
  untouched; the e2e/live environment must install them (documented in
  `docs/blocked-register.md`).
- Neutral: cost tracking (`usage["cost_usd"]`) is left `None` pending the cost
  tracker (FF-0106).
