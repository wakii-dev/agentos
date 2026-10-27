# digital-worker-factory — seed + smoke on CI — 2026-10-26

Owner KhoiPD@fpt.com · CI `https://ci-agentos.frt.vn`, ns `agentos` · code read from `origin/ci` @ `9f95775d` (docs-only after `c1e72793`; detached worktree `tmp/wt-ci-seed`) · B authorised: seed scripts in the api pod, credentials via the app API, publish. **Nothing committed. No deployment / configmap / secret touched.** Driver scripts + logs: `tmp/ci-factory/` (gitignored). No secret printed; test-user password only through the named-field loader.

## Verdict (pass 3 — owner transfer to test admins, orchestrator decision under B's delegation; CI only)
**Targets met: AMS 47/47, HR 7/7 distinct workflows published** (W1 4 · W2 13 · W3 7 · W4 2 · W5 11 · W6 7 · W7 3 · H4 1 · H5 1 · H6 2 · H7 1 · H8 2). Instances: fptshop AMS 15/20 + HR 7/10, long_chau AMS 42/45 + HR 7/10; the rest stay `tested` by pack design (W4 facebook steps; H1, H2, the second H7 workflow).
**Smoke:** 10 of 13 workers PASS through the BFF door, and every broken set fails as it should (exit 1). Red: H5, H6/HR-08 (owner has no e-mail), W5 (golden expects the bare id). All 4 chat turns route to the right workflow. Worker replicas are now **3** (checked after the smoke).

### Owner transfers — REVERT THESE for UAT/prod (pack owners stay the real people)
Path: `POST /workers/{id}/transfer` `{to_sub}` by the admin of that tenant (cross-tenant writes are refused), audited `worker.transferred`. All 23 returned 200 and the `owner_after` value matched. Raw: `tmp/ci-factory/transfers.json`.
| worker instance | tenant | old → new |
|---|---|---|
| wk_ams_w1.fptshop, wk_ams_w2.fptshop, wk_ams_w4.fptshop, wk_ams_w6.fptshop, wk_ams_w7.fptshop, wk_hr_h2.fptshop, wk_hr_h5.fptshop, wk_hr_h6.fptshop, wk_hr_h7.fptshop, wk_hr_h8.fptshop | fptshop | khoipd → factory.admin.fpt |
| wk_ams_w3.fptshop | fptshop | finance.lead → factory.admin.fpt |
| wk_ams_w1.long_chau, wk_ams_w2.long_chau, wk_ams_w4.long_chau, wk_ams_w5, wk_ams_w6.long_chau, wk_ams_w7.long_chau, wk_hr_h2.long_chau, wk_hr_h5.long_chau, wk_hr_h6.long_chau, wk_hr_h7.long_chau, wk_hr_h8.long_chau | long_chau | khoipd → factory.admin |
| wk_ams_w3.long_chau | long_chau | finance.lead → factory.admin |
Unchanged: wk_hr_h1.*, wk_hr_h4.* (hr.lead). Revert = the same call with `to_sub` = old owner, then the old owner re-binds their own PAT (credentials belong to the owner and do not move).

### Credentials + publish (pass 3)
- Synthetic PATs (`ci-mock`, never printed), registered and bound by each new owner: fptshop **33** binds and long_chau **40**, all 200. Only `facebook` was refused (409: no header; external zone, deliberately not configured). Logs: `creds-fpt.log`, `creds-lc.log`.
- 3b re-seed of all 14 packs: **14/14 rc 0**, 0 REFUSED. Unpublished = only the W4 workflows that use `facebook` (fptshop inc_02_1/2/3, inc_04_1/2; long_chau inc_04_1/2, inc_06_1). Log: `seed-3b-all.log`.

### Smoke (pass 3) — canonical runner, BFF door (`tmp/ci-factory/golden_bff.py`), one workflow per worker + HR-08
| Worker | Workflow (tenant) | Accounts | Golden | Broken |
|---|---|---|---|---|
| W1 | wf_ams_w1_02 (long_chau) | lc.operator / factory.admin | **PASS** | FAIL ✓ |
| W2 | wf_ams_inc_03_1 (long_chau) | lc.operator / factory.admin | **PASS** | FAIL ✓ |
| W3 | wf_ams_inc_01_1 (long_chau) | lc.operator / lc.approver | **PASS** | FAIL ✓ |
| W4 | wf_ams_inc_09_1 (fptshop) | hr.lead / factory.admin.fpt | **PASS** (1st run with factory.admin.fpt as both: 403 "không thể tự duyệt" = my mapping, re-run with a separate requester) | FAIL ✓ |
| W5 | wf_ams_sr_01_1 (long_chau) | lc.operator / lc.approver / factory.admin | **FAIL 0.25** (lenient 0.93) | FAIL ✓ |
| W6 | wf_ams_sr_05_1 (long_chau) | lc.operator / lc.approver | **PASS** | FAIL ✓ |
| W7 | wf_ams_sr_06_1 (long_chau) | lc.operator / lc.approver / factory.admin | **PASS** | FAIL ✓ |
| H4 | wf_hr_02 (fptshop) | hr.operator / hr.approver | **PASS** | FAIL ✓ |
| H5 | wf_hr_07 (fptshop) | hr.operator / hr.approver / hr.lead | **FAIL 0.667** | FAIL ✓ |
| H6 | wf_hr_12 (fptshop) | hr.operator / hr.approver | **PASS** | FAIL ✓ |
| H6 | **wf_hr_08** (fptshop) | hr.operator / hr.approver | **FAIL 0.125** | FAIL ✓ |
| H7 | wf_hr_10 (fptshop) | hr.operator / hr.approver | **PASS** | FAIL ✓ |
| H8 | wf_hr_14 (fptshop) | hr.operator / hr.approver | **PASS** | FAIL ✓ |
Evidence: `tmp/ci-factory/smoke/<wf>{,_broken}.{run,score}.log`, `smoke-summary.log`.

### Pass 7 — real FPT Chat delivery test to B (orchestrator approval, B's request), 07:41–07:42Z (14:41–14:42 +07)
**Setting changes — giữ cho CI test** (all via audited admin/API paths, as `factory.admin.fpt`):
| Change | Path | Before → after | Audit |
|---|---|---|---|
| fptshop allowed notify e-mail domains | `PUT /admin/notify-recipient-domains` `{tenant_id: fptshop, domains: [fpt.com]}` | `[]` (source unknown) → `["fpt.com"]` (source tenant) | admin policy write |
| extra recipient on `wf_hr_07.fptshop` step `s07a_notify` | `PUT /workflows/wf_hr_07.fptshop/notify-recipients` | none → `khoipd@fpt.com` (role extra) | `notify.recipient.added` 07:41:24Z |
| extra recipient on `wf_hr_08.fptshop` step `s06a_notify` | `PUT /workflows/wf_hr_08.fptshop/notify-recipients` | none → `khoipd@fpt.com` (role extra) | `notify.recipient.added` 07:41:25Z |
long_chau was not touched; both runs are fptshop. To revert: PUT the same routes with `emails: []` / `domains: []`.

**Runs** (single-case goldens, BFF door, `--tenant fptshop`; `tmp/ci-factory/smoke7/`):
| Run id | Case | Time (UTC / +07) | Recipients in the send | Attempts (worker log) | Result |
|---|---|---|---|---|---|
| `run_6271fcde22af43e8` | H5 `h07_hdtv_new_hire_full_chain` | 07:41:55–07:41:58Z / 14:41:55–58 | 2: `hr.operator@test.agentos.local` (owner) + `khoipd@fpt.com` (extra), audit `recipients_count 2, extras_count 1` | #1 **http_401**, #2 http_0, #3 http_0 | not sent, run failed |
| `run_db3ee6974a6d41cd` | HR-08 `h08_continuous_match_file` | 07:42:11–07:42:15Z / 14:42:11–15 | same 2 | #1 http_0, #2 **http_401**, #3 http_0 | not sent, run failed |
- **Nothing was delivered** (every call ≥ 300 ⇒ `success=False`). B should see **no** message from these two runs.
- Extras were not blocked (no `notify.send.extras_blocked`), so the approval-gate check passed and the real address was in the request.
- **Per-recipient split is not possible from our side.** One request carries both addresses (`service.py:182`, `send_message(user_emails=[…])`). A request that **includes a real FPT employee address still got 401**.
- An unrelated run `run_f632f86bf53b4b47` (`wf_ams_w1_03.long_chau`, initiator `factory.admin`, 1 recipient @test.agentos.local) also got 401 ×3 at 07:40Z.
- **Conclusion (likely, still not proven):** the 401 is **global** (bot credential / bot API auth), not "unknown recipient". If FPT Chat rejected only unknown users, it would more likely answer per user or with another 4xx. The response body is not logged (`client.py:321-325`), so this is inference; FPT Chat admin can confirm from their side by bot + time.
- `http_0` = our circuit breaker open after the 401s (`client.py:293-295`), not network.
- **Next:** DevOps/B check the CI bot token (`AGENTOS_FPTCHAT_*` in the worker secret; names only, values not read). The cleanest confirmation is then one run whose only recipient is `khoipd@fpt.com`.

### Pass 6 — CI on `ci` 42c41fa6 (MR !56; api `ci-37926`, worker `ci-37933` ×2 ready, mocks `agentos-mcp-mock:ci-3`), 14:15–14:40Z
Worktree `tmp/wt-ci-seed` moved to `origin/ci` 96c8aa28 (42c41fa6 + docs only). BFF door, `--tenant` everywhere; logs in `tmp/ci-factory/smoke6/`, `smoke6-summary.log`.

**Scan image — NEW image is served.** Fetched through the hub path: the gateway as the fptshop service identity, `ssc_download_file` on `minio://mock/tenants/fptshop/mcp/ssc/SSC-MOCK-0104/giay-thai-san.png`. Got 9 169 B, sha256 `82e403d47ab2373b44a9780f6ff72cee16d622e32329f0d6c14164de8ba7a81b`, identical to `origin/ci:tools/mcp_mock/files/ssc/SSC-MOCK-0104/giay-thai-san.png`. A direct call to the mock pod is refused (401, the mock wants the passthrough Bearer), so the hub path is the right door.

**HR-08 OCR case — the OCR part PASSES.** In `run_039fc5bd8f484e1c`, every step up to the notify succeeded: `s02a_read_text`, `s02b_extractor`, `s03a…s03d`, `s04_report`, `s05_approval`. The only diffs are the notify-dependent paths (`s06a_notify` failed `http_0`; `s07_report`/`send_employee_message`/`writes` not reached). It is counted as notify-only below.

**Per case:**
| Golden | Case | Result | Run id |
|---|---|---|---|
| wf_hr_07 (H5) | missing_contract_end_stops_before_any_contract | PASS | run_83de0dd41a6b477a |
| | change_type_not_matching_contract_kind_degrades | PASS | run_770ff4f7b2234b38 |
| | hr_rejects_data_nothing_created | PASS | run_b5c51a499e3044ce |
| | qhld_rejects_contract_not_sent_to_sign | PASS | run_367b960550b34e0d |
| | hdtv_new_hire_full_chain | notify-only (401) | run_e9f085be000447fc |
| | hr_rejects_signing_result_nothing_stored | notify-only (401) | run_56c7b11035c74757 |
| wf_hr_08 (H6) | rejected_by_hr_no_file | PASS | run_81e15b9274424d5f |
| | continuous_match_file | notify-only (401) | run_43ffaaf265b04b57 |
| | broken_leave_on_inside | notify-only (401) | run_d858d7c01b984d54 |
| | absent_on_inside | notify-only (401) | run_f10d445425db4eef |
| | unmapped_leave_type_to_person | notify-only (http_0) | run_462a6c177f804079 |
| | maternity_scan_ocr_match | notify-only (http_0; OCR ✓) | run_039fc5bd8f484e1c |
| | missing_end_date_to_person | notify-only (http_0) | run_a1c34a05aa2d4179 |
| | queue_scan_then_match | notify-only (http_0) | run_a73802c8f6984bf5 |
Totals: H5 4 PASS / 2 notify-only; HR-08 1 PASS / 7 notify-only; **0 failures for any other reason**. `_broken` sets FAIL exit 1 ✓.
**AMS sanity after the redeploy: W1, W2, W3, W4, W5, W6, W7 all PASSED**, and every `_broken` FAILED exit 1.

**FPT Chat failures (worker logs, 2 pods, last 3 h; no token printed, FPT Chat not called by me):**
- Count: **19 × `http_401`, 11 × `http_0`** (`NOTIFY_SEND_FAILED`, `notify_send.py:343`, every attempt of `notify_send`, 3 attempts per step). One recipient per send (`recipients_count: 1`): the run initiator, domain **`test.agentos.local`**.
- **No response body is logged.** `services/integrations/fptchat/client.py:321-325` keeps only the status (`_count_error(f"http_{status}")`), and `services/notifications/service.py:189-191` logs `notification_text_failed` with `status_code` in `extra` (not rendered by the formatter). So the FPT Chat error code/message is **not available** from logs.
- **401 meaning — not provable from our side.** HTTP 401 from the bot API normally means the bot credential is rejected, not an unknown recipient (that is usually a 4xx with a body). But the body isn't logged, so this is unverified. A per-recipient test (below) is the way to settle it.
- **`http_0` is NOT a timeout and NOT DNS/connect — it is our circuit breaker.** In this code, `status_code=0` with outcome `failed` comes only from `client.py:293-295` (`_cb_is_open()`, threshold 5 failures, 60 s recovery, `:75-76`). A real timeout or transport error raises (`:326-339`), and `send_text` turns that into outcome `ambiguous`/`error`, never `failed (http_0)`. So http_0 = "circuit open after ≥5 consecutive 401s in that pod", 11 times. It follows from the 401s; it is not a second fault.
- Code gap (P2, for the ledger): log the FPT Chat error body/code, redacted, on a non-2xx. Without it a 401 cannot be told apart (token vs recipient).

**Delivery test to B (KhoiPD@fpt.com as EXTRA recipient) — STOPPED, policy refuses it.**
- The canonical path exists: `PUT /workflows/{wf_id}/notify-recipients` (`services/api/routes_notify_recipients.py:208`). As `factory.admin.fpt` on `wf_hr_07.fptshop` step `s07a_notify` and `wf_hr_08.fptshop` step `s06a_notify`, both steps were accepted as notify steps, but the call returned **422 `recipient_domain_not_allowed`**. Nothing was written (`tmp/ci-factory/notify-extra.log`).
- Cause: the tenant recipient policy is empty. `GET /admin/notify-recipient-domains?tenant_id=fptshop` → `domains: [], effective_domains: []` (same for long_chau), so every extra address is refused.
- To proceed, someone must allow `fpt.com` for fptshop: `PUT /admin/notify-recipient-domains` (admin; tenant data, audited). That is a tenant governance setting I was not asked to change, so **B to confirm**; I can do it as `factory.admin.fpt`. Note: the sender also drops extras unless an enforced approval gates the step (`notify_send.py:198-205`). H5/HR-08 have approval steps before the notify, but whether they count as enforced is not yet verified.
- Also note: one send carries every recipient together (`FPTChatClient().send_message(user_emails=[owner, extra])`, `service.py:182`). If that call returns 401, we still cannot tell which recipient caused it. A success would prove the 401 is per-recipient (the fake domain). The cleanest test is a run whose owner row is KhoiPD alone.

### Pass 5 — after DevOps Việc 1–5a (worker `ci-37847`, api `ci-37806`, mock `agentos-mcp-mock:ci-2`; all pods Ready, healthz 200; worker env has `AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET` = true; worker readyReplicas **2**)
H5 + HR-08 re-run exactly as before through the BFF door, `--tenant fptshop` (`tmp/ci-factory/smoke5/`, `smoke5-summary.log`).
- **Recipient: RESOLVED.** No more `NOTIFY_NO_RECIPIENT`. Audit `notify.send.failed {channel: fptchat, recipients_count: 1}`, so the Keycloak lookup now returns the address.
- **New blocker — the send itself fails:** `NOTIFY_SEND_FAILED: failed (http_401)` ×4 and `(http_0)` ×4 (`notify_send.py:343`). The **fptchat channel on CI rejects the call** (401 = bad or missing bot credential) or cannot be reached (http_0 = connection). That is channel config, owned by DevOps/B. Choose one:
  - (a) a valid FPT Chat bot credential and an egress route for CI;
  - (b) turn the fptchat channel off for the test tenant. `channel_enabled` ⇒ the step ends `skipped` (`notify_send.py:179-180, 308-318`). Check that the goldens accept `skipped`, which is not yet verified.
- Per case:
  | Golden | Strict | Cases |
  |---|---|---|
  | wf_hr_07 (H5) | **0.667 FAIL** | ✅ missing_contract_end_stops_before_any_contract · ✅ change_type_not_matching_contract_kind_degrades · ✅ hr_rejects_data_nothing_created · ✅ qhld_rejects_contract_not_sent_to_sign · ❌ hdtv_new_hire_full_chain (NOTIFY_SEND_FAILED 401) · ❌ hr_rejects_signing_result_nothing_stored (NOTIFY_SEND_FAILED 401) |
  | wf_hr_08 (H6) | **0.125 FAIL** | ✅ rejected_by_hr_no_file · ❌ continuous_match_file (401) · ❌ broken_leave_on_inside (http_0) · ❌ absent_on_inside (http_0) · ❌ unmapped_leave_type_to_person (http_0) · ❌ missing_end_date_to_person (http_0) · ❌ queue_scan_then_match (401) · ❌ maternity_scan_ocr_match (OCR: no text) |
  | `_broken` sets | FAIL exit 1 ✓ | — |
- **HR-08 OCR image is still blank in `ci-2`.** Read-only check inside the `mcp-mock-ssc` pod: `/app/tools/mcp_mock/files/ssc/SSC-MOCK-0104/giay-thai-san.png` = 1 082 B, 400×300, sha256 prefix `dccb1a54853644c3`. That is **identical** to the blank fixture on `origin/ci` (MR !56 not merged). Expected until !56 lands and the mock is rebuilt.

### Pass 4 — root causes verified (corrects pass 3's guesses for groups 1–3 below)
**1. `NOTIFY_NO_RECIPIENT` (H5 ×2, HR-08 ×6) — cause: the worker has no Keycloak admin client secret. The owner transfer and the e-mails are NOT the cause.**
- Who is addressed: `services/runtime/run_owner.py:33-34`. A person-started run is addressed to its **initiator** (here `hr.operator`), not the worker owner. `services/runtime/activities/notify_send.py:187` passes that name on.
- `notify_send.py:188-190` + `:122-135`: look for an owner row in `notify_recipients` (`role='owner'`, `added_by = initiator`). None exists, so `:191-192` falls back to `_keycloak_email(owner_username)`.
- `notify_send.py:113` calls `get_keycloak_admin_client()`. That raises at `services/runtime/keycloak_client.py:404-408`: **`RuntimeError: keycloak admin client unavailable: AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET is not set`** (worker log, 9 hits 11:43–11:46Z, all on `hr.operator`).
- `notify_send.py:115-117` swallows the error into `None` (WARNING only), so `:207-208` gives an empty list and `:318-327` raises `NOTIFY_NO_RECIPIENT … (owner address unknown…)`.
- Checked: neither the worker nor the api pod env has `AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET` (boolean check). The worker has only the two `_FPTSHOP`/`_LONG_CHAU` runtime secrets.
- **Not a data fix.** A first login does not help, because no app user directory is read on this path. Writing `notify_recipients` owner rows per requester would only mask the problem. Not re-run.
- **Needs DevOps:** add `AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET` (client `agentos-admin`, realm-management `view-users`; `services/api/config_infra.py:135`) to Vault `bo-ci/data/agentos-worker` → `agentos-worker-secret`, then restart the worker. Then I re-run `wf_hr_07` + `wf_hr_08`. Same probable gap on the api; the handoff §0 table listed this key as "ngoài đợt này".
- **Generic code fix (not done):** an unconfigured directory is a deployment fault, not "address unknown".
  - `_keycloak_email` should let `RuntimeError` from a missing secret propagate as a CONFIGURATION error, naming the cause.
  - The worker should fail its readiness/boot check when a notify-capable deployment lacks the admin client: one guard in the config home, plus a test that is red when the secret is missing.
  - The message at `:326` should state which lookup failed.
- Side note: once the secret is set, notify steps on CI send real FPT Chat messages to `<user>@test.agentos.local`, if the channel is enabled.

**2. HR-08 scan OCR — the fixture image is blank. Not CI, not the model.**
- CI vision tier (configmap `agentos-worker-config` = api = pod env): `LLM_PROVIDER_VISION=openai_compat`, `LLM_BASE_URL_VISION=http://10.206.137.95:8090/v1`, `LLM_MODEL_VISION=google/gemma-4-26B-A4B-it`, `LLM_EXTRA_BODY_VISION={"reasoning_effort":"none"}`. No `LLM_IMAGE_MODE_VISION` ⇒ resolved `image_mode=auto` ⇒ url passthrough for a remote vLLM (`services/runtime/ai/image_fetch.py:181-185`). Object store `https://s3-sgn10.fptcloud.com` (allowlist env unset ⇒ code default `.fptcloud.com`).
- **The image reaches the model.** Run log: `llm.call feature=kb.ocr … tokens_in=513 tokens_out=1`; no `image_undelivered`. OQ-E4b-1 is answered: delivery works on CI.
- The model is VL. Probe from the worker pod with a synthetic PNG with text, inline: it transcribed the text exactly (276 in / 50 out).
- The probe with **the exact fixture** `tools/mcp_mock/files/ssc/SSC-MOCK-0104/giay-thai-san.png` (1 082 B, 400×300), inline, got: "hình ảnh trống (chỉ có một màu xám đồng nhất) và không chứa bất kỳ chữ viết nào". **The synthetic scan has no text.** Kind never delivered it, so the gap never showed.
- **Fix = test data:** regenerate that PNG with the text the case expects (date range, name, leave type, as in `wf_hr_08.jsonl` `h08_maternity_scan_ocr_match`). Rebuild the mock image (D-2 job); its `--selftest` could assert that a served image has non-uniform pixels. The step fails loud as designed ("không đọc được chữ nào…").

**3. W5 `target_workflow` mismatch — my invocation error, not a harness bug. Now PASS.**
- The scorer already compares canonical vs instance ids: `services/runtime/ai/eval/workflow_golden_data.py:430-435` (`_same` accepts `value == pack_v2.instance_id(expected, tenant, True)`). It takes the tenant at `services/runtime/ai/eval/workflow_golden_score.py:74-79` from the instance suffix, **else from the runner's `--tenant`**. That is the exact E2E-4 W5 case it was written for.
- W5 is a per-tenant pack (`wf_ams_sr_01_1`, no suffix), and I ran it without `--tenant`, so the tenant was `None` and the compare was literal.
- Re-run with `--tenant long_chau`: **PASSED**, `_broken` FAILED exit 1 (`smoke-summary.log`).

**Smoke after pass 4: 11/13 workers PASS** (W1–W7, H4, H6 wf_hr_12, H7, H8). Red: H5 and HR-08, both blocked on the worker secret (group 1); HR-08's OCR case is also blocked on the blank fixture (group 2).

**Failures, grouped by root cause (pass 3 — groups 1–3 SUPERSEDED by pass 4 above):**
1. **`NOTIFY_NO_RECIPIENT` — 8 cases (HR-08 ×6, H5 ×2).** Root (environment, caused by the transfer): the notify step addresses the workflow owner. `notify_send._prepare` falls back to `_keycloak_email(owner)`, and `factory.admin.fpt` has no e-mail on `ain-dev`. Before the transfer, the owner was a real person. **Fix: the Keycloak admin sets an e-mail on `factory.admin` / `factory.admin.fpt`.** Note: on CI that sends a real FPT Chat/e-mail message, if the channel is on, so pick a mailbox you own. It fails loud, as designed.
2. **HR-08 `h08_maternity_scan_ocr_match` — OQ-E4b-1 answered in part.** On CI the scanned page **does reach the vision tier** (no `image_undelivered`; log `llm.call feature=kb.ocr model=google/gemma-4-26B-A4B-it tokens_in=513 tokens_out=1`). But the model returned no text: `kb ocr produced NO text for giay-thai-san.png — check that the vision tier really is a VL model`. The step fails loud ("không đọc được chữ nào…"). **Needs the router/LLM owner** to check the CI vision tier config (`LLM_*_VISION`, image mode) for this synthetic PNG. Not fixed (config, outside my mandate).
3. **W5 `wf_ams_sr_01_1` — 3 cases.** Every run succeeds or degrades as expected. The only diff: `outputs.s06b_handoff.target_workflow` expected `wf_ams_w1_04`, observed `wf_ams_w1_04.long_chau`. The hand-off resolves to the tenant instance, which is correct on CI, where only suffixed W1 instances exist. My hypothesis (**unverified**): kind still has a bare `wf_ams_w1_04`. **Golden data issue, not runtime** → the golden should expect the tenant instance. Not changed (no code edits in this mandate).

**Chat turns (`POST /intent/route`, surface `teams_chat`)** — `chat-turns-pass3.log`:
| User | Text | Route |
|---|---|---|
| lc.operator | "khách đã chuyển khoản online thành công mà đơn web vẫn chưa đẩy về shop" | `plan` · `status:wf_ams_inc_03_1.long_chau` · 0.95 (right workflow; kind = status query) |
| lc.operator | "khách mua thuốc đủ điều kiện mà không nhận được voucher ORCA" | `clarify` · `workflow:wf_ams_inc_10_1.long_chau` · 0.96 · missing_params ✓ |
| hr.operator | "em cần đối chiếu file điều chỉnh lương tháng này với hệ thống C&B" | `clarify` · `workflow:wf_hr_02.fptshop` · 0.93 ✓ |
| hr.operator | "thống kê nghỉ việc theo nhóm lý do trên ticket SSC" | `clarify` · `workflow:wf_hr_14.fptshop` · 0.94 ✓ |

### Open for B / orchestrator
1. Keycloak: give `factory.admin` + `factory.admin.fpt` an e-mail (clears group 1 → H5, HR-08 text cases), then I re-run `wf_hr_07` and `wf_hr_08`.
2. Vision tier on CI returns empty OCR for the synthetic scan (group 2) — router/LLM owner.
3. W5 golden expects the bare `wf_ams_w1_04` (group 3) — golden fix, a small IR.
4. **W1-01 ticket poll is live**: 1 stray `wf_ams_w1_01` run per tenant is `awaiting_approval` (mock AMS-101; known U-8). Pause the poll before the teams start, or tell testers to ignore those runs. Not paused by me (not in mandate).
5. AMS goldens in fptshop need a requester with `runs.trigger`. No fptshop finance user is held, so I used `hr.lead`; a `finance.operator` test user in fptshop would be cleaner.
6. Revert the 23 owner transfers above before UAT/prod.

## Verdict (pass 2, 04:20–04:45Z, with the orchestrator's test admin `factory.admin`)
Admin steps **done**: catalog refresh, credential headers, A-1 RBAC. `hr.lead` bound its packs and **H4 is published on both tenants**. The H4 golden passes on CI through the BFF door (3/3; the broken set fails as it should). The HR chat turn routes to `wf_hr_02.fptshop`.
**Still blocked:** the 11 packs owned by `khoipd` and W3 (owner `finance.lead`). The platform does not let an admin bind on the owner's behalf. Published now: **AMS 0/47 · HR 2/7 instances** (H4 ×2); per-workflow targets: AMS 0/47 · HR 1/7.

### Pass 2 — what was done (evidence in `tmp/ci-factory/`)
| Step | Result | Evidence |
|---|---|---|
| login `factory.admin` (BFF) | long_chau, roles `platform.admin`, `workflow.publish` | — |
| 1. catalog refresh | fptshop **seen 118 / upserted 118**, long_chau **118 / 118**, disabled [], skipped []. The edge proxy answered 502 after 30 s, but the api finished (audit `admin.mcp.refresh` ×2; `mcp_server_tools` 73→119 and 78→119) | `refresh.log` |
| 2. credential headers | `PATCH /admin/mcp/servers/{key}` on every `skill_owner_secret` server except `facebook` (external zone): fptshop **31/31**, long_chau **32/32**, all 200. Header names = the kind E2E-4 rule, `X-<Server>-Token`; `jira-confluence` = `X-Jira-Token`, `X-Confluence-Token`. **inside/ssc get `X-Inside-Token`/`X-Ssc-Token`, not "sso_passthrough"**: the pack declares them `skill_owner_secret` in `mcp_servers`, and the registration gate needs a header (the workbook's `sso_passthrough` only lives in the `mcp_endpoints` registry, which runs do not read yet). The 409 is gone | `patch-headers.log` |
| 3. A-1 RBAC (platform-wide table, no tenant column ⇒ both tenants at once) | `runs.trigger` += hr.operator, hr.lead · `approvals.decide` += hr.approver, hr.lead · `inbox.read` += hr.approver, hr.lead — 200 ×3 | `rbac-a1.log` |
| 4. bind owner PATs (synthetic) | `hr.lead`: H4 payroll fptshop+long_chau → `ready=True`; H1 inside+ssc fptshop+long_chau → `ready=True`. **Admin on the owner's behalf: refused by design** — `PUT /mcp/credentials/workers/wk_ams_w1.long_chau/servers/jira-confluence` as factory.admin with its own credential → **403 "Chỉ gắn được kết nối của chính chủ sở hữu quy trình."** (`mcp_credentials.bind_credential`: credential owner must equal the workflow owner; `POST /mcp/credentials` always stores `owner_sub = caller`). The probe credential was revoked afterwards (`bindings_revoked 0`) | `creds-hr-lead.log`, `creds-admin-probe.log` |
| 5. publish / 3b | re-seeded `hr-h4`, `hr-h1` → `wf_hr_02.fptshop` + `wf_hr_02.long_chau` **published**; `wf_hr_15` stays `tested` (the pack holds it at `tested`, not a target). Headers survived the re-seed (31/32) | `seed-3b-hr.log` |
| 6. smoke | see the table below | `golden-wf_hr_02*`, `chat-turns.log` |

### Published vs target (SQL, `status='published'`)
| | W1 | W2 | W3 | W4 | W5 | W6 | W7 | H4 | H5 | H6 | H7 | H8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| target | 4 | 13 | 7 | 2 | 11 | 7 | 3 | 1 | 1 | 2 | 1 | 2 |
| fptshop | 0 | 0 | 0 | 0 | — | 0 | 0 | **1** | 0 | 0 | 0 | 0 |
| long_chau | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **1** | 0 | 0 | 0 | 0 |
Totals: fptshop 1 published / 29 tested · long_chau 1 / 54.

### Smoke (pass 2)
| Worker | Golden (BFF door, canonical runner) | Result |
|---|---|---|
| H4 `wf_hr_02.fptshop` (hr.operator → hr.approver) | 3 cases: each `running → awaiting_approval → succeeded` | **PASSED** (http_5xx 0, pii 0, case_errors 0); `wf_hr_02_broken` → **FAILED, exit 1** (correct) |
| W1–W7, H5–H8, HR-08 (H6) | not runnable: not published (owner credential missing) | blocked |
| chat HR (hr.operator, "em cần đối chiếu file điều chỉnh lương tháng này với hệ thống C&B") | `clarify` · target **`workflow:wf_hr_02.fptshop`** · confidence 0.93 · reason `missing_params` (asks for the file) | ✅ right route |
| chat AMS (lc.operator, W2 sample) | `clarify` · `action:mcp:fptshop-web.reproduce_purchase_flow` · `ambiguous` | ❌ expected: no AMS workflow published yet |

### Still needs B (exactly)
1. **B logs in as `khoipd`** (Portal → Kết nối của tôi; or I run the same script if B gives that password through the secret channel). B registers a `ci-mock` PAT and binds it ("Gắn cho mọi lượt dùng…") for W1, W2, W4, W5, W6, W7, H5, H6, H7, H8 (H2 needs none). Do this in both tenants, via the `tenant` selector (X1). The headers are already set.
2. **`finance.lead`'s owner** binds W3 (bravo, fund-report, jira-confluence, mail, rsa-by-project), or B decides to transfer W3.
3. **Or B decides** the alternative: an admin transfers those workers to test owners whose password I hold (`POST /workers/{id}/transfer`, e.g. AMS → `lc.operator`, HR → `hr.lead`). That is an owner change, not in my mandate; B's call.
4. After 1–3: I re-run `seed_workers.sh` (3b) → count vs target → one golden per worker + `wf_hr_08` → AMS chat turn.
5. AMS goldens: 15 steps need `approver_role: platform.admin`. Map `--user-for approver/final_approver=factory.admin` (long_chau only; fptshop instances need a fptshop admin, so **please add one**, as offered).
6. Worker replicas still **1** (checked 04:45Z).

---

## Pass 1 (before `factory.admin`) — kept for the record

### Verdict (pass 1)
Seed **done** (library 39/39/39, 14 worker packs, 36 `ci` endpoints). Credentials, publish and the smoke are **BLOCKED on an admin login**: no workflow is published yet, so HR/AMS cannot start testing. What B / DevOps must do is in the last section.

## 1. Health
| Check | Result | Evidence |
|---|---|---|
| pods | all `1/1 Running` after DevOps' redeploy (04:05–04:10Z). Images: api `ci-37806`, worker `ci-37812`, bff `ci-37813`, ui-v2 `ci-37811`, edge-gw `ci-37810`, mcp-mock ×3 `ci-c1e72793`, gateway v1.6.0 helm rev 4 | `kubectl get pods/deploy` |
| `/api/healthz` | 200 (before and after the rollout) | curl |
| **worker replicas** | **`agentos-worker` replicas = 1** (04:16Z; was 3; it showed 3 just after the rollout, then 1). Limits 2 CPU / 3Gi, requests 500m / 1Gi ✅. **Not changed by me — DevOps to confirm 1 is intended** (sizing for CI = 3 × worker, capacity §12) | `kubectl get deploy agentos-worker` |
| api resources | still 250m/256Mi → 1 CPU / 2G (the `agentos-api.resources-ci.yaml` diff, 500m/1Gi → 2/3Gi, is not applied); `AGENTOS_DB_POOL_MAX_SIZE=30` ✅ | deploy spec, pod env |
| Vault keys reached the worker | ✅ every worker pod (before AND after the redeploy) has both `AGENTOS_KEYCLOAK_CLIENT_SECRET_{FPTSHOP,LONG_CHAU}` set (checked as booleans) and `AGENTOS_PLATFORM_ENVIRONMENT=ci` | `kubectl exec … os.environ.get(...)` |
| T-2 gateway with the service identity | ✅ fptshop 200 / 101 tools, long_chau 200 / 101 tools; owner targets + inside 8 / ssc 3; **no** `ar`/`bapp`/`pim`/`sharepoint`/`survey-tool`/`tool-87333` (as designed) | worker-pod script (no token printed) |
| gateway config | 36 targets → mock, `download_file` ×2 (F14), no-token = 401 | configmap + gateway log |
| catalog refreshed from the gateway | ❌ **not possible**: `POST /admin/mcp/refresh` needs `mcp.admin` (platform.admin) and a user token; `admin.platform`'s password is not known to me. Seed wrote the server/tool rows from the packs instead (see 2) | — |
| boot seed | `AGENTOS_SEED_DEMO_PACKS` unset on api ⇒ no boot-seed window | pod env |

## 2. Seed (S-1)
| Step | Result | Evidence |
|---|---|---|
| S-1a 39 library packs, install (owner `khoipd`) → trial → publish (maintainer `khoipd`), both tenants | **117/117 rc 0**, 0 `INVALID PACK/REFUSED/ERROR`. First pass was cut by the DevOps rollout → stopped and re-run whole (idempotent) | `tmp/ci-factory/seed-libs.log` |
| S-1b 14 worker packs | **14/14 rc 0**, 0 REFUSED | `tmp/ci-factory/seed-workers.log` |
| S-1c `import_mcp_endpoints.py` env `ci` | dry-run 36 `create` → `--apply` **36 rows**, audit `admin.mcp.endpoint_upsert`; `--render-gateway ci` → `unresolved: []`. Run in the api pod (DSN stays in the pod); the sheet module was copied to the pod's `/tmp` for the run and removed after | `tmp/ci-factory/import-endpoints.log` |
| S-1d intent backfill | not run (nothing published ⇒ nothing to check) | — |

Per-tenant counts after seed (SQL in the api pod, read-only):
| | fptshop | long_chau |
|---|---|---|
| skills (library + worker) | 114 | 109 |
| `mcp_servers` (enabled) | 32 (32) | 34 (33; `lc-inside-service` pre-existing, disabled) |
| `mcp_server_tools` | 73 | 78 |
| factory workers | 13 instances | 14 instances (W5 long_chau only) |
| factory workflows | **30 tested, 0 published** | **55 tested, 0 published** |
| `mcp_endpoints` env `ci` | 36 (platform-wide) | |

Owners as in the packs: `khoipd` (W1, W2, W4–W7, H2, H5–H8), `finance.lead` (W3), `hr.lead` (H1, H4). `khoipd` has never logged in on CI (no `auth.login` audit row) ⇒ U-5 (is B's `ain-dev` username `khoipd`?) still open.

## 3. Credentials + publish (S-2 / 3b) — BLOCKED
- **Admin step 1 (headers) not done:** every `skill_owner_secret` server has `credential_headers = {}` on both tenants. Registering an owner credential is refused until an admin sets them: `hr.lead` → `POST /mcp/credentials` payroll / inside / ssc = **409 CONFIGURATION_REQUIRED** "…chưa khai header nhận thông tin xác thực" (6 × , `tmp/ci-factory/creds-hr-lead.log`). There is **no admin path to bind on an owner's behalf** (`/admin/mcp/credentials` = list + revoke only), by design.
- **Owners:** I hold the password of `hr.lead` only. `khoipd` / `finance.lead` / `admin.platform` passwords are unknown to me.
- **Publish:** `hr.lead` `POST /workflows/wf_hr_04.fptshop/publish` → 403 "cần quyền `workflow.publish_wide`" (expected, AD-S5-3); 3b (re-seed after binding) not run because nothing is bound.
- **RBAC A-1 not applied:** `runs.trigger` = finance.tax_lead, finance.operator, platform.admin; `approvals.decide` = finance.approver, platform.admin (rows `updated_by=seed`). HR roles cannot run or approve.

Ready (published) vs target:
| Tenant scope | W1 | W2 | W3 | W4 | W5 | W6 | W7 | H4 | H5 | H6 | H7 | H8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| target | 4 | 13 | 7 | 2 | 11 | 7 | 3 | 1 | 1 | 2 | 1 | 2 |
| actual (both tenants) | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

## 4. Smoke (T-4) — BLOCKED by 3
- **Runner door:** CI's core ROPC login `POST /api/auth/login` answers **503 `login_misconfigured`** (U-4: `agentos-web` / `AGENTOS_KEYCLOAK_ROPC_CLIENT_ID` not usable on `ain-dev`). The BFF password login works for all 5 new test users (roles + tenant correct). I ran the **canonical runner** (`workflow_golden_run`, `--container python`, mock control through `kubectl exec` into the worker) with only its `PlatformClient` swapped for a BFF-session one (`tmp/ci-factory/golden_bff.py`: `/bff/auth/login`, cookie + `X-CSRF-Token`, `/bff/api/*`). The wrapper reaches `POST /runs`:
  - `wf_hr_14` (fptshop, hr.operator) → **403 `runs.trigger`** (A-1 missing).
  - `wf_ams_inc_08_1` (long_chau, lc.operator/lc.approver) → **404 WORKFLOW_NOT_FOUND** (not published).
- Per-worker results (14 + HR-08): **not run** — 0 published workflows. HR-08 scan-OCR (OQ-E4b-1) still unproven on CI.
- **Chat turn per team** (`POST /intent/route`, surface `teams_chat`): lc.operator "đơn FPTShop không hoàn tất được vì đã ghi nhận thanh toán" and hr.operator "thống kê nghỉ việc theo nhóm lý do" → both `plan` → **`kb:default`** (no published workflow ⇒ no intent examples ⇒ router cannot pick W2 / H8). Expected; to re-check after publish. (`portal_chat` is not a surface: valid = kb_chat, teams_chat, cowork, fptchat, a2a.) `tmp/ci-factory/chat-turns.log`.
- Golden personas: AMS goldens name `finance.lead` / `admin.platform`; `admin.platform` approves 15 AMS steps (`approver_role: platform.admin`) and no test user holds `platform.admin` ⇒ those cases need an admin test account or B.

## Needs B / DevOps (in order)
1. **B or admin (`admin.platform` / any `platform.admin`) on the Portal:** (a) Kết nối hệ thống → **Làm mới catalog** for fptshop and long_chau; (b) set "Header nhận mã truy cập" `X-<Server>-Token` (`jira-confluence`: `X-Jira-Token`, `X-Confluence-Token`) for every server in the S-2 table, both tenants; (c) **A-1 RBAC**: `runs.trigger` += hr.operator, hr.lead; `approvals.decide` += hr.approver, hr.lead; `inbox.read` += hr.approver, hr.lead. Alternative to sharing a password: give me the `admin.platform` password through the secret channel (same loader pattern), then I run 1a–1c and the rest.
2. **Owners bind their mock PAT** (Kết nối của tôi, label `ci-mock`): `khoipd` for 11 packs, `finance.lead` for W3. Or: admin transfers those workers to test users I hold (e.g. `hr.lead` fptshop HR packs, `lc.operator` long_chau AMS) — B's choice; then I bind + re-seed (3b) + smoke.
3. **U-5:** confirm B's username on `ain-dev` is `khoipd` (never logged in on CI).
4. **DevOps:** worker replicas now **1** (confirm intended; CI sizing = 3); api resources diff not applied; **U-4** ROPC client for `POST /api/auth/login` (the canonical runner + API smoke need it; BFF works).
5. **Test account with `platform.admin`** (or B) for the 15 AMS admin-approval steps in the goldens.

After 1–2 I re-run, in order: `seed_workers.sh` (3b) → readiness/published counts vs target → `golden_bff.py` one workflow per worker (14) + `wf_hr_08` → chat turns (expect W2 / H8 routes).
