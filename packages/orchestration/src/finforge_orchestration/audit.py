"""Structural integrity audit (ADR-0032) — catch drift before a human goes looking.

Distinct from the other two watchdogs already in this package:

- ``healthcheck.py`` asks "is the machine ALIVE" (DB integrity, cron freshness,
  broker creds, judge auth).
- ``hypothesis_validation.py`` asks "is a STRATEGY working" (FDR confirmation,
  decay flags) — a statistical judgment call over graded outcomes.

This module asks a third, narrower question: "is the system's own data and
configuration still internally consistent with what it claims to be." It exists
because ADR-0031's one-time manual provider audit found two real, silent
look-ahead bugs (FRED, finance_toolkit) that neither of the above would ever
have caught. This generalizes that one-time audit into a standing, automated
one — the mechanical half of it here; a scoped LLM semantic pass runs alongside
it nightly (see ``scripts/audit_nightly.sh``) for the drift this module cannot
mechanically see (prose docs vs. code shape).

**Every check here is engineered specifically to avoid false positives**, even
at the cost of narrower coverage — a standing audit nobody trusts because it
cries wolf is worse than no audit. Concretely:

- :func:`_period_end_lookahead_check` only fires on a period string it can
  parse with total certainty ("2025-Q4", "Q1 2026"); anything else (TTM,
  rolling windows, freeform text) is silently exempted rather than guessed at.
  The condition it checks — ``observed_at`` at or before the fiscal period's
  own close — is a temporal impossibility, not a heuristic: no legitimate
  publication can describe a quarter before that quarter has ended. Verified
  against real fixture data before being written: several providers
  (``edgar_events``, ``alpaca_quotes``, ``insider_transactions``,
  ``analyst_actions``) legitimately stamp midnight-UTC timestamps for
  day-granularity data, so a naive "midnight is suspicious" heuristic was
  rejected during design — it would have flagged correct, deliberate code.
- :func:`_paper_broker_pin_check` asserts actual, constructed broker objects
  (not just the source constant) still point at Alpaca's paper endpoint —
  every real call site uses the class default, so this covers what actually
  runs, not just what the code merely permits.
- :func:`_cli_docs_alignment_check` is intentionally one-directional: it only
  flags a real CLI command with zero mention anywhere in onboarding.md (a
  command Typer actually registered — ground-truth introspected, not
  hand-maintained). It does NOT flag doc content with no matching command,
  since onboarding.md legitimately documents things that aren't commands
  (``view`` kind values, file paths) and treating those as violations would
  misfire on correct docs.

Kept PURE and testable, same discipline as ``healthcheck.py``: every I/O-bound
input (facts already queried, doc text already read, command names already
introspected) is passed in as a primitive by the CLI.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import TYPE_CHECKING

from finforge_core.logging import get_logger
from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from collections.abc import Sequence

    from finforge_core.models.facts import FundamentalMetric

logger = get_logger("orchestration.audit")


class AuditFinding(BaseModel):
    """One named structural check with its verdict."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    ok: bool
    critical: bool  # a failing critical finding makes the whole report unhealthy
    detail: str


class AuditReport(BaseModel):
    """The full integrity-audit verdict."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_at: str
    findings: list[AuditFinding] = Field(default_factory=list)

    @property
    def healthy(self) -> bool:
        """Unhealthy iff any CRITICAL finding failed (warnings do not fail the run)."""
        return all(f.ok for f in self.findings if f.critical)

    @property
    def failures(self) -> list[AuditFinding]:
        return [f for f in self.findings if not f.ok]


_QUARTER_END_MONTH_DAY = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}
_RE_YEAR_QUARTER = re.compile(r"(\d{4})-Q([1-4])")
_RE_QUARTER_YEAR = re.compile(r"Q([1-4])\s+(\d{4})")


def _parse_quarter_end(period: str) -> date | None:
    """The last calendar day of a fiscal quarter, or None if unparseable.

    Only recognizes the two unambiguous formats actually seen in this codebase's
    providers ('2025-Q4', 'Q1 2026'). Everything else (TTM, '30d' rolling windows,
    freeform text) returns None so the caller exempts it — this check only ever
    fires when it is CERTAIN of the period boundary, never a best-effort guess.
    """
    period = period.strip()
    m = _RE_YEAR_QUARTER.fullmatch(period)
    if m:
        year, quarter = int(m.group(1)), int(m.group(2))
    else:
        m2 = _RE_QUARTER_YEAR.fullmatch(period)
        if not m2:
            return None
        quarter, year = int(m2.group(1)), int(m2.group(2))
    month, day = _QUARTER_END_MONTH_DAY[quarter]
    return date(year, month, day)


def _period_end_lookahead_check(facts: Sequence[FundamentalMetric]) -> AuditFinding:
    """A fact cannot be observed at or before the fiscal period it describes closes.

    This is the exact structural shape of the two real bugs ADR-0031 found and
    fixed (FRED, finance_toolkit): both stamped ``observed_at`` as the period's
    own end date instead of a true publication instant. Generalizes that fix
    into a standing check across every future fact of this kind.
    """
    violations = [
        f"{f.source} {f.ticker} period={f.period!r} observed_at={f.observed_at.date()}"
        for f in facts
        if (period_end := _parse_quarter_end(f.period)) is not None
        and f.observed_at.date() <= period_end
    ]
    ok = not violations
    detail = (
        "no parseable-period fact observed at/before its own period close"
        if ok
        else f"{len(violations)} fact(s) observed at/before their period's close: "
        + "; ".join(violations[:5])
    )
    return AuditFinding(name="period_end_lookahead", ok=ok, critical=True, detail=detail)


def _paper_broker_pin_check() -> AuditFinding:
    """Every real construction site uses the class default — assert it is still paper.

    Constructs both broker classes with zero overrides (the shape every actual
    call site uses; grep-verified, see ADR-0032) and asserts the resulting
    object's base URL is still Alpaca's paper endpoint. Catches a future
    refactor that quietly changes the default, not just the source constant.
    """
    from finforge_orchestration.brokers.alpaca import PAPER_BASE_URL, AlpacaBroker  # noqa: PLC0415
    from finforge_orchestration.brokers.alpaca_read import AlpacaReadClient  # noqa: PLC0415

    problems: list[str] = []
    for label, cls in (("AlpacaBroker", AlpacaBroker), ("AlpacaReadClient", AlpacaReadClient)):
        try:
            instance = cls()
        except Exception as exc:  # construction itself must never fail this check silently
            problems.append(f"{label} failed to construct: {exc}")
            continue
        actual = instance._base_url
        if actual != PAPER_BASE_URL.rstrip("/"):
            problems.append(f"{label} default base_url is {actual!r}, expected {PAPER_BASE_URL!r}")
    ok = not problems
    detail = (
        "both broker defaults pinned to paper-api.alpaca.markets" if ok else "; ".join(problems)
    )
    return AuditFinding(name="paper_broker_pin", ok=ok, critical=True, detail=detail)


def _cli_docs_alignment_check(
    registered_commands: Sequence[str], onboarding_doc_text: str
) -> AuditFinding:
    """Every real CLI command must be mentioned at least once in onboarding.md.

    One-directional by design: flags a command Typer actually registered
    (ground-truth introspected by the CLI, not hand-maintained) that appears
    nowhere in the doc. Does NOT flag doc content without a matching command —
    onboarding.md legitimately mentions non-command things (view kind values,
    file paths), and checking that direction would misfire on correct docs.

    Matches on a backtick-opened span with a boundary right after the command
    name (closing backtick, whitespace, or end of string) - a plain substring
    check would wrongly treat 'ingest' as documented purely because
    '`ingest-lab`' shares its prefix, masking a real gap if 'ingest' itself
    were ever removed from the doc.
    """
    undocumented = [
        cmd
        for cmd in registered_commands
        if not re.search(rf"`{re.escape(cmd)}(`|\s|$)", onboarding_doc_text)
    ]
    ok = not undocumented
    detail = (
        "every registered CLI command is mentioned in onboarding.md"
        if ok
        else f"undocumented command(s): {', '.join(undocumented)}"
    )
    return AuditFinding(name="cli_docs_alignment", ok=ok, critical=False, detail=detail)


def run_integrity_audit(
    *,
    now: datetime,
    fundamental_metrics: Sequence[FundamentalMetric],
    registered_commands: Sequence[str],
    onboarding_doc_text: str,
) -> AuditReport:
    """Run every structural check and return a structured, renderable verdict."""
    findings = [
        _period_end_lookahead_check(fundamental_metrics),
        _paper_broker_pin_check(),
        _cli_docs_alignment_check(registered_commands, onboarding_doc_text),
    ]
    report = AuditReport(run_at=now.isoformat(), findings=findings)
    logger.info("integrity_audit", healthy=report.healthy, failures=len(report.failures))
    return report
