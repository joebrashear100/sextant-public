# 0032 — Structural integrity audit: mechanical checks + a bounded nightly semantic pass

- **Status:** Accepted
- **Date:** 2026-07-03
- **Decider(s):** joe (owner)

## Context

ADR-0031's Phase C work included a one-time, manual, read-only audit of every provider's
`observed_at` discipline. That audit found two real, previously silent look-ahead bugs —
`fred` and `finance_toolkit` both stamped `observed_at` as the fiscal period's own end
date instead of a true publication instant (fixed same day: commits `9b6d6c5`, `c99a982`).
Neither `healthcheck.py` (operational liveness — DB integrity, cron freshness, broker
creds, judge auth) nor `hypothesis_validation.py` (statistical decay of a learned edge)
would ever have caught either bug: both ask different questions than "is this specific
piece of data or configuration internally consistent with what it claims to be."

The owner asked to generalize that one-time manual audit into a standing, automated one,
explicitly scoped to auditing only (not self-healing — no autonomous remediation, of any
kind, is in scope here or planned), run autonomously overnight, and explicitly prioritizing
avoiding false positives over maximizing coverage — an audit nobody trusts because it
cries wolf is worse than no audit. A second, reflexive requirement: the audit tooling
itself must not drift from the repo or carry a bug that renders its own findings
unreliable — the same anti-drift discipline this whole initiative exists to enforce,
applied to the enforcer.

## Decision

**Two independent passes, one mechanical and deterministic, one semantic and LLM-driven,
composed in `scripts/audit_nightly.sh` and run nightly via cron.**

### 1. Mechanical pass — `finforge_orchestration.audit.run_integrity_audit`

A third watchdog module alongside `healthcheck.py` and `hypothesis_validation.py`, same
PURE/testable discipline (every I/O-bound input passed in as a primitive by the CLI),
wired to a new `finforge audit` command. Three checks, each specifically calibrated
against a real false-positive risk found and rejected during design (see the module's own
docstring and `docs/onboarding.md`'s "Ops" bullet for the wired command):

- **`period_end_lookahead`** (critical). Flags a `FundamentalMetric` whose `observed_at`
  is at or before the close of the fiscal period it describes — a temporal impossibility,
  not a heuristic, and the exact structural shape of both real bugs above. Only fires on a
  period string it can parse with total certainty (`"2025-Q4"`, `"Q1 2026"`); `"TTM"`,
  rolling windows (`"30d"`), and freeform text are silently exempted rather than guessed
  at. A candidate "midnight timestamp is suspicious" heuristic was designed first and
  rejected after checking real fixtures: `edgar_events`, `courtlistener`, `sec`,
  `alpaca_quotes`, `insider_transactions`, and `analyst_actions` all legitimately stamp
  midnight UTC for genuinely day-granularity data (filing dates, trade days) — that
  heuristic would have flagged six correct providers on day one.
- **`paper_broker_pin`** (critical). Constructs `AlpacaBroker()` and `AlpacaReadClient()`
  with zero overrides — the shape every real call site in the codebase uses
  (`__main__.py:447,553`, `autopilot.py:249`; grep-verified) — and asserts the resulting
  `_base_url` is still `paper-api.alpaca.markets`. Covers what actually runs in
  production, not just what the source constant merely permits, and catches a future
  refactor that quietly changes the default.
- **`cli_docs_alignment`** (warning). Flags a CLI command Typer actually registered
  (introspected from `app.registered_commands` at runtime, not hand-maintained) with zero
  mention anywhere in `docs/onboarding.md`. Deliberately one-directional: it never flags
  doc content without a matching command, since `onboarding.md` legitimately documents
  non-command things (`view` kind values, file paths) and checking that direction would
  misfire on correct docs. Matches on a backtick-opened span with a boundary
  (`` `{cmd}` ``/`` `{cmd} ``, not a bare substring) after a design review caught that a
  naive substring check would treat `ingest` as documented purely because `` `ingest-lab`
  `` shares its prefix — a real collision in this codebase's actual command list, masking
  a genuine gap if the bare `ingest` mention were ever removed.

Every check's calibration was verified against real repository data before being written,
not just reasoned about abstractly — see the "rejected" heuristic above, and
`packages/orchestration/tests/test_audit.py`'s tests reconstructing both historical bugs
verbatim to prove the check catches the exact shape that once shipped silently.

### 2. Semantic pass — `claude -p`, Sonnet 5, max effort, read-only-restricted

The mechanical pass cannot see prose-vs-code drift (a README claim about package count, an
architecture doc's description of a module's responsibility) — this is what started the
whole session (nimbus-trade's docs had drifted from an autonomous-machine identity that
was never written down). `scripts/audit_nightly.sh` runs a second pass:

```
claude -p "$semantic_prompt" \
  --model claude-sonnet-5 --effort max \
  --allowedTools "Read Grep Glob" \
  --permission-mode bypassPermissions \
  --output-format text
```

The prompt (full text in the script) is narrowly scoped: compare specific, checkable
claims only (package names/counts, module responsibilities, ADR references, safety-rail
descriptions) against files the model reads itself in the same invocation — never from
training-data recall. It must cite exact `file:line` on both sides of any claimed mismatch,
must not report style/quality opinions, must not duplicate what the mechanical pass
already covers, and — the explicit anti-false-positive instruction — must output the
literal sentinel `NO FINDINGS` and nothing else when uncertain rather than report a guess.

**`--allowedTools "Read Grep Glob"` is the actual safety mechanism**, not the prompt
wording: the semantic pass structurally cannot call Edit, Write, or Bash. A hallucinated
or adversarially-influenced response can produce a *misleading report file* — never a
file, config, or system change. This was a deliberate, narrow design choice specifically
so `--permission-mode bypassPermissions` (required for unattended cron execution — there
is no interactive session to approve a prompt at 2am) is defensible: bypass is only being
granted over a tool surface that has nothing left to approve.

**This is auditing only.** No finding from either pass is ever auto-applied. Nothing in
this ADR or its implementation performs remediation of any kind — that is a deliberately
separate, not-yet-approved future decision (see Follow-ups).

### The audit-tool-audits-itself requirement

Per the explicit reflexive requirement, every check above was verified against live,
real data before being trusted, not merely unit-tested against synthetic fixtures written
to match my own assumptions:

- The paper-broker-pin check's true-positive path was proven via `monkeypatch`, but its
  true-negative path (passing) was run against the actual, real, unmocked broker classes.
- The docs-alignment check was run against the real `docs/onboarding.md` and the real
  Typer `app.registered_commands` output before any test was written, confirming zero
  false positives on the live repo — and the `ingest`/`ingest-lab` collision was caught
  this way, not by a test written after the fact.
- The nightly script's failure-handling itself had a real bug caught by literally running
  it end-to-end rather than reasoning about the bash abstractly: `claude -p`'s own 401
  auth-failure text on stdout leaked ahead of the `|| echo "SEMANTIC_PASS_FAILED"`
  fallback marker inside the same command substitution, so a naive string-equality check
  never matched and the tool failure was misclassified as "reported findings" — the exact
  false-positive failure mode this whole ADR exists to prevent, self-inflicted, caught by
  testing rather than review, and fixed to branch on the actual captured exit code
  (`|| semantic_exit=$?`, the `set -e`-safe idiom) instead of output content.

## Options considered

- **LLM-only, no mechanical layer.** Rejected: an LLM re-deriving "is `observed_at` before
  the period it describes" from scratch every night is slower, costs tokens for a
  deterministic question, and — critically — is exactly the kind of judgment call more
  prone to false positives than a hand-verified structural parser. Mechanical-first,
  LLM only for what mechanical genuinely cannot see.
- **Mechanical-only, no semantic pass.** Considered as the safer default (see below) but
  would leave the doc-drift class of bug — the one that opened this entire session —
  permanently uncovered by anything automated.
- **Full tool access for the semantic pass, relying on the prompt alone for safety.**
  Rejected outright: prompt instructions are not a security boundary. The session's own
  auto-mode safety classifier independently flagged `--permission-mode bypassPermissions`
  on an unattended cron-triggered agent as needing the owner's explicit sign-off rather
  than being inferable from "yes, audit" — correctly, since a broad tool surface plus
  bypassed permissions plus unattended execution is a materially different risk category
  than a narrow one. The owner was shown the exact tradeoff (narrow tool surface = worst
  case is a wrong report file, never a wrong change) and explicitly authorized this
  design as-is.
- **Self-healing / auto-remediation.** Explicitly out of scope, raised and discussed the
  same day but not approved. The owner's own framing (Doug's heal-branch/ledger/
  `HEAL_AUTODEPLOY`-flag pattern from a separate project) is a reasonable template shape
  for a *future*, much more narrowly-gated proposal — not something this ADR authorizes.

## Consequences

- A future provider with a genuinely new bug shape (not "period-end used as publication
  date") will not be caught mechanically until a new check is designed for it — this audit
  generalizes the two bugs actually found, it does not achieve general correctness proof.
- The mechanical pass's coverage is intentionally narrow (three checks) rather than broad;
  each was chosen because it is both high-consequence and verifiably zero/near-zero
  false-positive, not because it is exhaustive. Broader coverage is a future, additive
  decision, not a gap in this one.
- The semantic pass's real success path (a working Sonnet auth + an actual finding-or-clean
  verdict) could not be verified in the development sandbox (no interactive keychain
  session — the same known limitation the judge's own auth already has, per
  `docs/runbooks/go-live-paper.md`). Only the failure path was provable there; the happy
  path is provable on the owner's actual cron environment where judge auth already works.
- `data/audit-reports/` is generated, gitignored, and rotated (last 30 kept) — not
  committed. A finding that matters should prompt a human action (fix the doc, or file a
  follow-up), not accumulate as permanent repo history.

## Follow-ups

- Self-healing / auto-remediation of anything this audit finds remains explicitly
  unapproved. If pursued later, ops-only remediation (log rotation, stale-lock cleanup)
  is a much smaller risk surface than anything touching grading/verification logic, which
  should never be self-applied in a real-money-adjacent system regardless of gating.
- Broader mechanical coverage (e.g. a generalized per-provider ADR-0031-compliance
  breadcrumb check) was considered during design and deferred rather than rushed — see the
  module docstring's design-rationale section for the reasoning against a source-text
  "did someone remember the comment" check as this ADR's launch scope.

## References

- ADR-0031 (point-in-time correctness; the manual audit this generalizes)
- ADR-0015 (`claude -p` judge backend; the same headless-auth mechanism the semantic pass
  reuses)
- `packages/orchestration/src/finforge_orchestration/audit.py`
- `packages/orchestration/src/finforge_orchestration/healthcheck.py` (the pattern mirrored)
- `scripts/audit_nightly.sh`
- `docs/runbooks/audit-nightly.md`
