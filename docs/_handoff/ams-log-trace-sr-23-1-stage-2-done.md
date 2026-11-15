# ams-log-trace-sr-23-1 — Stage 2 (build) — BLOCKED on an owner decision, NO MR yet

> Final shipped version: `wf_ams_log_trace` **2.2.2** (MR !509); 2.2.0 / 2.2.1 below were never published.

> Issue #2083 · branch `feat/2083-ams-log-trace-oms-employee` · worktree `agentos/tmp/wt-2083` ·
> spec `docs/specs/ams-log-trace-worker.html` (§Design "SR-23.1", T-25, OQ-2083a/b) · design review: stage-1 file.

## Where it stands
Built (pack `wf_ams_log_trace` 2.2.0, table `order_employee_steps` 1.0.0): s01o–s01t OMS read
(`ict-order-read.getOrderCheckSnapshot`, token_strategy `user`) → table «Nhân viên theo bước của đơn (OMS)»;
s07a/s07c «Mô tả» + «Nguồn mã NV»; s07d/s07e evidence PNG; s08c attach after s08a (live only), s08b names the file;
3 intent phrasings. Files: pack, `tools/mcp_mock/fixtures/ict-order-read.json` (4 overrides), tests
`services/tests/test_ams_log_trace_{oms_steps(new, 12),pack,chat_results,completeness,golden,multi_chain}.py`,
`scripts/e2e/fixtures/pack_goldens.json`, spec. Offline (fake engine, no DB): golden 29/29 PASS, all log-trace test
modules pass except parametrized ones (not run offline). Full pytest on EKS: see "EKS" below.

## Why no MR — independent review (opus) verdict "not mergeable"
- **P1-1 (verified in code):** `assert_requester_identity` (services/runtime/tools/mcp_requester_identity.py:201) refuses
  the WHOLE run at the run door (`sso_required`) when the requester has no company IdP and ANY usage reaches an aegis
  `user` server — runtime skipping (s01o) does not help. Adding ict-order-read to log-trace therefore refuses
  password-login users (CI test account factory.admin.fpt — the account of the reproduced run run_0c7fe464513940ec —
  and the pack_goldens lane persona) before any log is read. Regression vs 2.1.0.
- **P1-2:** table_evidence_image fails above 10 A3 pages / 5 MB (report_delivery/renderers.py); ~100 main actions with
  7 columns ⇒ s07e fails the run (no degrade). Fix = cap image rows (head/tail + "còn N dòng"), guard s08c on the image.
- P2-1 s08a should depend on s07d/s07e (approval payload = what is written). P2-2 handoff runs carry no user token ⇒
  OMS always refused there. P2-3 do not lend the OMS code to HTTP ≥ 400 rows. P2-4 evidence source line names ICT
  servers for every chain. P3: raw tool error text into Jira (use a reason category), month-boundary ts_sec, legend
  change without catalog version bump, spec text "phiên hết hạn ⇒ chờ đăng nhập" is wrong for `user` (item just fails).

## Owner decision needed (pick one)
- **A** keep the in-workflow OMS read: accept that log-trace needs a company-SSO requester (password test accounts
  refused; CI E2E lane waits for an SSO persona, #1596); handoff runs show "không mang phiên người chạy".
- **B (recommended, one source, no platform change):** drop the `user` server from log-trace; take employees per step
  from the existing input `expected_events` (process_step, employee_code, ts = OMS employees, already read with the
  user's token by the caller W2/SR-02.1 via getOrderCheckSnapshot) — s07a maps them exactly as now; direct chat runs
  without that input say «chưa có: lượt không có dữ liệu đơn OMS (chạy từ SR-02.1/W2 để có)». Keeps step table,
  «Mô tả», evidence PNG, attachment.
- **C** platform change: an "optional, fails-soft" usage flag the requester gate ignores (needs B sign-off + spec).

## Acceptance matrix (handoff/kiro-e2e/e2e-matrix-ict.md §2) coverage
01/13 employee per step + times: OMS table (code + step + VN time) ✓; claim ĐẠT/KHÔNG ĐẠT vs requester's U-A not
automated (AMS reads table; expected_events compares log only) — gap. 04/05 missing ticket fields: B2.1 gate is W1/W2
intake, not this worker (log-trace only stops on missing anchor — golden missing_anchor_no_call). 06/07 order not found /
other chain: «chưa đọc được OMS (OMS không trả đơn X)» ✓ test. 08/09 API refused/5xx: degrade ✓ test (but see P1-1:
password users never reach it). 10/11 log key missing / cut: existing log_source_unavailable / log_incomplete ✓.
12 Jira attach error: s08c fails loud and no comment (matrix wants B8 with "chưa đính kèm") — divergence, OQ.
Evidence content: ticket, mốc, khoảng tra, kết luận, NV theo bước (OMS), nguồn; codes only, no names ✓; commitTime /
payment times not on the image (gap). Bước 5 ICT1 / VanLTB8 (never anhblv1): owned by W1-02 routing, untouched here.
Chat phrasings: 3 SR-23.1 examples added to intent; negatives (LC/VAC) not changed.

## EKS (full `pytest services -n 8`, 14/11)
- Branch (staged state before the last fixture/intent/doc edits): run `20261114-184420-2870268` — 128 failed / 31278 passed.
- Clean baseline at merge-base c9360f0c: run `20261114-184433-2871448` — 127 failed / 31268 passed.
- Red-list diff: the only NEW red was `test_mcp_tool_contracts_doc::test_build_is_deterministic_and_committed_file_is_current`
  (generated doc stale) ⇒ fixed by rerunning `docs/integrations/_tools/build_mcp_tool_contracts.py` (committed). Other
  diff lines are log ERROR lines with random run ids (noise). The 127 pre-existing reds are on ci HEAD, not this branch.
- NOT yet rerun on EKS after the last edits (no-order fixture, intents, regenerated doc) — rerun after the owner decision.

## Next command (fresh session)
`cd agentos/tmp/wt-2083` → read this file + stage-1 → apply the owner's choice (B: edit pack via a script, remove the
ict-order-read server + s01o–s01q read, feed s01s from `expected_events`) → fix P1-2, P2-1, P2-3, P2-4 →
`PYTHONPATH=$PWD .venv/bin/python` offline goldens → `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash
scripts/test-eks.sh services/tests -k "log_trace or ict_order or pack" -n 8` → re-review → commit → MR into ci `Closes #2083`.
