# Architecture

sextant is an evidence-first spine wrapped in an autonomous discover -> place -> grade ->
meta-learn -> evolve loop, with a separately-gated real-money path — inherited unchanged
from nimbus-trade (ADR-0030). LangGraph (ADR-0005, inherited history) was deferred and is
not imported anywhere; orchestration is the plain, testable loop below.

The diagram and contracts below are accurate as of the fork. The build-out plan
(`docs/roadmap.md`) adds to this picture without changing its shape: a point-in-time
query layer inside `store` (Phase C, done), new provider nodes feeding `Facts` (Phase D,
done), new routes running alongside `catalyst_discovery` through the same `Gen`/`Loop`
machinery (Phase E, done), and an execution-realism stage between `Gate` and `Place`
(Phase F, pending). Phase G (done, ADR-0036) is the one exception — a factor/risk-premia
sleeve that deliberately sits outside this diagram entirely, reading `Facts` directly
without any `Gen`/`Loop`/`Gate` involvement. See "Build-out plan status" at the end of
this doc.

## System diagram

```mermaid
flowchart TD
    classDef domain fill:#e1f5ff,stroke:#0277bd,color:#01579b
    classDef infra fill:#fff3e0,stroke:#e65100,color:#bf360c
    classDef external fill:#f3e5f5,stroke:#6a1b9a,color:#4a148c
    classDef gate fill:#ffebee,stroke:#c62828,color:#b71c1c

    %% External data
    EXT[(23 providers: finnhub, yfinance, sec, edgar, fred,\nctgov, openfda, insider Form4, news, analyst actions,\nalpaca quotes, tradier, snaptrade, openbb, 13F,\ntranscripts, ...)]:::external
    ANTH[(Claude CLI: claude -p judge)]:::external
    ALP[(Alpaca paper-api — hard-pinned)]:::external

    subgraph Core["packages/core"]
        Models[Pydantic models + Protocols]
    end
    class Core domain

    subgraph Store["packages/store — SQLite + sqlite-vec (single-writer)"]
        Facts[(facts)]
        Hyps[(hypotheses)]
        Outcomes[(order_outcomes)]
        Edge[(structure edge + confirmations + decay)]
        Promo[(promotions)]
    end
    class Store infra

    subgraph Gen["Strategy factory — hypothesize"]
        Prop[proposer -> compiler]
        Evo[evolution: breed + cull]
    end
    class Gen domain

    subgraph Loop["Autonomous loop — autopilot / reconcile"]
        Disc[discover + refresh universe]
        Score[12-criterion scorecard + judge overlay]
        Gate{Monte-Carlo go-live gate\n+ kill switch + $2k cap}:::gate
        Place[place on paper -> attribute to hypothesis_id + regime]
        Grade[grade outcomes]
        Learn[recalibrate priors + structure edge]
        FDR[BH-FDR confirmation + decay flags]
    end
    class Loop domain

    subgraph Out["Payoff"]
        Views[views: structure-edge, confirmed, decay, shelf]
        Promote{promote --live:\nseven independent gates}:::gate
        Live[(gated live broker — nothing autonomous calls it)]:::gate
    end

    EXT --> Facts
    Facts --> Disc
    ANTH --> Score
    Prop --> Hyps
    Evo --> Hyps
    Hyps --> Disc
    Disc --> Score --> Gate
    Gate -->|pass| Place --> ALP
    Place --> Outcomes
    Outcomes --> Grade --> Learn --> Edge
    Edge --> FDR --> Edge
    Edge --> Views
    Edge --> Evo
    Views --> Promote --> Promo
    Promo --> Live
```

## Dependency direction (enforced via `import-linter`)

Three contracts in `pyproject.toml`, each failing CI on violation via `lint-imports`:

1. **"core has no internal dependencies"** - `finforge_core` imports nothing internal. It
   is the bottom of the stack.
2. **"providers do not import each other"** - every provider sub-package is independent.
3. **"store does not import providers/scorer/agents"** - `finforge_store` is downstream of
   `core` only; it never reaches up into providers, the scorer, or the agents.

The dependency flow at runtime:

```
cli -> orchestration -> agents (judge/proposer) + scorer + rules + backtest + regime
                     -> providers + store -> core
views + alerts -> store -> core
```

## Provenance chain

Every prediction traces back to its evidence, and every outcome traces forward to the
structure it tested:

```
Hypothesis (id=hyp-...)                      # a structured strategy the factory proposed
  -> structure_features [floor_gated, insider_confirmed, catalyst:pdufa, ...]
  -> order_outcome (hypothesis_id, regime_label, predicted_p)   # what was placed + graded
       -> ScorecardRun -> CriterionScore -> Facts (F-NNNN)      # why it was placed
            -> source: provider name + endpoint, observed_at, content_hash
  -> structure edge (learned posterior) -> FDR confirmation      # did the structure pay
```

`finforge trace <id>` walks the per-ticker scorecard chain; `finforge view structure-edge`
/ `confirmed` / `shelf` walk the learned-and-confirmed chain.

## Idempotence and replay

- **Facts** are idempotent on `content_hash` (SHA-256 of the canonical payload, including
  `observed_at`, excluding `fetched_at`). `observed_at` must be a stable value - the trade
  day or published instant - never `utcnow()`, or replay breaks.
- **Fixture mode** (`FINFORGE_FIXTURE_MODE=1`) forces every provider and the judge onto
  captured fixtures, so CI and local runs never touch the network or an API key.

## Observability

- **structlog** repo-wide, JSON output, correlation IDs through the loop. No `print()`.
- **`finforge diagnose`** - quick local health (imports, fixture mode, provider registry).
- **`finforge doctor`** - deep watchdog (DB integrity, cron freshness, broker config,
  judge auth); exits non-zero when unhealthy. Runs in the daily cron (ADR-0028).
- **`finforge trace <id>`** - walk one recommendation's provenance.

## Build-out plan status (A-E, G done; F pending)

- **Phase C (done, ADR-0031)** added `store/queries/temporal.py` (`facts_as_of`,
  `universe_as_of`) as a new public entry point into the `Store` subgraph above — same
  box, new query surface, no new package (the import-linter "store has no internal deps"
  contract is satisfied by extending `store` in place).
- **Phase D (done, ADR-0033)** added new nodes to `EXT` (options surface via `tradier`'s
  new `OptionsChain` fact, `holdings_13f`, `earnings_transcripts`) feeding `Facts` exactly
  like every other provider does (23 total). Market-microstructure/Level-2 depth remains a
  deliberately deferred gap — tied specifically to feeding Phase F's execution model, so
  it is scoped there instead of built speculatively ahead of that model's actual field
  requirements.
- **Phase E (done, ADR-0034)** added a new `options_positioning` `route` value running
  through the same `Gen`/`Loop` boxes alongside `catalyst_discovery` — its own new
  discovery/placement surface (`finforge_orchestration.options_positioning`, since there
  is no catalyst analogue to match against), but the same `Learn`/`FDR` machinery
  completely unchanged (confirmed generic over any `structure_features` in practice, not
  just in theory).
- **Phase F (pending)** adds an execution-realism stage between `Gate` and `Place` in the
  `Loop` subgraph — slippage/capacity/adverse-selection modeling before an order is
  placed.
- **Phase G (done, ADR-0036)** is deliberately **not drawn into the diagram above** — same
  precedent as Phase C's `capacity_tagging` (also absent from the diagram): it is an
  observational reporting surface, not a stage in the `Gen`/`Loop` pipeline. It reads
  `Facts` directly (`finforge_orchestration.factor_exposure_tagging` /
  `factor_backtest`, mirroring `capacity_tagging.py`'s pure/wiring split) and writes to two
  new, otherwise-disconnected surfaces: `view factor-tilt` (current point-in-time snapshot)
  and the dedicated `factor-backtest` command (long-horizon Sharpe/t-stat walk-forward).
  No placement wiring exists yet — the factor sleeve does not connect to `Gate`, `Place`,
  or `ALP` in this diagram, and ADR-0036 names that connection as a deliberately deferred
  follow-up, not an oversight.
