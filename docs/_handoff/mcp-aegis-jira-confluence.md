# mcp-aegis-jira-confluence — Execution Prompt
> Plan: docs/specs/mcp-aegis-jira-confluence.html (duyệt 2026-10-26) · Stages: 4 · Deliverables: R-1…R-8, R-10…R-12 (R-9 hoãn)

## TASK
Chạy thật SR-10.1 (`wf_ams_sr_10_1`, phân quyền Confluence/Jira/Tailieu) qua 5 server Jira/Confluence của aegis,
với PAT theo từng người (BYOT) và một kết nối mỗi hệ thống.

## WORKING DIR
`agentos/` (repo frt-agent-os/agentos), nhánh `docs/mcp-aegis-jira-confluence` (tách từ `ci`). KHÔNG commit trong stage.

## CONTEXT
- Đường gọi có sẵn: `mcp_client_hub.call_tool` → `_dial` nhánh `transport='aegis'` (spec `mcp-aegis-inside`); seed server qua pack (`workforce_seed/writers.py`, `_aegis_base_url`); hợp đồng tool từ `tools/mcp_mock/fixtures/<server>.json` (`workforce_seed/pack_tools.py`).
- aegis CI (probe 2026-10-26): 5 server `jira` · `confluence` · `jira-write` · `jira-admin` · `confluence-admin`; không annotation, không outputSchema, kết quả JSON trong text; thiếu PAT ⇒ 403 `client_pat_missing: x-jira-token` (cả `tools/list`). Định nghĩa tool (input schema + `responseTemplate`) đọc từ Nacos — tóm tắt ở §Design spec.
- Test PG: `source tmp/test-env.sh` (container `agentos-test-pg`, 127.0.0.1:5435) rồi `.venv/bin/python -m pytest <file> -n 0`. **Chỉ chạy test của module đổi**, không chạy cả `services`.
- Kind: context `kind-agentos`, ns `agentos`, ingress `https://agentos.test:8443`, `./scripts/deploy-fast.sh api worker`.

## QUYẾT ĐỊNH (OQ đã chốt)
- OQ-2: PAT theo từng người (BYOT). Đọc + bình luận = người chạy; cấp quyền sau duyệt = người duyệt. Thiếu PAT ⇒ chờ (awaiting_login); 403 ⇒ dừng có lý do. Không bao giờ dùng PAT người khác.
- OQ-4: Jira cấp theo **vai trò project** (`jira_add_user_to_project_role`; id vai trò tra bằng `jira_list_project_roles`). `jira_add_user_to_group` không vào `allow_tools`.
- OQ-5: một kết nối mỗi hệ thống (1 PAT Jira cho 3 server Jira, 1 PAT Confluence cho 2 server Confluence).
- OQ-7: R-9 hoãn (ghi sổ nợ khi commit).
- `jira_get_project_role` KHÔNG vào `allow_tools` (liệt kê mọi người ⇒ trái tối thiểu hoá NĐ 13).

## CONSTRAINTS
rules §0 (generic, không per-case), §3.2 (không tên use case trong code production), §4, §5 (PG-only, migration idempotent),
§6 (size budget, config tập trung, không bare except), §9 (không PAT/token trong log, input/output activity, Temporal history),
§13 (đọc trước khi viết, không bịa symbol, phạm vi tối thiểu). Server `jira-confluence` cũ giữ nguyên hành vi.

## STAGES (DAG)

### Stage 1 — song song (không trùng file)
| Agent | Deliverables | FILES TO WRITE | Khuôn |
|---|---|---|---|
| A | T-1 (R-2, R-7) | `tools/mcp_mock/fixtures/{jira,confluence,jira-write,jira-admin,confluence-admin}.json` (mới) · `tools/mcp_mock/server.py` · `infra/kind/mcp-mocks.yaml` · `services/tests/test_mcp_mock_contract.py` | `lc-inside-service.json` (wire aegis), `jira-confluence.json` (`credential_headers`) |
| B | T-4b (R-11, R-12) | `services/runtime/tools/mcp_client_hub.py` · `services/runtime/tools/mcp_credentials*.py` · `services/runtime/tools/mcp_schema_ddl.py` (nếu cần cột) · `services/runtime/workforce_seed/{writers,pack_v2}.py` (nếu cần khai hệ thống) · route + trang Kết nối của tôi (`services/api/…`, `services/ui-v2/src/…`) · test cạnh test hiện có | BYOT `v3-teach-byot` O-5 (`mcp_user_token.py`, `awaiting_login`), `mcp_credentials_call.resolve_owner_identity` |
- Exit gate: pytest các file test đã đổi/thêm xanh (`-n 0`); `python -m tools.mcp_mock.server --selftest` OK; ruff + `scripts/lint-guardrails.sh --staged`-tương đương sạch trên file đổi; ui-v2 `npm run test` (file đổi) + `npm run check:ts` nếu đụng FE.
- Handoff: `docs/_handoff/mcp-aegis-jira-confluence-stage-1-done.md`.

### Stage 2 — Reads: stage-1-done
| C | T-2, T-3, T-4 (R-1, R-3, R-4, R-5, R-6) | `services/runtime/workforce_seed/packs/library-atlassian-aegis.json` (mới) · `packs/authoring/ams-w6-access-config-admin.json` → sinh lại `packs/ams-w6-access-config-admin.json` + `packs/drafts/…` · `services/tests/fixtures/workflow_golden/wf_ams_sr_10_1*.jsonl` · `test_s3_w6_pack.py`, `test_s3_w6_golden.py` · tầng generic cho R-5/R-6 (chốt file trong handoff trước khi code) | `library-jira-confluence.json`, generator `scripts/pack_from_template.py` |
- Exit gate: golden SR-10.1 đủ ca (chỉ Confluence · chỉ Jira · cả hai + Tailieu · AMS từ chối · user chưa tồn tại · thiếu PAT · Tailieu chưa sẵn sàng); `scripts/pack_lint.py` sạch; test pack/seed xanh.

### Stage 3 — tài liệu + E2E kind (R-8a, R-10, R-13, R-14)
T-5 docs: hướng dẫn từng bước cho người không rành kỹ thuật (người xin quyền · AMS duyệt · người kiểm thử), VN + EN,
ảnh chụp từ kind · deploy-fast api worker ui-v2 + apply mock · Playwright trên Portal qua ingress đi đúng các bước của
hướng dẫn (đăng ký PAT → chat xin quyền → duyệt → kết quả; vế âm thiếu PAT / thiếu quyền / user mới) · kiểm R-14:
cùng image + pack, đổi `AGENTOS_MCP_AEGIS_BASE_URL` là chạy aegis thật. Handoff stage-3-done.

### Stage 3b — sau Stage 3 (owner duyệt 2026-10-27) — Reads: stage-2-done, stage-3-done
T-9: R-5 (mở rộng an toàn `mcp_gate._enforces`: write guard `X and G` ⇒ được duyệt có guard `G` bảo vệ; `X or G`
vẫn từ chối; duyệt bị bỏ qua ghi audit "bỏ qua") · R-6 (mở rộng cổng kiểm trước khi chạy
`mcp_credentials_resolve.missing_credentials`-pattern với trạng thái `mcp_endpoints` theo môi trường; không cờ mới) ·
R-15 (`group` tuỳ chọn có điều kiện, 6 quy trình lên phiên bản qua generator) · R-16 (sai tên vai trò ⇒ dừng trước duyệt) ·
**OQ-3 thật (probe 2026-10-27):** user không tồn tại ⇒ aegis trả tool error `isError` + text `call failed, status: 404, response: …`
⇒ hub `McpCallError reason=http`. Sửa mock cho giống (bỏ giả định `{}`/`[]`) + chuẩn hoá chung "404 của tool đọc = không tìm thấy"
ở transport aegis (khai trên hợp đồng tool, không theo tên server), rồi R-5 dựa vào đó.
**Username = mã nhân viên dạng số** (vd `12345`, probe 2026-10-27; output thật khớp schema fixture) ⇒ nhãn ô `username`
"Mã nhân viên (tên đăng nhập Jira/Confluence)", mock users/golden dùng mã dạng số cho giống thật.
Exit gate: golden SR-10.1 + 6 quy trình bị ảnh hưởng (hẹp, -n 0) · test gate/readiness đỏ khi gỡ bản sửa ·
chạy lại E2E Portal các ca: user mới, sai vai trò, Tailieu chưa sẵn sàng, chỉ Jira bỏ trống Group.
Handoff: stage-3b-done.

### Stage 4 — Senior review (§8) → scan (§9) → chờ user test + xác nhận rồi mới commit
T-8 smoke CI (R-8b) chờ OQ-1 (client v3 vào use case aegis) + PAT test.

### Stage 5 — CI ready (để owner chỉ cần đưa PAT + dữ liệu test là chạy)
Điều kiện ngoài repo (theo dõi tới khi xong): (1) team aegis thêm client v3 (`agentos-bff`, `agentos-runtime-*`)
vào use case + cấp 5 server Jira/Confluence (checklist aegis §1, OQ-1); (2) owner test kind + xác nhận ⇒ commit ⇒ MR
vào `ci` ⇒ CI deploy (`https://ci-agentos.frt.vn`, realm `ain-dev`); (3) user test trên `ain-dev` có vai trò chạy W6
và vai trò duyệt AMS tạm (`finance.approver`) — kiểm bằng Keycloak admin (chỉ đọc), thiếu thì báo Keycloak admin.
Owner đưa: PAT Jira + PAT Confluence test · 1 ticket, 1 project, 1 space test · 2 tài khoản đích (đã/ chưa đăng nhập).
Chạy: T-0 probe đọc → hướng dẫn kiểm thử mục SR-10.1 trên `https://ci-agentos.frt.vn` → R-8b.

## ORCHESTRATOR
Đọc lại spec mỗi stage · giao stage cho sub-agent · tự verify exit gate bằng lệnh · FAIL ⇒ §13.3 · ghi handoff · stage kế.

## ERROR RECOVERY
Agent trả thiếu ⇒ chạy lại phần thiếu, scope hẹp · hạ tầng chết ⇒ khởi động lại, không mock · Context7 không có ⇒ ghi `unverified`.

## FINAL EXIT
R 100% ✅ (trừ R-9 hoãn, R-8b chờ OQ-1) · golden + E2E kind xanh · review 0 P0–P1 · scan CLEAN · user xác nhận ⇒ commit.
