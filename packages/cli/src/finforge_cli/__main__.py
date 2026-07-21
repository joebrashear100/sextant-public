"""`finforge` command-line entrypoint.

Subcommands (POC):
  - version    Print the package version.
  - analyze    Run the POC orchestration graph end-to-end on a ticker.
  - discover   Screen for net-new binary trades clearing the N-of-12 bar.
  - trace      Walk a recommendation's provenance chain.
  - view       Generate a markdown view (positions, scorecards) to stdout or file.
  - diagnose   Quick health check on the local install.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer
from finforge_core import __version__
from finforge_core.enums import Track
from finforge_core.logging import configure_logging

app = typer.Typer(
    add_completion=False,
    help="finforge — typed, measurable, replayable financial-advisor platform.",
    no_args_is_help=True,
)


def _parse_tracks(values: list[str] | None) -> set[Track] | None:
    """Parse repeated --track options into a track filter (None = all tracks)."""
    if not values or any(v.lower() == "all" for v in values):
        return None
    return {Track(v.lower()) for v in values}


def _parse_as_of(value: str) -> datetime:
    """Parse an ISO date/datetime option; a bare date is coerced to UTC midnight.

    Mirrors the same naive-to-UTC coercion `finforge_providers.fundamentals`
    already applies to fixture data (ADR-0031's observed_at discipline) — a
    CLI-supplied date is no less prone to arriving without a timezone.
    """
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


@app.callback()
def _global_options(
    verbose: Annotated[
        bool,
        typer.Option("--verbose", "-v", help="Enable DEBUG-level structured logging."),
    ] = False,
    json_logs: Annotated[
        bool,
        typer.Option("--json-logs/--text-logs", help="Emit JSON logs (default: text in TTY)."),
    ] = False,
) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    configure_logging(level=level, json=json_logs or not sys.stdout.isatty())


@app.command()
def version() -> None:
    """Print finforge version."""
    typer.echo(f"finforge {__version__}")


@app.command()
def analyze(
    ticker: Annotated[str, typer.Argument(help="Ticker symbol, e.g. MNKD")],
    db: Annotated[
        Path,
        typer.Option("--db", help="Path to evidence.db", show_default=True),
    ] = Path("data/evidence.db"),
    correlation_id: Annotated[
        str | None,
        typer.Option("--correlation-id", help="Trace ID for log joining."),
    ] = None,
    graph: Annotated[
        str,
        typer.Option(
            "--graph",
            help="poc | mvp (default mvp = full agent topology)",
        ),
    ] = "mvp",
) -> None:
    """Run an orchestration on TICKER, end-to-end."""
    from finforge_orchestration.graphs.mvp import run_mvp  # noqa: PLC0415
    from finforge_orchestration.graphs.poc import run_poc  # noqa: PLC0415
    from finforge_store.db import EvidenceStore  # noqa: PLC0415

    store = EvidenceStore(db)
    if graph == "poc":
        state = run_poc(ticker, store=store, correlation_id=correlation_id)
    elif graph == "mvp":
        state = run_mvp(ticker, store=store, correlation_id=correlation_id)
    else:
        typer.echo(f"Unknown graph: {graph!r} (poc | mvp)", err=True)
        raise typer.Exit(code=2)
    typer.echo("")
    typer.echo(f"Ticker:           {state.ticker}")
    typer.echo(f"Correlation ID:   {state.correlation_id}")
    typer.echo(f"Facts ingested:   {len(state.facts)}")
    if state.scorecard_run:
        typer.echo(
            f"Aggregate score:  {state.scorecard_run.aggregate_score:.3f} "
            f"({state.scorecard_run.aggregate_method})"
        )
    if state.recommendation:
        typer.echo(f"Decision:         {state.recommendation.decision.value}")
        typer.echo(f"Rec ID:           {state.recommendation.recommendation_id}")
        typer.echo("")
        typer.echo(
            f"Trace this recommendation: finforge trace {state.recommendation.recommendation_id}"
        )
    if state.notes:
        typer.echo("")
        for n in state.notes:
            typer.echo(f"note: {n}")
    store.close()


@app.command()
def trace(
    recommendation_id: Annotated[str, typer.Argument()],
    db: Annotated[
        Path,
        typer.Option("--db", help="Path to evidence.db"),
    ] = Path("data/evidence.db"),
) -> None:
    """Walk a recommendation's full provenance chain as readable markdown."""
    from finforge_store.db import EvidenceStore  # noqa: PLC0415
    from finforge_views.trace import render_trace  # noqa: PLC0415

    store = EvidenceStore(db)
    typer.echo(render_trace(store, recommendation_id))
    store.close()


_VIEWS = (
    "positions",
    "scorecards",
    "catalysts",
    "trade-log",
    "outcomes",
    "calibration",
    "priors",
    "hypotheses",
    "structure-edge",
    "confirmed",
    "decay",
    "shelf",
    "capacity",
    "factor-tilt",
)


@app.command()
def view(
    name: Annotated[str, typer.Argument(help=" | ".join(_VIEWS))],
    db: Annotated[
        Path,
        typer.Option("--db", help="Path to evidence.db"),
    ] = Path("data/evidence.db"),
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Write to file instead of stdout."),
    ] = None,
) -> None:
    """Generate a markdown view from the evidence store."""
    from finforge_backtest.calibration import calibration_report  # noqa: PLC0415
    from finforge_store.db import EvidenceStore  # noqa: PLC0415
    from finforge_views.calibration import render_calibration  # noqa: PLC0415
    from finforge_views.capacity import render_capacity  # noqa: PLC0415
    from finforge_views.catalysts import render_catalysts  # noqa: PLC0415
    from finforge_views.confirmed import render_confirmed  # noqa: PLC0415
    from finforge_views.decay import render_decay  # noqa: PLC0415
    from finforge_views.factor_exposure import render_factor_tilt  # noqa: PLC0415
    from finforge_views.hypotheses import render_hypotheses  # noqa: PLC0415
    from finforge_views.outcomes import render_outcomes  # noqa: PLC0415
    from finforge_views.positions import render_positions  # noqa: PLC0415
    from finforge_views.priors import render_priors  # noqa: PLC0415
    from finforge_views.scorecard_runs import render_recent_scorecards  # noqa: PLC0415
    from finforge_views.shelf import render_shelf  # noqa: PLC0415
    from finforge_views.structure_edge import render_structure_edge  # noqa: PLC0415
    from finforge_views.trade_log import render_trade_log  # noqa: PLC0415

    renderers: dict[str, Callable[[EvidenceStore], str]] = {
        "positions": render_positions,
        "scorecards": render_recent_scorecards,
        "catalysts": render_catalysts,
        "trade-log": render_trade_log,
        "outcomes": render_outcomes,
        "calibration": lambda s: render_calibration(calibration_report(s)),
        "priors": render_priors,
        "hypotheses": render_hypotheses,
        "structure-edge": render_structure_edge,
        "confirmed": render_confirmed,
        "decay": render_decay,
        "shelf": render_shelf,
        "factor-tilt": lambda s: render_factor_tilt(s, datetime.now(tz=UTC)),
        "capacity": lambda s: render_capacity(s, datetime.now(tz=UTC)),
    }
    renderer = renderers.get(name)
    if renderer is None:
        typer.echo(f"Unknown view: {name}. Choose from {_VIEWS}.", err=True)
        raise typer.Exit(code=2)
    store = EvidenceStore(db)
    text = renderer(store)
    store.close()
    if output is None:
        typer.echo(text)
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text + ("\n" if not text.endswith("\n") else ""), encoding="utf-8")
        typer.echo(f"wrote {output}")


@app.command()
def ingest(
    ticker: Annotated[str, typer.Argument(help="Ticker symbol")],
    db: Annotated[
        Path,
        typer.Option("--db", help="Path to evidence.db"),
    ] = Path("data/evidence.db"),
    providers_csv: Annotated[
        str | None,
        typer.Option("--providers", help="Comma-separated provider names; default = all"),
    ] = None,
) -> None:
    """Ingest facts for a ticker without scoring or composing.

    Useful for seeding the store before debate / scoring runs.
    """
    from finforge_providers.registry import get_provider, list_providers  # noqa: PLC0415
    from finforge_store.db import EvidenceStore  # noqa: PLC0415
    from finforge_store.writers.facts import write_fact  # noqa: PLC0415

    store = EvidenceStore(db)
    names = (
        [n.strip() for n in providers_csv.split(",") if n.strip()]
        if providers_csv
        else list_providers()
    )
    total_written = 0
    total_skipped = 0
    for name in names:
        try:
            provider = get_provider(name)
        except KeyError:
            typer.echo(f"WARN: unknown provider {name!r}; skipping", err=True)
            continue
        try:
            facts = provider.fetch(ticker)
        except (FileNotFoundError, NotImplementedError) as exc:
            typer.echo(f"WARN: {name} fetch unavailable: {exc}", err=True)
            continue
        for fact in facts:
            res = write_fact(store, fact)
            if res.outcome == "written":
                total_written += 1
            else:
                total_skipped += 1
    store.close()
    typer.echo(f"Ingest complete. {total_written} new fact(s); {total_skipped} duplicate(s).")


@app.command()
def score(
    ticker: Annotated[str, typer.Argument(help="Ticker symbol")],
    db: Annotated[
        Path,
        typer.Option("--db", help="Path to evidence.db"),
    ] = Path("data/evidence.db"),
) -> None:
    """Score TICKER against the full 12-criterion scorecard using current evidence."""
    from finforge_core.models.state import TradingStateSnapshot  # noqa: PLC0415
    from finforge_scorer.aggregate import aggregate_full_scorecard  # noqa: PLC0415
    from finforge_store.db import EvidenceStore  # noqa: PLC0415
    from finforge_store.queries.facts import find_facts_by_ticker  # noqa: PLC0415
    from finforge_store.writers.scoring import write_scorecard_run  # noqa: PLC0415

    store = EvidenceStore(db)
    facts = find_facts_by_ticker(store, ticker.upper(), limit=500)
    snap = TradingStateSnapshot(
        snapshot_id="cli-score",
        ticker=ticker.upper(),
        facts=facts,
    )
    sr = aggregate_full_scorecard(ticker=ticker.upper(), state=snap)
    write_scorecard_run(store, sr)
    typer.echo(
        f"Scored {ticker.upper()}: aggregate = {sr.aggregate_score:.3f} ({sr.aggregate_method})"
    )
    for cs in sr.criterion_scores:
        typer.echo(
            f"  [{cs.criterion_id:>2}] {cs.criterion_name:<24s} "
            f"score={cs.score:.2f} conf={cs.confidence:.2f}"
        )
    store.close()


@app.command()
def discover(
    db: Annotated[
        Path,
        typer.Option("--db", help="Path to evidence.db"),
    ] = Path("data/evidence.db"),
    days_ahead: Annotated[
        int,
        typer.Option("--days-ahead", help="Catalyst look-ahead window in days."),
    ] = 180,
    min_criteria: Annotated[
        int,
        typer.Option("--min-criteria", help="Passing criteria to qualify (the 7 in 7/12)."),
    ] = 7,
    pass_threshold: Annotated[
        float,
        typer.Option("--pass-threshold", help="Criterion 'passes' when score >= this."),
    ] = 0.5,
    tickers_csv: Annotated[
        str | None,
        typer.Option("--tickers", help="Comma-separated universe override; default = store."),
    ] = None,
    include_existing: Annotated[
        bool,
        typer.Option("--include-existing", help="Do not drop tickers already on book."),
    ] = False,
    rubric: Annotated[
        str,
        typer.Option("--rubric", help="legacy (12-criterion mean) | v2 (asymmetric scorecard)."),
    ] = "legacy",
    judgments: Annotated[
        Path | None,
        typer.Option(
            "--judgments",
            help="v2 only: JSON file of per-ticker analyst inputs (P, floor, evidence, ...).",
        ),
    ] = None,
    track: Annotated[
        list[str] | None,
        typer.Option(
            "--track",
            help="v2 only: restrict to track(s) — biotech, m_and_a, tender_offer, "
            "antitrust_court, spinoff, index_inclusion, special_situation, "
            "regulatory_nonfda, or all (repeatable).",
        ),
    ] = None,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Write markdown to file instead of stdout."),
    ] = None,
    json_out: Annotated[
        bool,
        typer.Option("--json", help="v2 only: emit the report as JSON (machine-readable)."),
    ] = False,
) -> None:
    """Discover net-new binary trades. `--rubric v2` applies the canonical scorecard.md."""
    from finforge_store.db import EvidenceStore  # noqa: PLC0415

    store = EvidenceStore(db)
    if rubric == "v2":
        import json  # noqa: PLC0415

        from finforge_orchestration.discovery_v2 import (  # noqa: PLC0415
            discover_binary_trades_v2,
            render_v2_report,
        )

        overlay = json.loads(judgments.read_text(encoding="utf-8")) if judgments else None
        v2_report = discover_binary_trades_v2(
            store,
            days_ahead=days_ahead,
            exclude_existing=not include_existing,
            overlay=overlay,
            tracks=_parse_tracks(track),
        )
        store.close()
        text = v2_report.model_dump_json(indent=2) if json_out else render_v2_report(v2_report)
        if output is None:
            typer.echo(text)
        else:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(text, encoding="utf-8")
            typer.echo(f"wrote {output}")
        return

    from finforge_orchestration.discovery import (  # noqa: PLC0415
        discover_binary_trades,
        render_discovery_report,
    )

    tickers = [t.strip() for t in tickers_csv.split(",") if t.strip()] if tickers_csv else None
    report = discover_binary_trades(
        store,
        tickers=tickers,
        days_ahead=days_ahead,
        min_criteria_passed=min_criteria,
        pass_threshold=pass_threshold,
        exclude_existing=not include_existing,
    )
    store.close()
    text = render_discovery_report(report)
    if output is None:
        typer.echo(text)
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
        typer.echo(f"wrote {output}")


@app.command()
def execute(
    ticker: Annotated[str, typer.Argument(help="Ticker symbol, e.g. GILD")],
    db: Annotated[Path, typer.Option("--db", help="Path to evidence.db")] = Path(
        "data/evidence.db"
    ),
    live_paper: Annotated[
        bool,
        typer.Option("--live-paper/--dry-run", help="Place on the paper account vs dry-run."),
    ] = False,
    equity_cap_pct: Annotated[
        float, typer.Option("--equity-cap-pct", help="Max share of equity for the position.")
    ] = 0.25,
    judgments: Annotated[
        Path | None,
        typer.Option("--judgments", help="JSON of per-ticker analyst inputs (P, floor, ...)."),
    ] = None,
) -> None:
    """Size and (optionally) place a single deployable trade for TICKER.

    Scores TICKER under the v2.0 rubric; refuses anything not deployable. Default
    is dry-run (prints the order intent + exit plan); `--live-paper` submits.
    """
    import json  # noqa: PLC0415
    from datetime import UTC, datetime  # noqa: PLC0415

    from finforge_orchestration.brokers.alpaca import AlpacaBroker  # noqa: PLC0415
    from finforge_orchestration.discovery import _binary_universe  # noqa: PLC0415
    from finforge_orchestration.discovery_v2 import (  # noqa: PLC0415
        TICKER_CATALYST_LOOKAHEAD_DAYS,
        derive_inputs_for_ticker,
    )
    from finforge_orchestration.execution import plan_entry  # noqa: PLC0415
    from finforge_orchestration.order_prediction import record_order_prediction  # noqa: PLC0415
    from finforge_scorer.asymmetric import score_asymmetric  # noqa: PLC0415
    from finforge_store.db import EvidenceStore  # noqa: PLC0415
    from finforge_store.writers.orders import write_order  # noqa: PLC0415

    sym = ticker.upper()
    now = datetime.now(tz=UTC)
    store = EvidenceStore(db)
    overlay = json.loads(judgments.read_text(encoding="utf-8")) if judgments else None
    inputs = derive_inputs_for_ticker(store, sym, today=now, overlay=overlay)
    card = score_asymmetric(inputs)
    if not card.deployable:
        store.close()
        typer.echo(f"{sym}: NOT deployable — {card.summary}")
        return

    broker = AlpacaBroker(dry_run=not live_paper)
    intent = plan_entry(
        card,
        account_equity_usd=broker.get_account_equity(),
        client_order_id=f"execute-{sym}-{now.isoformat()}",
        equity_cap_pct=equity_cap_pct,
    )
    typer.echo(f"{sym}: {card.total_points}/12 deployable ({card.deploy_band}).")
    typer.echo(f"  intent: {intent.side} ${intent.notional_usd:,} {intent.order_type}")
    typer.echo(f"  exit:   {intent.exit_plan.note}")
    if not live_paper:
        typer.echo("  (dry-run — not submitted; pass --live-paper to place)")
        store.close()
        return
    result = broker.submit(intent)
    order_id = f"ord-execute-{sym}-{now.isoformat()}"
    asym_run_id = f"asym-execute-{sym}-{now.isoformat()}"
    write_order(
        store,
        order_id=order_id,
        client_order_id=result.client_order_id,
        broker_order_id=result.broker_order_id,
        ticker=sym,
        side=intent.side,
        notional_usd=intent.notional_usd,
        status=result.status,
        scorecard_run_id=asym_run_id,
        dry_run=False,
        submitted_at=now.isoformat(),
    )
    # Capture the prediction this order was placed on so reconciliation can
    # grade it later (fills/exits/catalyst resolution -> calibration).
    universe = _binary_universe(store, today=now.date(), days_ahead=TICKER_CATALYST_LOOKAHEAD_DAYS)
    record_order_prediction(
        store,
        order_id=order_id,
        ticker=sym,
        asym_run_id=asym_run_id,
        inputs=inputs,
        card=card,
        catalyst=universe.get(sym),
    )
    store.close()
    typer.echo(f"  placed: {result.broker_order_id} [{result.status}]")


@app.command()
def autotrade(
    db: Annotated[Path, typer.Option("--db", help="Path to evidence.db")] = Path(
        "data/evidence.db"
    ),
    live_paper: Annotated[
        bool,
        typer.Option("--live-paper/--dry-run", help="Place on the paper account vs dry-run."),
    ] = False,
    enable: Annotated[bool, typer.Option("--enable", help="Arm the kill switch and exit.")] = False,
    disable: Annotated[
        bool, typer.Option("--disable", help="Engage the kill switch and exit.")
    ] = False,
    max_concurrent: Annotated[
        int, typer.Option("--max-concurrent", help="Concurrency rail (<= 2).")
    ] = 2,
    days_ahead: Annotated[
        int, typer.Option("--days-ahead", help="Catalyst look-ahead window in days.")
    ] = 180,
    judge: Annotated[
        bool,
        typer.Option("--judge/--no-judge", help="LLM-judge the qualitative overlay."),
    ] = False,
    track: Annotated[
        list[str] | None,
        typer.Option("--track", help="Restrict to track(s); default = all (repeatable)."),
    ] = None,
) -> None:
    """Run ONE automatic paper-trading cycle (kill-switch + Monte-Carlo-gate guarded).

    Default is dry-run. `--enable`/`--disable` toggle the persistent kill switch.
    Placement also requires the Monte Carlo go-live gate to have passed.
    """
    from finforge_store.db import EvidenceStore  # noqa: PLC0415
    from finforge_store.writers.orders import set_autotrade_state  # noqa: PLC0415

    store = EvidenceStore(db)
    if disable:
        set_autotrade_state(store, enabled=False)
        store.close()
        typer.echo("autotrade DISABLED (kill switch engaged).")
        return
    if enable:
        set_autotrade_state(store, enabled=True)
        store.close()
        typer.echo("autotrade ENABLED (the Monte Carlo gate must also pass to place).")
        return

    from datetime import UTC, datetime  # noqa: PLC0415

    from finforge_orchestration.autotrade import run_autotrade_cycle  # noqa: PLC0415
    from finforge_orchestration.autotrade_config import AutotradeConfig  # noqa: PLC0415
    from finforge_orchestration.brokers.alpaca import AlpacaBroker  # noqa: PLC0415

    config = AutotradeConfig(
        enabled=True,
        dry_run=not live_paper,
        max_concurrent_binaries=max_concurrent,
        days_ahead=days_ahead,
    )
    broker = AlpacaBroker(dry_run=not live_paper)
    report = run_autotrade_cycle(
        store,
        broker,
        config=config,
        today=datetime.now(tz=UTC),
        judge=judge,
        tracks=_parse_tracks(track),
    )
    store.close()
    typer.echo(
        f"autotrade [{report.reason}] — {len(report.placed)} placed, "
        f"{len(report.skipped)} skipped (of {report.candidates_seen} deployable)."
    )
    for r in report.placed:
        typer.echo(
            f"  placed {r.ticker} ${r.submitted_notional_usd:,} [{r.status}] {r.broker_order_id}"
        )


def _emit_reconcile_alert(store: object, report: object) -> None:
    """Persist (and, if configured, deliver) one summary alert for the reconcile pass."""
    import os  # noqa: PLC0415

    from finforge_alerts import Alert, AlertRouter, NtfyChannel  # noqa: PLC0415
    from finforge_core.enums import AlertSeverity  # noqa: PLC0415
    from finforge_orchestration.reconcile import ReconcileReport  # noqa: PLC0415

    assert isinstance(report, ReconcileReport)
    if not (report.exits or report.resolutions or report.errors):
        return  # nothing noteworthy — no alert
    parts: list[str] = []
    if report.exits:
        parts.append(f"{len(report.exits)} closed")
    if report.resolutions:
        parts.append(f"{len(report.resolutions)} graded")
    if report.errors:
        parts.append(f"{len(report.errors)} error(s)")
    body_lines = (
        [f"closed: {line}" for line in report.exits]
        + [f"graded: {line}" for line in report.resolutions]
        + [f"error: {line}" for line in report.errors]
    )
    channels = {}
    if os.environ.get("FINFORGE_NTFY_TOPIC"):
        channels = {AlertSeverity.P1: [NtfyChannel()]}
    router = AlertRouter(store, channels_by_severity=channels)  # type: ignore[arg-type]
    router.emit(
        Alert(
            severity=AlertSeverity.P1,
            title=f"reconcile: {', '.join(parts)}",
            body="\n".join(body_lines),
        )
    )


@app.command()
def reconcile(
    db: Annotated[Path, typer.Option("--db", help="Path to evidence.db")] = Path(
        "data/evidence.db"
    ),
) -> None:
    """Reconcile placed paper orders against Alpaca: fills, voids, exits, catalyst grades.

    Read-only against the broker. Run after the close (cron) so fills and exits
    are settled; graded outcomes feed `finforge view calibration`.
    """
    from datetime import UTC, datetime  # noqa: PLC0415

    from finforge_orchestration.brokers.alpaca_read import AlpacaReadClient  # noqa: PLC0415
    from finforge_orchestration.recalibration import (  # noqa: PLC0415
        recalibrate_priors,
        recalibrate_structure_edge,
    )
    from finforge_orchestration.reconcile import run_reconciliation  # noqa: PLC0415
    from finforge_store.db import EvidenceStore  # noqa: PLC0415

    now = datetime.now(tz=UTC)
    store = EvidenceStore(db)
    report = run_reconciliation(store, AlpacaReadClient(), today=now)
    _emit_reconcile_alert(store, report)
    # Fully automatic self-tuning: the freshly graded outcomes above are exactly
    # the input to the prior recalibration, so re-learn priors in the same pass
    # off the same `now` (no new scheduling — reconcile_daily.sh already runs this
    # post-close). Structure edge (Level-3 meta-learning) recomputes off the same
    # outcomes so the generator's next batch is biased by what just graded.
    recal = recalibrate_priors(store, now=now)
    structure = recalibrate_structure_edge(store, now=now)
    # Scientific immune system: FDR-confirm which structure edges are real (not
    # multiple-testing luck) and flag losers for retirement, off the same outcomes.
    from finforge_orchestration.hypothesis_validation import (  # noqa: PLC0415
        confirm_structures,
        flag_decayed_structures,
    )

    confirmation = confirm_structures(store, now=now)
    decay = flag_decayed_structures(store, now=now)
    store.close()
    typer.echo(
        f"reconcile — {len(report.fills)} filled, {len(report.voided)} voided, "
        f"{len(report.exits)} closed, {len(report.resolutions)} graded, "
        f"{len(report.errors)} error(s)."
    )
    typer.echo(
        f"priors — {len(recal.published)} learned, "
        f"{len(recal.skipped_below_sample)} below min-sample, "
        f"{len(recal.errors)} error(s)."
    )
    for p in recal.published:
        typer.echo(
            f"  prior {p.catalyst_type}: p={p.posterior_p:.3f} "
            f"(n={p.n_resolved}, k={p.n_favorable})"
        )
    typer.echo(
        f"structure edge — {len(structure.published)} learned, "
        f"{len(structure.skipped_below_sample)} below min-sample, "
        f"{len(structure.errors)} error(s)."
    )
    for s in structure.published:
        typer.echo(
            f"  edge {s.feature}: p={s.posterior_p:.3f} (n={s.n_resolved}, k={s.n_favorable})"
        )
    typer.echo(
        f"confirmation — {len(confirmation.confirmed)} FDR-confirmed of "
        f"{confirmation.n_tested} tested; {len(decay.flagged)} flagged for retirement."
    )
    for feature in confirmation.confirmed:
        typer.echo(f"  CONFIRMED {feature}")
    for feature in decay.flagged:
        typer.echo(f"  retire {feature}")
    for line in report.exits:
        typer.echo(f"  closed {line}")
    for line in report.resolutions:
        typer.echo(f"  graded {line}")
    for line in report.errors:
        typer.echo(f"  ERROR {line}", err=True)


@app.command()
def hypothesize(
    n: Annotated[int, typer.Option("--n", help="Max hypotheses to propose.")] = 8,
    generation: Annotated[
        int, typer.Option("--generation", help="Breeding generation to stamp.")
    ] = 0,
    evolve: Annotated[
        bool, typer.Option("--evolve/--no-evolve", help="Also breed from confirmed structures.")
    ] = True,
    db: Annotated[Path, typer.Option("--db", help="Path to evidence.db")] = Path(
        "data/evidence.db"
    ),
) -> None:
    """Generate, compile, and persist new trading hypotheses (meta generator).

    Reads the learned structure edge, asks the proposer for a batch biased toward
    what has paid, compiles each into a runnable strategy, and persists the
    survivors. Uses the `claude -p` proposer unless `FINFORGE_FIXTURE_MODE=1`. With
    `--evolve` (default), also breeds single-axis mutations from FDR-confirmed
    structures. Inspect results with `finforge view hypotheses`.
    """
    from datetime import UTC, datetime  # noqa: PLC0415

    from finforge_agents.hypothesis_proposer import HypothesisProposer  # noqa: PLC0415
    from finforge_orchestration.evolution import evolve_population  # noqa: PLC0415
    from finforge_orchestration.hypothesis_pipeline import (  # noqa: PLC0415
        generate_hypotheses,
    )
    from finforge_store.db import EvidenceStore  # noqa: PLC0415

    now = datetime.now(tz=UTC)
    store = EvidenceStore(db)
    report = generate_hypotheses(store, HypothesisProposer(), now=now, n=n, generation=generation)
    evolution = evolve_population(store, now=now) if evolve else None
    store.close()
    typer.echo(
        f"hypothesize — {report.proposed} proposed, {len(report.persisted)} persisted, "
        f"{len(report.compile_errors)} rejected."
    )
    for h in report.persisted:
        typer.echo(f"  {h.hypothesis_id} [{h.route}] {h.name}")
    for err in report.compile_errors:
        typer.echo(f"  rejected: {err}", err=True)
    if evolution is not None:
        typer.echo(
            f"evolve — bred {len(evolution.children)} mutation(s) from "
            f"{len(evolution.parents)} confirmed parent(s)."
        )


@app.command(name="ingest-lab")
def ingest_lab(
    ledger: Annotated[
        Path, typer.Option("--ledger", help="Path to strategy_lab ledger.jsonl")
    ] = Path("data/lab/ledger.jsonl"),
    db: Annotated[Path, typer.Option("--db", help="Path to evidence.db")] = Path(
        "data/evidence.db"
    ),
) -> None:
    """Sync closed strategy-lab trades into the store for structure-edge learning.

    Reads the mechanical lab's ledger and records each closed trade as a graded,
    terminal outcome linked to its strategy's mechanical hypothesis, so
    `finforge reconcile` learns structure edge from the lab's high-frequency
    outcomes too. Idempotent. Inspect with `finforge view structure-edge`.
    """
    import json  # noqa: PLC0415
    from datetime import UTC, datetime  # noqa: PLC0415

    from finforge_orchestration.lab_ingestion import ingest_lab_ledger  # noqa: PLC0415
    from finforge_store.db import EvidenceStore  # noqa: PLC0415

    if not ledger.exists():
        typer.echo(f"No ledger at {ledger} (run the strategy lab first).", err=True)
        raise typer.Exit(code=1)
    rows = [
        json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    store = EvidenceStore(db)
    report = ingest_lab_ledger(store, rows, now=datetime.now(tz=UTC))
    store.close()
    typer.echo(
        f"ingest-lab — {report.ingested} closed trades from "
        f"{len(report.strategies)} strateg{'y' if len(report.strategies) == 1 else 'ies'} "
        f"({report.skipped_open} open skipped)."
    )
    for strategy in report.strategies:
        typer.echo(f"  {strategy}")


@app.command()
def doctor(
    heartbeat: Annotated[
        Path, typer.Option("--heartbeat", help="File holding the last-run ISO timestamp.")
    ] = Path("data/lab/heartbeat.txt"),
    db: Annotated[Path, typer.Option("--db", help="Path to evidence.db")] = Path(
        "data/evidence.db"
    ),
    max_staleness_hours: Annotated[
        float, typer.Option("--max-staleness-hours", help="Stale if no run within this window.")
    ] = 48.0,
) -> None:
    """Unattended-operation watchdog: DB integrity, cron freshness, broker config.

    Exits nonzero (for cron alerting) if any critical check fails. Reads the last-run
    timestamp from the heartbeat file the daily crons write. Judge auth is a warning,
    not a failure (the loop degrades to mechanical-only on a 401).
    """
    import os  # noqa: PLC0415
    from datetime import UTC, datetime  # noqa: PLC0415

    from finforge_orchestration.healthcheck import run_healthcheck  # noqa: PLC0415
    from finforge_store.db import EvidenceStore  # noqa: PLC0415

    last_run: datetime | None = None
    if heartbeat.exists():
        try:
            last_run = datetime.fromisoformat(heartbeat.read_text(encoding="utf-8").strip())
        except ValueError:
            last_run = None
    alpaca_present = bool(os.environ.get("ALPACA_API_KEY") and os.environ.get("ALPACA_SECRET_KEY"))

    store = EvidenceStore(db)
    report = run_healthcheck(
        store,
        now=datetime.now(tz=UTC),
        last_run=last_run,
        alpaca_env_present=alpaca_present,
        max_staleness_hours=max_staleness_hours,
    )
    _emit_doctor_alert(store, report)
    store.close()
    status = "HEALTHY" if report.healthy else "UNHEALTHY"
    typer.echo(f"doctor — {status}")
    for c in report.checks:
        mark = "ok " if c.ok else ("XX " if c.critical else "!! ")
        typer.echo(f"  {mark}{c.name}: {c.detail}")
    if not report.healthy:
        raise typer.Exit(code=1)


def _emit_doctor_alert(store: object, report: object) -> None:
    """Persist (and, if configured, deliver) one alert when any check fails.

    Fires on warnings too, not just critical failures: the blindfolded-judge
    incident showed that the expensive silent-rot conditions (drought,
    degenerate judge) are exactly the non-critical ones, and a warning nobody
    is shown is not a warning. Happy path stays silent.
    """
    import os  # noqa: PLC0415

    from finforge_alerts import Alert, AlertRouter, NtfyChannel  # noqa: PLC0415
    from finforge_core.enums import AlertSeverity  # noqa: PLC0415
    from finforge_orchestration.healthcheck import HealthReport  # noqa: PLC0415

    assert isinstance(report, HealthReport)
    if not report.failures:
        return
    severity = AlertSeverity.P0 if not report.healthy else AlertSeverity.P1
    body_lines = [f"{'XX' if c.critical else '!!'} {c.name}: {c.detail}" for c in report.failures]
    channels = {}
    if os.environ.get("FINFORGE_NTFY_TOPIC"):
        channels = {severity: [NtfyChannel()]}
    router = AlertRouter(store, channels_by_severity=channels)  # type: ignore[arg-type]
    router.emit(
        Alert(
            severity=severity,
            title=f"doctor {'UNHEALTHY' if not report.healthy else 'warnings'}: "
            f"{len(report.failures)} failing check(s)",
            body="\n".join(body_lines),
        )
    )


def _emit_audit_alert(store: object, report: object) -> None:
    """Persist (and, if configured, deliver) one alert when the audit is unhealthy.

    Mirrors ``_emit_reconcile_alert``'s pattern exactly. No alert on the happy
    path — silence when everything is fine is itself part of avoiding
    false-positive noise; only a real failure should page anyone.
    """
    import os  # noqa: PLC0415

    from finforge_alerts import Alert, AlertRouter, NtfyChannel  # noqa: PLC0415
    from finforge_core.enums import AlertSeverity  # noqa: PLC0415
    from finforge_orchestration.audit import AuditReport  # noqa: PLC0415

    assert isinstance(report, AuditReport)
    if report.healthy:
        return
    body_lines = [f"{f.name}: {f.detail}" for f in report.failures]
    channels = {}
    if os.environ.get("FINFORGE_NTFY_TOPIC"):
        channels = {AlertSeverity.P1: [NtfyChannel()]}
    router = AlertRouter(store, channels_by_severity=channels)  # type: ignore[arg-type]
    router.emit(
        Alert(
            severity=AlertSeverity.P1,
            title=f"audit: {len(report.failures)} finding(s), {len(report.findings)} checked",
            body="\n".join(body_lines),
        )
    )


@app.command()
def audit(
    db: Annotated[Path, typer.Option("--db", help="Path to evidence.db")] = Path(
        "data/evidence.db"
    ),
    onboarding_doc: Annotated[
        Path, typer.Option("--onboarding-doc", help="Doc checked for CLI-surface drift.")
    ] = Path("docs/onboarding.md"),
) -> None:
    """Structural integrity audit (ADR-0032): look-ahead bugs, gate drift, doc drift.

    Distinct from `doctor` (is the machine alive) - this asks whether the
    system's own data and configuration are still internally consistent with
    what they claim to be. Exits nonzero (for cron alerting) if any critical
    finding fails. A doc-alignment gap is a warning, not a failure.
    """
    from datetime import UTC, datetime  # noqa: PLC0415
    from typing import cast  # noqa: PLC0415

    from finforge_core.models.facts import FundamentalMetric  # noqa: PLC0415
    from finforge_orchestration.audit import run_integrity_audit  # noqa: PLC0415
    from finforge_store.db import EvidenceStore  # noqa: PLC0415
    from finforge_store.queries.facts import facts_by_kind  # noqa: PLC0415

    doc_text = onboarding_doc.read_text(encoding="utf-8") if onboarding_doc.exists() else ""
    registered = [c.name or c.callback.__name__.replace("_", "-") for c in app.registered_commands]  # type: ignore[union-attr]

    store = EvidenceStore(db)
    # facts_by_kind's return type is the full fact union (matches facts_as_of's
    # established precedent); the "fundamental_metric" kind filter guarantees
    # every element really is a FundamentalMetric at runtime.
    metrics = cast("list[FundamentalMetric]", facts_by_kind(store, "fundamental_metric"))
    report = run_integrity_audit(
        now=datetime.now(tz=UTC),
        fundamental_metrics=metrics,
        registered_commands=registered,
        onboarding_doc_text=doc_text,
    )
    _emit_audit_alert(store, report)
    store.close()

    status = "HEALTHY" if report.healthy else "UNHEALTHY"
    typer.echo(f"audit — {status}")
    for f in report.findings:
        mark = "ok " if f.ok else ("XX " if f.critical else "!! ")
        typer.echo(f"  {mark}{f.name}: {f.detail}")
    if not report.healthy:
        raise typer.Exit(code=1)


@app.command()
def promote(
    hypothesis_id: Annotated[str, typer.Argument(help="Hypothesis id to promote to real money.")],
    live: Annotated[
        bool, typer.Option("--live", help="Required: opt into the real-money tier.")
    ] = False,
    confirm: Annotated[
        str, typer.Option("--confirm", help="Type the exact confirmation phrase.")
    ] = "",
    armed_by: Annotated[str, typer.Option("--armed-by", help="Your name (audit).")] = "operator",
    db: Annotated[Path, typer.Option("--db", help="Path to evidence.db")] = Path(
        "data/evidence.db"
    ),
) -> None:
    """Promote a CONFIRMED structure to real money - quadruple-gated, human-only.

    Records a real-money promotion ONLY when all four gates hold: the structure is
    FDR-confirmed, the Monte-Carlo go-live gate passed, the kill switch is armed, and
    you typed the exact confirmation phrase. Recording a promotion still does not place
    an order - the live broker needs FINFORGE_LIVE_MONEY=1 too. Nothing autonomous
    calls this.
    """
    from datetime import UTC, datetime  # noqa: PLC0415

    from finforge_orchestration.promotion import (  # noqa: PLC0415
        REQUIRED_CONFIRM_PHRASE,
        PromotionBlockedError,
        promote_to_live,
    )
    from finforge_store.db import EvidenceStore  # noqa: PLC0415

    if not live:
        typer.echo("Refusing: pass --live to opt into the real-money tier.", err=True)
        raise typer.Exit(code=2)

    store = EvidenceStore(db)
    try:
        result = promote_to_live(
            store,
            hypothesis_id=hypothesis_id,
            confirm_phrase=confirm,
            armed_by=armed_by,
            now=datetime.now(tz=UTC),
        )
    except PromotionBlockedError as exc:
        store.close()
        typer.echo(f"BLOCKED: {exc}", err=True)
        typer.echo(
            f'(the confirmation phrase must be exactly: "{REQUIRED_CONFIRM_PHRASE}")', err=True
        )
        raise typer.Exit(code=1) from exc
    store.close()
    typer.echo(f"PROMOTED {result.hypothesis_id} -> {result.tier} by {result.armed_by}")
    typer.echo("Live orders still require FINFORGE_LIVE_MONEY=1 and an armed kill switch.")


@app.command(name="seed-demo")
def seed_demo(
    db: Annotated[Path, typer.Option("--db", help="Path to evidence.db")] = Path(
        "data/evidence.db"
    ),
    track: Annotated[
        list[str] | None,
        typer.Option("--track", help="Seed only these track(s); default = all (repeatable)."),
    ] = None,
) -> None:
    """Seed clearly-synthetic per-track example catalysts for offline discovery demos."""
    from datetime import UTC, datetime  # noqa: PLC0415

    from finforge_orchestration.seeds import seed_demo_universe  # noqa: PLC0415
    from finforge_store.db import EvidenceStore  # noqa: PLC0415

    store = EvidenceStore(db)
    seeded = seed_demo_universe(store, today=datetime.now(tz=UTC), tracks=_parse_tracks(track))
    store.close()
    typer.echo(f"seeded {len(seeded)} demo catalyst(s): {', '.join(seeded) or '(none)'}")


@app.command(name="refresh-universe")
def refresh_universe(
    db: Annotated[Path, typer.Option("--db", help="Path to evidence.db")] = Path(
        "data/evidence.db"
    ),
    track: Annotated[
        list[str] | None,
        typer.Option("--track", help="Restrict to track(s); default = all (repeatable)."),
    ] = None,
    limit: Annotated[
        int, typer.Option("--limit", help="Max hits per EDGAR full-text-search endpoint.")
    ] = 50,
) -> None:
    """Widen the funnel: pull cross-issuer binary catalysts from the live connectors.

    Fans out across every enabled track's discovery connector (EDGAR FTS,
    CourtListener, the index/regulatory scrapers), fail-soft, and writes each
    catalyst idempotently. This only *populates* the store — run `discover` or
    `autopilot` afterwards to screen and act on the widened universe.
    """
    from datetime import UTC, datetime  # noqa: PLC0415

    from finforge_orchestration.ingestion import refresh_catalyst_universe  # noqa: PLC0415
    from finforge_store.db import EvidenceStore  # noqa: PLC0415

    store = EvidenceStore(db)
    report = refresh_catalyst_universe(
        store,
        today=datetime.now(tz=UTC),
        tracks=_parse_tracks(track),
        limit_per_endpoint=limit,
    )
    store.close()
    typer.echo(
        f"refresh — {report.written} written, {report.skipped_duplicate} duplicate, "
        f"{report.discovered} discovered across {len(report.sources)} source(s)."
    )
    for s in report.sources:
        suffix = f"  ERROR: {s.error}" if s.error else ""
        typer.echo(
            f"  {s.source:<22} [{s.track}] discovered={s.discovered} "
            f"written={s.written} dup={s.skipped_duplicate}{suffix}"
        )
    if report.errored_sources:
        typer.echo(
            f"  ({len(report.errored_sources)} source(s) degraded to empty — fail-soft).",
            err=True,
        )


@app.command(name="factor-backtest")
def factor_backtest(
    start: Annotated[
        str, typer.Option("--start", help="Walk-forward start date, ISO (e.g. 2020-01-01).")
    ],
    end: Annotated[
        str, typer.Option("--end", help="Walk-forward end date, ISO (e.g. 2024-01-01).")
    ],
    db: Annotated[Path, typer.Option("--db", help="Path to evidence.db")] = Path(
        "data/evidence.db"
    ),
    rebalance_days: Annotated[
        int,
        typer.Option(
            "--rebalance-days", help="Calendar days between tilt rebalances (default 30)."
        ),
    ] = 30,
    top_n: Annotated[
        int | None,
        typer.Option("--top-n", help="Hold only the top-N composite-ranked tickers per period."),
    ] = None,
    min_periods_required: Annotated[
        int,
        typer.Option(
            "--min-periods-required",
            help="Minimum periods before a series reports Sharpe/t-stat (default 12).",
        ),
    ] = 12,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Write the markdown report to file instead of stdout."),
    ] = None,
) -> None:
    """Walk-forward long-horizon Sharpe/t-stat verification of the factor sleeve (ADR-0036).

    Distinct from `view factor-tilt` (a single point-in-time snapshot): this
    re-tags the point-in-time-fair factor tilt at every rebalance date between
    `--start` and `--end`, holds it until the next rebalance, and scores the
    realized tilt-vs-benchmark return series. This is real, potentially heavy
    computation over the store's full history — not run as part of any other
    command.
    """
    from finforge_orchestration.factor_backtest import run_factor_backtest  # noqa: PLC0415
    from finforge_store.db import EvidenceStore  # noqa: PLC0415
    from finforge_views.factor_backtest import render_factor_backtest  # noqa: PLC0415

    store = EvidenceStore(db)
    report = run_factor_backtest(
        store,
        start=_parse_as_of(start),
        end=_parse_as_of(end),
        rebalance_days=rebalance_days,
        top_n=top_n,
        min_periods_required=min_periods_required,
    )
    store.close()
    text = render_factor_backtest(report)
    if output is None:
        typer.echo(text)
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text + ("\n" if not text.endswith("\n") else ""), encoding="utf-8")
        typer.echo(f"wrote {output}")


def _render_autopilot_brief(report: object) -> str:
    """Markdown daily brief from an AutopilotReport (kept import-light for typing)."""
    from finforge_orchestration.autopilot import AutopilotReport  # noqa: PLC0415

    assert isinstance(report, AutopilotReport)
    lines = [
        "# finforge autopilot brief",
        "",
        f"- generated: {report.generated_at.isoformat()}",
        f"- deployable candidates: **{report.deployable}**",
        f"- Monte-Carlo gate: **{'PASS' if report.mc_gate_passed else 'fail'}**"
        + (
            f" (EV/trade {report.ev_per_trade_pct:.3f}, ruin {report.risk_of_ruin:.3f})"
            if report.ev_per_trade_pct is not None
            else ""
        ),
        f"- kill switch: **{'ARMED' if report.kill_switch_enabled else 'OFF'}**",
        f"- cycle: {report.autotrade.reason} — {len(report.autotrade.placed)} placed, "
        f"{len(report.autotrade.skipped)} skipped",
    ]
    if report.options_positioning is not None:
        op = report.options_positioning
        lines.append(
            f"- options-positioning cycle (ADR-0034): {op.reason} — "
            f"{len(op.placed)} placed, {len(op.skipped)} skipped"
        )
    if report.refresh is not None:
        lines.append(
            f"- universe refresh: {report.refresh.written} new catalysts "
            f"({report.refresh.discovered} discovered)"
        )
    op_placed = report.options_positioning.placed if report.options_positioning is not None else []
    if report.autotrade.placed or op_placed:
        lines += ["", "## Placed", ""]
        lines += [
            f"- {r.ticker} ${r.submitted_notional_usd:,} [{r.status}] {r.broker_order_id}"
            for r in report.autotrade.placed
        ]
        lines += [
            f"- {r.ticker} ${r.submitted_notional_usd:,} [{r.status}] {r.broker_order_id} "
            "(options-positioning)"
            for r in op_placed
        ]
    if not report.kill_switch_enabled and report.mc_gate_passed and report.deployable:
        lines += [
            "",
            f"> {report.deployable} candidate(s) cleared the gate but the kill switch is "
            "OFF — nothing was placed. Arm with `finforge autotrade --enable`.",
        ]
    return "\n".join(lines) + "\n"


def _emit_autopilot_alert(store: object, report: object) -> None:
    """Persist (and, if configured, deliver) one summary alert for the cycle."""
    import os  # noqa: PLC0415

    from finforge_alerts import Alert, AlertRouter, NtfyChannel  # noqa: PLC0415
    from finforge_core.enums import AlertSeverity  # noqa: PLC0415
    from finforge_orchestration.autopilot import AutopilotReport  # noqa: PLC0415

    assert isinstance(report, AutopilotReport)
    placed = len(report.autotrade.placed)
    if placed:
        title = f"autopilot placed {placed} paper trade(s)"
    elif report.deployable and not report.kill_switch_enabled:
        title = f"autopilot: {report.deployable} candidate(s) cleared the gate — kill switch OFF"
    elif report.deployable:
        title = f"autopilot: {report.deployable} deployable, {placed} placed"
    else:
        return  # nothing noteworthy — no alert

    channels = {}
    if os.environ.get("FINFORGE_NTFY_TOPIC"):
        channels = {AlertSeverity.P1: [NtfyChannel()]}
    router = AlertRouter(store, channels_by_severity=channels)  # type: ignore[arg-type]
    router.emit(
        Alert(
            severity=AlertSeverity.P1,
            title=title,
            body=_render_autopilot_brief(report),
        )
    )


@app.command()
def autopilot(
    db: Annotated[Path, typer.Option("--db", help="Path to evidence.db")] = Path(
        "data/evidence.db"
    ),
    live_paper: Annotated[
        bool,
        typer.Option("--live-paper/--dry-run", help="Place on the paper account vs dry-run."),
    ] = False,
    track: Annotated[
        list[str] | None,
        typer.Option("--track", help="Restrict to track(s); default = all (repeatable)."),
    ] = None,
    judge: Annotated[
        bool, typer.Option("--judge/--no-judge", help="LLM-judge the qualitative overlay.")
    ] = False,
    max_concurrent: Annotated[
        int, typer.Option("--max-concurrent", help="Concurrency rail (<= 2).")
    ] = 2,
    days_ahead: Annotated[
        int, typer.Option("--days-ahead", help="Catalyst look-ahead window in days.")
    ] = 180,
    limit: Annotated[
        int, typer.Option("--limit", help="Max hits per EDGAR full-text-search endpoint.")
    ] = 50,
    no_refresh: Annotated[
        bool,
        typer.Option("--no-refresh", help="Skip the live universe pull (use the store as-is)."),
    ] = False,
    alert: Annotated[
        bool, typer.Option("--alert/--no-alert", help="Emit a summary alert for the cycle.")
    ] = True,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Write the markdown brief to a file."),
    ] = None,
) -> None:
    """Full-auto paper cycle: widen the funnel, risk-gate, then place.

    Refreshes the catalyst universe from live connectors, screens it under the
    unchanged v2.0 rubric, computes the Monte-Carlo go-live gate from the
    deployable set, and runs one autotrade cycle. **The kill switch is never
    auto-armed** — arm it once with `finforge autotrade --enable` to go live on
    paper; until then this reports what *would* have placed. Default is dry-run.
    """
    from datetime import UTC, datetime  # noqa: PLC0415

    from finforge_orchestration.autopilot import run_autopilot  # noqa: PLC0415
    from finforge_store.db import EvidenceStore  # noqa: PLC0415

    store = EvidenceStore(db)
    report = run_autopilot(
        store,
        today=datetime.now(tz=UTC),
        dry_run=not live_paper,
        tracks=_parse_tracks(track),
        judge=judge,
        days_ahead=days_ahead,
        max_concurrent=max_concurrent,
        limit_per_endpoint=limit,
        refresh=not no_refresh,
    )
    text = _render_autopilot_brief(report)
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
    if alert:
        _emit_autopilot_alert(store, report)
    store.close()

    typer.echo(
        f"autopilot [{report.autotrade.reason}] — {report.deployable} deployable, "
        f"gate={'PASS' if report.mc_gate_passed else 'fail'}, "
        f"{len(report.autotrade.placed)} placed (kill switch "
        f"{'ARMED' if report.kill_switch_enabled else 'OFF'})."
    )
    for r in report.autotrade.placed:
        typer.echo(
            f"  placed {r.ticker} ${r.submitted_notional_usd:,} [{r.status}] {r.broker_order_id}"
        )
    if not report.kill_switch_enabled and report.mc_gate_passed and report.deployable:
        typer.echo(
            f"  {report.deployable} candidate(s) cleared the gate but the kill switch is OFF — "
            "arm with `finforge autotrade --enable` to place on paper.",
            err=True,
        )


@app.command()
def diagnose() -> None:
    """Quick local health check: imports, fixture mode, fact roundtrip."""
    import os  # noqa: PLC0415

    typer.echo(f"finforge {__version__}")
    typer.echo(f"Python:           {sys.version.split()[0]}")
    typer.echo(f"FINFORGE_FIXTURE_MODE: {os.environ.get('FINFORGE_FIXTURE_MODE', '0')}")
    try:
        from finforge_providers.registry import list_providers  # noqa: PLC0415

        typer.echo(f"Providers:        {', '.join(list_providers())}")
    except Exception as exc:
        typer.echo(f"Providers:        IMPORT-ERROR ({exc})", err=True)
    typer.echo("OK")


if __name__ == "__main__":
    app()
