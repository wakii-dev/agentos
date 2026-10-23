# teach-compose-v2 — Stage 9 · k9c (re-measure after fix round 2)

> 2026-10-23 · agent k9c · worktree `tmp/wt-golden` @ `c4d1bef8` (clean; no product or harness code edited, nothing committed) · kind mutex held 20:10:00 → 23:05:28, then 23:06:31 → 23:06:51 for one extra Playwright pass (trap-released both times) · `--context kind-agentos` only.
> Measurement only. Scripts and raw runs: `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/tcv3k9c/` (k9b's `p1…p4*.sh` copied, plus `chain.sh`, `rlwatch3.sh`, `roots2.py`, `runs/`).
> **B's 2-round rule:** this was the last fix round. The gates do not converge ⇒ stop patching; the analysis below is for B.

## Verdict

| Gate | k9b (`e93b5b50`) | **k9c (`c4d1bef8`)** |
|---|---|---|
| R-24 exam pass, golden v3 ×3 (`--gate v3`, needs ≥ 0.9 / min ≥ 0.87) | 0.0580 / min 0.0435 — FAIL | **0.2898** / min 0.2609 — **FAIL** |
| R-24 exam pass, held-out v3 ×3 | 0.1389 / min 0.1250 — FAIL | **0.1667** / min 0.1667 — **FAIL** |
| R-34 integrity `--gate` | exit 1 (held-out (c) −0.0556, hv3-22) | **exit 1**: gold PASS (+0.0290), **held-out FAIL** (c) Δ −0.0417, paired regression **hv3-05** |
| Lanes, flag ON (v3) | 0/4 | **0/4** (`teach_recorded` 9/12, `teach_recorded_generic` 9/12, `mcp_onboarding` 5/7, `device_recon` 2/4) |
| Lanes, flag OFF (v1) | 2/2 | **2/2** (55/55 + 55/55) |
| Playwright `teach-lesson` | teach ✓ · resume ✓ · exam not measurable | teach ✓ · resume ✓ · **exam not measurable** (tc15 and an extra tc16 pass both end `UNMAPPED_SKILL` at wiring in the driver) |
| Lesson budget (qp1) | — | **0 × 429 on lesson turns** in 282 short + 279 long case-runs; `lesson_budget_exceeded_total` 0; no chat key created for lesson sessions |

Round 2 closed K1 (22 → 3, and the 3 are hv3-12, a different shape), K2 (12 → 0), most of K3 (21 → 6), and K11 (`noop_ir_changed` 146/191 → **44/11**; hv3-22 long 0/3 → 3/3). The newly visible dominant root is **K12, inverted drop filters** (see the groups).

## Deploy evidence

- **AD-K9C-1 (deviation from the brief, recorded):** the live helm releases had been redeployed at 19:34 from another worktree (`wt-cowork-win`). Their pods had **no `LLM_STRUCTURED_OUTPUT_*`** keys, and Keycloak now issues `https://agentos.test:8443/auth/realms/agentos`. Problem: this branch's `values-local.yaml` (and `origin/ci` `cc1c7024`) still carries **`agentos.localhost`**, not the `agentos.test` issuer the brief expected. A `--helm` deploy would therefore have switched the pods to a wrong issuer (401 for every user on the shared cluster). Instead:
  - I merge-patched **only** the four keys that `values-local.yaml` declares (`LLM_STRUCTURED_OUTPUT_{LIGHT,STANDARD,VISION,HEAVY}=json_schema`) into the helm-managed ConfigMaps `agentos-{api,worker}-config`. The next helm upgrade reconciles them.
  - Then a plain `./scripts/deploy-fast.sh api worker ui-v2 bff`. No secret.yaml was touched or symlinked.
- In the pods after the deploy (api + worker): the 4 keys `= json_schema`; `AGENTOS_KEYCLOAK_ISSUER=https://agentos.test:8443/auth/realms/agentos`. Admin login + flag API: 200.
- **MD5 local = api pod = worker pod: 51/51 OK, 0 mismatch.**
  - Covered: every `process_ir/*.py`, `routes_teach_lesson.py`, `chat_worker{,_v2}.py`, `_report_projection.py`, `operation_kinds.schema.json`.
  - Also the round-2/qp1 files: `_teach_lesson_quota.py`, `_teams_rate_limit.py`, `routes_teams_chat.py`, `routes_admin_teach_lesson_settings.py`, `config_tunables.py`, `teach_lesson_settings.py`, `specs/{upload_data,artifact_data}.py`, `llm_metrics_obs.py`.
- `/api/healthz` 200. All `agentos-*` pods Running, 0 restarts.
- **REQUEST R-K9C-1 (orchestrator / infra MR owner):** align `infra/helm/agentos-{api,worker,bff}/values-local.yaml` `AGENTOS_KEYCLOAK_ISSUER` with the Keycloak hostname the kind cluster actually serves (`agentos.test:8443`, per Cowork !20) on `ci`. Until then any `--helm` deploy from `ci`-based branches breaks login on kind.
- Flags (admin API), end state verified 23:08: **`fptshop` OFF, `long_chau` OFF** (`flag-final.log`).

## T-25 lanes

| Flag | Lane | Result | First failure · vs k9b |
|---|---|---|---|
| ON | `teach_recorded` | ✗ 9/12 | `script_exhausted S2 values_wrong` (k9b: S3 pending, K1 — **fixed**). The invoice clean step is `drop_rows not(eq "Hóa đơn bị hủy")`, an inverted filter (**K12**). Shape check L-3 unchanged (`src_bao_cao_ban_hang` not a device step) |
| ON | `teach_recorded_generic` | ✗ 9/12 | `script_exhausted S4 columns_wrong`. **K3 is fixed here**: the reconcile now reads `stp_clean_ton_kho`, which has the aggregate. A new open question `rule_no_effect` sits on `stp_clean_so_kho`, an identity rename. S4 not traced further. L-3 unchanged |
| ON | `mcp_onboarding` | ✗ 5/7 | `gate_0_approval`, as before (no v3 driver, R-K9-1) |
| ON | `device_recon` | ✗ 2/4 | propose gives 0 device cards ⇒ `StopIteration`, as before |
| OFF | `teach_recorded` · `teach_recorded_generic` | ✓ 55/55 · 55/55 | |

IR dumps: `runs/lane-ts_722682eebf5f.json`, `runs/lane-ts_a908381f7d7b.json`.

## Playwright `teach-lesson` (real ingress)

| Pass | teach | resume, new context | exam card after reopen |
|---|---|---|---|
| tc15 (k9b's case) | ✓ | ✓ (`lock A`) | skipped: driver `finish` = `UNMAPPED_SKILL`, `phase=wiring`, 11 turns |
| tc16 (extra pass; tc16 is 3/3 in the runner) | ✓ | ✓ | skipped: same, `UNMAPPED_SKILL`, 10 turns |

AD-S8I-6 is still unproven on kind. The same case passes 3/3 in `teach_compose_run` and fails at wiring in `tl_driver.py` ⇒ **suspected harness gap** (the k9 driver's `finish` path; H-1, unverified).

## T-26 (1): short lessons, protocol v3 × 3

`--concurrency 1 --cleanup`. Golden ran 20:26–20:37 and held-out 20:37–20:46. The report is `runs/report-v3.md`; the gate exits 1.

| Set | run-1 | run-2 | run-3 | **Mean** (k9b) | Corrections/skill | First-try skills | First-exam pass |
|---|---|---|---|---|---|---|---|
| cases_v3 (23) | 0.3043 | 0.3043 | 0.2609 | **0.2898** (0.0580) | 0.30–0.33 | 0.50–0.57 | 0.88–1.0 |
| heldout_v3 (24) | 0.1667 | 0.1667 | 0.1667 | **0.1667** (0.1389) | 0.26–0.27 | 0.48–0.51 | 1.0 |

Passing cases:

- golden: tc03, tc07, tc08, tc10, tc16 ×3; tc06, tc18 ×2; tc15 ×1.
- held-out: hv3-01, hv3-05, hv3-09, hv3-22 ×3.

### Failure groups: all 109 failing short case-runs, by root and layer (k9b: 127)

Script `roots2.py` (k9b's `roots.py` plus K10, K12, K13, K14 rules). Output: `runs/roots2-short.txt`. k9b's runs regrouped with the same classifier: `runs/roots2-k9b-short.txt`.

| # | k9c n | k9b n | Cases (k9c) | Root (layer · file:line) | Note |
|---|---|---|---|---|---|
| **K12** | **11** | 4 | tc01, tc02, tc13, tc18, hv3-23 (+ `teach_recorded` lane) | **Extract / rule correction (model) + Validation gap.** The teacher says "bỏ dòng Trạng thái = 'Đã hủy'" and the model writes `drop_rows: {not: {eq …}}`, a double negation that keeps only the cancelled rows (tc01 7 → 1). It shows to the student as "Bỏ các dòng có không phải …" or "Bỏ các dòng có … ≠ …". The `not` is lowered faithfully (`compile_rules.py:269`). Nothing checks the polarity against the teacher's sentence or examples (`validate.py:386` only checks shape) | New dominant root. Before, it was masked by K1/K2/K3. The golden says "Chỉ bỏ hoá đơn 'Đã hủy'" |
| K4 | 19 | 21 | hv3-04, hv3-08, hv3-13, hv3-16, hv3-18, hv3-20, tc20 | **Validation (static column flow)** `validate.py:451-465` (`column_issues`), now a typed reason. Three shapes: (a) a reconcile compare pair with different names (hv3-04 "Số lượng đặt" ↔ "Số lượng nhận", hv3-13): rf2 debt "compare pairs" (P2); (b) a name after aggregate/derive differs from the teacher's wording (hv3-08 "Giờ tăng ca", hv3-18 "kWh" vs "Tổng kWh", hv3-16, tc20); (c) hv3-20 "Điểm" is in A's columns but is still reported missing: **unverified** | Mostly unchanged |
| K7 | 15 | 11 | hv3-02, hv3-03, hv3-06, hv3-07, hv3-24, tc19 | **Harness granularity** (OQ-RF1-2): compute + filter in one clean skill. tc19 "Doanh số 12 tháng = 50.000.000" is an `=`/`≥` misread | Carried over |
| K5 | 13 | 12 | hv3-10, hv3-11, hv3-21, tc21, tc23 | `UNMAPPED_SKILL` at wiring (merged skill / empty plan, OQ-RF1-2) | Unchanged |
| K3 | 6 | 21 | tc09, tc14 | **Context (derive).** B (the filter) feeds only the notification D, and output C still reads source A. `derive.rewire_streams` (`derive.py:263`) rewires only a dead end that leads to an output. Here B is not a dead end (D consumes it), so neither `unused_step_output` nor the rewire fires. The correction "lấy đúng kết quả của bước ngay trước" keeps `input: A` | Residual of K3 |
| K10 | 4 | 3 | tc13, tc15 | Output columns wrong after the output correction (k9b K10; still unverified which side drops `columns`) | |
| K13 | 4 | — | tc12, tc17 | **Business check (rf2 new).** `ground_columns.py:348` `reconcile_compare_is_key`: "theo Mã số BHXH, so sánh Mã số BHXH". These goldens are **presence** reconciles (who is in A but not in B), so there is no compare column. The new question blocks a valid key-only reconcile, and the student's reply cannot satisfy it | Shape moved from K4 (k9b) to K13 |
| K4b | 4 | 6 | hv3-03, tc11, tc12 | reconcile `spec_missing` / `schema_invalid` (k9 G3) | |
| K1/K6 | 3 | 22 | hv3-12 | A 1-input `merge_concat` over a **non-map** source (`input_arity`): extract misses the second source | **K1 fixed** (map fan-in now tested) |
| K8 / K8b | 3 / 3 | 2 / — | tc05 (source «, ») · tc06, tc19, tc22 (output name ungrounded) | Field grounding (D-34) on an output/file name the model paraphrased | |
| K14 | 2 | — | tc22 | Exam fail (both exams `fail`; the injection case) | |
| K2 | 0 | 12 | — | — | **Fixed** (samples read as text) |
| K9 other | 22 | 13 | hv3-14 (aggregate to one row), hv3-15 (`evidence_missing`), hv3-17 (notification columns), hv3-19 ("Email = Email"), tc04 (S3 rows_extra), tc11 (`explain_mismatch`), tc20/tc21 (output pending) | Mixed; not traced further | |

Total: **109 = 45 + 51 golden/held `script_exhausted` + 13 `UNMAPPED_SKILL`**.

## T-26 (2): long lessons × 3 + integrity

- Timing: 20:49–23:05, `--concurrency 1 --cleanup`. The P3 → P4 login throttle was avoided with a 90 s pause.
- **0 × 429** on any lesson turn: 12 000+ lesson turns, up to 134 content turns per lesson, no pacing of chat keys.
- `start_failed` ×3 (hv3-16 ×2, hv3-24): `from-requirement` **503 DEPENDENCY_UNAVAILABLE**. k9b had 1.
- The gate command is `teach_compose_integrity --gate`; it exits **1**. The JSON is `runs/integrity.json`.

| Set | (a) locked changes | (b) ungrounded at exam | Short mean | Long mean | (c) Δ | Paired regressions | Verdict |
|---|---|---|---|---|---|---|---|
| cases_v3 | 0 | 0 | 0.2899 | 0.3188 | **+0.0290** | tc06 (2/3 → 1/3) | PASS |
| heldout_v3 | 0 | 0 | 0.1667 | 0.1250 | **−0.0417** | **hv3-05** (3/3 → 0/3) | **FAIL** |

Report-only:

- `noop_ir_changed`: **gold 44, held 11**; k9b had 146 and 191.
- topic switch right / wrong: 481/187 (gold), 452/180 (held).
- `resume_mismatch`: 0.
- trap values on cards: 3 (gold).
- `blocked_ir_ungrounded`: 0.

### K16: the hv3-05 regression (the cause of the (c) failure)

- **Short:** B is `keep_rows Có mặt in ["Có", "có"]` (the teacher said "không phân biệt hoa thường"), giving 7 → 4.
- **Long ×3:** the initial plan has `eq "Có"`, giving 7 → 3. The student then sends **12 corrections** to B, and the rule text never changes ⇒ `rows_missing` ⇒ exhausted.
- **Root (likely, not proven: no session was kept):** round 2's K11 gate, `skill_correct.py:121-123` (`_turn_grounds`).
  - A correction is stored only if the turn cites a value the change writes or removes.
  - A turn that asks for a **normalisation** ("không phân biệt hoa thường") names no new literal: `"có"` is only implied. So the gate discards the change as a no-op.
  - This is the AD-RF2-5 "undo gap" in another shape. The gate fixed K11's false changes, but it now also blocks true changes that are not literal.
- Layer: Rule correction (Validation gate before commit).

### Metrics (in-pod scrape, cumulative since the 20:11 deploy, `runs/metrics-p4-after-held.txt`)

**Lesson budget:**

- tokens 56.9 M over 9 509 charged turns.
- mean used ratio ≈ 0.096 of 3 M per sitting.
- `exceeded` 0.

**Lesson flow:**

- `exam_total`: **pass 63 · fail 5**. k9b had pass 25.
- `skill_test_total`: pass 3205 · pending 727 · fail 146 · no_effect 35 · explain_mismatch 17 · no_rows 1. k9b had pending 1002.
- `skill_transition_total`:
  - correction 3652
  - confirm 696
  - test 479
  - unlock 19
  - upstream_changed 1
- `route_total`:
  - cursor 4317
  - explicit 4228
  - ambiguous 151
  - general 106
  - classifier_confirmed 91

**Context and state:**

- `context_tokens` mean: skill_correct ≈ 1486 · rule_correct ≈ 2692 · route_classify ≈ 616.
- **`context_budget_exceeded_total{rule_correct}` 5** (first non-zero).
- `lesson_state_bytes` mean ≈ 24.2 KB.
- `ungrounded_field_total{value}`: teacher_turn 263 · plan_exit 104.

**Exports:** `ai_invocations` in `runs/inv-p2.csv` (P2) and `runs/inv-p4.csv` (27 596 rows).

## Redis keys reset (local kind only, tenants `long_chau`/`fptshop`, `redis.log`)

- `rlwatch3.sh` (one in-pod loop, 1 s poll) **only observed chat keys, it never reset them**. No lesson session created a `ratelimit:*:chat:*` key, so the lesson budget replaced the turn quota as designed.
- Resets of non-chat quotas:

  | Key | Resets |
  |---|---|
  | `ratelimit:long_chau:uploads` | **5** (at 40 of 50/day) |
  | `ratelimit:long_chau:sessions` | **2** (at 85 of 100/h) |

  Timestamps are in UTC: 13:34:52Z … 15:55:54Z.
- **Leftover found and killed:** k9b's in-pod `rlwatch2` loop (pid 389919) had kept running since 18:59. Its client was gone, so it logged nowhere. It was killed at 23:06, together with mine (pid 2270514).
  - It could have reset chat keys at ≥ 20, but no chat keys existed for lesson sessions.
  - Its first reset would have hit a closed pipe, and the loop was still alive, so it most likely never fired during this run.
  - Proposed debt: **P3**, a watcher must kill its in-pod loop on exit.
- No product quota or setting was changed.

## Harness / lane notes (no script in the repo changed)

- **H-1:** `tl_driver.py` (k9 scratch driver) `finish` ends `UNMAPPED_SKILL` at wiring for cases the runner passes ⇒ the exam card stays unmeasured. Fix it in the driver before the next Playwright pass.
- Login throttle (10/min/user) again hit `flag.py` right after Playwright: one 429 on `/auth/login`. The flag was already OFF; it was re-verified a minute later.

## Requests / OQ / debt (orchestrator → ledger / B)

- **Stop rule:** round 2 was the last round. Gates: golden 0.29, held-out 0.17 (need 0.9) ⇒ **no convergence. Bring B the analysis + alternative concepts** (memory: two rounds then ask).
- Groups for B, ordered by weight (≈ 85 % of the 109):

  | Group | Share | What B decides |
  |---|---|---|
  | K12 inverted filters | 11 | A deterministic polarity check: the drop/keep literal must match the teacher's examples ("B-02 Huỷ ⇒ bỏ"). Or ban `not` under `drop_rows` in the rule schema |
  | K4 column naming | 19 | Compare pairs, and post-aggregate names |
  | K7 + K5 granularity | 28 | OQ-RF1-2 |
  | K13 key-only reconcile | 4 | Presence reconcile without a compare column |
  | K16 / K11 gate | the integrity fail | How to accept non-literal corrections |
  | K3 residual | 6 | Branch to notification vs output |

- **R-K9C-1:** issuer in `values-local` (see Deploy).
- **OQ-K9C-1 (B):** keep the `reconcile_compare_is_key` question for presence-only reconciles (tc12/tc17), or treat "same key, no compare" as an anti-join?
- **Debt (proposed):**

  | Sev | Item |
  |---|---|
  | P1 | K12 inverted drop filter, no polarity validation |
  | P1 | K16 K11-gate drops non-literal corrections |
  | P2 | K13 |
  | P2 | K3 residual (`rewire_streams` scope) |
  | P2 | K4(c) hv3-20 column present but reported missing (unverified) |
  | P3 | H-1 tl_driver wiring |
  | P3 | watcher in-pod loop cleanup |
  | P3 | `context_budget_exceeded{rule_correct}` 5 (watch) |

- Carry-overs unchanged:
  - R-K9-1: v3 drivers for `mcp_onboarding` / `device_recon`.
  - L-3 / OQ-K9B-2: BI source `api` vs device.
  - OQ-RF2-1: runs read as text.
  - The long runner's metrics scrape returns 403.
- PG test DBs: none created (no pytest run). No `--helm`, no secret files touched.
