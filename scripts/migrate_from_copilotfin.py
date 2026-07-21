"""Migrate CopilotFin's living markdown docs into finforge typed records.

Reads from a source CopilotFin checkout (path passed as --source). Parses
``investments/positions.md``, ``catalysts.md``, ``trade-log.md``,
``lessons-learned.md`` into typed Pydantic records and writes to the evidence
store.

POC scope: this script is a *scaffold*. Real parsers ship with FF-0064 in MVP
Sprint 14 once we know the exact CopilotFin source markdown shape. For now,
the script:

1. Validates the source directory exists and contains expected files.
2. Reports what it WOULD migrate.
3. Refuses to write unless --commit is passed.

Usage:
    uv run python scripts/migrate_from_copilotfin.py \\
        --source /path/to/CopilotFin \\
        --db data/evidence.db \\
        --dry-run

Add --commit to actually write.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

EXPECTED_FILES = [
    "investments/positions.md",
    "investments/catalysts.md",
    "investments/trade-log.md",
    "investments/lessons-learned.md",
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="CopilotFin checkout root")
    parser.add_argument("--db", default=Path("data/evidence.db"), type=Path, help="finforge DB")
    parser.add_argument("--dry-run", action="store_true", help="Don't write")
    parser.add_argument("--commit", action="store_true", help="Actually write")
    args = parser.parse_args(argv)

    source = args.source
    if not source.exists():
        print(f"ERROR: source directory does not exist: {source}", file=sys.stderr)
        return 2

    found = []
    missing = []
    for rel in EXPECTED_FILES:
        if (source / rel).exists():
            found.append(rel)
        else:
            missing.append(rel)

    print(f"CopilotFin source: {source}")
    print(f"Found:   {found}")
    print(f"Missing: {missing}")

    if missing:
        print("WARN: not all expected files present", file=sys.stderr)

    if args.commit and not args.dry_run:
        print(
            "ERROR: actual migration is FF-0064 (MVP Sprint 14); not implemented.",
            file=sys.stderr,
        )
        print("       Run with --dry-run to inspect.", file=sys.stderr)
        return 1

    print("\nDry-run complete. No writes performed.")
    print(
        "When FF-0064 ships, this script will write Position, Catalyst, Trade, "
        "and Lesson rows to the evidence store, with a diff report against the "
        "source markdown for verification."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
