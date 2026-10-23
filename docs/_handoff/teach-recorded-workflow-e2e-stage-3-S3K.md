# teach-recorded-workflow-e2e — Stage 3 · S3-K (T-11: real E2E lane on kind with mock sites)

Owner: KhoiPD@fpt.com · 2026-10-22 · agent `teach_s3k` · branch `feat/v3-teach-recorded-workflow` (uncommitted, nothing staged)

Harness: **Validation / Observability** (the lane is the measurable outcome of R-1…R-20) — and, for the ten
product defects it found, the component each fix lives in (§3).

## 0. Exit gate (run 2026-10-22, kind-agentos, branch images deployed with `deploy-fast.sh --helm api worker` + `ui-v2 bff edge-gateway`)

`make e2e-local -- --only teach_recorded,teach_recorded_generic,device_recon,device1,device2,mcp_onboarding,teach`
(log dir `tmp/e2e-local/20261022-064242-65661/`):

| lane | result |
|---|---|
| **teach_recorded** (einvoice) | **PASS 53/53 checks** (404 s) |
| **teach_recorded_generic** (warehouse, R-17) | **PASS 53/53 checks** (415 s) |
| device_recon | PASS 26/26 |
| device2 | PASS 60/60 |
| mcp_onboarding | PASS 50/50 |
| device1 | FAIL 29/35 in that run → **PASS 48/48** on a clean rerun (`tmp/e2e-local/20261022-072613-71182/`) — §5 |
| teach (real model) | FAIL 10/11 — tenant upload quota 429, not this branch — §5 |

Playwright project `teach-recorded`: **2 passed** inside the lane (U row); standalone `npx playwright test
--project=teach-recorded` ⇒ 2 skipped (env-driven, like `mcp-write-confirm`). `npm run check:e2e` clean.
kind-lock released after every deploy/run (`scratchpad/teach_s3k/lane.sh` holds it with a trap).

## 1. Files

| File | What |
|---|---|
| `scripts/e2e/teach_recorded_e2e.py` (new, 195) | driver: setup (S), scenario order S → T → R → U → P → Z, teardown (retire, restore tenant config, revoke machine) |
| `scripts/e2e/teach_recorded_teach.py` (new, 460) | D-1 two doors, T-1 compose, T-2/T-3 record + noise + typed params, T-4 test replays, T-5 rules + list + trial + activation |
| `scripts/e2e/teach_recorded_run.py` (new, 450) | R-0…R-12 runs, U (Playwright), P-1…P-6 schedule with expired sessions, Z-1/Z-2 scans |
| `scripts/e2e/teach_recorded_host.py` (new, 356) | simulated Cowork host: real Chromium (`playwright` python 1.59) per profile dir, replay rules of `replay.ts` (login detection before every step, account check before its step, click→download), `replay_test` report/screenshot uploads, `session_probe`, `open_login` |
| `scripts/e2e/teach_recorded_steps.py` (new, 145) | recordings (sign-in phase masked + 3 noise steps), typed param schema, rule-table loader |
| `scripts/e2e/teach_recorded_api.py` (new, 187) | SSE subscriber per door, tenant_config set/restore (product write door, in the api pod), FPT Chat stub control, DB-dump + log secret scan, `/metrics` names |
| `scripts/e2e/mock_sites/{__init__,sites}.py`, `sites_config.json` (new) | portal (N accounts, captcha stub, "Tài khoản đang đăng nhập", from–to form, xlsx per account+range) + report site (signed in once, UTF-16 csv); `/__debug/jars`, `/__control/{expire,break,reset}` |
| `scripts/e2e/mock_sites/fptchat_stub.{py,yaml}` (new) | in-cluster FPT Chat stub (ConfigMap + `mcp-mock:dev` image, ClusterIP only, never stores the bot token) |
| `scripts/e2e-local.sh` | lanes `teach_recorded`, `teach_recorded_generic` (full run only), Playwright pre-flight |
| `Makefile` | `make e2e-local -- <args>` / `make e2e-local-quick -- <args>` pass args to the script (no-op rules for the extra words) |
| `services/ui-v2/e2e/teach-recorded.spec.ts` (new) + `playwright.config.ts` (project `teach-recorded`) | step cards (recorded counts, "Chạy thử đạt" + 5-row preview, step list region "Các bước đã ghi", no noise hint left, typed params), activated workflow page, run summary, `run_result` card numbers |
| `infra/helm/agentos-{api,worker}/values-local.yaml` | local overlay only: `AGENTOS_FPTCHAT_BASE_URL` → stub (both), worker dummy bot id, api NetworkPolicy egress to the stub pod |
| product fixes | §3 (10 defects) + tests `services/tests/test_teach_rec_s3k_*.py` (9 files, 19 tests) |
| fixture | `services/tests/fixtures/teach_recorded/build_fixtures.py` + regenerated `rules.md` ×2 (canonical op vocabulary; data files byte-identical, sha256 checked) |
| tests edited (module behaviour changed) | `test_teach_rec_replay.py`, `test_teach_rec_s2l_replays.py`: the "recording edited" simulation now bumps `current_version` (the evidence pin, §3 #3) |

## 2. Lane design (what is real, what is simulated)

Real: ingress `https://agentos.test:8443`, Keycloak password grant (user `e2e-api-peer`), `/kb/chat` intent, teach
routes, composer, recordings/params/steps routes, test replays, trial Mode B, activation, Temporal runs + schedule,
edge gateway channel (Ed25519 machine, policy pack enforced), MinIO uploads, map expansion, merge/transform/
reconcile/report, run summary, notify → FPT Chat client → **in-cluster stub**, probes + notices + `open_login`,
run/teach SSE, `/metrics`, Postgres.
Simulated (as `device_recon` / `mcp_onboarding`): the **analysis** (T-0 fixture double `compose_analysis.json`,
target URLs pointed at the mock sites) and the **machine** (Python host + real headless Chromium). The person's
sign-ins are typed by the lane in the right profile. The rules (R-9) are applied from the T-0 rule table through
the spec form (`PATCH …/skills/{id}/spec`); the chat rule loop itself (`check_rule`, model) is not driven here.
LLM tier = cluster config (H100 `gemma-4`); only `/kb/chat` routing, the D-1 chat turn and the optional
narrative touch the model — nothing graded depends on model output.

Assertions (53 per variant): S-1…3 setup · D-1 ×4 (Cowork turn → Portal 0.02 s; Portal draft edit → Cowork 0.02 s;
409 stale) · T-1 ×4 (8 resp. 9 top-level nodes, list proposal fresh/3 rows, typed proposals, notify fptchat→owner) ·
T-2 ×3 (exactly the 3 noise hints; v1→v2, 14 steps, no hint left; both recordings bound, read) · T-3 ×2 (enum
without list ⇒ 422 naming the key; 2 date params `dd/MM/yyyy` relative + enum/iterate with account check) ·
T-4 ×6 (PASS + file + 5-row preview + no run row; site got `01/09/2026–30/09/2026`; selector break ⇒ FAIL at the
download step + JPEG screenshot via API; re-record ⇒ PASS; missing column ⇒ red diff naming it; report step PASS
in the default profile) · T-5 ×7 (rules via spec form; activation without list ⇒ 422 `paramSets.<map>`; list durable
in form_draft; 3 firings previewed; **Mode B dry run all nodes pass**; activation with cron `0 8 3 * *` + zone;
3 rows with row_key) · R-0…R-12 ×14 (bad typed input ⇒ 422 no run; wrong account on row 2 ⇒ `account_mismatch`,
run fails, nothing downloaded there; correct run succeeds; both doors see `awaiting_login`, "Tôi đã đăng nhập" ⇒
other door ≤ 2 s; map_item 0..2 ok with total 3; **3 distinct isolated profiles (64-hex keys)**; report step never
asks for login; the site confirms one jar per account; merged = 41+35+29; summary 88/4/4/9 = golden; projection =
`expected/reconcile_result.csv`; `run_result` event + chat card; exactly 1 FPT Chat message to the owner with the
Portal link; re-running the notify activity for the same (run, step) ⇒ `already_sent`, still 1) · U (Playwright
2/2) · P-1…P-6 (schedule moved to now+3 min; probes before the firing: row 2 isolated + report default =
`login_required`, the two other rows `ok`; sign-in page opened in exactly those 2 profiles; inbox 2 + FPT Chat 2,
a second tick adds none; the firing creates the run; it waits `awaiting_login`, the person signs in, it succeeds) ·
Z-1 (DB data dump + api/worker/gateway/bff logs + every job payload: 0 occurrences of any password/captcha) ·
Z-2 (all D-17 series present on api :8000 + worker :9100) · teardown.

## 3. Product defects found by the lane (10) (rules §13.3: reproduce → root cause by layer → one fix → test red when reverted)

| # | Symptom on the lane | Root (layer, file) | Fix | Test (red when reverted — verified) |
|---|---|---|---|---|
| 1 | every propose of a draft with a list step ⇒ 422 "Phân tích đã đổi trong lúc dựng đội" (also seen from another agent's session) | Orchestration/Context: `assert_membership_coherent` counted the `map` node as an executable node without spec (`ai/skill_identity.py` NON_OP set) | `map` is topology-only (`NON_OP_SKILL_TYPES`) | `test_teach_rec_s3k_membership.py` (3) |
| 2 | T-0 rules could not be saved through the spec form (schema refuses `strip`) | fixture generator used runtime-only aliases | `build_fixtures.py` speaks the schema vocabulary (`trim`); data byte-identical | `test_teach_rec_s3k_rule_table.py` (2) |
| 3 | trial ran the report step `simulated` (evidence "stale") after the first propose/trial | Validation: adoption into the skill renumbers `skill_recordings.version` (unique per skill; skill ids are shared across sessions) — the number evidence was pinned to | evidence pinned to `current_version` (fixed at write; an edit is a new row) in `devices/replay_test.recording_facts` | `test_teach_rec_s3k_evidence.py::test_adoption_renumbering…` |
| 4 | trial "passed" the list step on a replay of the recording it no longer uses (after re-record) | Validation: `trial_device_evidence` took the step's newest pass of any recording | only replays of the step's bound recording | `test_teach_rec_s3k_evidence.py::test_a_pass_of_the_previous_recording…` |
| 5 | every run failed `NOTIFY_NO_RECIPIENT` (step id seen as `notify_send`) | Orchestration: direct-execution activities got no node id in `ctx` (`worker_activities.py`) | `ctx["task_id"]` = the threaded node id | `test_teach_rec_s3k_activity_node.py` |
| 6 | owner address unknown (worker has no Keycloak admin secret; only `GET notify-recipients` wrote the owner row, no Portal caller) | Governance/Tool: activation door did not record the owner | `_teach_activation_extras.persist_activation_extras` records the activator's claim e-mail as `owner` row of every notify step (`store_owner_rows` made public) | `test_teach_rec_s3k_owner_row.py` |
| 7 | reconcile 0/88 matches on real runs (keys "21.0" vs "21") | Validation/ops: a natively read numeric key column (blank cell ⇒ float) stringified with ".0" in `transform` normalize and `key_normalize` | one canonical cell text (`_key_normalize.cell_text` / `series_text`): integral float ⇒ integer text | `test_teach_rec_s3k_native_keys.py` (6, replays the rule table on natively read fixtures) |
| 8 | no probe before a taught schedule fired | Governance: `session_scheduled_gate._schedule_rows` skipped rows without `created_by`; activation writes neither creator nor tenant on `workflow_schedules` | runner = schedule creator else workflow owner, tenant = schedule's else workflow's (one reader) | `test_teach_rec_s3k_probe_runner.py` |
| 9 | every live session reported expired (probe opened the recorded sign-in page) | Governance: `session_probe._site` used `target_url` | probe the first page after `__login_phase_end` (where the replay starts) | `test_teach_rec_s3k_probe_url.py` (2) |
| 10 | "Tôi đã đăng nhập" reached the other door only after ~60 s | Observability: the retry door did not publish the job transition (`routes_devices.retry_device_job`) | publishes `edge.job.updated` like every machine report (`_devices_internal.publish_job_event`) | `test_teach_rec_s3k_retry_event.py` |

Unit evidence (PG 5434, `-n 0`, worker `teach_s3k`): the 9 new files 19 passed; touched-module regression
(254 test files importing any changed module): **4464 passed, 6 skipped, 12 failed** — all 12 in the pre-existing
lists of stage-1 §5.1 / S2-L §4.1 (column_flow_gate, dataset_store_coverage, er2, intake_fetch_columns ×6, rc6,
session_remediation_revoke legacy-scope, spec_workflow cross-step) ⇒ no net-new failure. `ruff` clean on every
changed `.py`; `secret-scan.sh` on all new/changed paths: BLOCK 0, WARN 0, INFO 2 (placeholders) — CLEAN.

Lane-side defects fixed on the way (not product): run-stream frames are wrapped `{event, data}`; `/api/metrics`
is 403 at the ingress (read in-pod); projection paged ≤ 50; mock jar race (favicon) — sessions keyed by sid.

## 4. Decisions (for spec §D-19)
- AD-S3K-1 Machine simulated by a Python host driving real Chromium profiles (`--user-data-dir` per 64-hex key, `default`); the production extension replay is covered by device2 + extension tests. The mock site's cookie jar is the ground truth of profile isolation.
- AD-S3K-2 FPT Chat on local kind ALWAYS goes to the in-cluster stub (values-local, api+worker); the worker channel stays off by env and the lane switches it on per tenant (`integrations.fptchat_enabled`) and restores it.
- AD-S3K-3 Pre-firing check triggered by calling the devices GC tick (`devices_gc.reap_once`) in the api pod — the same sweep the 5-min loop runs — with lead time 10 min (tenant data).
- AD-S3K-4 "Re-run sends no duplicate" = re-invoking `notify_send` for the same (run, step) in the worker pod (what a Temporal activity retry does).
- AD-S3K-5 R-9 rules applied from the T-0 table through the spec form; the chat rule loop stays covered by S2-H unit tests + T-12 golden.

## 5. Regression lanes (proof of the two reds)
- **device1** 29/35 twice (06:42 and 07:12 runs), then **48/48** at 07:28. Cause: the lane takes the FIRST job its
  fresh machine leases; `finance.lead` had a still-`queued` job of an earlier interrupted device1 run
  (`ej_a3c2…` of `run_55fad…`, created 06:14 by another session's run; then `ej_6b14…` left by the 07:12 run). The
  machine served that job, the scenario waited for its own (`O-3 … edge_jobs.status=succeeded`), and every later
  scenario cascaded (auth_timeout, no lease). Cancelling the stale run (`POST /runs/{id}/cancel`) and rerunning ⇒
  green. Not caused by this branch (the lane runs only `finance.lead` file_read jobs, none of the changed paths).
  Debt below (lane hygiene).
- **teach** (real-model Playwright) 10/11 twice: O-1 never got a session; the page shows "Bạn vừa gửi quá nhiều
  yêu cầu" and the ingress logged `429 POST /bff/api/v2/setup/teach/from-requirement` — the TENANT-wide upload
  quota `check_tenant_limit(tenant, "uploads", 50, 86400)` (`routes_teams.py`) exhausted by the day's shared
  traffic on `fptshop` (golden runs, lanes of every agent). The route and quota are untouched by this branch;
  the lane passes once the 24 h window allows it. Not re-provable today without resetting another agent's counters.

## 6. Debt (for the orchestrator's ledger)
| Sev | Area | Description | Fix |
|---|---|---|---|
| P2 | runtime | schedule writers (`activate_flow`, `routes_workflows_schedule`, `builtin_usecase_teams`) write no `tenant_id`/`created_by` on `workflow_schedules`; the probe reader now derives both | write them at the source |
| P2 | runtime | a degraded login job ends the `edge_dispatch` attempt; after "Tôi đã đăng nhập" the RUN continues only at the next Temporal attempt (~60 s) — the doors update at once now (#10) | keep polling in-attempt while `login_required` (bounded by MAX_WAIT) |
| P2 | api | propose maps every `DraftInvariantError` to "Phân tích đã đổi trong lúc dựng đội" (hid #1) | surface the invariant's own reason |
| P2 | config | worker has no `AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET` locally (CI unverified): the Keycloak fallback of the notify owner is dead | add to worker secret or drop the fallback |
| P3 | runtime | skill ids derived from step names are shared by every teach session of a tenant (`bao_cao_ban_hang_bi`) — adoption renumbers versions | per-session or per-workflow skill identity |
| P3 | api | `GET /devices/test-replays` `stale` ignores the step's current binding (list badge after a re-record) | compare with `teach_step_recordings` |
| P3 | ui | step table numbers steps 1-based ("Bước 9") while a param shows "gắn bước #8" (seq) | one numbering |
| P3 | e2e | Portal "Tôi đã đăng nhập" button and Cowork webview not clicked by the lane (same route via API) | drive `LoginWaitCard` in Playwright |
| P3 | e2e | narrative "wrong number ⇒ held" not exercised (needs a model double); lane saw `narrative_status: none` | model double for `run.summary` |
| P2 | e2e | `device1` takes the first leased job without checking its run; a stale queued job of an interrupted run poisons the next run | filter jobs by run_id / cancel own leftovers at start |
| P3 | ops | tenant upload quota (50/day, `fptshop`) is shared by every lane + golden on the local cluster ⇒ the real-model `teach` lane 429s late in the day | per-lane tenant or a local-overlay quota |
| P3 | e2e | real-extension replay of these recordings in an isolated profile (`bridge.hello`, AD-S1G-1) not run | desktop lane with the harness extension |

## 7. Requests to other owners
- Orchestrator: ledger rows above; spec §Tasks T-11 ✅ with this evidence; record AD-S3K-1…5.
- T-12 (S3-L): `rules.md` changed vocabulary only (`strip`→`trim`); data files identical — your `test_teach_rec_reconcile_golden.py` still 11/11.

## 8. Versions
playwright (python) 1.59.0 (Context7 `/websites/playwright_dev_python`: async `launch_persistent_context(user_data_dir, accept_downloads=…, args=…)`, `page.expect_download()` + `download.save_as` — current API); @playwright/test 1.60.0 (unchanged). No new dependency.
