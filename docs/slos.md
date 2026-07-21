# Service Level Objectives (SLOs)

Phase 4 P4-C deliverable. Measurement starts at the first sprint of Phase 4.

## SLOs (single-tenant, solo dev)

| ID | Indicator | Objective | Window | Burn-rate alert |
|---|---|---|---|---|
| SLO-1 | Morning brief delivered by 08:30 ET | 99.0% | 30 days | P1 if 2 misses in 7 days |
| SLO-2 | Alert end-to-end latency (event → channel ack) | < 5 min for P0; < 15 min for P1 | per-event | P1 if 95p > target |
| SLO-3 | `finforge analyze` p95 latency | < 5 min in mvp graph | per-day | warn-only |
| SLO-4 | Cross-check agreement (finnhub vs yfinance price) | within 1% | per-call | P0 if delta > 5% |
| SLO-5 | DB integrity (no broken FK in nightly check) | 100% | 30 days | P0 immediately |
| SLO-6 | Provider availability (any non-P0 provider) | 95% | 30 days | warn-only |
| SLO-7 | Anthropic cost per recommendation | < $0.10 (p95) | 7 days | warn at $0.20 |

## SLI implementation map

| SLO | SLI computed from | Storage |
|---|---|---|
| SLO-1 | first `recommendations.issued_at` of trading day vs 08:30 ET | `recommendations` table |
| SLO-2 | `alerts.delivered_at` − `alerts.created_at` | `alerts` table |
| SLO-3 | `agent_runs.latency_ms` per `correlation_id` | `agent_runs` table |
| SLO-4 | `cross_checks.delta_pct` aggregated daily | `cross_checks` table |
| SLO-5 | nightly `PRAGMA foreign_key_check` | nightly cron + emit alert |
| SLO-6 | provider failure rate from `api_usage` | `api_usage` table |
| SLO-7 | sum(`recommendations.cost_usd`) / count over 7d | `recommendations` table |

## Error budget policy

- 99% SLO over 30 days = ~7.2 hours/month error budget.
- When ≥50% of budget consumed: freeze infra changes; only fixes ship until next window.
- When ≥75% consumed: open a postmortem (`docs/_templates/postmortem.md`).

## Reporting

- Daily `finforge slo-report` (Phase 4 CLI command, FF-0122)
- Weekly digest in the morning brief output

## Caveats

- Solo dev; "on-call" is the user. Alerts route to ntfy + Pushover.
- No external customers; SLOs are a discipline tool, not a contractual promise.
- If burn rate is consistently zero, tighten the objectives.
