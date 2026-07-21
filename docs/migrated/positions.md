# Positions (placeholder — to be replaced by CopilotFin import)

This file is a **placeholder** for the source-of-truth positions doc from CopilotFin's `investments/positions.md`. The Portfolio Architect persona is responsible for importing the real document during Phase 0 deliverable 0.12.

## Migration target schema

When imported, each Active Spec, Planned Entry, and Watchlist item maps to typed records:

### Active position

```python
class Position(BaseModel):
    ticker: str
    name: str
    thesis: str  # full text
    invalidation: str  # written falsification criterion
    entry_date: date
    cost_basis: Decimal
    target_size_pct: float  # of NAV
    current_size_pct: float
    catalysts: list[Catalyst]
    re_entry_triggers: list[ReEntryTrigger] | None
    behavioral_notes: list[str]
    last_review_date: date
```

### Re-entry trigger (typed threshold)

```python
class ReEntryTrigger(BaseModel):
    ticker: str
    condition_type: Literal["price_below", "price_above", "rsi_below", "iv_percentile_above", "catalyst_within_days", "fundamental_metric"]
    threshold: float
    metric_name: str | None  # e.g., "PE_ratio" if condition_type is "fundamental_metric"
    expires_at: date | None
    notes: str
```

### Watchlist catalyst

```python
class Catalyst(BaseModel):
    catalyst_id: str
    ticker: str
    catalyst_type: Literal["earnings", "pdufa", "trial_readout", "ana_day", "investor_day", "fda_advcom", "ftc_decision", "other"]
    expected_date: date | None
    confirmed_date: date | None
    binary: bool
    expected_magnitude_pct: float | None  # historical move size
    countdown_alerts_at: list[int]  # days before — e.g., [30, 14, 7, 3, 1]
    notes: str
```

## Active positions (placeholder list — populate from CopilotFin import)

| Ticker | Status | Thesis (1-line) | Invalidation (1-line) | Next catalyst |
|---|---|---|---|---|
| MNKD | Active | Inhaled-insulin TAM expansion + Tyvaso DPI royalty | PDUFA negative AND Tyvaso DPI growth stalls | PDUFA May 29, 2026 |
| _(import from CopilotFin)_ | | | | |

## Planned entries (placeholder)

| Ticker | Trigger condition | Target size % | Notes |
|---|---|---|---|
| _(import from CopilotFin)_ | | | |

## Watchlist (placeholder)

_(import from CopilotFin)_
