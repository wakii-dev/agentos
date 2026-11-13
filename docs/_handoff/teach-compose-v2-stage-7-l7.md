# teach-compose-v2 — Stage 7 · T-19 (agent l7): the skill loop

> Spec `docs/specs/teach-compose-v2.html`: R-17…R-21, R-29…R-32, D-21, D-22, D-24, D-25, D-29,
> D-33…D-35, and the stage-6 carry-overs addressed to T-19.
> Worktree `tmp/wt-golden`. Nothing committed or staged. No kind.

## Files

| File | Change | LOC |
|---|---|---|
| `process_ir/skill_loop.py` | **new**. Doors (D-29): `view`, `next`, `test`, `lock`, `unlock`, `remove`, `apply_edits`, plus thin `correct`, `confirm_unlock`, `add`. Also `follow_up` copy, phase/cursor rules, upstream propagation, the one commit path | 453 |
| `process_ir/skill_test.py` | **new, outside FILES TO WRITE (AD-L7-1)**. The skill-test bench (R-18/R-19, digests D-22) | 192 |
| `process_ir/skill_correct.py` | **new, outside FILES TO WRITE (AD-L7-1)**. The model-calling doors: correct, confirm_unlock, add | 217 |
| `process_ir/ir_edit.py` | **new**. Typed IrEdit: `make`, `review_edit`, `diff`, `apply`, `commit`, `next_seq`, `next_letter`, review helpers | 305 |
| `process_ir/verbalize.py` | **new**. Deterministic explanation (D-24) + default names | 209 |
| `process_ir/clarify.py` | `assert_only_target_changed(..., keep_locked=False)`. v3 branch of `reextract(..., context=AssembledContext)`: only the selected turns go out, `evidence.turn` enum = `ctx.turn_ids`, `ExtractionRun(context_kind=ctx.kind)` gates the whole request, and an index past the end means a new element. The v2 path is unchanged. | 463 → 488 |
| `services/tests/test_process_ir_{skill_loop,ir_edit,verbalize}.py` | **new** | 14 / 16 / 16 tests |
| `services/tests/test_process_ir_clarify.py` | +2 v3 tests | 18 tests |

AD-L7-1 follows the precedent of AD-W6-1. The loop came to about 830 LOC against the 500 budget. It is split by responsibility: the test bench is pure, the correction doors call the model, and the doors and commit path form the third part. Every D-29 name stays on `skill_loop`. **Orchestrator: please accept, or tell me where to merge.**

## Placement and canonical paths (§13.1)

The loop maps to three harness components: Orchestration, Validation and Governance (+ Context for corrections). Nothing below re-implements an existing path:

- **One compiler.** `derive_ir` → `source_frames` → `compile_ir`, the same chain exam and compose use.
- **One executor path.** `trial_runner._run_contract_trial`, as in dryrun and explain.
- **Reasons.** `explain.attach_row_ids` / `row_input` / `explain_step` / `explain_rows`, fed the same frames and `run_clock` (e6 Q1).
- **Digests.** `lesson_state.element_digest` and `exam.ir_digest`.
- **Lock rule.** `lesson_state.assert_locked_untouched`, called inside `ir_edit.apply`.
- **Persistence.** Every IR change goes through ONE `compose.compose_from_ir` + `compose.persist` (`mutate_draft`, `expect_version`). Loop-only changes go through `lesson_state.save`.
- **Corrections.** `context.assemble` → `clarify.reextract` (gateway, `json_schema_output`) → `clarify.apply_patch` (T-5 on the target only) → `field_grounding.ground_edit`.
- **Wiring.** `wiring_checks.order_steps` re-orders steps after `set_inputs`.
- **Expression wording.** `explain_copy.expr_text` / `cond_text`, so the card and the reasons share one copy owner.

## Contracts (for T-22 / T-23 / T-24)

```python
skill_loop.view(session, *, exam_result=None) -> LoopView          # validated vs TeachSkillLoop (test)
skill_loop.next(session, *, tenant_id, locale="vi", actor="")      # plan→skills (D-34 audit+demote, letters, cursor) | skip past a locked cursor
skill_loop.test(session, element_id, *, tenant_id, actor="")       # loop-only save of last_test
skill_loop.lock(session, element_id, *, test_digest, expect_version, actor, tenant_id, confirm_no_effect=False)
skill_loop.unlock(session, element_id, *, expect_version, actor, tenant_id)
skill_loop.correct(session, element_id, text, *, tenant_id, actor, llm=None, message_id=None, route=None)
skill_loop.confirm_unlock(session, *, tenant_id, expect_version, actor, llm=None)   # pending_unlock → unlock + that turn's correction
skill_loop.add(session, text, *, tenant_id, actor, llm=None, message_id=None)        # "Thêm bước …" (skill_add context)
skill_loop.remove(session, element_id, *, expect_version, actor, tenant_id)
skill_loop.apply_edits(session, edits, *, tenant_id, expect_version, actor, action, authorized=False, loop_update=None)
skill_loop.follow_up(loop_view, element_id) -> str | None          # unlock question / split offer (platform copy)
skill_test.run_tests(ir, samples, run_clock) -> {element_id: SkillRun}   # .view() = TeachSkillLoopSkillTest
ir_edit.apply(ir, edit, *, authorized=False, order=True) · ir_edit.commit(state, edits, *, authorized=False)
```

### Refusals

- `SkillLoopError.code`:
  - `SKILL_TEST_STALE`, `SKILL_LOCKED`, `SKILL_NOT_LOCKABLE`, `SKILL_IN_USE`, `NO_PENDING_UNLOCK` → 409;
  - `SKILL_NOT_FOUND` → 404;
  - `SKILL_ADD_EMPTY` → 422;
  - `DRY_RUN_CLOCK_MISSING` → 409.
- `lesson_state.LockedElementTouched` → 409 `SKILL_LOCKED`.
- `ir_edit.IrEditStale` / `IrEditInvalid` → 409.
- `context.ContextBudgetExceeded` → its `.question`, with no model call.
- `clarify.ClarifyError` `TURNS_DRIFT` / `ANSWER_EMPTY`.
- **Two stale shapes:** `compose.persist` raises `AppException('WORKFLOW_CONTRACT_INVALID')` with `errors[0].code == "DRAFT_VERSION_STALE"`. `lesson_state.save` raises a raw `DraftStaleError`. Both map to 409 + hydrate.

## Decisions (AD-L7-*)

- **AD-L7-1.** Split into `skill_test.py` and `skill_correct.py` (see Files above).
- **AD-L7-2 — `testing` is derived, not stored.**
  - `review.state` stores only `proposed` or `locked` (+ `stale_reason`). A skill is `testing` when `loop.skills[id].last_test.test_digest` equals the current test digest.
  - So a test run writes the loop only (D-32 "kết quả kiểm tra ⇒ lesson_state.save"), and an edit makes the state fall back to `proposed` with no extra write.
- **AD-L7-3 — test digest.** `test_digest = sha256([element_digest(LESSON element), [grid of each plain input frame], run_clock])`.
  - `run_clock` = `process_ir.dry_run_clock`. If it is missing ⇒ `DRY_RUN_CLOCK_MISSING`; there is no fallback, so the digest stays stable.
  - Upstream propagation recomputes every locked skill's test digest after a content edit. A changed digest ⇒ an `invalidate` edit (`upstream_change`, `stale_reason: upstream_changed`). It cascades because the frames move.
- **AD-L7-4 — lock / unlock / invalidate provenance.**
  - `lock` / `unlock` need `authorized=True`: the door holds the person's act (a click, the `pending_unlock` confirmation, or a wiring confirmation).
  - They carry source `teacher_turn` with `turn: null`. `IrEditSource` has no "click" value (AD-S6-3).
  - The authorised review change of the target is exempt from `lesson_state`'s model-review rule. Everything else still goes through `assert_locked_untouched`, so the target digest cannot change and other locked skills stay byte-for-byte.
  - `invalidate` must come from a non-model source.
  - Review ops may write `/<section>/<i>/review` only.
- **AD-L7-5 — patch anchoring and ordering.**
  - Patch paths are re-anchored on `element_id`, so `wiring.confirm_edits`' second edit stays valid.
  - The reference check runs on the `order_steps` view of the IR.
  - `commit` re-orders steps once at the end of a batch, after the per-edit digest checks (w6 R2).
- **AD-L7-6 — plan → skills.**
  - `next` runs `field_grounding.audit(stage=plan_exit)` + `demote`. Each demoted element becomes one `replace_element` edit with source `tim_proposal`: the value came from the plan extraction, and the gate reverted it.
  - So T-22 does not need its own plan-exit audit.
- **AD-L7-7 — corrections.**
  - **Context kind.** A clean/aggregate step uses `rule_correct` (re-extract the Rule IR only). Every other skill uses `skill_correct`.
  - **Turn storage.** The turn is stored redacted in `process_ir.turns` and raw in `source_turns`, in one redaction pass over all turns, as clarify does (TURNS_DRIFT check). It is booked in `turn_index` with `skill_ids=[target]` before the model call.
  - **Platform-owned members.** `letter` / `review` are restored after the model answer.
  - **Cursor.** A correction of a non-cursor skill pushes the cursor onto `focus_stack`. The lock pops it.
  - **Questions.** A bare "giữ" stays ungrounded (g6 R3): there is no bypass, and the question is re-asked.
- **AD-L7-8 — notifications, sources, outputs.**
  - A Notification test is `pass` with an empty table (nothing is sent, D-21).
  - A Source test = `source_row` rows.
  - An Output test = the projection of the upstream test output (`output_row`).
- **AD-L7-9 — removal and letters.**
  - `remove` is refused while the skill is locked (`SKILL_LOCKED`) or another skill or approval reads it (`SKILL_IN_USE`, letters named; "nối lại trước").
  - `add` mints `stp_added_<seq>`, and its letter comes after `letter_high_water` (never reused).
  - `commit` clears cursor, focus, `pending_route` and `pending_unlock` on removal (s6 debt).
- **AD-L7-10 — `view` and the exam.** `view(..., exam_result=)` passes the ExamResult T-22 just graded, because `loop.exam` only stores `{result, ir_digest, at}`. `wiring` is shown when `loop.wiring.pending` exists.

## e6 Q2 — decided at the root

**Rule (implemented, `skill_test.py`): a hidden explanation column may never change a verdict.**

- Each step runs twice through the executor:
  - the **plain** frames give the verdict, row counts and the downstream input (production semantics);
  - the **`__row`** frames give the reasons.
- The reasons are shown only when two conditions hold:
  - (a) explain reconciles with its run;
  - (b) the `__row` run's visible output equals the plain output (the transparency gate).
- Otherwise ⇒ `explain_mismatch`: the table holds the real rows by position, with no reasons, and the skill is not lockable (R-19).
- This covers dedupe-without-keys, joins of more than 3 inputs, and any future op, with no per-op list.

**Root fix for the two known cases (REQUEST R1, patches ready).** As things stand, keyless dedupe is `explain_mismatch`, so a "Bỏ dòng trùng" skill can never be locked.

| Request | File | Change |
|---|---|---|
| R1 | `compile_rules.py` (`_lower_step` dedupe) | Keys `[]` ⇒ the stream's known header, explicit. Whole-row dedupe then never depends on extra columns (lineage, the hidden row), in production too. |
| R1b | `explain.py` (`_rule`) | The replay schema is built from the visible columns, not `__row`. |

- Patches: `scratchpad/l7/R1-compile-rules-keyless-dedupe.patch` and `scratchpad/l7/R1b-explain-visible-schema.patch`. `git apply --check` is not run in the worktree; they were applied with `patch -p1` in a scratch copy only.
- Verified on that copy: `test_process_ir_{compile,explain,exam,compose,wiring,skill_loop}.py` = **330 passed**. The keyless dedupe becomes `pass` with reasons ("dòng 4 bị loại vì trùng (…) với dòng 3").
- The join of more than 3 inputs stays withheld (`explain_fanin._JOIN_ORIGINS` traces 3 origins). This is debt below, for T-18's owner.

## Tests (real numbers; PG 5434, private template `agentos_v2_l7_tmpl`, `-n 0`)

- **New tests:**

  | File | Result |
  |---|---|
  | `test_process_ir_skill_loop.py` | 14 passed |
  | `test_process_ir_ir_edit.py` | 16 passed |
  | `test_process_ir_verbalize.py` | 16 passed |
  | `test_process_ir_clarify.py` | 18 passed (2 new v3) |

- **All `test_process_ir_*.py` + `test_teach_skill_loop_schema.py` + `test_guard_surfaces.py`: 1035 passed, 0 failed** (82 s).
- **Red-when-reverted:** 11 mutations, each applied by a script and then restored. All 11 went **RED**:

  | # | Mutation | Red tests |
  |---|---|---|
  | M1 | stale-digest lock check off | 1 |
  | M2 | `assert_locked_untouched` off (model edit of a locked skill) | 5 |
  | M3 | unlock without a person allowed (model output) | 2 |
  | M4 | upstream propagation off | 1 |
  | M5a | letter-stable check off | 1 |
  | M5b | `letter_high_water` ignored | 2 |
  | M6 | evidence gate bypassed (unsaid value) | 1 |
  | M7 | v3 sends every turn (another skill's turns in the prompt) | 2 |
  | M8 | verdict from the `__row` run | 1 |
  | M9 | lock digest not written in the same state | 1 |
  | M10 | correction of a locked skill calls the model | 1 |
  | M11 | transparency gate off | 1 |

  The v2 cap of ≤ 3 answers stays pinned by the existing `test_fourth_answer_records_the_gap_without_a_model_call`. The new `test_v3_has_no_correction_cap…` covers v3: 4 corrections, then the split offer.
- **Prompt contract:** C's correction prompt contains `[turn 2]` and not B's `[turn 1]` / its words. A locked neighbour appears only as a read-only summary.
- **Real bug found by its test:** `_commit` passed the whole state to `_settle`, which would have crashed on the first IR change in the wiring phase. Fixed; the wiring test covers it.
- **Gates:**
  - `ruff` clean on all my files;
  - `lint-guardrails.sh` 0 BLOCK, with no line on my files;
  - `secret-scan.sh` on my 10 files: CLEAN;
  - grep `llm_service|complete_with_tool|teams_chat_store` in `skill_test.py`, `verbalize.py`, `ir_edit.py` and `skill_loop.py` = 0, plus AST tests for ir_edit and verbalize. The gateway is reached only via clarify in `skill_correct`.
- DBs dropped by exact name: `agentos_v2_l7_tmpl`, `agentos_flip_v2_l7`. Remaining: none.
- Context7: no new library (pandas and jsonschema used as in the sibling modules) — n/a.

## REQUESTS (orchestrator)

- **R1 / R1b** (compile_rules + explain owners): apply the two patches above (e6 Q2 root).
- **R2 (T-22):**
  - **`wiring.confirm`:**
    1. `wiring.confirm_pending(...)`;
    2. `skill_loop.apply_edits(..., authorized=True, loop_update=lambda l: lesson_state.mark_wiring_confirmed(l, digest))` — one save, with propagation;
    3. tested end to end in `test_a_confirmed_wiring_unlocks_rewires_and_reopens_downstream_in_one_save`.
  - **`exam.run`:** persist `loop.exam` with `lesson_state.save`, then return `skill_loop.view(session, exam_result=…)`.
  - **Chat routing:** map `topic_router` routes to `correct(..., route=, message_id=)`. A locked target ⇒ `correct` sets `pending_unlock` itself. "Có" ⇒ `confirm_unlock`.
- **R3 (T-28):** rules §4.3 json_schema caller: `clarify.reextract` v3 branch (via `skill_correct`).
- **R4 (T-23):**
  - SkillView `state` is computed per view (`testing` = matching last_test).
  - `follow_up(view, element_id)` gives Tím's unlock question or split offer (platform copy).

## Debt (orchestrator → ledger)

| Sev | Area | Item |
|---|---|---|
| P2 | runtime | A join of more than 3 inputs cannot be explained (`explain_fanin._JOIN_ORIGINS` has 3). The skill stays `explain_mismatch`, so it is not lockable. Generalise the origin tracking (`__row_<i>` per input). |
| P3 | runtime | `skill_test` / `skill_correct` use private names: `trial_runner._run_contract_trial`, `teach_rule_check._affected`, `clarify._audit`. Promote them with the e6 batch. |
| P3 | runtime | `clarify._v3_body` cuts the turn block off `context.render` by splitting the string. Add a public `render_body` in `context.py`. |
| P3 | runtime | `skill_loop.view` reruns every skill test on every read (two executor runs per step). It is fine for samples; cache by `test_digest` if T-26 shows latency. |
| P3 | runtime | `_commit` validates the loop with `lesson_state.load` (schema + lock digests) but not the writer-only ref checks (`lesson_state._check_refs`). Expose a public `validate_refs`. |
