# 0009 — In-repo Alpaca paper broker implementing `execution.BrokerAdapter`

- **Status:** Accepted
- **Date:** 2026-06-30
- **Decider(s):** tech-lead, portfolio-architect, sr-architect

## Context

`execution.py` defined the `BrokerAdapter` Protocol (`submit(intent) ->
OrderResult`) and the sizing logic (`plan_entry`, the $2,000 cap), but there was
**no in-repo implementation** — order placement only existed via a session MCP
tool, outside the codebase. To make the loop self-contained the code itself must
own placement.

## Decision

Add `orchestration/brokers/alpaca.py::AlpacaBroker`, the first in-repo
`BrokerAdapter`, hard-scoped to paper trading:

- **Paper-only, asserted in code.** The base URL is pinned to Alpaca's paper
  endpoint; any other host raises `PaperOnlyError`. There is no code path to a
  live brokerage account in this module.
- **Position cap re-asserted** at submit time (defense-in-depth over
  `OrderIntent`/`plan_entry`).
- **Dry-run** returns a synthetic `OrderResult` (and an offline default equity)
  with no network, so a cycle needs no credentials to rehearse.
- Credentials from `ALPACA_API_KEY` / `ALPACA_SECRET_KEY`; HTTP via small
  `_get`/`_post` methods (patched in tests; proxy + CA bundle from the env).

## Consequences

- Positive: the codebase can place paper orders deterministically-testably
  (mocked transport); the deterministic scoring core stays pure (the broker lives
  in the I/O-appropriate `orchestration` layer, satisfying import-linter).
- Negative: going to a real (non-paper) account is intentionally a separate,
  deliberate change — not a config flip — and is out of scope here.
- Neutral: live placement needs `ALPACA_*` env keys and `alpaca-py`/httpx at
  runtime; CI exercises only the mocked path.
