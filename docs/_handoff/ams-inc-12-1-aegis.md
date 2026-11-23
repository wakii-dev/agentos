# ams-inc-12-1-aegis — Execution Prompt
> Plan: docs/specs/ams-inc-12-1-aegis.html (bản nháp 5, B duyệt 2026-11-19) · Issue #2302 · Stages: 3 · Deliverables: T-2..T-10 (T-11 E2E do D/B)

## TASK
Đưa `wf_ams_inc_12_1` (W3) lên template v02, gộp nhánh INC-12.3, chỉ đọc qua aegis (`ict-order-read` có sẵn,
server mới `ict-pis-read`, tool log mới `searchPisPartnerCallLogs` trên `ict-log-read`); W1-04 1.11.0 `evidence_files`.

## WORKING DIR
- AgentOS: `~/Workspaces/work/agentos/wt-inc-12-1`, nhánh `feat/2302-ams-inc-12-1-aegis` (từ origin/ci 1317fcef).
- aegis: `~/Workspaces/work/agentos/aegis` (nhánh riêng theo luật repo aegis, từ main).
- agentos-mcps: `~/Workspaces/work/agentos/agentos-mcps` (nhánh riêng theo luật repo đó).

## CONTEXT
- Mẫu đã ship: INC-09.1 (MR !571: tool log REST agentos-mcps + aegis), INC-08.1 (cổng đầu vào), INC-03.1 (chuỗi ảnh OCR + 7 số cuối, `s06j_handoff` W1-04).
- Skill local `ams-usecase-aegis` (script: sim_rows, finish_one, pack_lint, check_pack_versions, score_golden, compare_tests, plainrun, jmerge). `PY=~/.cache/ams-usecase-aegis/venv/bin/python`.
- pytest PG chỉ chạy trên EKS (`scripts/test-eks.sh`); unit không PG chạy bằng plainrun.

## OWNER DECISIONS (spec §Open Questions, đã đóng)
OQ-1 trạng thái NCC = PIS app `/api/v3/transaction/{orderCode}/status` · OQ-2 ảnh phải đúng loại (chuỗi INC-03.1; ảnh đối tác đủ 3 thông tin) ·
OQ-3/8/9 chỉ MỘT route mới `ict-pis-read` (bỏ pis-portal, bỏ rsa-ecom) · OQ-4 nhánh 12.3 dùng `ict-order-read` ·
OQ-5 không có mã GD NCC · OQ-6 đọc ticket lỗi ⇒ vẫn tra nếu có mã + luôn kiểm log & gửi kèm · OQ-7 7 số cuối = `order_suffix` INC-03.1 ·
OQ-11 không khớp luật ⇒ W1-04 · thiếu thông tin ⇒ W1-04 + Assignee = Monitor · OQ-12 W1-04 1.11.0 `evidence_files`.

## CONSTRAINTS
G0/P1.2 (generic, không mega-skill, không tên file theo use case trừ pack/golden đã theo quy ước) · G4 change discipline ·
G9 (không host/IP nội bộ, không mã thật, mock CẤM dãy ≥9 chữ số) · thư viện chỉ THÊM version · không sửa pack thành phẩm bằng tay (overlay + finish) ·
KHÔNG commit, KHÔNG push, KHÔNG tạo MR/issue, KHÔNG ghi Jira/GitLab/aegis thật. Không gọi API ghi nào trên PROD.

## BOUNDARY CONTRACTS (chung cho mọi agent — lấy từ spec, không tự đổi)
- **ict-pis-read** (aegis `kong-routes/apis/ict-pis-app-service/`): tool `getTransactionStatusByOrderCode`, `GET /api/v3/transaction/{orderCode}/status`,
  arg `orderCode` (path). `response.select` = allowlist AD-4 (giữ đúng danh sách "Giữ", cắt hết danh sách "Cắt").
  Kết quả tới model: `{internalReferenceSystem, internalReferenceCode, internalReferenceStatus, internalReferenceStatusName, shopCode,
  transactions:[{type, transactionClassification, transactionCode, transactionStatus, transactionStatusName, lastModificationTime,
  sku, skuName, providerCode, totalPaid, quantity}]}`. 403 + `PISCoreAPI:00404` = không có giao dịch (AD-10/R-).
- **searchPisPartnerCallLogs** (AD-13): agentos-mcps `POST|GET /v1/ict/pis-integration/partner-calls/search` (theo kiểu các route log hiện có),
  args `phrase` (transactionCode, 4–40 ký tự `[A-Za-z0-9_-]`), `from`, `to`, `size`; server MCP `ict-log-read`;
  trả `{hits:[{id, ts(UTC ISO), kind, partner_client, path, method, status, response_type}], total, partial}` — KHÔNG body.
- AgentOS skill id: `mcp_ict_pis_read_get_transaction_status_by_order_code@1.0.0`, `mcp_ict_log_read_search_pis_partner_call_logs@1.0.0`
  (`on_tool_error: degrade`), `mcp_jira_requester_read_jira_get_issue@1.1.0` (= 1.0.1 + `on_tool_error: degrade`).
- `wf_ams_w1_04` 1.11.0: input tuỳ chọn `evidence_files` (array, advanced, handoff_only) — AD-18.

## STAGES (DAG)
### Stage 1 (song song) — Reads: spec
| Agent | Deliverables | FILES TO WRITE (không chồng) | Mẫu |
|---|---|---|---|
| S1-AEGIS | T-2 + phần aegis của T-3 | repo aegis: `kong-routes/apis/ict-pis-app-service/**` (mới), `kong-routes/apis/ict-log-center/**`, `kong-routes/apis/ict-log-center-prod/**`, test kong-routes liên quan | `ict-new-payment-gw`, `ict-be-rsa-v2-service`, route `searchPisCancelErrorLogs` |
| S1-MCPS | phần REST của T-3 | repo agentos-mcps: `servers/ict-log-center/**` | `searchPisCancelErrorLogs` |
| S1-W1 | T-5, T-8 | AgentOS: `packs/ams-w1-ticket-coordination.json`, `packs/authoring/ams-w1-ticket-coordination.json`, `packs/drafts/ams-w1-ticket-coordination.json`, `services/tests/fixtures/workflow_golden/wf_ams_w1_0{1,4}*.jsonl`, test W1 | W1-02 1.29.0 evidence; INC-15.1 `ams_use_case_fields` |
| S1-W3 | T-4, T-6, T-7, T-9 | AgentOS: `packs/ams-w3-finance-reconciliation.json` (+ authoring, drafts), `library-*.json` (thêm version), `tools/mcp_mock/fixtures/ict-pis-read.json` + override `ict-order-read`/`ict-log-read`, `infra/eks/mcp-mocks.yaml`, `dwf_catalog*.py`, `dwf_server_notes.py`, `docs/specs/_tools/dwf-tool-bindings.json`, `docs/integrations/*` sinh lại, golden `wf_ams_inc_12_1*.jsonl`, `test_s1_w3_*.py` | INC-03.1 chuỗi ảnh, INC-09.1 đuôi |
- S1-W1 KHÔNG sửa `dwf-tool-bindings.json`, library, mock; S1-W3 KHÔNG sửa pack W1. Spec + handoff: chỉ orchestrator.
- Exit gate: mỗi agent chạy và dán output: AgentOS `pack_lint` 0 finding pack mình, `check_pack_versions --base origin/ci` 0, `score_golden` exit 0 (strict/evidence 1.0, writes 0, pii 0) + `_broken` exit 1, plainrun các module test chạm; agentos-mcps `uv run pytest servers/ict-log-center`; aegis test kong-routes.
- Handoff: `docs/_handoff/ams-inc-12-1-aegis-stage-1-<agent>.md` mỗi agent → orchestrator gộp `…-stage-1-done.md`.

### Stage 2 — Reads: stage-1-done
Orchestrator: kiểm tích hợp (W3 handoff ⇒ W1-04 1.11.0 `evidence_files`), finish lại, `compare_tests.sh` (đỏ MỚI = 0), sinh lại mcp-requirements, ruff, secret-scan; G8 senior review (sub-agent, chỉ báo cáo) → sửa qua overlay + finish → lặp tới 0 P0–P3.

### Final stage: E2E EKS (T-11, cần deploy + auth thật) → G9 → commit SAU KHI B test xác nhận.

## ORCHESTRATOR
Đọc lại spec mỗi stage · verify gate bằng lệnh · FAIL ⇒ G4 · ghi handoff · cập nhật spec §Tasks.
## ERROR RECOVERY
Agent về thiếu ⇒ chạy lại đúng phần thiếu · hạ tầng lỗi ⇒ khởi động lại, không mock thay · không tra được version ⇒ `unverified`.
## FINAL EXIT
R/T 100% ✅ · golden đạt · review 0 P0–P1 · scan CLEAN · commit sau xác nhận của B.
