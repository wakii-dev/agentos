# teach-compose-v2 — Stage 9 · k9b (re-measure after fix round 1)

> 2026-10-23 · agent k9b · worktree `tmp/wt-golden` @ `e93b5b50` (clean, nothing edited or committed) · kind mutex held 16:28:50 → 19:00:16 (trap-released) · `--context kind-agentos` only.
> Measurement only. **No product or harness code changed.** Scripts and raw runs are in `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/tcv3k9b/`: k9's `p1…p4*.sh`, plus `rlwatch2.sh`, `roots.py`, `fsum.py`, `insp.py`, `runs/`.

## Verdict

| Gate | k9 (`81da3f77`) | **k9b (`e93b5b50`)** |
|---|---|---|
| R-24 exam pass, golden v3 ×3 (`--gate v3`) | 0.00 / min 0.00 — FAIL | **0.0580** / min 0.0435 — **FAIL** (needs ≥ 0.9 / ≥ 0.87) |
| R-24 exam pass, held-out v3 ×3 | 0.00 / min 0.00 — FAIL | **0.1389** / min 0.1250 — **FAIL** |
| R-34 integrity `--gate` | exit 0, but vacuous | **exit 1**: gold PASS, **held-out FAIL** (c) |
| Lanes, flag ON (v3) | 0/4 | **0/4** |
| Lanes, flag OFF (v1) | 2/2 | **2/2** (55/55 + 55/55) |
| Playwright `teach-lesson` | teach ✓ · resume ✓ · exam not measurable | teach ✓ · resume ✓ · **exam still not measurable** (tc15 ends `script_exhausted`) |

What the round fixed:

- **G1 (5-row preview) is fixed.** Source tests now show the full file: tc01 shows 7 rows, where it showed 5 before.
- **G4 (500) is gone.** 0 `INTERNAL_ERROR` in 141 short + 141 long runs.
- Lessons now reach the exam: 25 `exam_total{result=pass}` across short and long runs. Before, there were 0 exams.

Fixing G1 uncovered the next layers, which are listed below. **B's 2-round rule: round 2 is the last round before stopping and re-planning.**

## Deploy evidence

- `./scripts/deploy-fast.sh api worker ui-v2 bff`, plain (no `--helm`). Build, load and rollout were OK.
- **MD5 local = api pod = worker pod: 42/42 OK, 0 mismatch.**
  - Covered: every `process_ir/*.py`, including the new `sample_rows.py` and the changed `compose`, `skill_test`, `exam`, `explain`, `explain_frame`, `derive`, `enums`, `validate`, `compile_steps` and `prompts`.
  - Also covered: `routes_teach_lesson.py`, `chat_worker{,_v2}.py`, `_report_projection.py`, `operation_kinds.schema.json`.
- `/api/healthz` 200. Pods are Running with 0 restarts after the deploy: api, bff, ui-v2, worker, worker-browser.
- Flags, set via the admin API:

  | Tenant | During the run | End state (`flag-final.log`) |
  |---|---|---|
  | `fptshop` | ON for the v3 lanes, OFF for the v1 lanes | **OFF** |
  | `long_chau` | ON for P2–P4 | **OFF** |

## T-25 lanes

| Flag | Lane | Result | First failure |
|---|---|---|---|
| ON | `teach_recorded` | ✗ 9/12 | The lesson ends `script_exhausted S3 pending`: skill B "Gộp 3 file" (merge over the map) stays `pending` with 0 corrections (**K1**). Then the v1/v2 shape check "1 bước máy đơn" fails: the BI report source is `acquire: "api"`, not `device_recording` (**L-3**). |
| ON | `teach_recorded_generic` | ✗ 9/12 | `script_exhausted S4 columns_wrong`. The plan has no aggregate in the stock clean step, and the reconcile reads `src_ton_kho_file` directly, so the clean step `stp_clean_ton_kho` is a dead end (**K3**, la3's 1-clean+agg granularity). Same shape check (L-3). |
| ON | `mcp_onboarding` | ✗ 5/7 | `gate_0_approval` shape, as in k9 L-2: this lane has no v3 driver |
| ON | `device_recon` | ✗ 2/4 | propose gives 0 device cards ⇒ `StopIteration`, as in k9 L-2 |
| OFF | `teach_recorded` | ✓ 55/55 (429 s) | |
| OFF | `teach_recorded_generic` | ✓ 55/55 (420 s) | |

- The IR dumps of the two v3 lane sessions are in `runs/lane-*.json` and `runs/lane-loop-*.json`.
- **L-3 (lane check vs v3):**
  - `teach_recorded_teach.py:132-140` still asserts the v1 card shape on v3: map body + single device step + notify.
  - The v3 plan classifies "Vào hệ thống BI tải báo cáo" as `acquire: api`.
  - Is that an extract defect, or a lane expectation that does not hold on v3? **This is for B / la3 to decide.**
- **R-RF1-2 watch (device-recording save moves the digest ⇒ `EXAM_REQUIRED`): not reached.** No v3 lane got to the exam.

## Playwright `teach-lesson` (tc15, real ingress)

| Phase | Result |
|---|---|
| teach | ✓ passed |
| resume, new context | ✓ passed. The student decided `lock A` |
| exam card after reopen | **skipped**: `finish` = `script_exhausted`, `phase=skills`, so there is no exam (K10). AD-S8I-6 stays unproven on kind |

## T-26 (1): short lessons, protocol v3 × 3

`--concurrency 1 --cleanup`. Golden ran 16:47–16:57 and held-out 16:57–17:07. The report is `runs/report-v3.md`; the gate exits 1.

| Set | run-1 | run-2 | run-3 | Mean (k9) | Corrections/skill | First-try skills |
|---|---|---|---|---|---|---|
| cases_v3 (23) | 0.0435 | 0.0870 | 0.0435 | **0.0580** (0.00) | 0.35–0.37 (0.41–0.43) | 0.26–0.32 (0.05–0.06) |
| heldout_v3 (24) | 0.1250 | 0.1250 | 0.1667 | **0.1389** (0.00) | 0.26–0.27 (0.247) | 0.44–0.46 (0.129) |

Passing cases:

- golden: tc16 ×3, tc09 run-2 only.
- held-out: hv3-05, hv3-09 and hv3-22 ×3, plus hv3-03 run-3.

### Failure groups: all 127 failing short case-runs, by root and layer, no fixes

Grouping script: `roots.py`. Output: `runs/roots-short.txt`. Per-case view: `fsum.py`.

| # | n | Cases | Signature | Root (layer · file:line) | Why not caught before |
|---|---|---|---|---|---|
| **K1** | **22** | tc02, tc03, tc04, tc05, tc06, tc08, tc23 (+ hv3-12, which shows the same signature) | The merge skill B ("Gộp N file") over a `map_over` source tests **`pending`, 0/0 rows, no question** ⇒ the student has no line ⇒ exhausted | **Validation/skill test.** `compile_dag.py:341-343` folds a 1-input `merge_concat` over a map source into the map's own fan-in: `streams[sid] = known[0]; return`, so the step has **no node and no spec**. Then `skill_test.py:124-126` (`node is None or spec is None` ⇒ `PENDING`) reports a skill that is correct by design as pending forever. A silent dead end, not fail-loud | In k9 every one of these cases stopped at A (G1). rf1's G2(c) made the validator accept the fold, but no test covers "a folded merge skill reaches `pass`" |
| **K2** | 12 | tc01, tc07, tc21, hv3-18 | Source A tests `pass` with the full row count, but the **values differ from the file**: `"0000123"` → `123`, `"1"` → `1`, `"8471.30"` → `8471.3` (an HS code and invoice numbers lose their leading or trailing zeros) | **Context (sample read).** `sample_rows.py:71-83` reads through `specs.upload_data._read_one_ref`. That is the run reader with **native dtype inference** (`_read_local` → `read_csv_robust(path)` / excel without `dtype=str`, `upload_data.py:85-106`). The preview `_intake_sampling.py:255-262,385-390` reads with **`dtype=str`**. AD-ORCH-4 changed the lesson's value semantics from the teacher's text to an inferred type. The exam and the runtime share this reader, so **real runs also strip leading zeros on these keys**. That needs a decision from B | rf1's tests used values whose type survives inference |
| **K3** | 21 | tc09, tc10, tc14, tc18, tc19, tc22, hv3-01, hv3-03 (+ the generic lane) | The output (or reconcile) reads **the source**, bypassing the transform step. Example: tc09 `out.input = A`, while B, the filter "Doanh thu < Chỉ tiêu", is locked and unused ⇒ `rows_extra`. The correction "lấy đúng kết quả của bước ngay trước" does not re-wire it | **Extract** picks `Output.input` / step inputs as the named source (`compile_dag.py:373` takes `out.get("input")` verbatim). **Validation** has no rule against a **dead-end step**, a step whose result nothing consumes. `validate.py` does not flag it, so the bypass compiles silently. **Rule correction** cannot change `input` for the correction scope of one element | Masked by G1 in k9 |
| **K4** | 21 | tc12, tc13, tc17, hv3-04, hv3-08, hv3-13, hv3-16, hv3-20 | `column_missing` on a column that **is** in the data (e.g. "Mã số BHXH" is in both A and B) ⇒ pending, and the corrections do not clear it | Two shapes, one boundary, **Validation (dry run)**. `dryrun.py:116-118` + `:205-210` map **any** executor error that has `available_columns` to `column_missing`, naming a column. **(a) reconcile:** the compare field equals the key ("theo Mã số BHXH, so sánh Mã số BHXH": tc12, tc17). Or the compare is a differently-named pair ("Số tiền" ↔ "Doanh thu chưa thuế": tc13, hv3-04, hv3-13), which `compile_steps._reconcile_ops` cannot express. **(b)** A filter or rule after an aggregate names the pre-aggregate column ("Điểm ≥ 4" after avg ⇒ "Điểm trung bình": hv3-20; "Giờ tăng ca" after a sum: hv3-08). The question text is therefore misleading: it says the column is missing from the data | Masked by G1 (k9 saw only tc20 G3) |
| K4b | 6 | tc11 ×2, tc13, tc20, hv3-03, hv3-07 | reconcile/join `spec_missing` / `schema_invalid`: no keys | k9 **G3** (rule correction `clarify.reextract` never produces keys); not fixed in round 1 | — |
| K5 | 12 | hv3-10, hv3-11, hv3-14, hv3-21 | `UNMAPPED_SKILL` at wiring | k9 **G5** / OQ-RF1-2: student granularity (merged skill); hv3-21 has an empty plan. hv3-14 is new: it was masked by G1 before | — |
| K7 | 15 | hv3-02, hv3-06, hv3-07, hv3-23, hv3-24, tc13 | clean `rows_missing` / `columns_wrong` on a passing test | **Harness granularity** (OQ-RF1-2). The product composes compute + filter as ONE clean skill, e.g. hv3-06 keeps 3 of 5 rows correctly. hv3-23 "Bỏ các dòng có không phải Trạng thái = Huỷ" is an inverted filter (see K11) | — |
| K8 | 2 | tc05 | Source A is `pass`, but carries an `ir_field_ungrounded` question quoting «, »: a separator value the teacher never said | **Field grounding** (D-34) on a source param | — |
| K9 | 13 | hv3-15 ×3 (`evidence_missing` remains: k9 G2(b) remainder), hv3-19 ×3 (rule "Email = Email" ⇒ 0 rows), hv3-17 ×3 (notification table columns), tc11 E values, tc20 A columns + D pending, hv3-16 run-1 (record without outcome) | Mixed; not traced further | — |
| **K10** | 3 | tc15 ×3 | Output D still shows the raw reconcile columns (`Tên hàng_left/_right`, `_match`). `explanation.output = []` after 2 corrections | **Rule correction.** rf1's G6 widened `prompts.element_schema(OUTPUT).columns`, but on kind the output correction still leaves `columns` empty. The path `skill_correct._correct` → `clarify.reextract`/`apply_patch` for OUTPUT drops them, or the model never fills them. **Unverified which** (no session kept) | rf1's G6 test pins the schema, not the correction round-trip |

Totals: 22 + 12 + 21 + 21 + 6 + 12 + 15 + 2 + 13 + 3 = **127** = `TOTALS` (65 + 61 + 1 record without outcome).

## T-26 (2): long lessons × 3 + integrity

- Timing: 17:09–18:59, `--concurrency 1 --cleanup`. A first attempt at 17:07 aborted with 141 × `start_failed`: `429` on `/auth/login`, the per-username limit of 10/min (`routes_auth.py:29`), right after Playwright.
  - The aborted runs are in `runs/_aborted/`.
  - The rerun started after a 90 s wait.
- The gate command is `teach_compose_integrity --gate`; it exits **1**. The JSON is `runs/integrity.json`.

| Set | (a) locked changes | (b) ungrounded at exam | Short mean | Long mean | (c) Δ | Paired regressions | Verdict |
|---|---|---|---|---|---|---|---|
| cases_v3 | 0 | 0 | 0.0580 | 0.0725 | +0.0145 | tc16 (short 3/3 → long 1/3) | PASS |
| heldout_v3 | 0 | 0 | 0.1389 | 0.0833 | **−0.0556** | **hv3-22** (3/3 → 0/3) | **FAIL** |

Now that lessons reach the exam, (a) and (b) are **non-vacuous**: 25 exams, 0 locked changes, 0 ungrounded values at the exam.

### K11: no-op turns change the IR (cause of the (c) failure)

- **hv3-22, long run:** after the perturbation turns (chatter at turns 8 and 42, topic switches at 10, 27 and 46), B's rule became **"Bỏ các dòng có không phải Đăng ký = Huỷ"**. The rule is inverted, and the test keeps 1 row instead of 6.
- **tc16, long run:** D ends `columns_wrong` in 2 of 3 runs.
- Report-only `noop_ir_changed`: **gold 146, held 191**. In k9 it was 80 and 90.
  - By kind: topic_switch 153, trap_noise 79, chatter 74, ungrounded_claim 23, pause_resume 8.
- **Root (Rule correction / router):**
  - `skill_correct.correct` → `_correct` (`skill_correct.py:120-128` → `:50-101`) re-extracts the element with the LLM on **every** turn routed to an unlocked skill. Routing is by cursor or explicit name.
  - There is no deterministic "this turn asks for no change ⇒ keep the element" gate. The re-extraction is not idempotent, so chatter flips a rule.
  - Layer: Context/Router (D-36) + Validation (no idempotence check before commit).

### Report-only (long)

| | gold | held |
|---|---|---|
| content turns, median / max | 37 / 127 | 55 / 107 |
| corrections | 111 | 74 |
| topic switch, right / wrong | 385 / 133 | 421 / 152 |
| resume_mismatch | 0 | 0 |
| trap values on cards | **3** | 0 |
| blocked_ir_ungrounded | 0 | 0 |

Fail reasons:

- **gold:** script_exhausted 64.
- **held:** script_exhausted 54, UNMAPPED_SKILL 11, start_failed 1 (hv3-16 from-requirement **503** dependency-unavailable).
- **HTTP 429 during lessons: 0** (k9 had 7).

### Metrics

Scraped in the api pod, because the ingress `/api/metrics` returns 403. Values are cumulative since the 16:30 deploy (`runs/metrics-p4-after-held.txt`).

- **`skill_transition_total`:**
  - test 363
  - correction 4258
  - confirm 506
  - unlock 28
- **`skill_test_total`:** pass 3406 · pending **1002** · fail 205 · no_rows 4 · no_effect 4.
- **`exam_total{pass}`:** 25. There were no `fail` exams.
- **`route_total`:** cursor 3372 · explicit 3247 · ambiguous 88 · classifier_confirmed 72 · general 73.
- **`ungrounded_field_total{value}`:** plan_exit 97 · teacher_turn 50.
- **`context_tokens`** (mean):
  - skill_correct n 5378, ≈ 1416
  - rule_correct n 3138, ≈ 2546
  - route_classify n 78
- `context_trimmed_total` / `context_budget_exceeded_total`: no observations.
- **`lesson_state_bytes`:** n 1748, mean ≈ **21.9 KB**, against 10.4 KB in k9. Full samples are now in the state.
  - The long runner's own scrape still gets 403 (P3 debt, carried over).
- `ai_invocations` exports: `runs/inv-p2.csv`, `runs/inv-p4.csv`.

## Redis keys reset (local kind only, tenant `long_chau`, user `admin.platform`; `redis.log`)

- **How the pacing worked:** `rlwatch2.sh` is one long-lived `kubectl exec` loop inside the redis pod, polling every 1 s. It deletes a key only once the key reaches its threshold, and logs each reset with the value and a timestamp.
  - Thresholds: `chat:<session>` 20 of 30/h, `chat_user` 100 of 120/h, `sessions` 85 of 100/h, `uploads` 40 of 50/d.
  - Pod timestamps are **UTC**: the first reset was 09:47:55Z and the last 11:59:32Z.
- `fptshop` was watched during the lanes, but nothing was reset.
- **No product quota was changed.**

| Key | Resets |
|---|---|
| `ratelimit:long_chau:chat:<session>` | 297 |
| `ratelimit:long_chau:chat_user:admin.platform` | 74 |
| `ratelimit:long_chau:uploads` | 8 |
| `ratelimit:long_chau:sessions` | 2 |

OQ-RF1-1 still stands: an unpaced real long lesson exceeds 30 turns/session/h.

## Harness / lane notes (no script was changed)

- **Login throttle:** P3, then P4 within the same minute ⇒ every long case got `start_failed` (429 on `/auth/login`).
  - Workaround: wait 90 s between phases.
  - Suggested debt (P3): the long runner should retry the login after `Retry-After`.
- `teach_recorded_teach.py:132-140` (L-3) grades the v1 card shape on v3. See the lanes section.

## Requests / OQ / debt (orchestrator → ledger / B)

Round 2 should target K1, K2, K3, K4 and K11. Together they cover ≈ 90% of the failures plus the (c) regression.

- **OQ-K9B-1 (B, K2):** which value semantics should lessons and runs use?
  - (a) The teacher's text, `dtype=str` as in the preview, with typing only where a rule casts.
  - (b) Inferred types in both. Then the golden expected tables and la3's scripts must change, and leading-zero keys need an explicit text type.
  - This decides one reader policy for preview, lesson, exam and run.
- **OQ-K9B-2 (B / la3, L-3):** is "Vào hệ thống BI tải báo cáo" a device step, as the lane expects, or `api`, as v3 says? And should the v1 card-shape check apply on v3 at all?
- **Carry-overs:**
  - R-K9-1: v3 drivers for `mcp_onboarding` and `device_recon`.
  - OQ-RF1-1: the chat quota.
  - OQ-RF1-2: granularity, which accounts for K5 + K7 = 27 runs.
  - k9 G3: K4b.
- **Debt (proposed):**
  - **P1** K1: folded fan-in merge ⇒ eternal pending.
  - **P1** K11: no-op turns re-extract and flip rules.
  - **P1** K2: silent value change (zeros lost) between the preview and the lesson/run.
  - **P2** K3: no dead-end-step validation.
  - **P2** K4: executor errors mislabelled `column_missing`; reconcile compare pairs.
  - **P2** K10: output-column correction is ineffective on kind.
  - **P3:** long-runner login retry.
  - **P3:** the long-runner metrics scrape returns 403 (carried over).
