# ADR-0062 — A2A: ADOPT `a2a-sdk` 1.x làm biên agent↔agent; card ký JWS; task A2A = run Temporal; registry card tự xây

**Status:** Proposed — chờ B duyệt cùng `approve spec v3-digital-workforce`
**Date:** 2026-10-14 (vòng 3)
**Decider:** KhoiPD (B — Builder, CTO)
**Author (M):** agent (Claude Code) · nghiên cứu bởi sub-agent (verified PyPI/npm/spec 2026-10-14)
**Approver (A):** **KhoiPD (CTO)** — ⬜ chờ ký **Responsible AI Checklist** (`docs/governance/responsible-ai-checklist.md`) + **DPIA HO** trước merge; miễn RAI phải ghi trong một ADR riêng (rules §11).
**BMAD Delegation Level:** **L3** (mở bề mặt giao việc cho agent ngoài; hiệu ứng ghi vẫn qua HITL)
**Affected pillars / streams:** Pillar 04 (API `routes_a2a.py`, `runtime/a2a/`, `activities/a2a_delegate.py`) · Pillar 05 (Kong route `/a2a`) · Pillar 06 (policy chain/budget, audit)
**Related plan(s):** spec `v3-digital-workforce.html` R-18, R-19, T-19, T-23 · kiến trúc §11 (D11) · **ADR-0069** (deployment mới, API không tiền tố version)
**Reuse strategy:** **ADOPT** `a2a-sdk` (Python, Apache-2.0) cho giao thức; **LEARN** gateway (agentgateway OSS / Kong `ai-a2a-proxy` Enterprise); **BUILD** registry card nội bộ tối thiểu (chưa có chuẩn).

---

## Context

Nhân viên số (ADR-0058) là chủ thể có danh tính, nên cần giao thức agent↔agent chuẩn để (1) An Soát nhờ An Nhân trong cùng tenant, (2) agent ngoài (RAI, Kiro, nền tảng FPT khác) giao việc cho AgentOS, (3) AgentOS gọi agent của hệ thống khác. MCP chỉ phủ agent↔tool (ADR-0053).

Đã kiểm 2026-10-14: A2A spec **1.0.0** (Linux Foundation → Agentic AI Foundation, cùng nhà với MCP), 3 binding JSON-RPC / gRPC / REST, `securitySchemes` có OpenIdConnect/OAuth2 (khớp Keycloak), **Agent Card ký JWS**, khám phá tại `/.well-known/agent-card.json`, multi-tenant qua field `tenant`. SDK Python `a2a-sdk` **1.2.2** (2026-10-05, Apache-2.0; 1.2.0 thêm REST `application/a2a+json`, cache header card, **multi-replica cluster mode**), JS `@a2a-js/sdk` 1.3.0. Chưa có registry chuẩn (LF roadmap "consolidation" tương lai); gateway A2A còn trẻ: Kong `ai-a2a-proxy` (Enterprise), Solo agentgateway (OSS). Nghiên cứu bảo mật (A2ABreak) cảnh báo giả mạo card và task-injection.

## Decision

1. Biên A2A của AgentOS MUST dùng `a2a-sdk>=1.2,<2` (Starlette app mount trong FastAPI tại `/a2a`, binding JSON-RPC + REST), không viết giao thức tay; chỉ nhận phiên bản 1.x (không tương thích 0.3 ngoài lớp compat của SDK).
2. **Task A2A = một run Temporal** (`initiator = agent:<id>` nội bộ hoặc `external-agent:<card-id>` — cột thật là `initiator`, `services/runtime/migrations/base_schema.py:44`); trạng thái task ánh xạ 1-1 trạng thái run và **dẫn từ nguồn bền `set_run_status`**, không subscribe SSE trong pod API; artifact = artifact S3/MinIO qua presigned URL; `input-required` = bước duyệt/elicitation. Không executor thứ hai (AD-01).
3. **Agent Card**: mỗi Nhân viên số dùng chung có card riêng sinh từ `agents` + `workflows` + catalog kỹ năng; card tổng AgentOS tại `/.well-known/agent-card.json`; mọi card MUST ký JWS bằng khoá server; `securitySchemes` = OpenIdConnect Keycloak; card ngoài chỉ được gọi khi nằm trong **allowlist registry** (bảng `a2a_agent_cards`, mới) và chữ ký hợp lệ.
4. **Danh tính và quyền**: caller là principal Keycloak thật (service principal với claim `agent_id` đã có trong `services/api/auth.py`, hoặc token người ủy quyền). Callee áp cấp L của chính nó; hiệu ứng ghi vẫn qua 5 bước ADR-0053; người duyệt là người thật. `delegation_chain[]` + `trace_id` OTel bắt buộc; độ sâu và budget là policy; chain lặp bị từ chối.
5. **Tenant đóng mặc định**: A2A liên pháp nhân (FPTShop ↔ Long Châu) chỉ khi có hợp đồng allowlist tường minh + data minimization (OQ-16).
6. **Ra ngoài** qua một cổng `tools/http_gateway.py` (SSRF guard, vault, timeout, retry jitter, metric); kết quả từ agent ngoài là dữ liệu không tin → redact + validate schema.
7. Gateway/registry: **không** mua/đặt gateway A2A trong v3; theo dõi agentgateway (OSS) và Kong Enterprise; registry nội bộ tối thiểu do AgentOS sở hữu.

## Cập nhật quyết định (B, 2026-10-14 — vòng 2 + vòng 3)

**Vòng 2 — OQ-16 (tenant HO):** thêm tenant thứ ba `ho` (Head Office, BOD dùng chung). Tường FPTShop ↔ Long Châu vẫn đóng; **HO được đọc/tổng hợp hai tenant theo policy tường minh** (policy-as-data, scope phòng ban/quy trình), mọi truy cập cross-tenant có audit; nhân viên số của HO MAY giao việc A2A cho nhân viên số của hai tenant (card trong allowlist, chain ghi tenant nguồn/đích). Không cần hợp đồng allowlist giữa hai pháp nhân trong v3. Spec R-19, T-23.

**Vòng 3 — HO chỉ đọc, và 5 điểm sửa sự thật:**

1. **Tenant HO là CHỈ ĐỌC / tổng hợp.** `admin` của tenant `ho` = **KhoiPD**. Mọi ghi vẫn phải thuộc tenant nhà (`WITH CHECK` giữ `tenant_id` home); gộp tenant `frt` → `ho`.
2. **Đọc chéo live chỉ được bật SAU khi RLS enforce thật.** Sự thật đã verify: repo **không có** `FORCE ROW LEVEL SECURITY` (grep = **0**) và app kết nối bằng chính owner của bảng ⇒ RLS **không** chặn owner; `services/runtime/knowledge/rls.py::set_tenant_scope` **không bao giờ raise** ("Never raises — RLS is additive defense-in-depth, not the primary guard") ⇒ RLS hôm nay **không phải lưới thứ hai**. Tới khi enforce thật (role không-owner + `FORCE RLS` + test âm tính), HO **chỉ** dùng đường **export/aggregate** có audit, không đọc chéo live.
3. **Trạng thái task A2A dẫn từ nguồn BỀN, không từ SSE.** Không được để executor subscribe SSE trong pod API để theo dõi run (pod API có thể 1 replica ⇒ mất trạng thái khi restart); task state ánh xạ từ **`set_run_status`** (nguồn bền) — board review §8 dòng 29.
4. **Ranh giới activity vs workflow khi ủy quyền** (board review §8 dòng 30): **activity** `a2a_delegate` chỉ **kiểm policy / chain / budget + `create_run`**; **code workflow** mới được `start_child_workflow`; budget thời gian = `execution_timeout` của child, không tự đếm tay.
5. **Tên cột/bảng đúng** (board review §8 dòng 32, 39): người khởi tạo run là **`initiator`** (`services/runtime/migrations/base_schema.py:44`), **không** `requested_by`; bảng audit lời gọi model là **`ai_invocations`**, không `agent_invocations` (deployment mới: `worker_invocations`, ADR-0058). `a2a_tasks.push_config` lưu **TEXT ciphertext + `kid`** (không JSONB chứa ciphertext); `cross_tenant_access_log` dùng **`created_at`** để chạy chung helper housekeeping.
6. **Retention/partition** (board review §8 dòng 40): `cross_tenant_access_log` (và các bảng ghi nhiều khác) MUST **partition theo tháng + DETACH**, theo khuôn `services/runtime/migrations/domain_period_dataset.py`, cron chung với `services/runtime/memory/maintenance.py`.
7. **Path không tiền tố version** (ADR-0069): `/a2a` và `/.well-known/agent-card.json` ở **gốc origin** (không sau prefix `/api` bị strip).

## Consequences

### Positive
- Chuẩn mở, cùng foundation với MCP; Keycloak khớp trực tiếp; card ký + allowlist chặn lớp lỗi A2ABreak.
- Tái dùng toàn bộ Temporal/HITL/audit; không thêm engine.

### Negative
- `a2a-sdk` kéo `protobuf`, `google-api-core` (nặng); phải pin và theo dõi.
- Registry/discovery tự xây; khi LF ra chuẩn registry phải migrate.
- Thêm bề mặt tấn công: cần test giả mạo card, task-injection, chain-loop (cổng chấp nhận §11).

### Neutral
- `cross_domain/compile.py` (DAG liên phòng tĩnh) giữ nguyên cho quy trình thiết kế sẵn; A2A chỉ cho ủy quyền động.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Tự viết giao thức agent↔agent riêng (REST nội bộ) | Không tương tác với RAI/Kiro/nền tảng FPT khác; lặp lại việc LF đã chuẩn hoá. |
| A2 | Dùng MCP cho cả agent↔agent (agent = tool) | Mất ngữ nghĩa task dài/streaming/input-required; spec MCP 2026-07 chính thức tách tasks thành extension chưa có trong SDK. |
| A3 | Mua Kong Enterprise `ai-a2a-proxy` ngay | Chưa cần ở v3; license Enterprise chưa có; proxy không giữ state task. |
| A4 | Fork `a2a-sdk` để nhúng Temporal | Không cần: SDK cho phép handler tuỳ biến; fork = mất cập nhật monthly. |

## Implementation Tasks

### Backend
- `services/api/routes_a2a.py` (mới) — mount `a2a-sdk` app tại `/a2a`; handler `message:send/stream`, `tasks/*` → Cổng ý định (ADR-0064) → `create_run`/`start_workflow`; trạng thái task đọc từ nguồn bền (`set_run_status`).
- `services/runtime/a2a/cards.py` (mới) — sinh + ký card; migration `a2a_agent_cards` + `a2a_tasks` (`push_config` TEXT ciphertext + `kid`) + `cross_tenant_access_log` (`created_at`, partition tháng theo khuôn `services/runtime/migrations/domain_period_dataset.py`).
- `services/runtime/activities/a2a_delegate.py` (mới) — activity **chỉ** kiểm policy/chain/budget + `create_run`; **`start_child_workflow` nằm trong code workflow**, budget = `execution_timeout`; client ra ngoài qua `services/runtime/tools/http_gateway.py`.
- `services/api/auth.py` — principal ngoài qua gateway; claim `worker_id` (ADR-0058 §5).

### Infra
- Route `/a2a` (Kong/ingress); `/.well-known/agent-card.json` ở **gốc origin** (không sau prefix `/api` bị strip).

### Tests
- `services/tests/test_a2a_contract.py` (mới): 4 ca chấp nhận §11 (vào + input-required; nội bộ 2 run cùng `trace_id`; chain depth; card khác tenant từ chối); test card giả chữ ký; **test HO: principal tenant `ho` ghi ⇒ từ chối, đọc chéo live khi RLS chưa enforce ⇒ từ chối** (đỏ-khi-gỡ).

## References

- Kiến trúc §11 (D11) · spec R-18, R-19 · ADR-0053, 0056, 0057, **0058**, **0069**
- SoT quyết định: `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` §7, §8 · Board review `docs/architecture/v3-digital-workforce-board-review.html` §8 dòng 29, 30, 31, 32, 39, 40
- A2A spec 1.0 (a2a-protocol.org) · a2a-python CHANGELOG · LF press 2026-04-09 · Kong `ai-a2a-proxy` · agentgateway · A2ABreak (arXiv 2609.10871)
