# teach-compose-v2 — Stage 7 · s7 (T-24: simulated student + runner/scorer/report v3)

> Spec `docs/specs/teach-compose-v2.html` (R-24, R-25, D-27, D-29, D-31, §C-8). Worktree
> `tmp/wt-golden`. **Not committed.** No kind. Offline only: the HTTP doors of D-29 are T-22 (Stage 8).

## Files (exactly the T-24 row)

| File | LOC | What |
|---|---|---|
| `services/runtime/ai/eval/teach_compose_student.py` (new) | 499 | Pure student: case normalisation (both dialects), table comparison + mismatch classes, edge equality, `Student.decide(view)`, async `drive(api, student, rec)` |
| `services/runtime/ai/eval/teach_compose_run.py` | 451 | `--protocol v3`, `--case-minutes` (default 60), `HttpLesson` (D-29 doors over `TeachClient`), `run_lesson` (`asyncio.wait_for` safety stop) |
| `services/runtime/ai/eval/teach_compose_score.py` | 426 | `exam_passed`, `score_case_v3`, `score_run_v3`; `--protocol v3`; gate on `exam_pass_rate` only |
| `services/runtime/ai/eval/teach_compose_report.py` | 218 | `--run` v3 head; `--mean … --gate v3 [--gate-sets]` (`split_v3`, `v3_gate`, `v3_mean_report`) |
| `services/tests/test_teach_compose_student.py` (new) | 563 | 47 perfect lessons + 21 others (see below) |
| `services/tests/test_teach_compose_score_v3.py` (new) | 126 | scorer + mean gate |

## Contracts / shapes

- **Student → server (Portal paths only, same bodies as p7 `teachLessonApi.ts`)**:
  `GET /teach/{id}/lesson` · `POST …/lesson/next {expect_version}` · `…/skills/{eid}/test {}` ·
  `…/skills/{eid}/lock {test_digest, expect_version}` · `…/skills/{eid}/unlock {expect_version}` ·
  `…/lesson/wiring {text|null}` · `…/wiring/confirm {proposal_digest, expect_version}` ·
  `POST /uploads` (file only, **not** bound to the session, like the Portal) ·
  `…/lesson/exam {expected_upload_id, keys}` · every sentence (correction, "Bước này không cần.",
  add_missing, exam_fallback, the route button "Bước X") → `POST /teach/{id}/chat {message}` (SSE).
  A response `{data: …}` is unwrapped. After each action the view is re-read (`GET …/lesson`).
- **Error mapping**: 409 `SKILL_TEST_STALE` / `DRAFT_VERSION_STALE` / `WIRING_STALE` ⇒ re-read and
  decide again; 502/503/504 ⇒ the same action is retried (≤ 4, logged in `retries`); any other ≥ 400 ⇒
  case fails with the code read from `detail.error|code` / `error|code` (e.g. `LOCKED_ELEMENT_TOUCHED`,
  `CONTEXT_BUDGET_EXCEEDED`, `IR_UNGROUNDED`), else `HTTP_<status>`.
- **Record (results.jsonl, protocol v3)**: v2 record keys + `protocol:"v3"`, `outcome`,
  `fail_reason` (`script_exhausted` | `aborted` | `NO_PROGRESS` | `ROUTE_UNRESOLVED` |
  `WIRING_CHECK_FAILED` | `UNMAPPED_SKILL` | `CREDENTIAL_QUESTION` | `EXPLAIN_MISMATCH` | server code),
  `fail_detail`, `final_view` (the last LoopView), `log[]` `{do, letter, tag}`, `content_turns`,
  `clicks{kind:n}`, `clicks_total`, `k`, `skills{ref:{corrections, fallback}}`, `first_try`,
  `locked`, `matched`, `said`, `exams[]` `{result, ir_digest, match_pct}`.
- **Scores (protocol v3)**: `exam_pass_rate` (headline, `strict`/`lenient` are aliases for the
  shared `--run`/`--compare` views), `aborted`, `failure_causes`, `report_only{turns_to_done
  {n,median,p90}, clicks{median,p90}, corrections_per_skill, first_try_skill_rate,
  first_exam_pass_rate, fallback_share}`, `rows[]`.
- **Gate**: `teach_compose_score` exits 1 when `exam_pass_rate` < `--threshold` (0.9).
  `teach_compose_report --mean <dirs> --gate v3` exits 0 only when every `--gate-sets` set (default
  `cases_v3.json,heldout_v3.json`) has ≥ 3 v3 runs with mean ≥ 0.90 and min ≥ 0.87; 1 otherwise;
  2 when a set has no v3 run. Protocol-v2 runs (one-shot draft/executable-strict, R-10) in the same
  call are printed and never gate under `--gate v3`. Turns/clicks/corrections never enter a verdict
  (AST test on `exam_passed` + `v3_gate`).

T-26 command: `python -m services.runtime.ai.eval.teach_compose_run --protocol v3 --repeat 3
--golden …/cases_v3.json --out <dir>/gold` (same for `heldout_v3.json`), then
`python -m services.runtime.ai.eval.teach_compose_report --mean <dir>/gold <dir>/held --gate v3`.
Needs `teach.compose_v2` ON (new sessions stamped v3) and the T-22 doors deployed.

## Tests (real numbers)

- PG 5434, private template `agentos_v2_s7_tmpl`, `-n 0`: `test_teach_compose_{student,score_v3,
  score_v2,golden_score,outcome,long_session,version}.py` + `test_teach_skill_loop_schema.py` =
  **327 passed** (40 s). Every fake loop view is validated with the real `jsonschema` against
  `teach-skill-loop.schema.json`.
- Perfect lesson on **all 23 + 24 cases** (letters assigned in reversed fixture order, so the student
  must map by matching): every case passes with 0 corrections.
- Red-when-reverted (mutations run): dropped-row filter removed ⇒ 1 red; `ir_digest` check in
  `exam_passed` removed ⇒ 4 red; text-vs-number rule (`"0000123"` ≠ 123) weakened ⇒ 1 red; route
  answer not restricted to the skill meant ⇒ 1 red; no-progress guard removed ⇒ 1 red (aborts instead).
- `ruff` clean; `secret-scan.sh` on the 6 files: BLOCK=0 WARN=0 INFO=0; `lint-guardrails.sh`: no line
  for these files; every file ≤ its budget. DBs dropped by exact name (`agentos_flip_v2_s7`,
  `agentos_v2_s7_tmpl`); remaining none.
- Context7: no new dependency. `httpx` 0.28.1 and `jsonschema` 4.26.0 as installed (existing usage
  patterns only: `AsyncClient`/`MockTransport`, `Draft202012Validator` + `referencing.Registry`).

## Autonomous decisions

- **AD-S7-1** Corrections go through the teach chat, not `…/skills/{eid}/correct`: the Portal (p7,
  INV-2) has no correct door, and the student must act like the teacher on the Portal. So the topic
  router (D-36) and the guard are on the measured path. A `pending_route` is answered like the
  Portal button (`routeReplyText` = "Bước X") with the skill the last sentence was about; if that
  skill is not a candidate, the case fails as `ROUTE_UNRESOLVED`.
- **AD-S7-2** `element_id`/`cursor` are used only as route addresses, never matched on (a test renames
  ids and gets an identical log). `PORTAL_KEYS` is the whitelist the student reads; the contract test
  records every key read on a view that also carries `process_ir`/`ir`/`patches` and asserts none is
  read, and that `PORTAL_KEYS` ⊆ the loop schema (+ the embedded `ProcessIrQuestion`).
- **AD-S7-3** Matching: an expected skill needs ≥ 1 folded keyword as a whole word in name + rule_text
  + input names; ties go to the right kind, then an equal test table, then more hits, then fixture order.
  A keyword hit with the wrong kind is kept, and the student then says `kind_wrong`.
- **AD-S7-4** Each script line is said at most once per skill (`corrections[when]`, then `fallback`).
  `pending` with no scripted line falls back to the v2 `answers` match (`cases_v3`) before `fallback`.
  A credential question is never answered (`CREDENTIAL_QUESTION`).
- **AD-S7-5** Comparison rules: an expected number matches any numeric value; an expected string
  matches by text (`"123"` = 123, `"0000123"` ≠ 123); a `YYYY-MM-DD 00:00:00` cell equals its date.
  Dropped rows are not in the after-table. Columns are matched by exact name, then by unique folded
  name. Missing `Kết quả` on a reconcile is read from the per-row outcome label the Portal shows
  (`match→khớp`, `mismatch→lệch`, `missing_right→thiếu bên phải`, `missing_left→thiếu bên trái`).
  Held-out has no `compare`: unordered when the shown kind is aggregate/join/reconcile/output/
  notification, otherwise ordered. `key_outcome` keys are `expected_result.keys`.
- **AD-S7-6** Held-out dialect: `ref` = letter by `skills[]` index; fixture letters in `wiring` become
  `{A}` placeholders; kinds `merge→{merge_concat, join}`, `report→output`, `notify→notification`,
  `clean→{clean, aggregate}`; `add_missing` without `ref` is matched by kind.
- **AD-S7-7** Tím's wiring is asked first (`wiring {text:null}`, a click); the wiring sentence is said only
  when that proposal ≠ the expected edges, and only once.
- **AD-S7-8** Harness guards, not caps: a non-content click repeated 4× on the same `ir_digest` ⇒
  `NO_PROGRESS`; the 60-minute per-case wall clock ⇒ `aborted` (in `drive` and as `asyncio.wait_for`).
- **AD-S7-9** `HttpLesson`/`run_lesson` live in `teach_compose_run.py` so the student module stays
  pure (except `drive`) and ≤ 500 LOC.

## Risks / open questions (for orchestrator / B)

- **OQ-S7-1 (likely T-26 loss, fixture-vs-product)**: `cases_v3` notification skills (9 cases) expect a
  `Kênh | Người nhận` test table (`(người dạy)`), but `explain.explain_rows` shows the notification as a
  pass-through frame (which is what the held-out convention expects). As written, those skills hit
  `columns_wrong`, use up correction + fallback, and the case fails. Either the skill test shows
  channel/recipients for a notification (product, D-23) or B decides on the fixture convention. The
  student does not paper over it.
- **OQ-S7-2** x6 R4 (reconcile names/labels) stays. The student reads `Kết quả` from the row outcome
  (as the Portal shows it), but held-out `Chênh lệch` and the side column names still need the product
  presentation step.
- **REQUEST → T-22/T-19**: in phase `skills`, a chat sentence `"Bước này không cần."` at the cursor must
  reach `skill_loop.remove` (or give a named error). It must not be re-extracted as a replace.
- **REQUEST → T-22**: the routes must answer the same shape as `GET …/lesson` (LoopView, or `{data:
  LoopView}`). Error bodies must carry a code (`detail.error`). `next` must accept `{expect_version}`
  (as p7 sends).
- Plan-phase questions of the first propose are not answered (the v3 script has none); they surface
  on the skill cards and are answered there.

## Debt (for the ledger)

| Sev | Area | Description |
|---|---|---|
| P3 | eval | `teach_compose_student.py` is 499/500 LOC. The next addition must split the comparison helpers out (e.g. `teach_compose_compare.py`) |
| P3 | eval | `teach_compose_report.py` imports the private `_meta` from `teach_compose_report_mean`. Make it public when that file is next touched |
