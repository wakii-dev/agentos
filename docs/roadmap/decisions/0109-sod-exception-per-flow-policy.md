# ADR-0109 — Ngoại lệ tách vai (SoD) theo chính sách từng quy trình: "người khởi chạy được tự quyết" (AMS)

**Status:** Accepted — chủ dự án duyệt 2026-11-20 (chọn phương án A rồi chính sách theo quy trình chỉ cho AMS: "làm theo các đề xuất")
**Date:** 2026-11-20
**Decider:** B (Builder). Chủ dự án chọn phương án A (người hỏi tự bấm trong chat) và duyệt cách nới bằng chính sách theo quy trình, ngày 2026-11-20 (GitLab #2364).
**Affected pillars / streams:** Governance (ai quyết phiếu) · Security (tách vai) · Observability (audit)
**Related plan(s):** GitLab #2364, #2201 (K5 chat), TD-0465, ADR-0107, spec `docs/specs/ams-use-case-contract.html` (T-11)

---

## Context

`routes_approvals._assert_not_initiator` (TD-0465) cấm người **khởi tạo** lượt chạy quyết phiếu của chính lượt đó, không ngoại lệ, kể cả admin. Lượt chat do người hỏi khởi tạo (K5, #2201), nên phiếu `s06_chat_confirm` của W1-01 không ai bấm được trong chat: người hỏi bị SoD chặn, phải nhờ AMS khác duyệt trên Portal. Tái hiện: FADS-52365, `run_d846a08d54a44e20`. Với AMS, người xử lý ticket đi từ đầu đến cuối là một người, nên SoD theo từng phiếu không phản ánh vai trò thật.

## Decision

SoD vẫn là mặc định cho mọi phiếu. Thêm **một** ngoại lệ do chính sách của quy trình quyết định, không thêm loại bước hay đường thứ hai:

- **Một nguồn:** cột `initiator_may_decide BOOLEAN NOT NULL DEFAULT FALSE` trên `approval_step_policies` (cùng bảng, cùng khoá tenant × flow × bước, cùng lịch sử supersede với chế độ require / auto / inherit_parent). Chỉ người có `auto_approval.admin` đặt, ở màn Quản trị → Tự duyệt (ô "Cho người khởi chạy tự quyết"); đổi chế độ mà không nói gì về ô này thì giữ giá trị cũ.
- **Một chỗ đọc:** `approval_step_policy.initiator_may_decide(conn, …)`: đúng khi có dòng sống `active`, cờ bật, và bước **không đổi** từ lúc admin lưu (fingerprint). Mọi nghi ngờ ⇒ sai ⇒ SoD như cũ.
- **Chỗ áp:** `routes_approvals._assert_not_initiator` (nên `decide`, `options`, `decide_refusal` và thẻ chat đều đúng, thẻ chat tự bấm được qua đường decide sẵn có); `approval_auto_rules._person_refusal` (người đứng tên tự duyệt là người khởi thì không còn bị `INITIATOR` khi chính sách cho phép); feed chuông của người khởi.
- **Điều kiện giữ nguyên:** người quyết vẫn phải có `approver_role` của bước (cổng role chạy trước SoD); cổng tenant và `refuse_if_run_ended` giữ nguyên; mặc định tắt, không seed.
- **Phạm vi AMS do cấu hình:** admin bật theo từng flow/bước; code không ép theo flow hay UC (cố ý, tránh danh sách theo UC trong code).
- **Role bắt buộc cho người tự quyết:** kể cả `platform.admin` khi là người khởi; người khác quyết thì giữ hành vi cũ (admin miễn role).
- **Phạm vi:** mọi phiếu của bước được bật, kể cả phiếu dẫn tới lệnh ghi (chủ dự án chấp nhận cho AMS: một người xử lý ticket từ đầu đến cuối).
- **Audit:** `admin.approval_self_decision.set` khi đặt hoặc đổi cờ (người đặt, tenant, flow, bước, giá trị) và `approval.self_decided` mỗi lần người khởi quyết (cả quyết tay lẫn tự duyệt thay người khởi), cạnh dòng duyệt thường.
- Việc bật cho flow AMS (W1-01 s06 / s04 …) là cấu hình vận hành sau merge, không đổi pack.

## Consequences

### Positive
- Chat dùng được: người hỏi bấm trong chat bằng đường decide sẵn có; không thêm loại bước, không đổi pack.
- Ngoại lệ có chủ (admin), có phạm vi (một bước × một tenant), có dấu vết, tắt được bằng một cú bấm.

### Negative
- Với bước được bật, không còn tách "người xin ≠ người duyệt", kể cả phiếu có ghi: một người có thể mở yêu cầu rồi tự duyệt lệnh ghi của mình. Chấp nhận có điều kiện cho AMS; vẫn còn vai (`approver_role`), nhật ký và quyền Jira thật của người đó.
- Admin có thể bật nhầm cho bước nhạy cảm: chặn bằng quyền `auto_approval.admin` (chỉ admin nền tảng), mặc định tắt, nhãn cảnh báo trong HDSD và audit.

### Neutral
- Phiếu không được bật, và mọi phiếu của luồng khác, giữ SoD y như trước (có test).

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A | Bỏ SoD chung cho initiator | Mở lại lỗ TD-0465 cho mọi quy trình, admin tự duyệt. |
| B | Loại bước `decided_by: asker` (consent) khai trong pack | Thêm khái niệm thứ hai cạnh chính sách duyệt; chủ dự án chọn chính sách theo quy trình. |
| C | AMS khác duyệt s06 (Pass 3 cũ) | Chat không tự dùng được; người hỏi rời chat chờ người khác. |
| D | Bỏ bước s06 | Mất điểm dừng "chạy tiếp ticket này?" của K5. |

## Rollback

Tắt ô "Cho người khởi chạy tự quyết" ở màn Tự duyệt (hiệu lực ngay, lượt sau về SoD); hoặc gỡ nhánh trong `_assert_not_initiator`. Cột mới mặc định FALSE nên migration không cần gỡ.
