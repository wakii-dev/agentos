# ams-inc-12-1-aegis — Stage 1 done (#2302)

> 2026-11-19 · Spec `docs/specs/ams-inc-12-1-aegis.html` (Pass 6) · nhánh AgentOS `feat/2302-ams-inc-12-1-aegis`
> (từ `origin/ci` 1317fcef). Chưa commit / push / MR / issue. Chi tiết từng agent:
> `ams-inc-12-1-aegis-stage-1-{aegis,mcps,w1,w3}.md`.

## File đổi theo repo

### AgentOS (đã stage)

| Nhóm | File |
|---|---|
| Thư viện (chỉ thêm version) | `services/runtime/workforce_seed/packs/library-atlassian-aegis.json` (1.13.0: `mcp_jira_requester_read_jira_get_issue@1.1.0`), `library-ict-sales.json` (1.8.0: `mcp_ict_pis_read_get_transaction_status_by_order_code@1.0.0`), `library-log-center.json` (1.1.0: `mcp_ict_log_read_search_pis_partner_call_logs@1.0.0`) |
| Pack W3 | `packs/ams-w3-finance-reconciliation.json` (finish), `packs/authoring/ams-w3-finance-reconciliation.json` (overlay), `packs/drafts/ams-w3-finance-reconciliation.json` (sim_rows), `packs/authoring/blocks/ams_ticket_fields.json` (mới) |
| Pack W1 | `packs/ams-w1-ticket-coordination.json` (script, không finish_one), `packs/authoring/ams-w1-ticket-coordination.json` (mirror version + input) |
| Mock / hạ tầng | `tools/mcp_mock/fixtures/ict-pis-read.json` (mới), `ict-log-read.json`, `ict-order-read.json` (ADD-only), `infra/eks/mcp-mocks.yaml` |
| Catalog / tài liệu sinh | `docs/specs/_tools/dwf_catalog.py`, `dwf_catalog_logs.py`, `dwf_server_notes.py`, `dwf-tool-bindings.json`, `docs/integrations/mcp-requirements.{html,xlsx}` |
| Golden | `services/tests/fixtures/workflow_golden/wf_ams_inc_12_1{,_broken}.jsonl`, `wf_ams_w1_01.jsonl`, `wf_ams_w1_04{,_broken}.jsonl` |
| Test | mới: `services/tests/_w3_inc121_doubles.py`, `test_ict_pis_read_library_defs.py`; sửa: `test_s1_w1_pack.py`, `test_s1_w3_golden.py`, `test_s1_w3_pack.py`, `test_s1d_finish.py`, `test_s1e_conclusions.py`, `test_ams_sr10_status_flow.py`, `test_ict_log_library_defs.py`, `test_ict_sales_library_defs.py`, `test_atlassian_aegis_library_defs.py`, `test_mcp_mock_catalog.py`, `test_ict_sr021_*`, `test_ams_log_trace_{golden,completeness}.py`, và các test chỉ pin version (`test_2259_w1_pack.py`, `test_ams_2054/2084/2126/2132/2158/2190_*`, `test_approval_parent_approver_offline.py`) |
| Spec / handoff | `docs/specs/ams-inc-12-1-aegis.html`, `docs/_handoff/ams-inc-12-1-aegis*.md` |

### aegis (local, chưa commit)

- Nhánh A `feat/ict-pis-read` (từ `origin/main`): `kong-routes/apis/ict-pis-app-service/{api,openapi,tools}.yaml` (mới),
  `kong-routes/tests/ict_pis_read_test.py` (mới, 6 test), `kong-routes/tests/data_class_test.py`, `kong-routes/README.md`.
- Nhánh B `feat/ict-log-pis-partner-calls` (xếp chồng MR !321 Draft, worktree `aegis-wt-pis-partner-calls`):
  `kong-routes/apis/ict-log-center/{api,openapi,tools}.yaml`, `kong-routes/tests/log_center_multi_chain_test.py`.
- `ict-log-center-prod` không sửa (PROD vẫn gọi thẳng ES ở cả main và !321).

### agentos-mcps (local, chưa commit)

- Nhánh `feat/ict-pis-partner-calls` từ `origin/ci` (c77cc82): `servers/ict-log-center/src/ict_log_center/pis_partner.py` (mới),
  `schemas.py`, `app.py`, `openapi.json`, `README.md`, `tests/test_pis_partner.py` (mới, 58 test), `tests/test_aegis_parity.py`, `tests/test_api.py`.

## Contract cuối

- **`ict-pis-read` / `getTransactionStatusByOrderCode`**: `GET /api/v3/transaction/{orderCode}/status` (PIS app), arg `orderCode` (path).
  Kết quả = allowlist AD-4: `{internalReferenceSystem, internalReferenceCode, internalReferenceStatus, internalReferenceStatusName, shopCode,
  transactions:[{type, transactionClassification, transactionCode, transactionStatus, transactionStatusName, lastModificationTime, sku, skuName,
  providerCode, totalPaid, quantity}]}`. 403 + `PISCoreAPI:00404` = không có giao dịch (không `upstreamErrors: status-only`). dataClass `pii`, `auth: lc-sso-user`.
- **`ict-log-read` / `searchPisPartnerCallLogs`**: agentos-mcps `POST /v1/ict/pis-integration/partner-calls/search`; body `phrase`
  (`^[A-Za-z0-9_-]{4,40}$`, bắt buộc), `from`, `to` (ISO-8601 có múi giờ, bắt buộc, `from ≤ to`), `size` (1–20, mặc định 20).
  Trả `{hits:[{id, ts (UTC), kind, partner_client, path, method, status, response_type}], total, partial}`, cũ trước mới sau, không body / host / query / header.
  `kind` ∈ {`controller_request`, `partner_request`, `partner_response_type`, `partner_http`, `http`}; host `*.svc.cluster.local` hoặc 1 nhãn ⇒ `http`.
  PROD chỉ có `http` / `partner_http`. Index CI `logs-ci-ict-pis-integration.search-*`, PROD `logs-prod-ict-pis-integration*`.
- **AgentOS skill id**: `mcp_ict_pis_read_get_transaction_status_by_order_code@1.0.0` (không degrade, gọi qua `for_each` continue),
  `mcp_ict_log_read_search_pis_partner_call_logs@1.0.0` (`on_tool_error: degrade`), `mcp_jira_requester_read_jira_get_issue@1.1.0` (= 1.0.1 + degrade).
- **`wf_ams_w1_04` 1.11.0**: input tuỳ chọn `evidence_files` (array, advanced, handoff_only) → `s01d_evidence_check` → `s03a_evidence_items` →
  `s03b_jira_add_attachment` (sau duyệt, đứng tên Monitor, `item_actor_pat`) → comment. Không truyền ⇒ y hệt 1.10.1.
- **`wf_ams_w1_01` 1.46.2**: route INC-12.3 → `wf_ams_inc_12_1`; từ khoá 12.3 = từ khoá 12.1 ∧ `30298`, trọng số 2;
  `ams_use_case_fields` FADS · INC-12.1 / 12.3: `assignee monitor`, `monitor_only false`, pl / epic `''`, `monitor_ams_required false`.
- **`wf_ams_inc_12_1` 2.0.0** (W3): kết cục `no_ticket_no_code` (degraded) · `need_code` / `lookup_error` / `need_info` / `pis_not_found` /
  `not_matched` ⇒ W1-04 (`keep_status`, `evidence_files` 1 tệp trừ `need_code`) · `ict5` ⇒ W1-02 (PL ICT5, 1 tệp, không `assignee_from_monitor`).

## Gate đã chạy (kết quả)

| Gate | Kết quả |
|---|---|
| Golden W3 `wf_ams_inc_12_1` (+ doubles) | 36 case, strict 1.0, evidence 1.0, writes 0, pii 0, exit 0; `_broken` exit 1 |
| Golden W1-04 / W1-01 | strict 1.0 (15 / 41 case), `_broken` exit 1 |
| `compare_tests.sh` (24 module) | đỏ MỚI 0 (`test_s3_w6_pack` = finding có sẵn trên ci, chỉ khác đường dẫn) |
| `pack_lint` | W3 0 finding; W1 4 finding đều có sẵn trên ci (`s07c_action` → 07_1 / 14_1 / 19_1 `voucher_code`, sr_05_1 `shop_value`) |
| `check_pack_versions --base origin/ci` | rc 0 |
| ruff | 27 file sạch |
| `scripts/secret-scan.sh` | CLEAN; không dãy ≥ 9 chữ số trên dòng thêm + file mới |
| agentos-mcps | `uv run pytest servers/ict-log-center` 234 passed; `ruff check` sạch; openapi đồng bộ |
| aegis kong-routes | lint + build + test: 0 đỏ mới cả 2 nhánh (đỏ có sẵn do macOS: `deliver_in_cluster`, `egress_access`, `proxy_catalog`) |

Đỏ có sẵn trên ci (không do nhánh): 4 test trong `test_s1_w1_pack` (W1-03 golden, bảng monitor thiếu INC-13.1 / SR-05.1,
lint rai checklist, cấu trúc generator), 2 test `test_atlassian_aegis_library_defs` (`pack_version == "1.8.0"`, `s04f_role_actor`).

## Việc còn mở

1. **Issue aegis** (2): `ict-pis-read` (T-2) và `searchPisPartnerCallLogs` (T-3, sau !321); đổi tên nhánh `feat/<N>-…`, commit + MR sau khi B duyệt.
   Trước merge A: `catalyst:` ref + so `openapi.yaml` với Catalyst; người duyệt line-ict xác nhận route Kong ICT CI.
2. **MR !321** (Draft) phải merge trước nhánh B; đồng bộ enum `kind` (5 giá trị) trong `apis/ict-log-center/openapi.yaml` nếu còn 4.
3. **PROD**: MR go-live riêng — A thêm upstream prod + `x-a0.prod` + `timeoutsSource`; B chuyển `ict-log-center-prod` sang agentos-mcps
   + `logs-prod-ict-pis-integration*`. Tới lúc đó PROD chạy workflow được nhưng log NCC degrade ("chưa đọc được log").
4. **Upstream unverified**: `ict-pis-read` CI chưa gọi thử (1 mã thật + 1 mã không có, kỳ vọng 403 `PISCoreAPI:00404`); thu hộ / VNPAY trên CI chưa có mẫu log.
5. **T-10**: G8 senior review đang chạy (stage 2) → sửa qua overlay + finish (W3) / script (W1) → lặp tới 0 P0–P3; MR AgentOS `Closes #2302`.
6. **T-11 E2E** EKS qua ingress, auth thật (D / B): mỗi nhánh một lượt, gồm đơn 30298 qua `ict-order-read`, ticket không đọc được có mã, (a) và (c) tới W1-04 có đính kèm.
7. Hành vi lượt quét INC-12 với `monitor_only: false`: ghi due date theo SLA + chuyển Open → «1. Confirm» (như SR-10.1 / INC-21.1) — nếu AMS không muốn thì cần quyết thêm.
8. Workbook thêm dòng TT 0 (và TT 6 kết luận) của INC-12.1 — ngoài MR.
