# 0005 — POC orchestration uses a hand-rolled sequential graph; LangGraph is MVP-deferred

- **Status:** Accepted (revisit at MVP Sprint 12)
- **Date:** 2026-05-15
- **Decider(s):** tech-lead, sr-architect

## Context

The plan locks LangGraph as the orchestration layer for typed state machines. The POC needed a working spine in 4 sprints; LangGraph adds a meaningful dependency footprint (langchain-core, langchain-anthropic transitively, etc.) and a steeper API to learn before the node interface stabilizes.

POC Sprint 4 needed only sequential execution: ingest → cross-check → score → fundamentals → compose. No branching, no debate, no checkpoint replay yet.

## Decision

**POC ships a hand-rolled `POCGraph` class** in `packages/orchestration/graphs/poc.py` that calls each node sequentially over a typed `OrchestrationState`. The node interface (input: state snapshot, output: typed result) is identical to what LangGraph nodes use, so the swap-in is mechanical when branching becomes necessary.

**MVP Sprint 11–12** introduces LangGraph for the bull/bear debate state machine, where branching and checkpointing earn their dependency cost. The POC sequential graph remains for simple flows.

## Options considered

1. **LangGraph from day one (rejected).** Premature dependency. Branching not needed in POC.
2. **Hand-rolled sequential POC (selected).** Satisfies POC. Defers LangGraph to where it shines.
3. **asyncio + custom executor.** Even more bespoke. Doesn't reduce future-LangGraph migration cost.

## Consequences

- Positive:
  - POC ships smaller, faster, with fewer transitive deps.
  - Node interface is locked early; LangGraph swap is contained.
- Negative:
  - Two orchestration patterns coexist briefly (sequential POC + LangGraph MVP).
  - We pay a small migration tax at MVP Sprint 12. Mitigated: tests catch interface drift.

## Follow-ups

- ADR-XXXX (MVP Sprint 12): LangGraph adoption decision, dependency justification.
- Story FF-0053 wires bull/bear debate via LangGraph.
