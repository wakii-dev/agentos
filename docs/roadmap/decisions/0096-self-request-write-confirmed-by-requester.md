# ADR-0096 — Lệnh ghi "yêu cầu cho chính mình" do chính người gửi xác nhận (L2), không cần người duyệt thứ hai trong AgentOS

**Status:** Accepted
**Date:** 2026-10-26
**Decider:** B (Builder) — quyết định OQ-1 của spec `docs/specs/leave-request-aegis.html`, 2026-10-26
**BMAD Delegation Level:** L3 (đổi mức ủy quyền của một tool ghi vào hệ thống công ty)
**Affected pillars / streams:** Pillar 04 (MCP Client Hub, `ai/mcp_chat_plan.py`) · Pillar 06 (mức L, duyệt, audit)
**Related:** ADR-0053 (5 bước HITL) · ADR-0095 (MCP nội bộ qua aegis) · TD-0465 (người tạo run không được tự duyệt) · spec `mcp-aegis-inside` R-6 · spec `mcp-enablement` R-5

---

## Context

`createLeaveRequest` (server `lc-inside-service`, qua aegis) được seed ở **L3**, nên `mcp_gate` đòi một bước `approval` đứng trước nó. Từ chat, `ai/mcp_chat_plan.tool_graph` luôn chèn bước duyệt trước mọi lệnh ghi. Người tạo run lại không được tự duyệt (`services/api/routes_approvals._assert_not_initiator`, TD-0465). Kết quả: nhân viên tự xin nghỉ phép thì phải chờ một người khác duyệt trong AgentOS. Sau đó Inside còn đưa đơn qua luồng duyệt của chính nó, tức là duyệt hai lần cho một *yêu cầu* chưa có hiệu lực gì.

Luật chung đã có sẵn chỗ cho trường hợp này: `mcp_policy.assert_approval_ancestor` chỉ đòi bước duyệt khi mức hiệu lực ≥ L3, và `effective_level` giữ nguyên mức đã khai của một lệnh ghi **không destructive**.

## Decision

- Một tool ghi MAY được khai **L2, không destructive** khi thoả cả ba điều kiện: (a) nó chỉ tạo một *yêu cầu* của chính người gửi, (b) nó chạy bằng **token của chính người đó** (`token_strategy=user`), nên hệ thống đích áp quyền cho đúng người, (c) hệ thống đích có luồng duyệt riêng trước khi yêu cầu có hiệu lực. `createLeaveRequest` là trường hợp đầu tiên. Nhãn này đặt bằng dữ liệu (seed/override có lý do), không phải code theo use case.
- Với tool như vậy, HITL là **xác nhận `plan_hash` của chính người gửi** (`ai/chat_confirm.py`: một lần, đúng người, TTL 15 phút). Lệnh ghi L2 MUST vẫn đi qua thẻ xác nhận, không bao giờ tự chạy.
- `tool_graph` MUST chèn bước `approval` theo đúng luật của `mcp_gate` (`mcp_policy.requires_approval(level)`), dùng mức đã resolve của tenant, không dùng một luật thứ hai.
- Tool ghi destructive, hoặc tool ghi tác động tới người khác, vẫn ≥ L3 và cần người duyệt thứ hai (không đổi).

## Consequences

### Positive
- Nhân viên tự nộp đơn ngay trong chat. Duyệt nghiệp vụ nằm đúng một chỗ (hệ thống đích).
- Một luật duy nhất về việc khi nào cần bước duyệt, cho cả chat lẫn workflow.

### Negative / residual risk
- Nếu nhãn L2 bị gán nhầm cho một tool có hiệu lực ngay thì lệnh ghi chạy chỉ với xác nhận của người gửi. Giảm thiểu: tool thiếu annotation mặc định write/L3 (fail-closed), hạ mức phải qua seed/override có lý do, mọi lần gọi được audit (`ai_invocations`, run steps).
- Token của người dùng hết hạn khi xác nhận để quá lâu ⇒ lỗi `auth` (OQ-2 của spec `mcp-aegis-inside`).

## Alternatives Considered

| # | Alternative | Why rejected |
|---|---|---|
| A | Giữ L3, người có `approvals.decide` duyệt | Duyệt hai lần; đơn nằm chờ một người không liên quan |
| C | Giữ L3, quản lý trực tiếp duyệt trong AgentOS | Trùng với luồng duyệt của Inside |
