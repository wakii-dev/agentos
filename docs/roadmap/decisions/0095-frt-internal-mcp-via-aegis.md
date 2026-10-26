# ADR-0095 — Nội bộ FRT gọi MCP qua aegis; agentos-mcp-gateway là cổng thực thi của sản phẩm

**Status:** Accepted
**Date:** 2026-10-26
**Decider:** KhoiPD (B — Builder, CTO), quyết định ngày 2026-10-26, theo uỷ quyền B đã ghi: *"khoipd full quyền cả tổ chức, CTO incharge, đại diện BOD ký hết các yêu cầu"*.
**Approver (A):** KhoiPD (CTO), 2026-10-26, cùng uỷ quyền.
**BMAD Delegation Level:** L3 (biên tích hợp dùng chung toàn công ty). ADR này **chỉ đổi tài liệu và cấu hình**, không đổi code.
**Affected pillars / streams:** Pillar 04 (MCP Client Hub `services/runtime/tools/`, registry `mcp_endpoints`) · Pillar 05 (Helm `infra/helm/agentos-mcp-gateway`) · Pillar 06 (quyền theo tool, mức L, duyệt, audit) · xưởng nhân viên số (onboarding hệ thống thật).
**Related:** ADR-0061 (cổng MCP; vòng 5: Inside qua aegis) · spec `docs/specs/mcp-aegis-inside.html` · spec `docs/specs/mcp-enablement.html` · `docs/integrations/mcp-requirements.xlsx` · `docs/project/factory-onboarding-plan.html` · checklist `docs/integrations/aegis-platform-checklist.md`.
**Supersedes (một phần):** ADR-0061 vòng 4–5 ở điểm "mọi hệ thống công ty khác vẫn đi agentgateway tới thẳng hệ thống". Phần còn lại của ADR-0061 (agentgateway là cổng của AgentOS, chia quản trị) vẫn giữ.

---

## Context

- **aegis** là AI gateway chung của FRT do team nền tảng vận hành (repo `https://git2.fptshop.com.vn/frt-public-projects/ecc-public/aegis`). Nó có MCP gateway (Higress, định nghĩa tool trên Nacos, sinh MCP từ REST qua `kong-routes`), lối ra tool qua Kong AI, authz theo use case, token exchange, kill-switch và duyệt 4 mắt. Hiện aegis **chỉ chạy ở CI** (`ci-aegis.frt.local`, realm `ain-dev`); UAT và PROD chưa có cụm. Nguồn: phân tích ngày 2026-10-26 (`tmp/aegis-integration/aegis-integration-analysis.md`, `aegis-integration-review.md`, không commit).
- AgentOS đã có **`agentos-mcp-gateway`** (agentgateway v1.6.0, Helm `infra/helm/agentos-mcp-gateway`) cùng MCP Client Hub (`services/runtime/tools/mcp_client_hub.py`). Hai thành phần này giữ quyền theo tool, mức ủy quyền L0–L5, duyệt người gắn `plan_hash`, chiến lược token theo lượt dùng (`skill_owner_secret`, BYOT) và audit theo lượt chạy.
- Đã có sẵn hai thứ để chọn đích theo cấu hình: registry endpoint theo môi trường `mcp_endpoints` (`services/runtime/tools/mcp_endpoints.py`, nạp từ workbook bằng `scripts/import_mcp_endpoints.py`), và transport `aegis` theo từng server (`mcp_servers.transport = 'aegis'`, `_dial` trong `mcp_client_hub.py`; spec `mcp-aegis-inside`).
- Xưởng nhân viên số (onboarding từ 2026-10-28) cần nối ~33 hệ thống nội bộ. Workbook `mcp-requirements` đang xin từng team một "MCP endpoint riêng". Hỏi như vậy sẽ mở N đường tới N hệ thống, song song với đường mà team nền tảng đang xây cho cả tổ chức.

## Decision

1. **Ở FRT, mọi lời gọi MCP tới một hệ thống nội bộ MUST đi qua aegis.** AgentOS MUST NOT gọi thẳng hệ thống nội bộ. Hệ thống chưa có trên aegis thì **chủ hệ thống** đăng ký nó lên aegis theo quy trình aegis: MR vào `kong-routes` (REST → MCP), hoặc MCP server đăng ký trên Nacos. Tới khi hệ thống có trên aegis, các workflow dùng nó chạy trên **mock**.
2. **AgentOS GIỮ `agentos-mcp-gateway` làm cổng thực thi của sản phẩm.** Trong ADR này, "agentos-mcp-gateway" gồm release Helm `agentos-mcp-gateway` và MCP Client Hub. Nó sở hữu:
   - quyền theo từng tool;
   - mức ủy quyền L0–L5 và duyệt người;
   - BYOT / token của owner cho lượt chạy không người;
   - cổng sẵn sàng (readiness gate);
   - audit theo lượt chạy / theo nhân viên số;
   - thu hồi credential.
3. **Upstream của cổng là dữ liệu cấu hình.**
   - **Ở FRT:** mọi đích nội bộ = URL aegis theo môi trường (`ci` / `uat` / `prod`), khai trong registry `mcp_endpoints` có sẵn, đi bằng transport `aegis` có sẵn.
   - **Ở công ty khác:** đích trỏ vào MCP server của họ hoặc gateway của họ.
   - **Không đổi code.** Chỉ đổi cấu hình. AgentOS vẫn tự đủ và mang đi nơi khác được.
4. **Code MCP server Jira/Confluence** (`connectors/agentos-mcps-template/servers/jira-confluence`) **ở lại trong repo** với hai vai trò: (a) hợp đồng tham chiếu khi onboard Jira lên aegis; (b) bộ công cụ cho công ty không có gateway như aegis. **Ở FRT, AgentOS KHÔNG tự deploy server này.** Jira được chủ Jira hoặc team nền tảng đăng ký lên aegis. "Việc 6" của DevOps (deploy server Jira trên CI) được thay bằng việc đó.
5. **SaaS bên ngoài** (Facebook / TikTok / Zalo) vẫn là track riêng `mcp-external-gateway`. Track đó **không bị ảnh hưởng** bởi quyết định này, vì aegis không có đường ra Internet tới các hãng và không giữ token OAuth của họ.

## Phân chia trách nhiệm

| Mảng | aegis (team nền tảng) | agentos-mcp-gateway (AgentOS) |
|---|---|---|
| Đường tới hệ thống nội bộ | Cửa duy nhất: Higress → MCP (Nacos) → Kong AI → API | Không gọi thẳng; upstream = URL aegis trong `mcp_endpoints` |
| Định nghĩa tool | `kong-routes/apis/<api>/tools.yaml` hoặc MCP server trên Nacos; chủ API + security duyệt | Catalog `mcp_servers` / `mcp_server_tools`: nhãn đọc/ghi, mức L, fail-closed |
| Quyền | Use case → MCP server (quyền thô ở biên tổ chức) | Quyền theo tool, theo người, theo tenant, theo nhân viên số |
| Duyệt | Duyệt *cấp quyền* (ai được dùng server nào), 4 mắt | Duyệt *từng lời gọi ghi* (HITL, L3+, `plan_hash`) |
| Danh tính / token | Token exchange, cầu nối SSO cũ (lc-sso) | BYOT, token owner cho lượt chạy không người, thu hồi credential |
| Dừng khẩn | Kill-switch tổ chức (theo use case; theo tool khi có) | Dừng theo nhân viên số / tenant; cổng sẵn sàng |
| Audit | Log quyết định authz/guard kèm phiên bản chính sách | Audit theo lượt chạy / nhân viên số; gửi `X-AgentOS-Acting-As` + mã lượt chạy |
| Môi trường | Cụm + URL cho CI / UAT / PROD | Một dòng `mcp_endpoints` cho mỗi (hệ thống, môi trường) |

## Tính di động (portability)

- Thay aegis bằng thứ khác chỉ là **đổi dữ liệu**: `base_url` của từng (hệ thống, môi trường) trong `mcp_endpoints`, và transport của server. Không có tên aegis nào trong logic quyền, mức L hay duyệt.
- Công ty không có AI gateway dùng server mẫu trong `connectors/agentos-mcps-template/servers/` (Jira/Confluence, example-hr) sau `agentos-mcp-gateway`.
- Hợp đồng tool (`tools/mcp_mock/fixtures/<server>.json`) là một nguồn duy nhất cho mock, cho yêu cầu gửi chủ hệ thống và cho onboarding lên aegis.

## Consequences

### Positive
- Một đường tới mỗi hệ thống nội bộ cho cả tổ chức. Không có 33 endpoint riêng mà AgentOS phải giữ.
- Bảo mật hai lớp: aegis kiểm token và chỉ mở operation đã duyệt; AgentOS giữ quyền mịn, mức L và HITL. Không bỏ lớp nào, nên không hạ điểm CASAN (Security, Governance).
- AgentOS không phụ thuộc aegis về logic. Công ty khác chỉ cần đổi cấu hình.
- Yêu cầu gửi chủ hệ thống rõ hơn: "đăng ký lên aegis, rồi đưa URL aegis cho ci / uat / prod".

### Negative
- **Phụ thuộc lịch của team nền tảng.** aegis mới có CI; UAT / PROD chưa có cụm. Workflow không lên được UAT / PROD trước khi aegis có môi trường đó.
- **Run không người chưa chạy được qua aegis.** Tool `auth: lc-sso-user` chỉ chạy với token của người đăng nhập. Nhân viên số chạy theo lịch / handoff cần một chế độ token dịch vụ hoặc exchange token owner (xem checklist).
- **Client v3 chưa có trong use case.** `UC-AO-001` hiện gắn client v2 `agentops-web`; client v3 (`agentos-bff`, `agentos-runtime-fptshop`, `agentos-runtime-long_chau`) phải được đăng ký.
- **Hiện trạng code (đã kiểm 2026-10-26):** server `transport='aegis'` được hub gọi thẳng tới `base_url` của nó (`mcp_client_hub.py::_dial`). Khi đó các kiểm tra theo tool chạy ở hub (`allow_tools`, `mcp_policy`, `mcp_gate`), không ở CEL của agentgateway. `base_url` của server aegis đang được ghi lúc seed từ `AGENTOS_MCP_AEGIS_BASE_URL` (`config_integrations.py`), chưa đi qua `mcp_endpoints`. Cả hai vẫn là cấu hình. Nếu cần hợp nhất hai nguồn URL, đó là việc riêng và phải có spec.
- Thêm một chặng mạng; độ trễ p95 của aegis chưa được đo.
- Rủi ro bus-factor phía aegis (phần lớn commit gần đây do một người).

### Neutral
- `mcp-requirements.xlsx` vẫn giữ các bảng hợp đồng tool, nay là "các tool AgentOS cần mở ra trên aegis". Sheet "Môi trường" giữ nguyên hợp đồng importer; `base_url` = URL aegis.
- Kế hoạch onboarding đổi hạn "hệ thống mới sẵn sàng" thành "hạn đăng ký lên aegis (CI)".
- Long Châu nghỉ phép (`lc-leave`, `lc-leave-request`) đã có trên aegis CI. Các tool Inside mà workflow HR của xưởng cần (vd WF-HR-12 qua server `inside`) **chưa** có trên aegis.

## Điều kiện aegis phải đáp ứng trước khi chở lượt chạy không người của nhân viên số

Chi tiết và cách nghiệm thu: `docs/integrations/aegis-platform-checklist.md`.

1. Client v3 của AgentOS (`agentos-bff`, `agentos-runtime-fptshop`, `agentos-runtime-long_chau`) có trong use case (không dùng chung `UC-AO-001` của v2).
2. Chế độ token cho lượt chạy không người (danh tính dịch vụ hoặc exchange token owner), không chỉ token lc-sso của người đang đăng nhập.
3. Cấp quyền theo tool hoặc nhóm tool (không chỉ cả MCP server).
4. CA và DNS chính thức cho `ci-aegis`.
5. Cụm và URL UAT / PROD.
6. Kill-switch theo tool.
7. Chuyển tiếp `traceparent` (nối audit hai bên).

Trước khi đủ các điều kiện này, workflow có người đăng nhập vẫn chạy được qua aegis CI; workflow không người chạy trên mock.

## Alternatives Considered

| # | Phương án | Quyết định | Lý do |
|---|---|---|---|
| A1 | **Độc lập:** AgentOS gọi thẳng từng hệ thống qua `agentos-mcp-gateway`, xin mỗi team một endpoint | Bác | Mở một đường thứ hai song song với cửa chung của tổ chức. N hệ thống × 3 môi trường endpoint phải giữ. Mỗi team phải tự lo kiểm token và duyệt security cho AgentOS. Trái hướng "một cửa" của chuẩn AI Harness FRT |
| A2 | **Hợp nhất:** bỏ `agentos-mcp-gateway`, dùng aegis làm gateway duy nhất | Bác | aegis chỉ có quyền theo MCP server, không có mức L, không duyệt từng lời gọi ghi, không có token theo lượt dùng hay thu hồi credential theo nhân viên số. Mất các thứ đó là hạ Governance. AgentOS sẽ không mang sang công ty khác được. aegis mới có CI |
| A3 | **Phân lớp (chọn):** aegis là cửa tới hệ thống nội bộ; `agentos-mcp-gateway` là cổng thực thi của sản phẩm, upstream là dữ liệu | **Chọn** | Giữ cả hai lớp phòng thủ, mỗi bên giữ phần của mình. Không đổi code, chỉ đổi cấu hình. AgentOS vẫn tự đủ và di động |

## Implementation Tasks (tài liệu + cấu hình, không code)

- `docs/integrations/_tools/mcp_requirements_content.json` + `build_mcp_requirements.py`: lời yêu cầu "đăng ký lên aegis, rồi đưa URL aegis cho ci / uat / prod"; regenerate `mcp-requirements.{xlsx,html}`.
- `docs/integrations/aegis-platform-checklist.md`: checklist cho team nền tảng.
- `docs/project/_tools/factory_onboarding/*`: cột "Đã có trên aegis?", hạn đăng ký lên aegis, điều kiện Jira lên aegis; rebuild.
- `docs/devops-deployment/ci-factory-deploy-steps.md`: ghi chú mock tới khi hệ thống lên aegis.
- `docs/project/tracker.md`: nhật ký, mục 0a.1, backlog điều kiện aegis.
- Cấu hình (khi aegis có URL từng hệ thống): nạp `mcp_endpoints` qua `scripts/import_mcp_endpoints.py`; server đặt `transport='aegis'`.

## References

- ADR-0061 `docs/roadmap/decisions/0061-mcp-integration-gateway-company-systems.md` (vòng 4–5).
- Spec `docs/specs/mcp-aegis-inside.html` (transport aegis, R-1…R-10).
- Code: `services/runtime/tools/mcp_client_hub.py` (`_dial`), `services/runtime/tools/mcp_endpoints.py`, `scripts/import_mcp_endpoints.py`, `infra/helm/agentos-mcp-gateway/`.
- Server tham chiếu: `connectors/agentos-mcps-template/servers/jira-confluence`.
- aegis: `https://git2.fptshop.com.vn/frt-public-projects/ecc-public/aegis` (`kong-routes/`, `docs/adr/`).
