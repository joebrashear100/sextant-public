# 0015 — Headless `claude -p` judge backend behind the `complete_typed` seam

- **Status:** Accepted
- **Date:** 2026-07-01
- **Decider(s):** tech-lead, portfolio-architect

## Context

The autonomous-core build makes the LLM judge (`JudgmentAnalyst`, ADR-0007/0011)
the production source of the qualitative overlay, but the only live transport is
`LiveLLMClient` (ADR-0008), which requires the `anthropic` + `instructor`
packages and an `ANTHROPIC_API_KEY`. The host already has Claude Code installed
and OAuth-authenticated (`claude` 2.1.198 at `/opt/homebrew/bin/claude`), so a
second transport can run the judge with no API key at all. The CLI's JSON
envelope also reports `total_cost_usd`, closing the cost-tracking gap ADR-0008
left open (`usage["cost_usd"]` was always `None` pending FF-0106). While no new
Python dependency is involved (stdlib `subprocess` only), this adds an external
process + auth dependency, a second production LLM transport, and a subprocess
security surface: material architecture, hence this ADR.

## Decision

Add `ClaudeCliLLMClient` (`agents/_llm_cli.py`) implementing the exact
`complete_typed(system, user, agent_name, ticker, schema)` protocol from
`agents/_llm.py`, shelling out to `claude -p` via stdlib `subprocess`.
Selection happens in `get_llm_client()`: `FINFORGE_JUDGE_BACKEND=claude_cli`
opts in; anything else keeps the SDK path; `FINFORGE_FIXTURE_MODE=1` always
wins, so CI stays hermetic and never spawns a subprocess. Zero changes to
`JudgmentAnalyst`, `build_overlay_from_judgments` call sites, autopilot, or
autotrade.

### Invocation contract (verified empirically on claude 2.1.198, 2026-07-01)

```
claude -p --output-format json --json-schema '<pydantic model_json_schema()>' \
  --append-system-prompt '<track judge prompt>' \
  --permission-mode plan --disallowedTools Bash,Edit,Write,WebFetch,WebSearch \
  [--model $FINFORGE_JUDGE_MODEL]        # user prompt piped on STDIN
```

- **argv list, `shell=False`, timeout** (`FINFORGE_JUDGE_TIMEOUT_SEC`, default
  120 s; `subprocess.run` kills the child on expiry). The user prompt travels on
  stdin (verified working) to dodge ARG_MAX/quoting issues with large fact
  lists. This is the safe subprocess form; the ruff/bandit S603 suppression on
  the single call site is intentional and justified inline.
- **Envelope** (single JSON object on stdout):
  `{"type":"result","subtype":"success","is_error":false,"result":"<text>",`
  `"total_cost_usd":<float>,"usage":{"input_tokens":N,"output_tokens":N,...},`
  `"modelUsage":{"<model-id>":{...}},...}`. Two empirically load-bearing
  details: (1) **`is_error` is authoritative, not `subtype`** — an auth failure
  still returns `subtype:"success"` with `is_error:true`, `api_error_status:401`
  and exit code 1 (probed live); (2) the envelope shape is identical on success
  and error, so one parser gates both.
- **Auth = environment inheritance.** The child gets `env=os.environ.copy()`;
  it resolves the host's interactive Claude Code OAuth from the inherited
  environment/credential store. A scrubbed environment yields 401
  (`duration_api_ms:0` — rejected before any API call). Consequence: the CLI
  judge only works on a host where `claude` is logged in interactively; it is
  explicitly not for CI (CI uses fixtures).
- **Child restriction.** The judge reasons only over facts already in its
  prompt, so the child needs no tools: `--permission-mode plan` plus
  `--disallowedTools Bash,Edit,Write,WebFetch,WebSearch`, and never
  `--dangerously-skip-permissions`.
- **Validation + one repair retry.** `result` text is stripped to the outermost
  JSON object and validated with the caller's pydantic schema (the same gate the
  SDK path uses). On `ValidationError`, exactly one re-invocation with the
  validation error appended to the prompt; still invalid → `ClaudeCliError`.
  Never fabricate an overlay ("when in doubt, score 0").
- **Real cost.** `total_cost_usd` and token counts map onto the seam's usage
  dict (summed across the repair retry, honest accounting); `AgentResult`
  already persists `cost_usd`, so `agent_runs` now records real spend on this
  path — the SDK path still reports `None`.
- **In-process memo cache** keyed on `(agent_name, ticker, sha256(system, user,
  schema name))` so one process never re-judges identical evidence.

### Judge volume cap

`build_overlay_from_judgments` (`orchestration/judging.py`) previously judged
every ticker handed to it; a wide discovery sweep could fan out into dozens of
LLM calls per cycle. It now judges at most `FINFORGE_JUDGE_MAX_TICKERS`
(default 12) per call, logging the dropped overflow, which falls back to
mechanical defaults (typically not deployable — the safe direction).

## Options considered

1. **`claude -p` subprocess behind the existing seam (selected)** — no API key,
   no new Python dependency, real cost tracking, zero call-site changes, tested
   via an injectable runner. Cost: host-bound auth, an external binary
   dependency, subprocess failure modes.
2. **Anthropic SDK only (status quo, ADR-0008)** — simpler process model, but
   requires an API key + two optional packages, and cannot report cost.
   Retained unchanged as the default non-fixture path.
3. **A parallel judge adapter returning overlays directly** — bypasses
   `AgentResult` provenance, per-track prompt selection, and `agent_runs`
   persistence; duplicates the seam. Rejected.

## Consequences

- Positive: the judge runs autonomously with the user's existing Claude Code
  login; `agent_runs.cost_usd` is real on this path; per-cycle judge spend is
  bounded; CI remains fully hermetic (fixture mode always wins, tests inject a
  fake runner and never shell out).
- Negative: production judging now depends on a logged-in `claude` binary on
  the host (documented failure: 401 envelope when the environment is scrubbed
  or the login is missing); a second transport means two code paths to keep in
  contract with the seam.
- Neutral: `FINFORGE_JUDGE_MODEL` optionally pins the child model (omitted by
  default — the CLI's configured default applies); `FINFORGE_CLAUDE_BIN`
  overrides binary discovery.

## Follow-ups

- Durable cross-process judgment cache reading `agent_runs` by evidence set
  (in-process memo ships now; the table already stores everything needed).
- Record-mode fixture capture (`FINFORGE_JUDGE_RECORD`) for refreshing the
  envelope fixtures from a live host run.

## References

- ADR-0008 (live LLM client via SDK — the retained fallback path)
- ADR-0004 (fixture-replay default — why CI never shells out)
- `packages/agents/src/finforge_agents/_llm_cli.py`,
  `packages/agents/tests/test_llm_cli.py` (recorded envelope fixtures:
  `claude_cli_envelope_success.json`, `claude_cli_envelope_auth_error.json` —
  the latter captured verbatim from the live probe)
