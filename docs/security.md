# Security — threat model + controls

Phase 4 P4-E deliverable (FF-0129).

## Trust boundaries

```
[ user laptop ]  ←→  [ GitHub / GitHub Actions ]  ←→  [ external APIs ]
      │                       │
      └──── data/evidence.db (local SQLite, gitignored)
      └──── secrets via 1Password CLI (dev) / GitHub Secrets (CI)
```

No external customers. No multi-tenant data.

## Assets (in priority order)

1. **API keys** — Finnhub, FRED, Anthropic, SnapTrade, Tradier. Loss = quota theft / unauthorized trading data access.
2. **`data/evidence.db`** — contains positions, recommendations, trades, lots, account-IDs (SnapTrade). Loss = reveals trading strategy + positions.
3. **`prompts/`** — current prompt versions. Loss = competitive but not catastrophic.
4. **The advisor's reputation** — via the views/positions.md commit history, anyone with repo access sees decisions. Mitigated: repo is private.

## Threats

| ID | Threat | Vector | Mitigation |
|---|---|---|---|
| T-001 | Key leak via committed file | accidental `git add .env` | pre-commit `detect-secrets` + `gitleaks`; `.env*` in `.gitignore` |
| T-002 | Key leak via fixture capture | screenshot of API response containing token | manual scrub at capture time; fixtures reviewed in PR |
| T-003 | Key leak via log output | logging `Bearer <token>` from a request header | structlog event names omit raw headers; never log secrets (CLAUDE.md hard rule) |
| T-004 | Unauthorized SQL access if DB shared | someone receives `evidence.db` accidentally | DB gitignored; encrypt at rest (Phase 4 FF-0132 — `cryptography.fernet`) |
| T-005 | LLM prompt injection via web content | upstream news / SEC filing contains adversarial text | analyst prompts wrap content in delimiters; instructor enforces typed output schema; no agent is allowed to call tools that take destructive action without an explicit human-in-the-loop confirmation |
| T-006 | Supply-chain compromise of pip dep | malicious PyPI package release | `pip-audit` on every CI run; Dependabot weekly; new deps require Tech Lead ADR |
| T-007 | Infra creds leak via CI logs | echoing a secret in a workflow step | always reference secrets via `${{ secrets.NAME }}` — no echo |
| T-008 | Fixture poisoning | bad upstream payload captured as fixture | fixtures reviewed in PR; nightly e2e re-captures and diffs |

## Controls (live)

| Control | Implementation | Status |
|---|---|---|
| Pre-commit secret scan | `.pre-commit-config.yaml` (detect-secrets, gitleaks) | ✅ |
| Bandit | `pre-commit` + CI | ✅ |
| pip-audit + Dependabot | CI nightly + weekly | ✅ |
| Secret allowlist | `.secrets.baseline` reviewed | ✅ |
| Settings allow-list for tool perms | `.claude/settings.json` (deny .env reads) | ✅ |
| Audit log of overrides | `overrides` table with `audit_hash` | ✅ schema; runtime enforcement is FF-0133 |

## Controls (Phase 4 todo)

- FF-0131 secret rotation runbook + first drill (quarterly cadence)
- FF-0132 at-rest encryption for `cost_basis.json`-equivalent + lots + transactions
- FF-0133 audit log review automation (SLO-style alert on missing override hashes)
- FF-0125 daily encrypted DB snapshot to S3 (Phase 4 only)

## Incident response (sketch)

1. Detect via SLO violation or security scan failure.
2. Stop the bleeding: revoke leaked key in upstream provider console.
3. Rotate the key. Update `.env` + GH Secret + 1Password.
4. Bandit/audit log review for blast radius.
5. Postmortem (`docs/_templates/postmortem.md`).

## Annual review

Threat model is revisited at every phase boundary and at minimum once per calendar year. Last review: 2026-05-15 (Phase 1 → Phase 4 buildout).
