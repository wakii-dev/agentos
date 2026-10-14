# ADR-0053 — Hành động qua chat (MCP): LLM chỉ điền form typed; code validate; người dùng xác nhận; rồi mới gọi tool

**Status:** Proposed — Phase 2 (chờ OQ-7: hệ thống ticket + cách xác thực)
**Date:** 2026-10-07
**Decider:** KhoiPD (B — Builder)
**Author (M — Maker):** agent (Kiro)
**Approver (A):** ⬜ chờ
**BMAD Delegation Level:** **L3** (agent ghi vào hệ thống ngoài thay người dùng)
**Affected pillars / streams:** Pillar 04 — Harness components **Tool**, **Governance**, **Validation**, **Security**
**Related plan(s):** `docs/specs/kb-policy-chatbot.html` (R-21, D-15) · sơ đồ luồng "Xin nghỉ phép (P2)"

---

## Context

Bước tiếp theo sau hỏi đáp: nhân viên nói "cho tôi xin nghỉ phép 2 ngày tuần sau" và hệ thống tự tạo ticket. Đây là thao tác **ghi** thay người dùng vào hệ thống FRT. Nếu để LLM tự quyết và gọi tool, một lỗi sinh chữ (sai ngày, sai loại phép, sai người) thành ticket sai.

Đã có: `ToolRegistry` với descriptor MCP + `risk_level` + `delegation_level` (ADR-0022); `gateway` hỗ trợ forced tool call; `routes_mcp.py` mới có `tools/list` (chưa có `tools/call`); MCP Python SDK 2.3.0 có Streamable HTTP, elicitation (hỏi người dùng giữa chừng), OAuth resource-server.

## Decision

Mọi action tool ghi MUST theo đúng 5 bước:

1. **Intent** — T0 router (ADR-0048) xác định `action:<name>`; decision model (ADR-0049) có thể kiểm thêm.
2. **Điền form typed** — LLM điền schema JSON cố định của action (forced tool qua `gateway`). LLM không được tự gọi tool ghi.
3. **Validate deterministic** — code kiểm: kiểu/miền giá trị, ngày hợp lệ, quy tắc nghiệp vụ từ **hệ thống đích** (số phép còn lại, người duyệt), không từ LLM. Thiếu thông tin ⇒ hỏi lại (elicitation), không đoán.
4. **Xem trước + xác nhận** — người dùng thấy bản xem trước đầy đủ và bấm xác nhận (HITL). Không xác nhận ⇒ không gọi.
5. **Thực thi** — `tools/call` qua `ToolRegistry`: descriptor `delegation_level ≥ L3`, `risk_level ≥ medium`; idempotency key cho mỗi bản xác nhận; danh tính người yêu cầu từ token Keycloak (ADR-0052), không từ text chat; audit đầy đủ (ai, khi nào, payload đã redact, kết quả).

Bổ sung:
- Output từ hệ thống ngoài là dữ liệu không tin cậy — redact + injection-defend trước khi đưa lại LLM.
- Credential ở vault/Secret; không trong prompt, không trong log.
- `routes_mcp.py` mở rộng `tools/call`; đánh giá chuyển sang MCP Python SDK chính thức trong spec Phase 2 (`mcp-action-tools`).

## Consequences

### Positive
- Sai sót của LLM không thể trở thành giao dịch sai: chặn ở validate hoặc ở bước xác nhận.
- Một mẫu dùng lại cho mọi hệ thống FRT (nghỉ phép, đặt phòng, hoàn ứng…), đúng nguyên tắc fix ở tầng generic.

### Negative
- Thêm một bước bấm xác nhận cho người dùng.
- Mỗi action cần schema + validator riêng dựa trên API hệ thống đích.

### Neutral
- Action chỉ-đọc (tra số phép còn lại) có thể L0–L1, không cần xác nhận.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Agent tự do gọi tool (ReAct) | LLM quyết định ghi — vi phạm Governance, không kiểm soát được |
| A2 | Chỉ dựa xác nhận người dùng, không validate | Người dùng hay bấm xác nhận mà không đọc kỹ; lỗi nghiệp vụ phải chặn bằng code |
| A3 | RPA (browser recording) thay API | Chỉ dùng khi hệ thống không có API; vẫn áp nguyên 5 bước |

## Implementation Tasks (Phase 2 — spec riêng)

- `services/api/routes_mcp.py` — `tools/call` (hoặc thay bằng MCP SDK).
- `services/runtime/tools/registry.py` — action descriptor L3 + idempotency.
- `services/runtime/ai/kb_action.py` (mới) — form filling qua gateway + validator + preview.
- `services/ui-v2` — thẻ xem trước + nút xác nhận trong chat.
- Tests: LLM mock điền sai ngày ⇒ validate chặn; không xác nhận ⇒ không gọi; gọi lại cùng idempotency key ⇒ không tạo ticket trùng.

## Responsible AI Checklist

Bắt buộc hoàn tất `docs/governance/responsible-ai-checklist.md` (L3) trước khi merge code Phase 2.

## References

- Related ADRs: ADR-0010 (delegation L0–L5), ADR-0022 (MCP tool protocol), ADR-0048, ADR-0049, ADR-0052
- MCP Python SDK docs (Context7 `/websites/py_sdk_modelcontextprotocol_io`): Streamable HTTP, elicitation, authorization
- Spec: `docs/specs/kb-policy-chatbot.html`
