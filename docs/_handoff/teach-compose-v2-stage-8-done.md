# teach-compose-v2 — Stage 8 done (s8i integration: a8 T-22 · i8 T-35 · s7i fixes)

> 2026-10-23 · Worktree `tmp/wt-golden`, nothing committed (only `contracts/` staged, by a8).
> No kind. Reads: `-stage-8-a8.md`, `-stage-8-i8.md`, `-stage-8-s7i.md`. Each scratch patch was
> reviewed before it was applied. Every fix has a test that goes red when the fix is reverted
> (mutations were run; listed below).

## Scope

| T | Deliverable | Status |
|---|---|---|
| T-22 | Lesson doors `/teach/{id}/lesson…`, v3 version, `EXAM_REQUIRED` gate, OpenAPI | ✅ (a8) |
| T-22 | Phase-aware chat **wired**: `chat_worker.run_chat_turn` → `chat_worker_v2.lesson_turn` (a8 R1) | ✅ |
| T-22 | Prompt contract, 150 turns through the API (R-29/R-30) | ✅ (green with R1) |
| T-35 | Long-lesson runner + integrity scorer (a)/(b)/(c), `--gate` | ✅ (i8); live run = T-26 (2) |
| T-23 mount | `<TeachLessonPanel>` mounted in `TeachWorkflow.tsx` (reducer SoT) | ✅ (s7i) |
| T-24/T-26 prerequisites | Reconcile labels and status wording reach the shipped report; GET view re-shows the exam | ✅ |

## Applied fixes (what · where · red-when-reverted)

| # | Fix | Files | Red when reverted |
|---|---|---|---|
| a8 R1 | 8-line hook inside the `try`, after the input guard. v1/v2 and the plan phase get `None` and run the agentic loop. Guard in and out are unchanged (`test_guard_surfaces` green) | `ai/chat_worker.py` (450→458) | 5 lesson-API tests |
| a8 R2 | **Root fix.** `topic_router._pending_answer` takes a whole-turn reference, alone or behind ONE cue word (`refs.CUE_WORDS`: "Bước C", "bước d", "Kỹ năng D."). Trailing text, or a letter group, is not an answer. The interim `chat_worker_v2._routing_text` is removed | `process_ir/topic_router.py`, `chat_worker_v2.py` | 3 router params + the lesson-API route test |
| a8 R3 | Deterministic remove rule (AD-S8I-3) | `process_ir/skill_loop.py` | 3 mutations → 3 different reds |
| i8 R1 | `run_case(..., lesson=)` hook. `long_case` = `run_case(protocol="v3", lesson=drive)`, which replaces "v2 + 0 rounds then relabel" | `eval/teach_compose_run.py`, `eval/teach_compose_long_run.py` | `test_teach_compose_integrity` 71 green |
| i8 R2 | Declined unlock (AD-S8I-5) | `chat_worker_v2.py` | new lesson-API test |
| s7i R1 | `compose._project_reports` keeps the column names that the report's `column_map` builds | `process_ir/compose.py` | new compose test |
| s7i R2 | `{as, from, map}` words values **at the report step only**. The executor's `_match` is untouched. v1 never emits `map`. `map` passes through `_output_projection`. Only `str` cells are mapped. **Missed by the patch:** `operation_kinds.schema.json` `column_map` had to accept `map` (`additionalProperties:false` ⇒ `validate_skill_spec` rejected the report) | `operations/_report_projection.py`, `_intake_build_parts.py`, `specs/schemas/operation_kinds.schema.json` | 3 mutations (projection, passthrough, apply) |
| version | The 4 reds had already been updated by a8, with reasons (flag ON ⇒ v3; v3 plans with `propose_v2`). I added v3 to the chat `build_team` invariant test. Invariant kept: v2/v3 never reach `compose_team_from_analysis` (propose, chat, reground) | `test_teach_compose_version.py` | 39 green |
| OQ-A8-1 | Re-propose is refused once any skill is locked (AD-S8I-4) | `process_ir/compose.py` | new compose test |
| wiring bug (found by the offline student) | `GET /lesson` always returned `exam: null`, because `loop.exam` caches only the verdict. The student, and the Portal after a reload, never saw the pass ⇒ `NO_PROGRESS`. The full `ExamResult` is now saved beside the loop in the same write (`lesson_state.save(extra=…)`, `process_ir.exam_result`). `view()` shows it only while its `ir_digest` equals both the current IR and `loop.exam`. No contract change. This closes a8 debt P3 #2 | `lesson_state.py`, `skill_loop.py`, `routes_teach_lesson.py` | lesson-API exam test (KeyError) |

## Decisions (AD-S8I-*)

- **AD-S8I-1:** a8 R1 applied as written; no new guard surface.
- **AD-S8I-2:** "Bước C" is decided at the router (one place for chat and every client). The cue words are the resolver's own `CUE_WORDS`, not a new list.
- **AD-S8I-3: remove = the dead-end chain.**
  - Removing X also removes every upstream **source/step** whose readers all lie in the chain (a fixpoint). A producer with another consumer stays.
  - Outputs and notifications are never cascaded.
  - The chain is removed only while another output/notification remains. Removing the **last** output removes X alone: its upstream is kept for a "Thêm bước …" replacement, and wiring's `REACHES_OUTPUT` reports it until then (degrade-to-resolvable).
  - A **locked** chain member ⇒ `SKILL_LOCKED`, naming its letter and asking to unlock or rewire it first. Nothing is written.
  - Edits are typed `remove_element`, applied downstream first, in one save.
- **AD-S8I-4 (OQ-A8-1, safest default):** a v3 session with ≥1 locked skill ⇒ `propose_v2` refuses with 409 `RESOURCE_CONFLICT`, `errors[0].code = LESSON_REPROPOSE_LOCKED`. The message points to per-skill edits. There is no model call and no write. A same-input re-propose still returns the cached proposal. With no lock, a re-propose stays allowed and keeps the loop (s6i). **B to confirm.**
- **AD-S8I-5: declined unlock.**
  - Only an explicit yes (`UNLOCK_YES`) confirms an unlock.
  - "Không" or **any other turn** declines it. The pending unlock is cleared and the decline is recorded as a versioned `lesson_keep` save (teach event + resume stamp). The locked skill is unchanged.
  - A later "Đúng rồi" therefore answers the question it was said to, never a stale unlock.
  - The Portal doors (test/lock/next) work while the question is open (tested).
- **AD-S8I-6:** the full exam result is a read model in `process_ir`, outside the contract-validated loop, and is shown only on its own digest.
- **AD-S8I-7:** the report wording map is data in the report spec (`column_map[].map` = `explain_copy.OUTCOME_WORDS`, emitted by `compile_dag`). The status column is chosen by elimination (s7i AD-S7I-2).

## Tests (real numbers; PG 5434, private template `agentos_v2_s8i_tmpl`, `-n 0`)

- **Wide regression**, 170 files (`test_process_ir_*`, `test_teach_compose_*`, lesson API, guard surfaces, `test_teach_rec*`, chat worker, `routes_teams_chat`, report*, spec-validator users of `column_map`/`operation_kinds`): **3381 passed, 4 failed. All 4 are pre-existing**, proven on a `git archive HEAD` copy:
  - `test_usecase2_quality_audit_golden` fails alone on HEAD.
  - 3 `test_process_ir_clarify::test_chat_*` are order-dependent: they fail after the first 33 files on HEAD too and pass alone.
- **Final subset after the last change:** `test_process_ir_*`, `test_teach_*`, `test_guard_surfaces`, `test_chat_worker*`, `test_routes_teams_chat*`, `test_report_projection`, `test_routes_teach*`, `test_skill_spec*`: **2271 passed, 0 failed**.
- **ui-v2:**
  - `npm run check:fe`: rc 0.
  - `vitest`: **1326 passed** (150 files).
- **Other gates:**
  - `make contracts-check`: OK.
  - `ruff`: clean on all touched files.
  - `lint-guardrails.sh`: **0 BLOCK**, no line on the touched files.
  - `secret-scan` on my 19 files: CLEAN.
- **LOC:** `skill_loop.py` **500/500**, `compile_dag.py` 499, `compile_rules.py` 495, `teach_compose_long_run.py` 493. All are within budget.
- **DBs** dropped by exact name: `agentos_flip_v2_s8i`, `agentos_v2_s8i_tmpl`; none left.

### Offline student (NOT a gate, §7)

- Script: `scratchpad/s8i/student_smoke.py`. The real `Student` + `drive` + `HttpLesson` run over the real lesson API in-process (TestClient), with the deterministic double at the provider seam.
- **(1) A perfect synthetic case** (built from the seeded IR's own test tables) **passes**: next → 4×(test, lock) → wiring propose → confirm → exam upload → pass → done. It failed before the exam-view fix.
- **(2) All 47 cases** (23 golden v3 + 24 held-out v3) were driven against the seeded lesson. All **ended by name** (`script_exhausted`: the seed is not their process), with **0 HTTP 5xx** and 0 exceptions.
- This proves wiring only, not quality. The gate is T-26 on kind.

## Consolidated debt (→ ledger)

| Sev | Area | Item | Source |
|---|---|---|---|
| P2 | api | The exam reads the API pod's local upload folder only. Add a MinIO fallback for more than 1 replica | a8 |
| P3 | runtime | `chat_worker_v2` uses `skill_loop._parts/_commit/_fresh` and `skill_correct._redact_turn/_correct`. Expose public helpers | a8 |
| P3 | runtime | `CONTEXT_BUDGET_EXCEEDED` in chat is said but not stored as an open IR question | a8 |
| P3 | runtime | `UNLOCK_YES` / `NAV_WORDS` / remove-add phrases are closed vocabularies. Widen them from T-26 route metrics | a8 |
| P3 | runtime | `skill_loop.py` 500/500 and `compile_dag.py` 499/500. The next addition must split them (remove/chain → own module; label mapping → own module) | s8i, s7i |
| P3 | runtime | In chat, a `SKILL_LOCKED` refusal of a remove (locked chain member) arrives as an error event, not as Tím's reply (the 409 list in `_lesson_events`) | s8i |
| P3 | eval | `teach_compose_long_run.py` 493/500. `LongLesson` calls `Student._match` and `run._json`/`_pinned_date`. The integrity test imports the student test's `Fake` | i8 |
| P3 | runtime | `verbalize.py` lists Output columns via `output_projection`, so cards omit labelled reconcile columns. Switch to `labelled_columns` (s7i R3 → T-27/T-28) | s7i |
| P3 | test | Pre-existing reds: `test_usecase2_quality_audit_golden` (HEAD); `test_process_ir_clarify::test_chat_*` are order-dependent (HEAD) | s8i |
| OQ (B) | IR | How to answer `COLUMN_QUESTION` (Output column `{name, from}` in the IR vs a rename skill); held-out `Chênh lệch` derive over `X_left`/`X_right` | s7i |
| OQ (B) | IR | Presence-only reconcile (tc12, tc17: `compare_fields minItems 1`) and "either of two columns" (tc05) | s7i |
| OQ (B) | lesson | AD-S8I-4 default (no re-propose after a lock) needs B's confirmation | s8i |

## Ready for kind (Stage 9) — exact commands

Take the lock first, release it on exit, and always use `--context kind-agentos`:

```bash
until mkdir /private/tmp/claude-501/kind-lock 2>/dev/null; do sleep 60; done
echo "teach-v2 $(date)" > /private/tmp/claude-501/kind-lock/owner
trap 'rm -rf /private/tmp/claude-501/kind-lock' EXIT
cd /Users/koi/Documents/workspaces/agentos/tmp/wt-golden
```

1. **Deploy:**

   ```bash
   ./scripts/deploy-fast.sh api worker ui-v2 bff
   ```

   Code only, no `--helm`: no values changed. The `operation_kinds.schema.json` change ships in the image.

2. **Health:**

   ```bash
   kubectl --context kind-agentos get pods -n agentos
   curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/api/healthz
   ```

3. **T-25:**
   - Lanes `teach_recorded` and `teach_recorded_generic`, with flag ON (v3) and flag OFF (v1).
   - Playwright `teach-lesson`. It must include a reload or a new browser context after the exam: the exam card must still show (the AD-S8I-6 fix).
   - `/metrics` through the ingress: `agentos_teach_{route,context_trimmed,context_budget_exceeded,locked_edit_rejected,ungrounded_field}_total` and `agentos_teach_lesson_state_bytes`.

4. **T-26 (1):**

   ```bash
   python -m services.runtime.ai.eval.teach_compose_run --protocol v3 --repeat 3 \
     --golden services/tests/fixtures/teach_compose_golden/cases_v3.json --out <d>/gold
   ```

   Run the same with `heldout_v3.json`, output `<d>/held`. Then:

   ```bash
   python -m services.runtime.ai.eval.teach_compose_report --mean --gate v3 <d>/gold <d>/held
   ```

   Gate: mean ≥ 0.90, min ≥ 0.87.

5. **T-26 (2):**

   ```bash
   python -m services.runtime.ai.eval.teach_compose_long_run --golden …/cases_v3.json --out <d>/long-gold --repeat 3
   ```

   Run the same for held-out, output `<d>/long-held`. Then:

   ```bash
   python -m services.runtime.ai.eval.teach_compose_integrity --gate \
     --long <d>/long-gold <d>/long-held --short <d>/gold <d>/held
   ```

   Gate: a = 0, b = 0, Δ ≥ −0.03, paired regressions ≤ 1. Use the same image as (1). `--concurrency 1` if the metric deltas must be attributable.

6. **Gate fails** ⇒ §13.3 + **B's 2-round rule** (round 3 = STOP + concept; for (2) use `stop-context-integrity`).
