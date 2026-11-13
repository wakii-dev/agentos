# ams-dsms-aegis — Execution Prompt
> Plan: docs/specs/ams-dsms-aegis.html (B duyệt trước qua chat 2026-11-08) · Stages: 2 (+ aegis MR) · Deliverables: 9 (T-A, T-1…T-8; T-9 ngoài tầm)

## TASK
Nối DSMS qua aegis cho `wf_ams_sr_05_1` (tạo shop và kho) và `wf_ams_sr_17_1` (đổi khu vực): hợp đồng 7 tool theo aegis MR !106, mock, catalog, thư viện, binding, pack W6, golden, test.

## WORKING DIR
`/Users/llg94th/Workplace/agentos/tmp/wt-1935`, nhánh `feat/1935-ams-dsms-aegis` (từ `origin/ci` `a08170f9`). aegis: `~/Workplace/aegis`, nhánh `feat/lc-master-data-dsms-tools` (MR !106).

## CONTEXT
- Hợp đồng tool = `kong-routes/apis/lc-master-data-{api,be}/tools.yaml` của MR !106 (3 server: dsms-master-data, dsms-shop-read, dsms-shop-write). Mọi kết quả là object hoặc mảng (`mcp_wire.tool_output`).
- Test không hạ tầng: `.venv/bin/python -m pytest <files> --noconftest -q -n 0`; test PG qua `scripts/test-eks.sh` (máy này không có profile AWS).
- Sinh pack: binding `docs/specs/_tools/dwf-tool-bindings.json` → generator thật với hàng tổng hợp → overlay `packs/authoring/ams-w6-…json` → `finished()`.

## OWNER DECISIONS
Duyệt spec trước qua chat; chạy tự động; không commit khi B chưa thử; không push/merge/deploy (spec §Autonomous Decisions). OQ-1…OQ-10 mở, không chặn phần AgentOS.

## CONSTRAINTS
G0 (Tool, Validation, Governance, Security), G4 (không phát minh: mọi tên tool/trường đọc từ tools.yaml và dữ liệu CI thật), P1.2 (không hardcode theo use case: tool và điều kiện là dữ liệu overlay), P3 (không đụng cluster dùng chung), G13.

## STAGES (DAG)
### Stage 1: lớp hợp đồng — Reads: aegis MR !106
Files: `tools/mcp_mock/fixtures/dsms-{master-data,shop-read,shop-write}.json`, `infra/eks/mcp-mocks.yaml`, `docs/specs/_tools/{dwf_catalog,dwf_server_notes}.py`, `services/runtime/workforce_seed/packs/library-dsms.json`, `services/tests/{test_dsms_aegis_library_defs,test_mcp_mock_catalog}.py`.
Exit gate: `pytest test_dsms_aegis_library_defs.py test_mcp_mock_catalog.py --noconftest` xanh (299 đạt, 1 skip). Handoff: `ams-dsms-aegis-stage-1-done.md`.
### Stage 2: nối workflow — Reads: stage-1 done
Files: `dwf-tool-bindings.json`, `packs/drafts/ams-w6-…json`, `packs/authoring/ams-w6-…json`, `packs/ams-w6-…json`, goldens `wf_ams_sr_{05,17}_1{,_broken}.jsonl`, `scripts/e2e/fixtures/pack_goldens.json`, tests W6 + `test_s1d_gen`/`test_wl_config_library_defs`, `docs/integrations/mcp-{tool-contracts,requirements}.*`.
Exit gate: golden offline strict 1,0 + `_broken` mã 1; `pack_lint` 0; danh sách test đỏ bằng baseline `origin/ci`. Handoff: `ams-dsms-aegis-stage-2-done.md`.
### Final: reviewer độc lập (G8) → scan (G9) → KHÔNG commit đến khi B thử.

## ERROR RECOVERY
Hạ tầng (aegis CI, EKS) không có ⇒ ghi `Chưa kiểm`, không giả lập; hàng tổng hợp generator lệch bản nháp cũ ⇒ hiệu chuẩn lại trước khi dùng.

## FINAL EXIT
R-1…R-7 ✅ cục bộ · golden đạt · review 0 P0–P1 · scan sạch · T-8 PG qua EKS + T-9 mở khóa CI là việc sau (cần aegis deliver).
