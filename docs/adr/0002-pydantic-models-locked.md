# 0002 — Pydantic v2 models for all I/O

- **Status:** Accepted
- **Date:** 2026-05-15
- **Decider(s):** tech-lead, sr-architect

## Context

The defining property of finforge is "every claim is measurable, every recommendation has a provenance chain". This requires that every data crossing a system boundary (provider → store, store → scorer, scorer → agent, agent → view) is typed at runtime, not just at lint time.

Three options for runtime typing:

1. Pydantic v2 — runtime validation, JSON-Schema, mypy plugin, ecosystem.
2. attrs + cattrs — lightweight but ecosystem support thinner.
3. dataclasses + manual validation — minimal runtime cost but every boundary needs a hand-rolled validator.

The agents emit structured outputs that must be parseable. The store reads/writes typed rows. The CLI accepts typed inputs. LLM responses need typed parsing (via `instructor`, which is Pydantic-native).

## Decision

**All I/O, all DB rows, all agent state use Pydantic v2 models.** No untyped dicts crossing module boundaries. `instructor` for LLM-typed I/O. mypy plugin enabled.

## Options considered

1. **Pydantic v2 (selected).** Runtime + static typing, instructor compatibility, mypy plugin, JSON-Schema export for free.
2. **attrs + cattrs.** Faster, lighter — but loses the LangChain/LangGraph/instructor ecosystem alignment.
3. **dataclasses + manual validators.** Fewer deps, but every boundary becomes hand-rolled. Doesn't justify itself.

## Consequences

- Positive:
  - Single typing approach throughout the codebase.
  - LLM I/O via instructor is essentially free.
  - mypy --strict catches missing fields at static-analysis time; Pydantic catches at runtime.
- Negative:
  - Pydantic adds ~10ms model construction overhead per object — irrelevant at our scale.
  - Pydantic v2's strict mode has subtle differences from v1; team training needed.
- Neutral:
  - `model_dump_json()` becomes the canonical serialization everywhere.

## Follow-ups

- Story FF-0001: implement first models in `core/`.
- ADR-0003: Evidence store schema (will use Pydantic-derived schemas).

## References

- Pydantic v2: https://docs.pydantic.dev/latest/
- instructor: https://python.useinstructor.com/
