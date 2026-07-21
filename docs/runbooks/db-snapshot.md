# Runbook — Daily DB snapshot

- **Owner:** sr-architect
- **Schedule:** Daily 12:30 UTC (after morning brief)
- **Last reviewed:** 2026-05-15

## Purpose

Persistent backup of `data/evidence.db` for point-in-time recovery. Phase 1–3 commits a gzipped snapshot to the repo; Phase 4 P4-D moves to S3 + Litestream.

## Procedure

```
uv run python scripts/snapshot_db.py --dated
git add data/evidence.db.snapshot.gz
git commit -m "snapshot: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
git push
```

In CI: `.github/workflows/snapshot.yml`.

## Restore

```
gunzip -c data/evidence.db.snapshot.<TIMESTAMP>.gz > data/evidence.db
finforge diagnose                 # sanity
```

For point-in-time recovery (Phase 4 P4-D, FF-0126):
```
litestream restore -timestamp "<ISO8601>" -o data/evidence.db s3://finforge-snapshots/evidence
```

## Failure modes

| Symptom | Cause | Fix |
|---|---|---|
| `db not found` | DB doesn't exist at expected path | Run a real `analyze` first OR set `--db` |
| Snapshot too large to commit (>500MB pre-gzip) | DB has grown beyond comfortable size | Move to S3 (P4-D); meanwhile prune `agent_runs.output_json` for old runs |
| Restore drill fails | snapshot was corrupt or untested | This is exactly why we drill quarterly (FF-0128) |

## Recovery RTO / RPO targets

- RTO (recovery time): < 4 hours
- RPO (recovery point): < 1 hour (Phase 4 with Litestream); < 24 hours (current snapshot cadence)

## Related

- Code: `scripts/snapshot_db.py`
- ADRs: ADR-0003 (sqlite + WAL); future ADR-0007 (Litestream replication)
- SLO-5 (DB integrity)
