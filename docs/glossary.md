# Glossary

Hand-maintained. Split into the per-ticker evidence spine (original vocabulary) and the
autonomous machine built on top of it (ADR-0021 onward) - read both, the machine is what
runs day to day.

## Evidence spine

| Term | Definition |
|---|---|
| **Fact** | A typed, time-stamped observation from one provider. Idempotent (content_hash). |
| **CrossCheck** | Two facts compared on a named metric; records agreement + delta. |
| **CriterionScore** | One of 12 scores in a ScorecardRun, with score, confidence, evidence fact IDs, and rationale. |
| **ScorecardRun** | A complete 12-criterion evaluation of one ticker at one moment. |
| **Recommendation** | The typed output of a scorecard run: decision (BUY/HOLD/etc.), target_size_pct, rationale, links to ScorecardRun + RuleChecks. |
| **RuleCheck** | A typed predicate evaluation against state + proposed action; records pass/fail/severity. |
| **Provenance chain** | rec → scorecard_run → criterion → fact → source. Walked by `finforge trace`. |
| **Fixture mode** | `FINFORGE_FIXTURE_MODE=1`. Providers + LLM use captured fixture data instead of live calls. |
| **Idempotent write** | `write_fact(...)` returns `outcome="skipped_duplicate"` on re-write of the same content_hash. |
| **Regime tag** | Macro-environment label (`risk_on` / `neutral` / `risk_off` / `unknown`) computed from FRED metrics. |
| **Behavioral flag** | A pattern detector's output (advisory by default), referencing `lessons-learned.md` L-NNN ids. |
| **Wash sale** | IRS Section 1091: loss-realizing sell within ±30 days of a same-security buy. Disallowed. |
| **HIFO / LIFO / FIFO / SpecID** | Lot selection methods. finforge defaults to HIFO when no market price; tax-aware ranking when supplied. |

## The autonomous machine

| Term | Definition |
|---|---|
| **Hypothesis** | A structured, parameterized trade strategy the generator proposes: an edge_source, catalyst gates, structure_features. Compiled before it can place anything. |
| **CompiledStrategy** | A `Hypothesis` compiled into a placement-ready spec (tracks, gates, sizing) that `autopilot` can act on. |
| **Structure feature** | The unit the meta-learner scores: tags like `floor_gated`, `insider_confirmed`, `catalyst:pdufa`, `mechanical`, `strategy:<name>`. |
| **hypothesis_id** | Stamped onto an `order_outcome` at placement, linking the trade back to the structure it tested. The seam that lets the machine learn from its own trades. |
| **Structure edge** | The learned posterior win-rate for a structure feature, via Bayesian shrinkage (`posterior_p = (prior_mean*K + k)/(K + n)`). A *learned* edge, not yet a *verified* one. |
| **FDR confirmation** | Benjamini-Hochberg correction across all structures tested, at `FDR_ALPHA=0.10`. A structure is CONFIRMED only if it survives correction - the guard against declaring luck to be edge. |
| **Decay flag** | Marks a structure whose edge has gone stale (regime shift since inception, falling hit-rate, stale posterior) - a retirement signal. |
| **Evolution / generation** | `evolve_population` breeds single-axis mutations from FDR-confirmed BASE structures (`origin=mutation`, `parent_id`, `generation+1`); one generation per pass. |
| **The shelf** | `view shelf` - the machine's strongest claim: FDR-confirmed structures ranked by learned posterior, plus any real-money promotions. The payoff view. |
| **Promotion** | A `promotions` row recorded only when a structure clears all four promotion gates (FDR-confirmed, MC go-live gate, kill switch armed, typed confirmation phrase). Places no order by itself. |
| **Live broker gates** | Three more independent locks enforced at construction of the real-money broker: `FINFORGE_LIVE_MONEY=1`, a promotion row, and the kill switch armed again. Seven gates total across promotion + construction. Nothing autonomous calls this path. |
| **Kill switch** | The autotrade enable/disable flag in the store. Never auto-armed; a human arms it explicitly to let paper (or, separately, live) placement proceed. |
| **Monte-Carlo go-live gate** | `passes_go_live_gate` - simulated EV > 0 and ruin <= 5% under a P-haircut stress test, required before a cohort is deployable. |
| **Judge** | The `claude -p` headless LLM client (ADR-0015) that fills qualitative scorecard criteria and, via the proposer, drafts new hypotheses. |
| **doctor** | `finforge doctor` - the deep watchdog: DB integrity, cron freshness, broker config, judge auth. Exits non-zero when unhealthy. |
