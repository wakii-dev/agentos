# ams-inc-02-2-aegis — Execution Prompt
> Plan: docs/specs/ams-inc-02-2-aegis.html (approved 2026-11-23, bản nháp 7) · Stages: 4 · Deliverables: R-1..R-15

## TASK
Port `wf_ams_inc_02_2` (INC-02.2 «Web/App FPTShop — Detail sản phẩm thiếu / sai thông số») từ 2 mock
(`fptshop-web`, `cms`) sang chỉ-đọc qua aegis: so thông số PIM portal (BE) ↔ trang web (FE, BFF) / ảnh App (OCR),
theo quy chuẩn luồng E2E AMS (một handoff W1-02 / W1-04).

## WORKING DIR
- AgentOS: worktree này, nhánh `feat/2389-ams-inc-02-2-aegis` (fast-forward lên `origin/ci` c061e2c3).
- aegis: worktree riêng từ `origin/main` (f106c21b), nhánh `feat/ict-pim-portal-read` (quy ước aegis `feat/<topic>`).

## CONTEXT
- Pack W4 `services/runtime/workforce_seed/packs/ams-w4-channel-integration-check.json`: `wf_ams_inc_02_2` 1.0.3 (tested, mock).
- Khuôn: `wf_ams_inc_02_1` 1.2.0 (cùng pack; cổng s00a/s00b, `mcp_server_strategies`, W1-02 §4.2, W1-04 §5.2) +
  chuỗi OCR `wf_ams_inc_03_1` (pack W2: `s02a_jira_get_attachment` → `document_text_extract` → `document_image_extract` 1.1.0).
- W1 trên ci: `wf_ams_w1_01` 1.57.0, `ams_use_case_fields` 1.23.0.
- Skill local `~/.claude/skills/ams-usecase-aegis/` (SKILL.md, reference.md, scripts/).

## OWNER DECISIONS (đóng OQ-1..OQ-14, spec §Open Questions)
FE web = BFF `public/product/attribute?slug=<slug>%3Fsku%3D<SKU>`; bỏ CMS; BE = PIM portal (get-by-sku → get-by-upc →
template type=SKU; sku/filter chỉ khi ticket chỉ có UPC); đầu vào bắt buộc đủ 3 mục; App = OCR ảnh; đọc bằng Monitor,
chỉ GET; từ khoá AD-16 thêm lúc publish; PL rỗng ⇒ AMS chọn (#2386); ảnh mờ một phần ⇒ unchecked.

## CONSTRAINTS
G0, G4, G9, P1, P3, P5, P7. Không commit / push / MR / comment GitLab. Không gọi API thật bằng token người dùng.
Không host / IP / token / dữ liệu owner (mã UPC/SKU thật, tên) vào repo; mock tự dựng ẩn danh, không dãy ≥ 9 chữ số.
Không sửa tay pack thành phẩm (binding → sim_rows → overlay → finish_one). Workflow khác trong W4/W1 giữ nguyên.

## BOUNDARY CONTRACT (aegis ↔ AgentOS) — hai stage song song cùng theo bảng này
| Server.tool | Operation | Args | Output (response.select) |
|---|---|---|---|
| `ict-product-read.getProductAttributes` | GET `/api/bff-before-order/v1/public/product/attribute` | `slug` (query, bắt buộc, kèm `?sku=`), `channel` (header `order-channel`, enum [web]→"1") | `skuCode`, `productType{code,name}`, `groups[].{groupName, attributes[].{propertyName, displayName, values[].{value, displayValue}}}` |
| `ict-pim-portal-read.getSkuBySku` | GET `/api/product/sku/get-by-sku` | `sku` (query) | `sku, refSKU, upc, productId, isActive, attributeValues[].{propertyName, propertyDisplayName, value, name, unit}` |
| `ict-pim-portal-read.getUpcByUpc` | GET `/api/product/upc/get-by-upc/{upc}` | `upc` (path) | `productId, upc, name, isPublished, isActive, categories[].{uniqueId, level}, attributeValues[].{propertyName, propertyDisplayName, value, name, unit, productUnitId}` |
| `ict-pim-portal-read.getSkusByProductId` | GET `/api/product/sku/filter` | `productId` (query), `skipCount` fixed 0, `maxResultCount` ≤ 50 | `totalCount, items[].{id, sku, name, isActive, type}` (đo DTO khi làm) |
| `ict-pim-portal-read.getSpecTemplate` | GET `/api/attribute/template` | `type` enum [SKU, UPC], `stepId` enum [1..6], `categoryUniqueId`, `subCategoryUniqueId`, `upc` | `[].{displayName, componentType, items[].{propertyName, label, type, groupName, list[].{propertyName, label, type, groupName}}}` |
Cắt: creationBy / lastModificationBy / mọi thời điểm / option.* / taxonomies / measures / oldAttributeValues / rootCategories / reason.
Auth: `lc-sso-user` (SSO người dùng = Monitor). AgentOS strategy: `item_actor_sso`.

## STAGES (DAG)
### Stage 1: aegis (song song Stage 2) — Reads: spec
| Agent | Deliverables | FILES | Template |
|---|---|---|---|
| A1 | getProductAttributes; server mới ict-pim-portal-read (4 GET) + test âm ghi | `kong-routes/apis/ict-bff-before-order/{openapi,tools}.yaml`, thư mục API mới PIM portal, tests chạm | `ict-bff-before-order`, `ict-pim-product-v2-node` |
- Exit gate: `uv run --no-project --with pyyaml python scripts/build.py lint` rc 0 + tests chạm xanh.
- Handoff: `docs/_handoff/ams-inc-02-2-aegis-stage-1-done.md`

### Stage 2+3: AgentOS pack + golden + test (song song Stage 1) — Reads: spec, contract trên
| Agent | Deliverables | FILES | Template |
|---|---|---|---|
| A2 | thư viện 5 skill, mock fixture, mcp-mocks, dwf_catalog, mcp-requirements, binding, overlay, finish, strategies, W1 fields, golden + broken, test luật + ranh giới | `packs/library-ict-product.json`, `packs/library-ict-pim-portal.json` (mới), `tools/mcp_mock/fixtures/*`, `infra/eks/mcp-mocks.yaml`, `dwf_catalog*.py`, `dwf_server_notes.py`, `docs/integrations/*` (sinh), `docs/specs/_tools/dwf-tool-bindings.json`, `packs/authoring/ams-w4-…json`, `packs/ams-w4-…json`, `packs/ams-w1-ticket-coordination.json`, `services/tests/fixtures/workflow_golden/wf_ams_inc_02_2*.jsonl`, `services/tests/test_ams_2389_inc022_*.py` | INC-02.1 1.2.0, INC-03.1 OCR |
- Exit gate: pack_lint 0; check_pack_versions --base origin/ci rc 0; score_golden rc 0 strict 1.0 (broken rc 1); plainrun test mới xanh; compare_tests đỏ mới 0; ruff 0.8.6; secret-scan CLEAN.
- Handoff: `docs/_handoff/ams-inc-02-2-aegis-stage-2-done.md`

### Stage 4: G8 senior review (chỉ báo cáo) → sửa → lặp tới 0 P0–P2; §Tasks + Reviewer Log.

## ORCHESTRATOR
Re-read spec mỗi stage · verify gate bằng lệnh · FAIL ⇒ G4.3 · viết handoff · stage kế.
## ERROR RECOVERY
Agent về thiếu ⇒ chạy lại phần thiếu · EKS không có quyền ⇒ ghi "chưa chạy".
## FINAL EXIT
R/T ✅ (trừ phần chờ publish / deliver CI) · gate xanh · G8 0 P0–P2 · scan CLEAN · KHÔNG commit (owner test trước).
