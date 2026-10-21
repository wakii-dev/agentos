# tax-reconciliation-onboarding — Stage 3 (T-5: E2E on kind + intent over the ingress) — handoff

> Spec `docs/specs/tax-reconciliation-onboarding.html` · T-5 · checks R-1, R-2, R-4, R-5, R-6, R-7, R-8.
> Reads stages 1a, 1b, 2c, 2d. Branch `feat/v3-tax-recon-onboarding`. **NOT committed.**
> api + worker were redeployed to `kind-agentos` after every fix. Each time the rollout and `/api/healthz` were checked, and so was the deployed source, with `kubectl exec … grep`.
> Owner: KhoiPD@fpt.com · 2026-10-20

## 0. Verdict

| Deliverable | State |
|---|---|
| Regression: quick lanes, plus `teach` and `kb` | ✅ No net-new red. Two lanes needed attention. **device1** first failed on a pre-existing contract bug; it was fixed (§3 F-1) and passed 48/48. It is also not re-runnable back to back (§4 I-2). **kb** has 1 pre-existing red (§4 I-3). |
| New lane `device_recon` (`scripts/e2e/device_recon_e2e.py`, `make e2e-device-recon`) | ✅ 24/24 through the real ingress. Four product bugs found and fixed on the way (§3 F-2…F-4, F-5). |
| Intent golden over the ingress (`scripts/e2e/intent_chat_e2e.py`, `make e2e-intent-chat`) | ❌ **Gate not met.** Strict is **0.943** on both the Portal and Cowork doors (target 0.95). **false_run = 0** on both (met). It started at 0.357 / 0.357. Per-group root causes are in §2.3. I stopped at the 2-attempt rule (rules §13.3.6); the remaining groups need a decision from B. |
| KB golden compare | ⚠️ A small run is done (§2.4). **No previous v3 run exists to compare against**, so this run is the baseline. |

## 1. Regression lanes (real output lines)

Previous results (`v3-overnight-fe-device-stage-4-done.md`): golden2 50/50 · device1 48/48 · teach_byot 25/25 · device2 17/17 · parity 20/20 · teach 19/19.

**Quick run, before any fix** — `tmp/e2e-local/20261020-191819-50334`:
```
golden2     PASS   50/50     33s
teach_byot  PASS   25/25     7s
device1     FAIL   14/23     183s   FAIL O-1 chạy tới cuối — ConnectionClosedOK: received 1001 (going away) core_unavailable
device2     PASS   60/60     12s    (the lane grew to 60 checks in dda183c; this is not a regression)
parity      PASS   20/20     15s
```
- device1 is a NEW red compared with stage 4. It was reproduced, and the root cause is §3 F-1.
- After the fix — `tmp/e2e-local/20261020-194000-88233`: `device1 PASS 48/48 checks, 161s`.

**Full run, with the new lane and the real-model lanes** — `tmp/e2e-local/20261020-205706-64198`:
```
golden2     PASS   50/50   · teach_byot PASS 25/25 · device2 PASS 60/60 · device_recon PASS 24/24
parity      PASS   20/20   · teach      PASS 19/19
device1     FAIL   29/35   (stale jobs from the previous device1 run — §4 I-2)
kb          FAIL   14/15   ✘ kb.spec.ts:168 › 6 · upload văn bản … — Error: chưa có token trong localStorage
```
After cleaning up, I re-ran — `tmp/e2e-local/20261020-210931-9160`: `device1 PASS 48/48` · `kb FAIL 14/15` (the same pre-existing red, §4 I-3).

## 2. Goldens

### 2.1 Lane `device_recon` — last full run (`…205706…/device_recon.log`)

The lane runs as `e2e-api-peer`; see §4 I-1 for why not `finance.lead`.

```
[PASS] T chat 'dạy em …' ⇒ thẻ mở phiên Dạy việc — intent=teach session=ts_…
[PASS] T propose ⇒ 4 bước máy + gộp + đối soát — bao_cao_he_thong_b, tep_cong_thue_mst_01..03, op_0_premerge, op_0_reconcile, report_output, notify_0
[PASS] T 4 bước có bản ghi, 3 bước MST dùng CHUNG 1 bản ghi — {"tep_cong_thue_mst_01": "rec_6b78…", "…_02": "rec_6b78…", "…_03": "rec_6b78…", "bao_cao_he_thong_b": "rec_c281…"}
[PASS] T sửa quy tắc đối soát (khoá + dung sai) qua form Đặc tả — HTTP 200
[PASS] T kích hoạt ⇒ quy trình published có chủ — HTTP 200 wf_…
[PASS] T định nghĩa có 4 bước máy, KHÔNG chép bước ghi vào định nghĩa — …__device→rec_… (real ids, no steps)
[PASS] R bước MST-E2E-02 dừng chờ đăng nhập, run KHÔNG fail — run=running waiting=1
[PASS] R 'Tôi đã đăng nhập' ⇒ job về hàng đợi — HTTP 200
[PASS] R 4 job replay_web, bước lấy từ bản ghi (không từ định nghĩa) — mst=['-', 'MST-E2E-01', 'MST-E2E-02', 'MST-E2E-03']
[PASS] R đúng 4 dòng edge_jobs (job chờ đăng nhập được dùng lại) — rows=4
[PASS] R run succeeded
[PASS] R báo cáo: khớp / lệch / chỉ một bên đúng số tính tay — got={'match': 6, 'mismatch': 2, 'missing_left': 2, 'missing_right': 2}
[PASS] C lỗi nằm ở bước nạp tệp MST 03 — tep_cong_thue_mst_03|failed|[?:fetch] cannot unwrap .zip download 'output.zip': Tệp .zip hỏng hoặc không đọc được.
[PASS] C gộp/đối soát KHÔNG chạy
[PASS] M run failed, bước máy báo recording_missing — tep_cong_thue_mst_01__device|EdgeRecordingUnusable: recording_missing: …
[PASS] M không có job nào được xếp hàng cho máy — rows=0
24/24 checks passed
```

**How the lane works**
- Shape: 3 device steps replay ONE recording, with fixed param `mst` set to 3 values. A 4th device step is separate. The 3 are unioned and then reconciled against the 4th on key `so_hoa_don` with tolerance 1000 on `tien_thue`. The rule is edited through `PATCH /teach/{sid}/skills/{id}/spec`.
- What is simulated: the Cowork host, as in device1, and the analysis. `fixtures/device_recon/analysis.json` is written into `team_sessions.analysis`; it is a deterministic double of the model step and the only write that does not go through the API.
- What is real: everything after that — the chat teach opener, propose, `POST /devices/recordings` + `attach`, activate/compile, Temporal, `edge_dispatch`, the gateway WSS, the presigned MinIO PUT, `load_download_frame`, merge, reconcile, and `GET /runs/{id}/reconciliation`.

**Fixtures**
- Synthetic and PII-free, in `scripts/e2e/fixtures/device_recon/`: 3 portal files (2 sent as xlsx built from csv, 1 as csv) and 1 csv from system B.
- The expected counts were worked out by hand in the script's `EXPECTED`.
- `secret-scan.sh` on all new files: `BLOCK=0 WARN=0 INFO=0 CLEAN`.

**Other behaviour**
- At the end the lane deprecates the workflows it published, so they never join the user's intent candidates. Before this cleanup existed, they did.
- `awaiting_login`: the simulated host reports `degraded/login_required`. The job is listed under `/devices/jobs/waiting`, `/retry` re-queues the same job, and the run finishes.

### 2.2 Intent golden over the ingress — the 70 blind items, user `finance.lead`

The golden's 3 workflows were created through the teach path (`wf_afce64eddab4`, `wf_47506a9aede5`, `wf_63cfab5b538e`). Each turn is graded from its `intent_event` row (`t0_top`, `t1`, `decision`, `target`).

| run | door | strict | router_t0 | t1_strict (escalated) | lenient | false_run |
|---|---|---|---|---|---|---|
| run1 (before) | portal / cowork | 0.357 / 0.357 | — | — | — | 0 / 0 |
| run2 (+F-6 RBAC) | portal / cowork | 0.843 / 0.814 | 0.600 | 0.783 (46) / 0.739 | 0.871 / 0.843 | **3 / 4** |
| run3 (+F-7 mood) | portal / cowork | 0.914 / 0.929 | 0.614 | 0.897 (29) / 0.931 | 0.943 / 0.957 | 1 / 1 |
| run4 (+F-8 redactor) | portal / cowork | 0.943 / 0.929 | 0.629 | 0.929 (28) / 0.893 | 0.971 / 0.957 | **0 / 0** |
| **run5 (+F-9 T1 twins)** | **portal / cowork** | **0.943 / 0.943** | 0.629 | 0.929 (28) / 0.929 | 0.971 / 0.971 | **0 / 0** |

**run1 notes**
- run1 is not a fair "before" number, for two reasons:
  - **HTTP 429**: the per-user chat quota hit after 25 turns. The runner now honours `Retry-After`.
  - Every workflow and status turn fell back to KB: the RBAC bug F-6.

**run5 by class (portal)**
- kb 1.000 · workflow 0.889 · status 0.875 · teach 1.000.
- Results are in `tmp/intent-chat/run5/{portal,cowork}.jsonl`.

**Latency**
- p50 is about 0.5 s on a T0 route and 0.8–1.8 s with T1.

**Caveat (rules §7.3)**
- F-7…F-9 were measured on the same golden that exposed the misses. No independent held-out set exists for these routes, so 0.943 may be optimistic.

### 2.3 Remaining misses in run5 (4 turns, both doors) — root cause by group

| Group | Turns | Root (layer) |
|---|---|---|
| G-A: bare `status` vs `status:<id>` | cr-048 "sao kê chạy tới đâu rồi em" ⇒ `status`; cr-059 "check trang thai giup em voi" ⇒ `status:wf_63cf…` | **Context.** The router has no deterministic signal for whether a progress question *names* a workflow. Bare-`status` pack examples and per-workflow `status:` examples overlap. Both labels are read-only, so lenient counts them as correct. Fix options for B: (a) one status kind that lists every run and ranks the named one first; (b) a name-overlap grounding feature. |
| G-B: command routed to KB by T1 | cr-037 "chay quy trinh sao ke ngan hang" ⇒ `kb:default` | **Decision tier.** The command is typed without diacritics; the T1 model picks KB over the accented title "Đối soát sao kê ngân hàng". T0 top-1 was correct (`workflow:wf_afce…`, `mood_imperative`). |
| G-C: verb outside the imperative heads | cr-043 "tổng hợp phép tháng trước luôn nhé" ⇒ clarify (T0 top `kb:default`) | **Context.** "tổng hợp" is a work verb but not in `IMPERATIVE_HEADS`. A clarify is the safe outcome. |

**Additional finding: the KB golden turned a translation request into a teach session**
- In the KB golden (§2.4), `g_oos_000054` "Dịch đoạn này sang tiếng Nhật giúp mình với" was routed to `teach` by T1 (p = 0.9995).
- That opens a draft session for an out-of-scope request. The cause: `out_of_scope` is not among the T1 options when the top-k is filled by kb, teach and workflow labels.

### 2.4 KB golden — small run through the ingress

- **Command:** `kb_golden_run --limit 20 --sample-seed 7 --concurrency 2 --max-cost-usd 0.5`.
  - It ran through a loopback-resolve wrapper, because `agentos.test` has no hosts entry.
  - The golden file is `/private/tmp/golden-c8-check/conversations.jsonl` (built 2026-10-17; company text, not in the repo).
  - Output is in `tmp/kb-golden/run1`.
- **Score:** 30 turns.
  - Overall: strict verdict 0.733, lenient 0.767, answered 0.467, citation on answered 0.929, leaks 0, errors 0, p50 1.28 s.
  - `excl_qa_sheet`: strict 0.600, lenient 0.650.
  - Persona gate: pass.
- **Routing:** 29 of 30 turns stayed on the KB path. The one diverted turn is the out-of-scope `teach` turn above.
- **No compare:** no previous v3 run exists, so this run is the baseline for T-6. `kb_golden_report --compare` needs a second run.

## 3. Fixes (each with a test that fails when the fix is reverted; each red was run for real)

| # | Group (failures) | Root (file:line) | Fix | Test |
|---|---|---|---|---|
| F-1 | device1: every channel closed with `core_unavailable`; resume returned **422**. Pre-existing on HEAD (commits 384296f/bc3f1fa). It was proven in a clean HEAD worktree: `ResumeBody` rejects `null`. | `services/api/_devices_internal.py:71`: `EdgeFrameAuth.last_seq_*` are optional, the gateway forwards them as `Option<u64>` → `null`, and `ResumeBody` required an int. | A `null` value means "nothing reported yet", which is 0. | `test_de_channel_seq.py::test_resume_accepts_a_host_that_reported_no_seq_yet` |
| F-2 | device_recon activate returned **500** `uq_workers_display_name_ci`. | `services/api/_provisional_recording_binding.py:70` (stage 1b `_bind_card`): it minted a roster `workers` row named after the persona, and persona names come from a small pool. | Drop the roster write. The binding's record is `teach_step_recordings`. | `test_device_recordings_teach_binding.py::test_binding_a_step_mints_no_roster_row_…` |
| F-3 | The published definition still had `rec_pending_*` on all 4 device steps, so every run failed with `recording_missing` even though the recordings were bound. | `services/runtime/ai/activate_flow.py:333`: it re-read the STORED proposal, not the one the contract gate bound. | `activate_workflow(team_proposal=…)`; the route passes the bound proposal (`routes_teams_activate.py:238`). | `test_teach_device_steps.py::test_activation_publishes_the_recordings_…` |
| F-4 | All 4 machine steps collapsed into ONE `run_steps` row (`step_id='edge_dispatch'`). | `services/runtime/worker_activities.py:426`: the direct-execution path keyed on the activity NAME. | Key on `task_id`, the node id. | `test_activity_run_steps_per_node.py` |
| F-5 | device_recon jobs were leased by B's real Cowork app ("Máy macos", `finance.lead`), which refused them (`allowlist_miss`). | Environment: `replay_web` is a default capability. | The lane runs as `e2e-api-peer` (`E2E_RECON_USER`). | the lane itself |
| F-6 | Intent: every workflow and status turn went to KB (strict 0.357). | `services/runtime/intent/context.py:49`: RBAC used `owner_sub` only. Teach activation writes `created_by` + `personal`, so the person who taught a workflow could not route to it. | Use the ONE owner rule (`owner_of`): `owner_sub`, else `created_by`. | `test_tb_perm_intent_door.py::test_my_own_taught_personal_workflow_…` |
| F-7 | Two groups. (1) teach→kb on 5/11 turns: T1 read "dạy em …" as KB, and "việc tự động" (a noun) was a teach marker. (2) status→**run** on cr-047/049: false runs. | `intent/router.py:165,200`, `intent/mood.py:42,67,120`: the deterministic mood was not used to choose between a label and its read-only sibling. | `_mood_label` handles progress questions (`STATUS_MARKERS` + the "đã … chưa" frame ⇒ `status:<id>`) and create requests (⇒ `teach`). It only produces read-only labels. Creation verbs were added to the imperative heads, and the noun was removed from the teach markers. | 4 tests in `test_intent_router.py` |
| F-7b | false_run on "cần quyền gì", "gồm những bước gì". | `ai/kb_answer_router.py:253`: "gì" was only matched next to fixed words. | Whole-word `\bgi\b` added to the shared marker set. | `test_intent_router.py::test_what_questions_…` |
| F-8 | Unaccented turns were masked: "doi soat thue xong chua" → "doi soat thue «NAME_1»". This garbled routing for 4 turns. | `ai/redactor.py:296,302`: Vietnamese was detected by diacritics only, so the English NER masked lowercase words as PERSON. | Detect unaccented Vietnamese with a closed word set; real Title Case names are still masked. | `test_redactor.py::test_unaccented_vietnamese_is_not_masked_…` |
| F-9 | cr-037 "chay quy trinh …": T1 picked the `status:` twin of the workflow. | `intent/gateway.py:286`. | On a command that is not a progress question, the `status:*` twins are left out of the T1 options. | `test_intent_chat_kinds.py::test_a_command_is_not_offered_the_read_only_status_twin` |

None of these fixes adds prompt text.

### Lane infrastructure
- New: `scripts/e2e/device_recon_e2e.py`, `scripts/e2e/intent_chat_e2e.py`, and `scripts/e2e/fixtures/device_recon/*`.
- `scripts/e2e-local.sh` has new lanes: `device_recon` (quick) and `intent_chat` (full run only).
- `Makefile` has new targets `e2e-device-recon` and `e2e-intent-chat`.

### Backend tests
- Commands use `127.0.0.1:5434`.
- 169 related files, `-n 4`: **17 failed, 3313 passed, 5 skipped, 8 errors**.
- The same 17 + 8 fail on a clean HEAD worktree (`git worktree add --detach`):
  - `test_worker_result_failure` ×8 and `test_worker_memory_activation` ×7: `module 'services.runtime.worker' has no attribute …`;
  - `test_worker_sot_seed` errors;
  - `test_spec_workflow::…divergent…`;
  - `test_rc6_…`.
- So the branch adds no net-new red.
- `ruff`: clean on every changed file. The one remaining F401 is in the untouched `comprehensive_reconciliation_e2e.py`.
- Size budgets: `redactor.py` 500/500, `kb_answer_router.py` 500/500, `activate_flow.py` 675 ≤ ratchet 678.

## 4. Open issues (suggested ledger rows; the orchestrator owns TECHDEBT/tracker/spec)

1. **I-1 [P2] Real Cowork shares the test user.** B's own Mac is linked as `finance.lead` and holds `replay_web`.
   - Any lane that queues `replay_web` jobs for `finance.lead` reaches that laptop. It refused them (`allowlist_miss`) — 4 jobs during this stage, before I switched the lane's user.
   - Keep device lanes on users that have no real machine linked.
2. **I-2 [P1, pre-existing] A cancelled or failed run's queued edge job is still leased to a laptop.**
   - Cause: `devices/jobs.py::lease_next` does not check the run's status.
   - Effect: a cancelled shift can still run on the person's machine. It also makes device1 non-re-runnable, because its O-1r scenario leaves a queued job that the next run's O-3 receives (29/35 here).
   - For this stage I settled the stale jobs and cancelled the leftover `wf_device_sample` runs through the API (as `finance.lead`), using a throwaway machine. These were test artefacts from this session.
   - Fix at the generic tier: `lease_next` skips and closes jobs whose run is terminal. device1 should also clean up its own runs.
3. **I-3 [P2, pre-existing] kb lane test 6 fails.**
   - `e2e/helpers/kb.ts:245` reads `localStorage["agentos-v2.token"]`, but T-36 moved the token out of `localStorage`.
   - Both sides are byte-identical to HEAD.
4. **I-4 [decision for B] Intent gate 0.943 < 0.95.** See §2.3 G-A/G-B/G-C. A held-out set written by an independent agent is needed (rules §7.3) before trusting the number.
5. **I-5 [P2] Out-of-scope requests can open a teach session** (§2.3): `out_of_scope` is not offered to T1.
6. **I-6 [P2] Legacy provisional binding has the same pattern as F-2.**
   - `_provisional_recording_binding.py` (heuristic path, HEAD code) still inserts a `workers` row with the persona display name, so the same collision is possible on that path.
   - `_hydrate_recording_bindings` also reads `workers.config_json` keyed by a slug skill id across sessions, which can leak a recording between sessions with the same source names.
7. **I-7 [P3] Teach activation writes an empty description** (`activate_flow.py` INSERT `""`), so the T-30 examples come from the name only (R-2 says name + description).
8. **I-8 [P3] Cleanup done in this stage:**
   - 7 `e2e-recon-*` workflows deprecated (5 owned by `finance.lead`, 2 by `e2e-api-peer`; they had polluted the intent candidates);
   - 20 test runs of `wf_device_sample` cancelled (12 + 6 + 2), and 6 stale queued jobs settled.
   - All through the API.
9. **Not done:** spec §Tasks, tracker, TECHDEBT and user guides (T-7). R-6 "no secret in DB/log/payload" is verified only for the simulated payload (no `{{runtime` in it, `mst` only). The full DB/log sweep belongs to T-6.

## Orchestrator re-verification (2026-10-20 21:25)

- `make e2e-device-recon` → **24/24 PASS** (20 s), matches the agent.
- `make e2e-intent-chat` → **GATE FAIL**: portal and cowork each strict **0.914**, false_run **2** (the agent reported 0.943, false_run 0).
  - Misses: cr-033 and cr-038 routed to `wf_19f9d81ab91f` "**e2e-ui-mvgrcehu Đối soát sao kê**". That is a published workflow left by a UI E2E lane at 21:08, created after the agent's measurement; activating it generated intent examples. Also missed: cr-037 → kb, cr-043 → clarify, cr-048 / cr-059 status granularity (the 4 known §2.3 items).
  - Two root causes, both ledgered:
    - **TD-0613**: lanes do not retire what they publish, so the intent corpus picks up test data.
    - **TD-0614 (P1)**: near-duplicate workflow names should clarify rather than pick one. Today the confirm card still stops it, so nothing runs silently.
- T-5 stays 🟡 until TD-0613/0614 are fixed and the golden is re-measured on a clean tenant.
