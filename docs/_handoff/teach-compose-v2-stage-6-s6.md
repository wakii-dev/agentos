# teach-compose-v2 — Stage 6 · T-33 (agent s6) — durable lesson state

> Spec R-28, R-29, R-31, D-22, D-32, D-35 · worktree `tmp/wt-golden` · not committed · no kind.

## Files (exactly the s6 row)

| File | Change |
|---|---|
| `services/runtime/ai/process_ir/lesson_state.py` | **new**, 346 LOC — load/upgrade/record/save of `process_ir.loop`, D-22 digest, D-35 lock rule |
| `services/tests/test_process_ir_lesson_state.py` | **new**, 382 LOC, 27 tests (PG) |

Harness: Context (lesson state = SoT, not the transcript) + Governance (lock rule, CAS).
Template read: `compose.persist` (mutate_draft + expect_version), `assemble.upgrade_ir`,
`validate._validator` (schema loading), `test_process_ir_clarify.py` (PG session fixture).

## API (for T-19 / T-22 / T-34 / T-35)

```python
lesson_state.LOOP_KEY = "loop"; UPGRADED_AT = "1970-01-01T00:00:00Z"
lesson_state.element_digest(element) -> str          # sha256 canonical JSON w/o review, letter (D-22)
lesson_state.locked_ids(ir) -> tuple[str, ...]
lesson_state.locked_touched(before_ir, after_ir, *, source) -> tuple[str, ...]
lesson_state.assert_locked_untouched(before_ir, after_ir, *, source)  # raises LockedElementTouched + metric
lesson_state.MODEL_SOURCES = {teacher_turn, tim_proposal, wiring_llm_confirmed}
lesson_state.initial_loop(ir, *, draft_version) -> loop     # deterministic v2 upgrade
lesson_state.load(session) -> loop                          # deep copy; upgrade when absent; validated
lesson_state.validate_loop(loop)                            # TeachSkillLoopLessonState (jsonschema)
lesson_state.record_turn(loop, *, turn, message_id, route, skill_ids, at=None) -> loop  # pure
lesson_state.save(session, loop, *, tenant_id, actor, expect_version: int,
                  action="lesson_state", at=None, store=None) -> saved loop
LessonStateInvalid (code LESSON_STATE_INVALID, ValueError) · LockedElementTouched (code LOCKED_ELEMENT_TOUCHED, .element_ids)
```

- `save`: `mutate_draft(..., target="lesson", invalidate_trial=False, expect_version=…)`; patch =
  `{process_ir: {<in-lock process_ir>, loop: new}}`, `changed_fields=()` (IR/patches/turns copied
  from the in-lock blob). `resume = {updated_at: at|now, updated_by: actor, draft_version: before+1}`.
  `DraftStaleError` propagates (T-22 maps → 409 `DRAFT_VERSION_STALE`). Unchanged content (all but
  `resume`) ⇒ no write, no version bump, returns stored loop. Observes
  `agentos_teach_lesson_state_bytes` (whole `process_ir`, bytes).
- Writer invariants (save only): `turn_index` turns < `len(process_ir.turns)`, unique turns,
  unique non-null message ids; cursor / focus_stack / pending_route / pending_unlock name existing
  skills. Load and save: schema + every locked skill has `loop.skills[id]` whose digest == current
  element digest (drift ⇒ `LockedElementTouched`, missing ⇒ `LessonStateInvalid`).
- Lock rule: a skill locked in `before` that `after` removes or whose digest changes ⇒ rejected (any
  source); a model source may not change its `review` either. Unlock = review-only edit (digest
  unchanged) from a non-model source; the next edit may then change it (D-35 "two seqs").

## Decisions

- **AD-S6-1** Digest + lock rule live here (the module that stores the lock digest), as pure
  functions; T-19 `ir_edit.apply` must call `assert_locked_untouched` (one rule, not two).
- **AD-S6-2** Upgrade uses fixed `UPGRADED_AT` (determinism; first save stamps real time).
  `letter_high_water` = max letter of `upgrade_ir(ir)` (c5b R2); locked skills seeded with digest.
- **AD-S6-3** Unlock provenance: `IrEditSource` has no "teacher click" value; the rule only forbids
  model sources from touching review. T-19 decides which source an unlock edit carries.
- **AD-S6-4** No SSE emitted on loop-only save (spec silent); T-22 may emit `draft_updated`.

## Gates (run)

- PG 5434, private template `agentos_v2_s6_tmpl`, `-n 0`: `test_process_ir_lesson_state.py` **27 passed**.
  150-turn state: `process_ir` = 33 361 B, `loop` = 18 669 B (asserted < 256 KiB).
- `test_process_ir_*.py` + `test_teach_skill_loop_schema.py`: **652 passed, 1 failed** —
  `test_process_ir_derive.py::test_every_emitted_question_code_has_a_template` (`ir_field_ungrounded`
  has no template) comes from g6's in-progress `field_grounding.py` (7 hits; 0 in mine) — not s6.
- Red-when-reverted (monkeypatch plugin): lock check off ⇒ 2 red; CAS dropped ⇒ 2 red (sequential +
  threaded); idempotency off ⇒ 2 red; model-review rule off ⇒ 1 red; writer refs off ⇒ 3 red.
- grep `llm_service|complete_with_tool|teams_chat_store` in lesson_state.py = 0; AST gate test: no
  gateway/chat-store/psycopg import, no `.update/.merge/.execute/locked_session` calls.
- ruff clean; `lint-guardrails.sh` rc 0, no BLOCK; `secret-scan.sh` on both files CLEAN.
- DBs dropped by exact name: `agentos_v2_s6_tmpl`, `agentos_flip_v2_s6`. Context7: no new library
  (jsonschema/referencing used as in `validate.py`) — n/a.

## REQUESTS

- **R1 (T-19)**: `ir_edit.apply` calls `lesson_state.assert_locked_untouched(before_ir, after_ir,
  source=edit.source)` and, on lock, writes `loop.skills[id].element_digest =
  lesson_state.element_digest(el)` in the same `compose.persist` mutation (IR + loop together), or
  `load` will refuse the session (missing bookkeeping).
- **R2 (T-19/compose)**: `compose.persist`/`propose_v2` must carry `process_ir.loop` forward when
  rewriting `process_ir` (today `propose_v2` builds `new_state` without it — fine for plan phase,
  but a re-propose after lessons started would drop the loop).
- **R3 (orchestrator)**: g6's `ir_field_ungrounded` needs a question template (derive test).

## Debt

- P3: `save` validates `turn_index` / refs only on write; a stored loop naming a since-removed skill
  in `cursor` stays loadable — T-19 must clear cursor/focus on remove.
