# teach-compose-v2 — Stage 5b done (long-lesson contracts · long-session generator)

> 2026-10-23 · Agent sections: `-stage-5b-{c5b,d5b}.md`

## Exit gate (orchestrator re-ran)
- `make contracts-check` OK (after applying c5b's R1 patch: `PendingReason.IR_FIELD_UNGROUNDED` in process-ir schema, enums, pins, Portal copy).
- pytest (PG 5434, private template, dropped by exact name) `test_process_ir_*.py`, `test_teach_skill_loop_schema.py`, `test_teach_compose_long_session.py` → 651 passed; ui-v2 vitest 1230 passed.

## Scope
| T | Status | Evidence |
|---|---|---|
| T-29 | ✅ | LessonState (D-32, `letter_high_water`), LoopView resume/pending_route/pending_unlock, IrEdit grounding, enums + 7 metrics D-33…D-36, `refs.py` resolver (240 tests) |
| T-30 | ✅ | deterministic long-session generator (47 lessons, 50–148 turns, 8 perturbation kinds, integrity expectations), 25 tests, independent author D |

## Carry into Stage 6
- Shapes for T-18/T-20/T-21/T-31/T-32/T-33: see `-stage-5b-c5b.md` (AD-C5B-1…8).
- Student correction turns are generated at run time (not in L) — report-only (d5b AD).
