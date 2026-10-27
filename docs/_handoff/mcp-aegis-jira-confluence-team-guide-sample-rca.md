# mcp-aegis-jira-confluence — RCA: lane `team-guide-sample` 5/5 red on kind

> 2026-10-27 · branch `docs/mcp-aegis-jira-confluence` (uncommitted) · kind context `kind-agentos`, ns `agentos`.
> Rules applied: §7.6 / §10 (prove pre-existing, ledger), §12 (every state below was read with a tool), §13.3.
> **No code changed by this RCA.** Kind data was changed (runbook S-2 prep, listed at the end).

## Verdict

**Not caused by the branch. All 5 are kind environment/data: the lane's own prerequisite
("Cần các pack đã nạp + kết nối chủ sở hữu đã gắn", spec header of `e2e/team-guide-sample.spec.ts`;
guide §2 "Trên kind, B đã gắn sẵn kết nối thử cho các nhân viên số") is not met on this cluster.**

One root cause, two symptoms:

1. The worker packs W2, W3, H6, H8 (and W6's SR-12.1) were installed on this cluster on 2026-10-26
   (`workers.created_at` 17:53–18:10 UTC) with **no owner connection for the systems they call**, and
   W2/H6/H8 are still owned by the pack owner `khoipd`, who has no kind account. The pack install writes
   every workflow `tested` and promotes it only through `workflow_versions.set_published`, whose
   `mcp_credential` pre-publish hook refuses while an owner binding is missing
   (`services/runtime/workforce_seed/loader.py:306-321`). api log at the last boot (03:23 local):
   `publish of wf_hr_12.fptshop … refused by hook mcp_credential` (same for wf_hr_14, …).
2. **Symptom A — chat clarifier (4 flows).** The chat's candidate set is built from published
   workflows only: `services/runtime/intent/context.py:36` `_RUNNABLE_STATUS = "published"` + `:46`
   `AND status = %(status)s`. A `tested` workflow is never a label, so the "Chọn việc" card cannot offer
   it and the lane's `expect(pick ≥ 0)` (`team-guide-sample.spec.ts:84`) fails.
3. **Symptom B — run door (wf_ams_inc_12_1).** Its chat turn did not clarify, the lane fell to
   Cách 2 (`/workflows/<id>/run`), and `POST /v2/workflows/{id}/run` answered **409
   RESOURCE_CONFLICT** (api log 03:23:33 … 03:55:07) from the run-door credential gate with reason
   **`missing`** — sentence "chưa có kết nối … — chủ sở hữu cần đăng ký"
   (`services/runtime/tools/mcp_credentials_resolve.py:174`, unchanged vs `ci`). The branch's NEW
   readiness rule (`mcp_run_readiness.not_connected`) uses reason `server_not_connected` and the
   sentence "… chưa được nối ở môi trường này", which is **not** what the page showed.

## Per failing test

| Flow | Symptom (run 1, 2026-10-27 03:55 local) | Root cause (file:line) | Branch-caused? Evidence | Action |
|---|---|---|---|---|
| wf_ams_inc_08_1 (W2) | `không có lựa chọn cho wf_ams_inc_08_1`: options = W1 "Phản hồi kết quả…", "Tiếp nhận & phân loại…", "Theo dõi SLA…", KB | `workflows.status='tested'` (DB) ⇒ not a chat label (`intent/context.py:36,46`). Publish refused: `rsa-by-project` owner binding missing (`missing_for` → 2 × `missing`). Worker owner `khoipd` (no kind account) | **No.** `ams-w2` pack unchanged vs `ci`; `intent/` unchanged except `dispatch.start_run` (passes `inputs`); `_publish_hook` / `missing_for` unchanged (`git diff ci` hunks only add the `inputs` branch + `acting_identity`) | Needs owner re-assign + S-2 (see "Not done") |
| wf_ams_inc_12_1 (W3) | Form submitted, `POST /v2/workflows/…/run` 409, URL stays `/workflows/wf_ams_inc_12_1.fptshop/run` | Run-door gate `assert_run_ready` → `missing_for` → 3 × `missing` (rsa-ecom, pim, jira-confluence): no bindings at all for this workflow (`skill_credential_bindings` empty); also `tested` ⇒ no chat label | **No.** Refusal reason `missing` = pre-existing gate (on `ci` `_run_start_service.assert_credentials_ready` already calls `assert_run_ready`); new R-6 rule would say `server_not_connected` | Prepped (S-2) ⇒ passes once the lane's zero-runs matcher gap (pre-existing, below) is bypassed |
| wf_ams_sr_12_1 (W6) | `không có lựa chọn`: options = `mrp · classify_skus`, `outside · get_supplier_account`, W1 intake, KB | `tested`: outside, mrp, jira-confluence owner bindings missing | **No.** The W6 diff only rewrites SR-10.1 (servers jira/confluence/…-admin/jira-write, inputs, steps); SR-12.1 still calls `outside`/`mrp`/`jira-confluence`, whose strategy (`skill_owner_secret`) and missing-rule are unchanged | Prepped (S-2) ⇒ **passed** |
| wf_hr_14 (H8) | `không có lựa chọn`: options = `lc-inside-service · getLeaveRequests`, "Xin nghỉ phép", `createLeaveRequest`, KB | `tested`: `ssc` owner binding missing; owner `khoipd` | **No.** `hr-h8` pack unchanged | Needs owner re-assign + S-2 |
| wf_hr_12 (H6) | `không có lựa chọn`: options = "Xin nghỉ phép", "Cập nhật số liệu công khai…", `getLeaveRequests`, KB | `tested`: `inside` owner binding missing; owner `khoipd` | **No.** `hr-h6` pack unchanged | Needs owner re-assign + S-2 |

`approvalButtonName` (stage 4) and `guideRun.ts` (stage 3) are not reached by any failure: all 5 stop
before a run exists.

## Proof by prep (runbook `docs/devops-deployment/ci-factory-test-handoff.md` S-2, through the API)

For the two flows whose worker owner already is a kind user (`finance.lead`):

1. `admin.platform` `PATCH /admin/mcp/servers/{rsa-ecom,pim,outside,mrp}` `credential_headers` (fptshop) → 200 ×4.
2. `finance.lead` `POST /mcp/credentials` (fake PAT `kind-mock-<key>`, label `kind-owner-<key>`, 30 d) for
   rsa-ecom, pim, outside, mrp → 201 ×4; `PUT /mcp/credentials/workers/<wk>/servers/<key>?tenant=fptshop`
   → W3: rsa-ecom 1, pim 1, jira-confluence 1 · W6: outside 1, mrp 1, jira-confluence 5.
3. Step 3b re-seed in the api pod: `python scripts/seed_worker_pack.py --pack ams-w3-finance-reconciliation`
   → `published: ["wf_ams_inc_12_1.fptshop"]`; `--pack ams-w6-access-config-admin` →
   `published: ["wf_ams_sr_10_1.fptshop", "wf_ams_sr_12_1.fptshop"]` (sr_10_1 kept 1.3.2).

### Rerun after the prep

| Run | Result | Notes |
|---|---|---|
| `--project=team-guide-sample -g "wf_ams_inc_12_1\|wf_ams_sr_12_1"` | **sr_12_1 passed** · inc_12_1 failed | `[guide] wf_ams_sr_12_1 status=succeeded :: chat: link «Mở … để nhập thông tin» · run=run_c360ee77f55245ca · duyệt s03a_jira_add_comment_notice_approval`. The approval was opened through the stage-4 `approvalButtonName` (a step with no `title`), so the changed helper is now verified on kind too |
| inc_12_1 (same run) | timeout at `team-guide-sample.spec.ts:77` | **Second, separate cause (lane gap, pre-existing).** Once the workflow is published the guide sentence routes to its read-only twin `status:wf_ams_inc_12_1.fptshop` (the known misroute, E2E-4 step 9 / OQ-E3-3). With **no earlier run** the answer is "Em chưa thấy lượt chạy nào của «…» do anh chị khởi chạy." (`services/runtime/intent/chat_kinds.py:125`); the lane's fallback matcher `/em cần thêm\|lượt chạy gần nhất\|Xác nhận/` (`spec.ts:76`) only knows the "has runs" wording (`chat_kinds.py:144`). Both files are **unchanged vs `ci`** (`git diff ci` of `chat_kinds.py` empty; the spec's line 76 comes from `ci`). On the E2E-4 cluster finance.lead had runs, so it matched |
| inc_12_1 with the matcher temporarily widened by `chưa thấy lượt chạy nào` (file restored byte-identical afterwards, `cmp` ok) | **passed (7.3 s)** | `[guide] wf_ams_inc_12_1 status=succeeded :: chat: KHÔNG có link/thẻ — trả lời: Em chưa thấy lượt chạy nào…; dùng Cách 2 (menu) · run=run_ccdb4e43979f4fd1` |
| `--project=aegis-access-grant` (after the W6 re-seed + bindings) | **11 passed (7.2 m)** | unchanged |

So for the two flows whose prerequisites could be met, the product path is green end to end on the
branch build. Not touched (out of scope, §13.2): the lane matcher. Proposed ledger line 2 below.

## Not done (needs B / permission)

- **W2 / H6 / H8 owner re-assign.** Their workers are owned by `khoipd` (no kind account), so nobody on
  kind can register + bind their connections. The documented kind workaround (E2E-4 step 3, stage-3
  handoff "Owner on kind") is an SQL re-assign (W2 → finance.lead, H6/H8 → hr.lead), because no fptshop
  identity may call `POST /workers/{id}/transfer` (cross-tenant read-only) — the same gap as OQ-E4-3.
  **My SQL write was refused by the session's permission guard; not retried.** After it: S-2 for
  W2 `rsa-by-project` (+ hand-off target `wf_ams_w1_02` is already published), H6 `inside`, H8 `ssc`
  (admin PATCH headers, owner register + bind), then re-seed `ams-w2-order-payment-investigation`,
  `hr-h6-social-insurance`, `hr-h8-hr-analytics`. HR runs also need runbook A-1 RBAC
  (`runs.trigger` += hr.operator; `approvals.decide`, `inbox.read` += hr.approver) — not checked here.

## Proposed ledger lines (not written — ids collide often on `ci`; parent assigns the ids)

`| TD-yyyy | 2026-10-27 | P3 | test (ui-v2 e2e) | RCA team-guide-sample | Lane team-guide-sample's chat fallback matcher (e2e/team-guide-sample.spec.ts:76) only recognises the status answer "N lượt chạy gần nhất…" (intent/chat_kinds.py:144), not the zero-runs wording "Em chưa thấy lượt chạy nào…" (chat_kinds.py:125). When a guide sentence routes to the status twin (OQ-E3-3, wf_ams_inc_12_1) and the requester has no run yet, the lane times out instead of falling to Cách 2. Proven on kind 2026-10-27: widened matcher ⇒ pass. | Match the status card itself (the "Mở danh sách lượt chạy" link / status family) instead of reply wording, so both variants fall to Cách 2. | Open |`


`| TD-xxxx | 2026-10-27 | P3 | test/infra | RCA team-guide-sample (docs/_handoff/mcp-aegis-jira-confluence-team-guide-sample-rca.md) | Lane team-guide-sample has no prep driver: it assumes W2/W3/W6/H6/H8 published on kind with owner connections bound (runbook S-2) and kind-account owners, but nothing in scripts/e2e-local.sh sets that up, and the pack owner khoipd has no kind account (W2/H6/H8 need an SQL re-assign, OQ-E4-3). A fresh kind or re-installed pack turns the lane 5/5 red before any approval. | Add a lane prep step (API S-2 + re-seed, owner from a kind-realm user) to e2e-local.sh, or make the lane assert its prerequisites first and fail with "prep missing: <workflow> tested, missing <server>" instead of a clarifier mismatch. | Open |`

## Kind state changes made by this RCA

- `mcp_servers` (fptshop) `credential_headers`: rsa-ecom `X-Rsa-Ecom-Token`, pim `X-Pim-Token`,
  outside `X-Outside-Token`, mrp `X-Mrp-Token` (audit `admin.mcp.server_update`, actor admin.platform).
- `mcp_credentials` (fptshop, owner finance.lead, fake values, label `kind-owner-<key>`): rsa-ecom, pim,
  outside, mrp; bindings on `wk_ams_w3.fptshop` (rsa-ecom, pim, jira-confluence) and
  `wk_ams_w6.fptshop` (outside, mrp, jira-confluence ×5).
- Re-seeded `ams-w3-finance-reconciliation`, `ams-w6-access-config-admin`: `wf_ams_inc_12_1.fptshop`,
  `wf_ams_sr_12_1.fptshop` now `published`.
- Lane runs created `run_c360ee77f55245ca` (sr_12_1, approved by finance.approver) and `run_ccdb4e43979f4fd1` (inc_12_1), plus the aegis-access-grant lane's own runs.
