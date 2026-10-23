# teach-compose-v2 — Stage 7 · T-34 (agent r7) — topic router (R-33, D-36)

> Worktree `tmp/wt-golden`, branch `feat/v3-teach-compose-golden`. Not committed. No kind.

## Files (exactly the r7 row)

| File | Change | LOC |
|---|---|---|
| `services/runtime/ai/process_ir/topic_router.py` | **new** | 437 |
| `services/tests/test_process_ir_topic_router.py` | **new**, 65 tests (32-sentence table + flow + PG) | 425 |

Harness: Context (each turn goes to one skill; the context assembler and the grounding gate read
`turn_index`) + Governance (the classifier only proposes; unlocking is left to a person) +
Observability (`agentos_teach_route_total`).

Templates I read: `wiring.py` (refs + `fallback_assign`: `context.assemble` → `redact_parts` →
`defended_prompt` → `complete_with_tool(json_schema_output=True)` → validated against the sent
schema), `lesson_state.py` (`record_turn`, `save`, `validate_loop`), `context.py`,
`field_grounding.allowed_turns`, and the `test_process_ir_{wiring,lesson_state}.py` fixtures.

## API (for T-22 / T-23 / T-19)

```python
topic_router.route(ir, loop, turns, *, turn, message_id, samples=(), at=None) -> RouteDecision   # pure, no model
topic_router.classify(ir, loop, turns, *, turn, samples=(), tenant_id, llm=None) -> element_id | "new" | "general" | None
topic_router.propose(ir, loop, *, turn, choice, candidates=()) -> RouteDecision                  # pure
topic_router.confirm_route(ir, loop, turns, *, turn, choice: element_id | None) -> RouteDecision # pure, button path
topic_router.release(loop, element_id) -> loop               # call when a skill is locked: pops the focus
topic_router.route_session(session, *, turn, message_id, tenant_id, actor, expect_version,
                           llm=None, store=None, at=None) -> RouteDecision   # load → book → SAVE → classify → propose → SAVE
RouteDecision(route: RouteKind, skill_ids, loop, needs_classifier, candidates, ask, unlock, answered, columns)
ask = {code: route_which|route_name|route_new|route_confirm|unlock, text (vi), options: [letter]}
RouteError(ValueError)   # a caller bug: turn not stored, turn not booked before classify, no pending route
```

- **Order of the rules:**
  1. A pending route that gets a whole-turn answer: "đúng/ừ/vâng/ok…" confirms it, "không/sai…"
     rejects it, a lone letter, name or id chooses that skill. The answer turn itself is booked
     `general`.
  2. Plan phase ⇒ `cursor`, no skill.
  3. `refs.resolve` finds an ambiguous name or letter ⇒ `ambiguous`, with buttons.
  4. Two or more skills ⇒ `wiring.parse` reads it ⇒ `wiring`; otherwise `ambiguous`, with buttons.
  5. Exactly one skill ⇒ `explicit` (the focus moves to it).
  6. "quay lại" with a non-empty stack ⇒ pop the stack, `cursor`.
  7. The turn names a column owned only by another skill ⇒ booked `ambiguous` + `needs_classifier`.
  8. A cursor exists ⇒ `cursor`.
  9. No cursor: a question ⇒ `general`, anything else ⇒ `ambiguous`, ask the step name.
- **Locked target** (an explicit reference, the cursor, or a confirmed choice) and the turn is not
  a question ⇒ `pending_unlock {element_id, turn}` + `ask.code="unlock"`. The edit itself waits;
  T-19/T-22 apply it only after a person confirms.
- **Focus:** switching pushes the old cursor. Naming a skill that is already on the stack
  truncates the stack back to it, so the stack stays bounded. `release` pops the stack after a lock.
- **Metric:** `record_route` counts the final route once per turn. A turn still waiting for the
  classifier is counted when it is resolved (`classifier_confirmed`, `ambiguous` or `general`).

## Decisions (AD-R7-*)

- **AD-R7-1:** While the classifier runs, the turn is booked `ambiguous` with `skill_ids: []`.
  `RouteKind` has no "pending" value, and `ambiguous` already means "context for no skill" to
  both `context.py` and `field_grounding.py`. On confirmation the same entry is rebooked
  (`classifier_confirmed`, `[id]`). `record_turn` forbids double booking, so the rebook is done here.
- **AD-R7-2:** The classifier runs with `target=None`. Every skill reaches it as a deterministic
  O1 summary (AD-K6-2). Only the current turn is required (budget 1 500 / output 64). The enum is
  `letters ∪ {cursor (only when there is a cursor), new, general}`.
- **AD-R7-3:** Any letter the classifier gives, including the cursor, becomes a proposal that
  needs confirmation. `general` is booked directly, because it applies nothing. `new` and failures
  (invalid answer, budget exceeded) stay `ambiguous` with a question. Nothing falls back silently.
- **AD-R7-4:** Question vs correction is a closed deterministic test: a `?`, or a last folded word
  in {không, chưa, nhỉ, sao, gì, nào}. Erring on the side of a "correction" only triggers an
  unlock question, which is safe for R-34(a).
- **AD-R7-5:** Column ownership is computed per skill: a skill owns what it reads and what it
  yields (`validate.stream_columns`). An output also owns its own `columns`; a notification owns
  none. A column is foreign when the cursor does not own it. Candidates = the cursor (if it owns a
  named column) + the owners.
- **AD-R7-6:** A question in the skills phase with a cursor and no reference stays `cursor`, so
  the skill being taught keeps the context its explanation needs. `general` = a question with no
  cursor, or the classifier's answer.
- **AD-R7-7:** A new turn arriving while `pending_route` is set and not answering it drops the
  proposal. The earlier turn stays `ambiguous` and nothing is applied.
- **AD-R7-8:** Plan phase: `cursor` + `[]` (g6 R2, so plan evidence still counts at `plan_exit`).

## Gates (run)

- PG 5434, private template `agentos_v2_r7_tmpl`, `-n 0`:
  - `test_process_ir_topic_router.py`: **65 passed**. The table holds 32 sentences covering
    letter / name / id / no reference / another skill's column / two references / locked skill /
    quoted value letter. The table test asserts `len(skill_ids) ≤ 1` outside wiring, and that
    the IR is unchanged.
  - All `test_process_ir_*.py` + `test_teach_skill_loop_schema.py`: **974 passed, 0 failed**.
- Red-when-reverted (each mutation was restored and the file diff-checked):

  | Mutation | Red tests |
  |---|---|
  | Classifier applies without confirmation | 4 |
  | Unlock ask removed | 3 |
  | Focus push removed | 4 |
  | Plan-phase rule removed | 1 |
  | Foreign-column rule removed | 26 |
  | "Booked before classify" check removed | 1 |
  | Model called before the booking is saved (PG) | 1 |

- PG test: the LLM double reads the stored row during the call. The entry is already there
  (`ambiguous`, `[]`), and `process_ir.ir` is byte-equal after the call.
- `ruff`: clean. `lint-guardrails.sh` (whole repo): PASSED WITH WARNINGS, 0 BLOCK.
  `secret-scan.sh` on both files: CLEAN.
- DBs dropped by exact name: `agentos_flip_v2_r7`, `agentos_v2_r7_tmpl`. None remain.
- Context7: no new library. `jsonschema` is used as in `wiring.py`, so this is n/a.

## REQUESTS

- **T-22:** Route each v3 chat turn with `route_session` **after** the turn is appended to
  `process_ir.turns`, and before any extraction or clarify call. The door also has to:
  - map `ask` to Tím's reply;
  - expose `confirm_route` as the TeachRouteConfirm button, through `lesson_state.save`;
  - on `pending_unlock` confirmation, do unlock + apply via `ir_edit` (T-19), as two seqs.
- **T-19:** After a lock, call `topic_router.release(loop, element_id)` in the same save.
- **T-23:** The `ask.options` letters are the button set. The `route_confirm` text names the
  letter and the name.
- **T-28:** Add `process_ir/topic_router.py` to the rules §4.3 `json_schema_output=True` callers.

## Debt

- P3: `QUESTION_ENDINGS`, `YES`/`NO` and `BACK_PHRASES` are closed vocabularies. Widen them only
  from the T-26 route metrics (counts per route and the share of on-target topic switches).
- P3: `classify` imports `extract.redact_parts` and `injection_defense` lazily, the same way
  `wiring.fallback_assign` does. This is the second copy of the "assembled context → one
  json_schema call" boilerplate (DRY ≥ 2). Extract a shared helper, e.g. `context.call_json`,
  in a later batch.
