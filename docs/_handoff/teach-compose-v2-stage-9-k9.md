# teach-compose-v2 — Stage 9 · k9 (T-25 + T-26 on kind)

> 2026-10-23 · agent k9 · worktree `tmp/wt-golden` @ `81da3f77` (+ 2 harness files, below) · kind mutex held 13:45:26 → 15:43:11 (trap-released) · `--context kind-agentos` only · nothing committed.
> Measurement only. **No product code edited.** Scripts + raw runs: `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/tcv3k9/` (`p1…p5*.sh`, `*.log`, `runs/`).

## Verdict

| Gate | Result |
|---|---|
| T-26 (1) R-24 exam pass, golden v3 | **FAIL** — 0/23 × 3 runs (mean 0.00, min 0.00) |
| T-26 (1) R-24 exam pass, held-out v3 | **FAIL** — 0/24 × 3 runs (mean 0.00, min 0.00) |
| T-26 (2) R-34 integrity (`--gate` exit 0) | **PASS but VACUOUS** — a=0, b=0, Δ=+0.00, paired=0 on both sets, yet no lesson (short or long) ever reached the exam, so (b) and (c) prove nothing |
| T-25 lanes flag ON (v3) | **0/4** lanes green |
| T-25 lanes flag OFF (v1) | **2/2** green (55/55 + 55/55) |
| T-25 Playwright `teach-lesson` | teach ✅ · resume in new browser context ✅ · exam card after reopen **not measurable** (no lesson reaches the exam) |

One root cause (G1, Context layer) stops 92/141 short lesson-runs at the very first source skill. It masks everything downstream. B's 2-round rule now applies to the fixes (round 1 = G1).

## Deploy evidence

- `./scripts/deploy-fast.sh api worker ui-v2 bff`, plain (no `--helm`): values unchanged since `03184f94`. Build, kind load and rollout OK in 69 s.
- MD5 local = api pod = worker pod: **41/41 OK**, 0 mismatch. The list covered:
  - all `process_ir/*.py` (incl. `skill_loop`, `context`, `topic_router`, `exam`, `lesson_state`)
  - `api/routes_teach_lesson.py`
  - `ai/chat_worker.py`, `ai/chat_worker_v2.py`
  - `operations/_report_projection.py`
  - `specs/schemas/operation_kinds.schema.json`
- Health:
  - `/api/healthz` 200.
  - Pods all Running/Ready before and after: api, bff, ui-v2 and worker show 0 restarts.
  - Notify domain `example.test` was already allowed for `long_chau`.
- Flags, set via the admin API (data + audit):
  - Golden tenant `long_chau`: ON for T-26.
  - Lanes tenant `fptshop`: ON for the v3 lanes, OFF for the v1 lanes.
  - At the end, both are back **OFF**, confirmed by GET.

## T-25

### Lanes

| Flag | Lane | Result | Cause |
|---|---|---|---|
| ON (v3) | `teach_recorded` | ✗ 5/6 | `RuntimeError: session … carries an unknown compose_version 'v3'`, raised by the lane driver |
| ON (v3) | `teach_recorded_generic` | ✗ 5/6 | same |
| ON (v3) | `mcp_onboarding` | ✗ 5/7 | T-2 proposal shape (`gate_0_approval`), and the Playwright check of the read-step label "Hệ thống: inside · new_hires" is not found |
| ON (v3) | `device_recon` | ✗ 2/4 | `propose` returns 0 device cards ⇒ `next()` raises `StopIteration` |
| OFF (v1) | `teach_recorded` | ✓ 55/55 (344 s) | |
| OFF (v1) | `teach_recorded_generic` | ✓ 55/55 (476 s) | |

All 4 v3 failures share one root: **the lane harness has no v3 lesson protocol.**

- **L-1:** `scripts/e2e/teach_recorded_v2.py:45-50` (`protocol_of`) accepts only v1 and v2, and fails loud on v3, which is correct behaviour for that code.
- **L-2:** `device_recon_e2e.py:155-166` and `mcp_onboarding` seed the **v1 analysis double**, then call `POST /teach/{id}/propose`. A v3 session plans from the description (`propose_v2`) and ignores the seeded analysis, so the expected v1 card shape never appears. The same lanes also failed under v2 in m3.

**Request R-K9-1:** a v3 lane driver (the lesson doors plus a scripted student, as in `teach_compose_run.run_lesson`). Without it, "lane v3 green" in FINAL EXIT cannot be met.

### Playwright `teach-lesson`

The `teach-lesson` Playwright project did not exist; T-23 had left it unbuilt. I wrote it as harness, see "Files I added". It runs through the real ingress (`https://agentos.test:8443`) on case `tc15-supplier-price-vs-erp`.

How the phases run:

1. The driver `tl_driver.py` uses the runner's own session start: description, uploads, analyze and `propose`, stopping at the plan.
2. Playwright runs phase by phase.
3. Between phases, the simulated student decides what to do next.

| Phase | What | Result |
|---|---|---|
| teach | New context. Login → "Bắt đầu dạy từng bước" → "Chạy kiểm tra" → the test table shows | ✓ |
| resume | New context: the test table is still there. Lock via the UI button, because the student decided `lock A`. Then another new context: A is still "Đã khoá" and the cursor is unchanged | ✓ |
| exam | New context: `exam-result` is current and has the right result | **skipped**: the student's lesson ended `script_exhausted` at D (G6), so no exam exists. The AD-S8I-6 reload check stays **unproven on kind** |

The first resume attempt failed on my own assertion, not on the product. A lock moves the cursor, so the card shows B. The process graph is the correct place to assert A's lock.

### Metrics

`/api/metrics` through the ingress returns **403** by design (`agentos-api-metrics-deny`), so I scraped it inside the api pod. Each phase's snapshot is in `runs/metrics-*.txt`. Values after T-26 (2), cumulative over P2–P4:

- **D-28:**
  - `skill_transition_total`:
    - test proposed→testing 206
    - correction proposed→testing 1594
    - confirm testing→locked 112
    - unlock 2
  - `skill_test_total`: pass 1416 · pending 331 · fail 49 · no_effect 4.
  - `skill_corrections` histogram, as count / sum:
    - source 882 / 3850
    - clean 263 / 1871
    - reconcile 197 / 1817
    - output 117 / 457
    - merge_concat 42 / 240
    - aggregate 37 / 74
    - notification 41 / 128
    - join 15 / 33
  - `wiring_parse_total{source=tim,outcome=proposed}` 14.
  - `exam_total`: **absent** (0 exams).
- **D-33 / D-34:**
  - `context_tokens`:
    - skill_correct: n 2588, sum 3.58 M (mean ≈ 1385)
    - rule_correct: n 600, sum 1.52 M (mean ≈ 2527)
    - route_classify: n 19, sum 7890
  - `context_trimmed_total`, `context_budget_exceeded_total`: **0 observations** (family absent).
- **D-35:** `locked_edit_rejected_total` 0 observations. `ungrounded_field_total{leaf=value}`: plan_exit 97 · teacher_turn 19.
- **D-36:** `route_total`: cursor 1262 · explicit 1013 · ambiguous 33 · classifier_confirmed 19 · general 19.
- **Lesson state:** `lesson_state_bytes` n 375, sum 3.92 MB (mean ≈ 10.4 KB).

## T-26 (1): protocol v3 × 3

Runs were sequential with `--concurrency 1 --cleanup`. Golden ran 14:02–14:12 and held-out 14:12–14:20. The report is `runs/report-v3.md`; `teach_compose_report --mean --gate v3` exits **1**.

| Set | run-1 | run-2 | run-3 | Mean | Corrections/skill | First-try skills | Turns-to-done |
|---|---|---|---|---|---|---|---|
| cases_v3 (23) | 0.00 | 0.00 | 0.00 | 0.00 | 0.41–0.43 | 0.05–0.06 | n/a (0 done) |
| heldout_v3 (24) | 0.00 | 0.00 | 0.00 | 0.00 | 0.247 | 0.129 | n/a |

Failure reasons over 141 case-runs:

- `script_exhausted` 127
- `UNMAPPED_SKILL` 9
- `INTERNAL_ERROR` 2
- held-out: 3 more `UNMAPPED_SKILL` counted above

The grouping script is `groups.py`; its output is `runs/groups-short.txt`.

### Failure groups (all 141 short case-runs; root cause by layer; no fixes made)

| # | n | Signature | Root (layer · file:line) | Why not caught before |
|---|---|---|---|---|
| **G1** | **92** | First source skill tests show **5 rows, `truncated:false`**; the case expects 6–7 (53 runs ×6, 39 ×7). The student says the scripted correction; nothing can add rows ⇒ `script_exhausted`. Hits tc01–tc14 + tc17 (B) + tc05, and held-out hv3-01/02/03/05/08/09/14/16/17/19/20/22 | **Context** (sample grounding). `process_ir/compose.py:100-117` `session_samples` builds lesson samples from the upload **`row_sample` preview**, capped by `api/_intake_sampling.py:27 SAMPLE_ROW_LIMIT = 5`. `skill_test._Bench` (`skill_test.py:80`, `sources` `:106-112`) treats it as the whole file and reports `truncated:false`. **Silent-wrong** (rules §0 #4); the exam reads the full file, the lesson does not | Offline tests and the s8i student smoke use fixtures with ≤ 5 rows. The m3 one-shot path never shows source tables |
| G2 | 15 | Skill test `pending` forever (reconcile, clean, aggregate, merge as the first skill): hv3-04 ×3, hv3-13 ×3, hv3-15 ×3, hv3-18 ×3, hv3-12 ×3 | **Extract**. The plan has **`sources: []`** despite 1–2 uploads. Steps read non-existent ids (`stp_don_dat_hang`, `stp_tai_san`), so `validate.py:257-261` raises `dangling_reference`. The per-skill correction (`skill_correct.py:50-100`) re-extracts only that element and cannot create a source ⇒ stuck. Verified on hv3-04 and hv3-15 (DB dump); hv3-12/13/18 have the same signature (unverified) | The lesson has no "missing source" route. Correction scope is one element |
| G3 | 3 | tc20 reconcile C stays pending: `q_…_spec_missing`, no keys/compare_fields. 2 corrections, then Tím: "đã sửa 3 lần … tách bước" (+ tc20 run-2 output pending downstream) | **Rule correction**. `skill_correct._correct` → `clarify.reextract` never produces `reconcile.keys`. Reproduced: replaying the scripted correction leaves the step unchanged | Ambiguous cases need key extraction from a correction that omits the key column name (the script's `pending` line) |
| G4 | 3 | `POST /lesson/next` → **500 INTERNAL_ERROR** (tc11 run-1/3; long ×3) + tc11 run-2 join pending | **Validation/explain**. `process_ir/explain.py:277` `cur[ROW].astype(int)` raises `ValueError: cannot convert NA to integer` when a clean/aggregate input frame has NA row ids, i.e. after a join or multi-report fan-in. Not mapped to `ExplainError` ⇒ 500 instead of fail-loud `explain_mismatch` | No test with a NA row-id input |
| G5 | 9 | `UNMAPPED_SKILL` at wiring: hv3-10 ×3, hv3-11 ×3 (the system merged compute+filter into one clean skill, the student locked it, and scripted C has no system skill); hv3-21 ×3 (**plan with 0 skills**) | hv3-10/11: **harness**. `eval/teach_compose_student.py:298-303` `wiring_text` returns `None` ⇒ fail, with no `add_missing`/merge handling. hv3-21: **extract** (empty plan) | Student tests used a 1:1 skill granularity |
| G6 | 15 | Wrong values or columns that corrections never fix: tc15 output D `columns_wrong` ×3 (`Tên hàng_left/_right`, `_match` instead of labelled columns); hv3-24 clean `columns_wrong` ×3; hv3-06/07/23 clean `rows_missing` ×9 (filter rule) | **Rule correction / report projection**. tc15 = known s7i debt (`verbalize.py` uses `output_projection`, not `labelled_columns`). hv3-06/07/23/24: corrections went through `skill_correct._correct` without a passing test; not traced further | — |
| G1′ | 4 | tc23 ×3, tc06 run-2: output D `pending` after A `rows_missing` | Consequence of G1 (the upstream is not settled) | — |

Totals: 92 + 15 + 3 + 3 + 9 + 15 + 4 = 141.

## T-26 (2): long lessons × 3 + integrity

Runs: 14:29–15:31, `--concurrency 1 --cleanup`. Command: `teach_compose_integrity --gate --long … --short …`, exit **0**. Full JSON: `runs/integrity.json`.

| Set | (a) locked changes | (b) ungrounded at exam | (c) Δ | Paired regressions | Verdict |
|---|---|---|---|---|---|
| cases_v3 | 0 | 0 | +0.00 (0 − 0) | 0 | PASS (vacuous) |
| heldout_v3 | 0 | 0 | +0.00 (0 − 0) | 0 | PASS (vacuous) |

Report-only fields:

| Field | gold | held |
|---|---|---|
| content turns, median / max | 16 / 86 | 21.5 / 80 |
| corrections | 129 | 70 |
| topic switches, right / wrong | 174 / 10 | 205 / 20 |
| resume_mismatch | 0 | 0 |
| noop_ir_changed | 80 | 90 |
| trap values on cards | 0 | 0 |
| blocked_ir_ungrounded | 0 | 0 |

Fail reasons:

- **gold:** script_exhausted 63, INTERNAL_ERROR 3 (G4), HTTP_429 3.
- **held:** script_exhausted 61, UNMAPPED_SKILL 5, HTTP_429 4, start_failed 2.
  - The 2 `start_failed` are from-requirement **503** dependency-unavailable on hv3-16 and hv3-11.

Why the PASS is vacuous: **every** long and short lesson stops before the exam. (b) never sees an exam and (c) compares 0 with 0. (a) = 0 covers only the few skills locked before G1/G6 hit.

R-34 is **not proven**. It has to be re-measured after G1 is fixed.

### Quota finding (product)

The long lessons hit `chat limit exceeded (30/session/hr)` 7 times. The limit is set by `routes_teams_chat.py:270-274` (`teams_chat_session_limit_per_hour` = 30).

- R-34 lessons are 50–150 content turns. **A real teacher's long lesson cannot finish within the product's own per-session chat quota.**
- My watcher's 8 s, then 3 s, `kubectl exec` loop could not keep up with the bursts.

→ **OQ for B:** the lesson chat quota vs D-27 "no turn cap".

### Harness finding

`teach_compose_long_run` scrapes `/metrics` via the ingress, so it got 403 and its `lesson_state_bytes`/trimmed deltas are `unavailable`. I measured them in the pod instead (above).

## Report-only items

- **One-shot v2** (protocol v2 on the v3 image, ×1 each; `runs/report-oneshot-*.md`):

  | Set | draft-strict | executable-strict | lenient |
  |---|---|---|---|
  | cases_v2 | 0.4348 | 0.2609 | 0.8994 |
  | heldout_v2 | 0.2917 | 0.2500 | 0.8630 |

- **Rule phrasings** (47 × 3, worker pod, real gateway, json_schema):
  - Mean **0.7731**, min 0.766; the module's own gate = fail (report-only here).
  - `teach_ir.rule` json_schema: ok 144, **truncated 8**.
  - `rule` extract: valid 142 / repaired 2 / question 3.
- **Token estimate vs actual** (P2 window): `route_classify` est 3761 / actual input 5994 ⇒ **0.63**. The estimate covers the user prompt only; the actual figure adds the system prompt and the schema.
  - Correction calls can't be separated from plan extraction in `ai_invocations`: both use `feature=teach_ir.<element>`, the same name. **Debt:** tag correction calls (e.g. `teach_ir.correct.<element>`) so R-16 can attribute them.
- **`ai_invocations` exports:** `runs/inv-p2.csv` (3301 rows), `inv-p4.csv` (10754), `inv-p5.csv` (1075).

## Redis rate-limit resets

All resets were on local kind only, on tenant `long_chau` and user `admin.platform`. Every reset is logged with its value and time in `redis.log`.

| Key | Resets |
|---|---|
| `ratelimit:long_chau:chat:<session>` | 93 |
| `ratelimit:long_chau:chat_user:admin.platform` | 28 |
| `ratelimit:long_chau:uploads` | 8 |
| `ratelimit:long_chau:sessions` | 4 |

- The first reset was at 14:08:18 and the last at 15:36:19.
- The watcher was retuned once, at 14:39: per-session threshold 24 → 15, poll 8 s → 3 s. It is stopped now.

## Files I added (harness; listed for the orchestrator, uncommitted)

- `services/ui-v2/e2e/teach-lesson.spec.ts` (new). An env-driven project with 3 phases (`E2E_TL_*`); it is skipped when run on its own. eslint and tsc are clean.
- `services/ui-v2/playwright.config.ts`: adds the project `teach-lesson` (+8 lines).
- Nothing else in the repo changed. Probe sessions and the Playwright sessions were all deleted (200).

## Requests / OQ / debt (orchestrator → ledger / B)

- **R-K9-1:** a v3 lane driver for `teach_recorded*`, `device_recon` and `mcp_onboarding`. Without it, FINAL EXIT "lane v3 green" cannot be met.
- **OQ-K9-1 (B, round 1 of 2):** which sample window does the lesson test? The full upload rows (as the exam does) or a capped preview. If capped, it must be `truncated:true` and the golden expectations must be over the same rows. Fix layer: `compose.session_samples` / the upload record, at the generic tier.
- **OQ-K9-2 (B):** the per-session chat quota of 30/h vs long lessons (D-27/R-34).
- **Debt:**
  - **P1:** `explain.py:277` NA→int raises a 500, not fail-loud (G4).
  - **P2:** a lesson has no route to add a missing source (G2).
  - **P2:** correction calls are not separable in `ai_invocations`.
  - **P3:** `teach_compose_long_run` metrics scrape is denied at the ingress.
  - **P3:** the student cannot handle a merged skill at wiring (G5 hv3-10/11).
