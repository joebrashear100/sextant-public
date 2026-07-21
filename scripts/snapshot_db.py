"""Daily DB snapshot (Phase 4 P4-D, FF-0125).

POC scope: snapshot to a gzipped file at `data/evidence.db.snapshot.gz`.
Phase 4 swaps in S3 + encryption (`cryptography.fernet`).

Usage:
    uv run python scripts/snapshot_db.py [--db data/evidence.db]

Idempotent: safe to run multiple times per day; latest snapshot overwrites.
"""

from __future__ import annotations

import argparse
import gzip
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("data/evidence.db"))
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("data/evidence.db.snapshot.gz"),
        help="Output path for the gzipped snapshot.",
    )
    parser.add_argument(
        "--dated",
        action="store_true",
        help="Also write a date-stamped copy alongside the canonical snapshot.",
    )
    args = parser.parse_args(argv)

    if not args.db.exists():
        print(f"ERROR: db not found: {args.db}", file=sys.stderr)
        return 2

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.db.open("rb") as src, gzip.open(args.out, "wb", compresslevel=6) as dst:
        shutil.copyfileobj(src, dst)
    size_mb = args.out.stat().st_size / 1_048_576
    print(f"snapshot wrote {args.out} ({size_mb:.2f} MiB)")

    if args.dated:
        stamp = datetime.now(tz=UTC).strftime("%Y%m%d-%H%M%SZ")
        dated_path = args.out.with_suffix(f".{stamp}.gz")
        shutil.copy2(args.out, dated_path)
        print(f"snapshot also wrote {dated_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
