# Lessons learned (placeholder — to be replaced by CopilotFin import)

This file is a **placeholder** for the source-of-truth lessons-learned doc from CopilotFin's `investments/lessons-learned.md`. The Portfolio Architect persona is responsible for importing the real document during Phase 0 deliverable 0.12.

The lessons below are the operating priors that inform agent prompts and behavioral detection until the real doc is imported.

## Pattern library (categories)

Each lesson is a recorded failure mode + the corrective process change. Phase 3 makes this queryable from agents (RAG over lesson embeddings).

### L-001 — Anchoring on entry price

**Pattern:** Refusing to sell below basis even when thesis is invalidated.
**Detection:** `behavior/anchoring.py` (Phase 3) — flag positions held >N days past written invalidation.
**Correction:** Bear researcher prompt explicitly cites this lesson when arguing for exit.

### L-002 — Loss aversion

**Pattern:** Selling winners early and letting losers run.
**Detection:** `behavior/loss_aversion.py` — flag holding-period asymmetry.
**Correction:** Trader composer checks holding-period stats per closed trade.

### L-003 — Narrative momentum

**Pattern:** Adding to a position as news cycle intensifies, without independent re-evaluation.
**Detection:** `behavior/narrative_momentum.py` — correlate add events with news-keyword spikes.
**Correction:** P1 advisory before any add-on within 7 days of major news event.

### L-004 — Overtrading

**Pattern:** Trade frequency rising without thesis improvement.
**Detection:** `behavior/overtrading.py` — rolling 30-day trade count vs baseline.
**Correction:** Warn at 1.5× baseline; block new buys at 2× until cooling-off ends.

### L-005 — Catalyst window violation

**Pattern:** New entry within 7 days of binary catalyst (PDUFA, trial readout).
**Detection:** Rule R-009.
**Correction:** Block at risk-manager node.

### L-006 — Thesis drift

**Pattern:** Original thesis fails; new thesis quietly substituted to justify holding.
**Detection:** Compare current thesis text to original; flag substantive divergence.
**Correction:** Force explicit "thesis updated" event with old + new + reason logged.

### L-007 — Liquidity surprise

**Pattern:** Position size set without checking ADV; exit takes days, slippage material.
**Detection:** Criterion 9 + position-size check at risk-manager.
**Correction:** Position cap at N% of trailing 30-day ADV.

### L-008 — Concentration drift via appreciation

**Pattern:** Single position grows past concentration cap via gains, not adds.
**Detection:** Rule R-002 — daily check of position weights.
**Correction:** Trim alert at 1.0× cap; force decision at 1.2× cap.

## Migration plan

Once the real `lessons-learned.md` is imported, every existing lesson becomes a `Lesson` record:

```python
class Lesson(BaseModel):
    lesson_id: str  # L-NNN
    pattern_summary: str
    detection_strategy: str
    correction: str
    related_rules: list[str]  # R-NNN ids
    related_criteria: list[int]  # 1-12
    embedding: list[float]  # for RAG, Phase 3
```

Stored in `lessons` table (Phase 3) with sqlite-vec embedding index.
