# teach-compose-v2 — Stage 8 · a8 (T-22: lesson API, v3 version, phase-aware chat, exam gate)

> Spec `docs/specs/teach-compose-v2.html`: R-20…R-23, R-27…R-33; D-29, D-30, D-33, D-35, D-36.
> Worktree `tmp/wt-golden`. **Nothing committed.** Only `contracts/` is staged (needed for
> `contracts-check`, same as s6i). No kind.

## Files

| File | Change | LOC |
|---|---|---|
| `services/api/routes_teach_lesson.py` | **new**. The 9 lesson doors | 293 |
| `services/api/routes_teach.py` | Mounts the lesson router (`router.include_router`) + the `EXAM_REQUIRED` activation gate (`_require_exam`) | 189 → 220 |
| `services/api/_teams_contract.py` | `lesson_exam_required(sess)`, next to `open_rule_questions` | 445 → 471 |
| `services/api/app.py` | **unchanged** (0 LOC). The router is mounted under `routes_teach.router` | 500 |
| `process_ir/version.py` | `COMPOSE_V3`, `is_lesson`. Flag ON ⇒ new session `"v3"`. `v2_propose_for` serves v2 and v3 (the v3 plan phase = `propose_v2`) | 191 |
| `services/runtime/ai/chat_worker_v2.py` | `lesson_turn` (v3 chat turns), `lesson_error` (one refusal → status/code table for the routes and the chat) | 118 → 437 |
| `services/tests/test_teach_lesson_api.py` | **new**. 10 tests, all through the API (TestClient) | 559 |
| `services/tests/test_teach_compose_version.py` | Updated for v3 (+1 test, + v3 params) | 347 |
| `contracts/openapi/agentos-core.yaml` + `contracts/generated/{ts/openapi.ts,python/openapi_models.py}` | 9 lesson paths, `TeachLessonEnvelope`, `TeachLessonError`, 6 body schemas. Regenerated | staged |

## Contract

Every door returns `{ok: true, data: LoopView}`. The LoopView is validated against `teach-skill-loop.schema.json` in every test. There is no `/api` prefix.

**Routes and their implementation:**

| Route | Body | Calls |
|---|---|---|
| `GET /teach/{id}/lesson` | — | `skill_loop.view` |
| `POST …/lesson/next` | `{expect_version}` | version check, then `skill_loop.next` |
| `POST …/skills/{eid}/test` | `{}` | `skill_loop.test` |
| `POST …/skills/{eid}/lock` | `{test_digest, expect_version, confirm_no_effect?}` | `skill_loop.lock` |
| `POST …/skills/{eid}/unlock` | `{expect_version}` | `pending_unlock` on this eid ⇒ `confirm_unlock` (unlock + the waiting correction); otherwise `unlock` |
| `POST …/skills/{eid}/correct` | `{text}` | `teams_chat` input guard, then `skill_loop.correct` |
| `POST …/lesson/wiring` | `{text\|null}` | `wiring.propose_plan` → `set_wiring_pending` → `lesson_state.save`. Nothing is applied |
| `POST …/lesson/wiring/confirm` | `{proposal_digest, expect_version}` | `confirm_pending` → `apply_edits(authorized, loop_update=mark_wiring_confirmed)` in one save. If no skill re-opened, the phase becomes `exam` (a second, loop-only save) |
| `POST …/lesson/exam` | `{expected_upload_id: ^up_[0-9a-f]{16}$, keys[]}` | details below |

**Exam door:**
- Reads `UPLOAD_DIR/<caller>/<upload_id>/<file>` through `csv_io`. Only the caller's own upload is read; ≤ 10 MB.
- Runs `field_grounding.exam_grounding` (`IR_UNGROUNDED` → 409), then `exam.grade`.
- `loop.exam = {result, ir_digest, at}`. Phase becomes `ready` on pass, otherwise `exam`.
- Returns `view(exam_result=full ExamResult)`.

**Errors:**
- **Lesson error body:** `{"detail": {error, code, message_vi, errors:[{code, detail}], question?, letters?}}`. The p7 FE reader (`detail.code`) and the s7 student (`detail.error`) both read it.
- **404:**
  - `LESSON_NOT_FOUND`: v1/v2 session.
  - `LESSON_NOT_STARTED`: no IR yet.
  - `SKILL_NOT_FOUND`.
  - `EXAM_UPLOAD_NOT_FOUND`.
- **409:**
  - `DRAFT_VERSION_STALE`: either writer's shape.
  - `SKILL_TEST_STALE`, `SKILL_LOCKED` (also covers `LOCKED_ELEMENT_TOUCHED`), `SKILL_NOT_LOCKABLE`, `SKILL_IN_USE`, `WIRING_STALE`.
  - `IR_UNGROUNDED`, `EXAM_DAG_NOT_RUNNABLE`.
- **422:**
  - `CONTEXT_BUDGET_EXCEEDED`, which carries `question`.
  - `WIRING_NOT_CONFIRMABLE`, which carries `letters`.
  - `EXAM_OUTPUT_AMBIGUOUS`, `GUARD_BLOCKED`.
- **Activation:** `POST /teach/{id}/activate` on a v3 session answers 422 `WORKFLOW_CONTRACT_INVALID` with `errors[].code = "EXAM_REQUIRED"` unless `loop.exam.result == "pass"` and `loop.exam.ir_digest == exam.ir_digest(ir)`. This is checked before anything is created. `/v2/setup` activation goes through the same door.

**Chat (`lesson_turn`)** handles a v3 session in phases `skills | wiring | exam | ready`. In the plan phase, and for v1/v2 sessions, it returns `None` and the agentic loop runs as before. Rules, in order:
1. **`pending_unlock` + whole-turn yes** (`topic_router.YES` ∪ {"có", "mở khoá", …}): `confirm_unlock`.
2. **`pending_unlock` + no:** clear the pending unlock and keep the skill locked. Nothing else ever unlocks.
3. **"Bước này không cần." / "Bỏ|Xoá bước X":** `skill_loop.remove`, aimed at the reference or the cursor. A refusal is said back as Tím's reply. There is no model call.
4. **"Thêm bước …" / "Còn thiếu bước …":** `skill_loop.add`.
5. **Everything else:**
   1. The turn is stored redacted and booked by `topic_router.route` before any model call.
   2. While a `pending_route` is waiting, "Bước C" is routed as the bare letter, so it confirms the candidate (p7 R2).
   3. Then exactly one act follows:
      - **classifier needed:** commit the `ambiguous` booking, then `classify` → `propose` → `lesson_state.save`;
      - **wiring:** pending proposal;
      - **answered route:** correct the earlier turn on the confirmed skill;
      - **cursor or explicit, not a question, not navigation-only:** correct this turn (`skill_correct._correct`, one save);
      - **otherwise:** store only. A question is answered with the skill's deterministic `rule_text`.
- Tím's reply is platform copy and goes through `guard_output_reply` (`teams_chat`).
- **Events:** `delta`, `draft_updated`, `done` (`suggested_replies` = "Bước X" chips).
- **Error events** only for `DRAFT_VERSION_STALE`, `SKILL_LOCKED`, `TURNS_DRIFT`, `LESSON_STATE_INVALID`, `IR_EDIT_STALE`. Other named refusals and composer refusals become the reply text.
- `message_id` = the `tcm_…` id of the turn's user row (looked up via `turn_id`).

## REQUESTS (orchestrator)

- **R1 (BLOCKING for the T-22 exit gate): `services/runtime/ai/chat_worker.py` is outside my row.**
  - The 8-line hook in `run_chat_turn` goes inside the existing `try`, after the input guard: `lesson_turn(...)`; if it is not `None`, `yield from` it and return.
  - Patch: `scratchpad/a8/R1-chat-worker-lesson-hook.patch`.
  - **Without it:** 5/10 tests in `test_teach_lesson_api.py` are red (verified: the chat goes to the agentic loop). D-29 assumed that `chat_worker_v2` is already on the chat path; it is reached only through the `build_team` tool.
  - **With it applied** (I applied it temporarily, ran the tests, then restored the file byte-for-byte): 10/10 green plus 1274 related tests green.
  - `chat_worker.py` goes from 450 to 458 LOC.
- **R2 (r7 / topic_router):** `_pending_answer` does not take "Bước C" (`refs.resolve_token("Bước C") == ()`). I normalise it in `chat_worker_v2._routing_text` as an interim. The root fix is for `_pending_answer` to accept "bước <ref>", after which `_routing_text` can be removed.
- **R3 (l7 / skill_loop.remove):** removing the only reader of a skill leaves its producer orphaned. `compose` then refuses (`COMPOSE_V2_NOT_RUNNABLE`), so a dead-end chain such as "source → output" cannot be removed at all: the source is `SKILL_IN_USE` and the output orphans it. The fix needs a decision: remove the producer chain together, or allow orphans in the lesson phases and check them at wiring.
- **R4 (T-25 / Playwright):** the p7 FE uploads the expected file via `/v2/setup/uploads`; the s7 student uses `/uploads`. Both write `UPLOAD_DIR/<user>/<id>`, so either works. Only the API pod's local folder is read (see debt).
- **R5 (T-28):** rules §4.3 / spec: `compose_version` "v3" (flag ON ⇒ v3); new `/teach/{id}/lesson…` routes in the OpenAPI contract.

## Decisions (AD-A8-*)

- **AD-A8-1:** The lesson router is mounted under `routes_teach.router` (same `/teach` prefix), so `app.py` grows by 0 LOC and `_app_bootstrap.py` is untouched. This uses FastAPI 0.115.2 `APIRouter.include_router` nesting, done before the parent is included (Context7 `/websites/fastapi_tiangolo`).
- **AD-A8-2:** The wiring proposal is always stored as pending (never auto-applied), so the Portal and the student confirm every wiring with one shape. A confirm that re-opens nothing moves the phase to `exam`, so the student's phase machine moves on.
- **AD-A8-3:** One store-and-book path per chat turn. It uses `skill_correct._redact_turn`/`_correct` and `skill_loop._parts`/`_commit`/`_fresh`, private names reused as `skill_correct` itself does (debt below). This keeps the router's booking and focus exactly, instead of `correct()` re-booking the turn.
- **AD-A8-4:** `CONTEXT_BUDGET_EXCEEDED` in chat keeps the turn booked, extracts nothing, and replies with the split question.
- **AD-A8-5:** The exam reads only the caller's own upload folder; the `upload_id` is a strict regex and the path is built from `Path(user).name`. The size cap is 10 MB.
- **AD-A8-6:** `"có"` / `"mở khoá"` count as a confirmation only while Tím's unlock question is pending (`UNLOCK_YES`). They are a closed list.
- **AD-A8-7:** A full `ExamResult` is returned by the exam door only. `GET /lesson` does not repeat it, because the contract `loop.exam` holds `{result, ir_digest, at}` (see debt).
- **AD-A8-8:** Re-proposing a started v3 lesson stays allowed (s6i: the loop is kept). This was not decided at the door: it is an open question for B (below).

## Tests (real numbers; PG 5434, private template `agentos_v2_a8_tmpl`, `-n 0`)

- `test_teach_lesson_api.py`: **10 passed** with R1 applied. Without R1, 5 fail (the chat tests and the exam/digest test).
- What the tests cover:
  - 404 for non-lessons;
  - every door's view validated by the schema;
  - named codes;
  - wiring confirm → exam → `EXAM_REQUIRED` before/after, and after an edit made after the exam;
  - only the caller's own upload is read;
  - chat cursor correction (booked with a `tcm_` message id, no transcript history);
  - in chat: remove (refused / done), locked ⇒ unlock ask, "Có" ⇒ unlock + correction, classifier ⇒ `pending_route` (booked `ambiguous` before the call), "Bước A" ⇒ `classifier_confirmed`;
  - v1/v2/plan phase never take the door;
  - the output guard replaces the reply;
  - OpenAPI ↔ routes cover each other.
- **150-turn prompt contract (R-29/R-30):** 150 chat turns cycle cursor corrections, topic switches to C, questions, trap numbers, another skill's column and "quay lại". The double records every request.
  - Each correction prompt holds only `[turn n]` booked to its skill, plus the current turn, plus the plan turn 0.
  - Turns about C never reach B's prompts. Unconfirmed foreign-column turns reach no correction prompt.
  - Classifier prompts hold only the current turn.
  - No history is passed, and no Tím reply or reason copy appears in a prompt.
  - At most 8 turn marks per prompt, and the last-20 prompt size is ≤ 1.5× the first-20.
  - ≥ 20 classifier calls and ≥ 50 rule calls. 25 s.
- `test_teach_compose_version.py` + `test_guard_surfaces.py` + `test_teach_rec_fin_question_gate.py`: **55 passed**.
- Related regression (with R1): `test_process_ir_*`, `test_routes_teach*`, `test_routes_teams_chat`, `test_chat_worker*`, `test_teams_chat_store`, `test_routes_teams_activate`, `test_v2_setup_activate_owner`, `test_workflow_owner_assign`, `test_teach_skill_loop_schema`, `test_teach_compose_{version,student}`: **1274 passed, 0 failed**. (i8's in-progress integrity test was excluded.)
- **Red-when-reverted (run):**

  | Mutation | Red test |
  |---|---|
  | M1: chat target = cursor instead of the router's booking | the 150-turn contract |
  | M2: hook absent | 5 tests |
  | M3: `_require_exam` removed | the exam/activation test |
  | M5: "Bước X" normalisation removed | the route-confirm test |

- **Gates:**
  - `make contracts-gen` + `make contracts-check`: OK (contracts staged).
  - `ruff`: clean on all files I touched.
  - `lint-guardrails.sh`: PASSED WITH WARNINGS, 0 BLOCK, no line on my files.
  - `secret-scan.sh` on my 8 files: CLEAN.
  - Every file within budget (`routes_teach_lesson` 293/400, `chat_worker_v2` 437/500, tests 559/800).
- DBs dropped by exact name: `agentos_flip_v2_a8`, `agentos_v2_a8_tmpl`; none remain.
- **Context7:** FastAPI `include_router` nesting (installed 0.115.2). pydantic 2.14.1 `Field(pattern, max_length)` is used as in sibling routes. jsonschema is used as in the l7 tests.

## Debt (→ ledger)

| Sev | Area | Item |
|---|---|---|
| P2 | api | The exam door reads the API pod's local upload folder only. With more than one API replica, add the MinIO fallback (`tenants/<t>/uploads/<id>/`) through the S3 factory |
| P3 | api | The full `ExamResult` is not persisted, so `GET /lesson` shows no exam card after a reload. Extend `TeachSkillLoopLessonExam` (contract change) |
| P3 | runtime | `chat_worker_v2` uses `skill_loop._parts/_commit/_fresh` and `skill_correct._redact_turn/_correct`. Expose a public `skill_loop.commit_turn` / `correct_stored` |
| P3 | runtime | `CONTEXT_BUDGET_EXCEEDED` in chat is only said. It is not attached as an open IR question on the skill |
| P3 | runtime | `UNLOCK_YES`, `NAV_WORDS` and the remove/add phrases are closed vocabularies. Widen them only from T-26 route metrics |

## Open question for B

- **OQ-A8-1:** May a v3 lesson that has left the plan phase be re-proposed (`POST /propose` rebuilds the IR, so letters and lock digests may no longer fit)? Today it is allowed and keeps the loop (s6i). The alternative is to refuse it with a named code at `version.v2_propose_for`.

## Scope (T-22)

| Deliverable | Status |
|---|---|
| Lesson routes under `/teach/{id}/lesson…`, LoopView everywhere, named codes, non-v3 ⇒ 404 | ✅ |
| `compose_version` v3 (flag ON ⇒ v3; plan = `propose_v2`) | ✅ |
| Activation gate `EXAM_REQUIRED` | ✅ |
| `exam.run` + `wiring.confirm` persistence | ✅ |
| Phase-aware chat routing (topic router + skill loop, "Bước C", "không cần", explicit unlock) + guard in/out | ✅ code + tests · ❌ **wired** until R1 is applied |
| Prompt contract, 150 turns through the API (R-29/R-30) | ✅ (needs R1) |
| OpenAPI + regen; `app.py` unchanged | ✅ |
