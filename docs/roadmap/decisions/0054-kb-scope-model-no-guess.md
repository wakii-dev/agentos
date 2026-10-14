# ADR-0054 — Mô hình phạm vi KB: áp dụng tách khỏi quyền xem; không bao giờ đoán phạm vi

**Status:** Accepted — B (KhoiPD) duyệt 2026-10-08
**Date:** 2026-10-07
**Decider:** KhoiPD (B — Builder) — chỉ đạo trực tiếp 2026-10-07: "không rõ thì phải hỏi, không đoán"
**Author (M — Maker):** agent (Kiro)
**Approver (A):** KhoiPD · ✅ duyệt 2026-10-08
**BMAD Delegation Level:** **L3** (thay đổi mô hình phân quyền / phạm vi dữ liệu theo tenant)
**Affected pillars / streams:** Pillar 04 — Harness components **Context**, **Security**, **Governance**, **Validation**
**Related plan(s):** `docs/specs/kb-policy-chatbot.html` (R-03, R-17, R-18, R-25, D-16, D-17; OQ-15, OQ-18 đã chốt 2026-10-07)

---

## Context

FRT có nhiều tenant, mỗi tenant có nhiều ngành (business unit — BU): FPTShop gồm ICT, Điện máy; Long Châu gồm Nhà thuốc, Vaccine, Xét nghiệm. Cùng một câu hỏi ("nghỉ phép được mấy ngày?", "quy trình đổi trả?") có thể có đáp án khác nhau theo tenant và theo BU.

Hiện trạng code (đã kiểm 2026-10-07): tenant lấy từ claim `chain` (`fptshop`, `long_chau`) trong `services/api/auth.py`, `tenant_of()` fail-closed. Chưa có khái niệm BU. Từ "domain" trong repo đã dùng cho *domain pack* (`services/domain/*`, `services/sdk/domain_pack`), nên không dùng lại tên này.

Bản nháp ban đầu đề xuất "phạm vi cụ thể hơn thắng" khi nhiều đáp án. B bác bỏ: chọn hộ người dùng giữa các phạm vi là **đoán**, không chấp nhận cho nội dung quy định.

## Decision

### 1. Hai trục, hai bảng
- **Phạm vi áp dụng** (nội dung đúng cho ai): `kb_scope(tenant_id NULL = toàn FRT, business_unit NULL = toàn tenant, label, aliases)` + `kb_applicability(subject_kind ∈ {document, faq, fact}, subject_id, scope_id)`. Nội dung không có phạm vi áp dụng MUST NOT ở trạng thái `ready`/`published`.
- **Quyền xem** (ai được đọc): `kb_document_audience` (ADR-0047), theo group/role Keycloak. Lọc trong SQL, fail-closed.
- Hai trục độc lập: quyền xem rộng không làm nội dung "áp dụng" cho người xem.

### 2. Giao thức xác định phạm vi câu hỏi — không đoán
Phạm vi của câu hỏi là **rõ** chỉ khi có một trong ba căn cứ tường minh (thứ tự xét):
- (0) **lựa chọn của người dùng** trong hội thoại (đã chọn ở lượt trước / chip phạm vi);
- (a) câu hỏi **nêu** tenant/BU — khớp từ điển `kb_scope.aliases`; decision model (ADR-0049) chỉ được dùng để nhận diện *cách gọi khác* của một phạm vi có trong danh mục, không để suy luận phạm vi từ ngữ cảnh;
- (b) **phạm vi từ tài khoản** (amendment B 2026-10-08): token đã xác thực (SSO Inside → Keycloak) mang tenant + bộ phận; khi bộ phận của người hỏi ánh xạ tới **đúng một** BU (`kb_scope.source_department_codes`), BU đó là phạm vi của câu hỏi — đây là dữ kiện danh tính, không phải suy đoán. Tài khoản thuộc nhiều BU, không có bộ phận, hoặc bộ phận chưa ánh xạ ⇒ không dùng được căn cứ này;
- (c) mọi ứng viên trả lời được (FAQ, dữ kiện, chunk trong quyền xem của người hỏi) thuộc **cùng một** phạm vi áp dụng.

Phạm vi từ tài khoản luôn hiển thị trên chip "Áp dụng cho" và người dùng đổi được (hỏi hộ / hỏi ngành khác). Câu hỏi nêu tên ngành khác (a) thắng phạm vi tài khoản (b).

Mọi trường hợp khác:
- ứng viên thuộc **> 1 phạm vi** ⇒ `verdict = needs_scope`, kèm `scope_options` là danh sách đóng (chỉ phạm vi người hỏi được xem). Không trả lời cho tới khi người dùng chọn;
- **cùng phạm vi, khác nội dung** (hai nguồn đang hiệu lực mâu thuẫn) ⇒ `verdict = abstained`, tạo `kb_conflict`, chặn trả lời cho tới khi quản trị xử lý;
- **không có ứng viên trong quyền xem** ⇒ từ chối, không tiết lộ là có nội dung ở phạm vi khác.

Quy tắc bổ sung:
- MUST NOT có quy tắc ưu tiên ngầm (cụ thể hơn thắng, mặc định theo BU khi tài khoản không ánh xạ được đúng một BU).
- **Văn bản mới thay văn bản cũ theo ngày ghi TRONG văn bản** (amendment B 2026-10-08): khi hai văn bản cùng phạm vi cùng nói về một nội dung (cùng mã văn bản gốc / cùng bản ghi nguồn / cùng thuộc tính dữ kiện), bản có **ngày hiệu lực (hoặc ngày ban hành nếu không ghi ngày hiệu lực) trích được từ nội dung** muộn hơn sẽ thay bản cũ. Ngày phải trích được kèm bằng chứng nguyên văn (`verify_span`); **không** dùng ngày tạo/ngày upload của file. Một trong hai bản không có ngày trích được, hoặc hai ngày bằng nhau ⇒ mâu thuẫn ⇒ chặn + `kb_conflict`. Ghi rõ "thay thế {mã văn bản}" trong nội dung vẫn là căn cứ thay thế trực tiếp.
- Lựa chọn phạm vi của người dùng ghi vào hội thoại, hiển thị thường trực, đổi được; mọi câu trả lời kèm nhãn "Áp dụng cho: …".
- Thông tin về người hỏi (tenant, BU, vai trò) lấy từ token đã xác thực, không lấy từ nội dung chat.

### 3. Nguồn tenant/BU của người dùng
Lấy từ **SSO công ty (mã Inside)** — có phân quyền FPTShop / Long Châu và thêm được bộ phận (B 2026-10-07). Keycloak broker + mapper (ADR-0052) đưa tenant vào claim `chain` và mã bộ phận vào token; `kb_scope.source_department_codes` ánh xạ mã bộ phận → BU (quản trị KB cấu hình). Người thuộc nhiều bộ phận vẫn theo giao thức trên; không mặc định BU nào.

### 4. Phạm vi của nội dung
Phạm vi áp dụng của nội dung lấy từ **cấu hình nguồn** (`kb_source.config.default_scope_ids`) — deterministic. Phạm vi trích được từ văn bản (ADR-0055) chỉ dùng để **đối chiếu**: khác cấu hình ⇒ chặn xuất bản, không tự sửa.

## Consequences

### Positive
- Không bao giờ trả quy trình của ngành này cho người hỏi về ngành khác mà người đó không biết.
- Mâu thuẫn trong tài liệu lộ ra thành việc cần xử lý, thay vì bị che bởi một quy tắc ưu tiên.
- Kiểm thử được bằng golden set (100% câu mơ hồ phải ra `needs_scope`).

### Negative
- Thêm một lượt hỏi lại khi câu hỏi chung chung mà đáp án khác nhau giữa các BU.
- Cần duy trì danh mục phạm vi + alias và gắn phạm vi cho mọi nội dung (ingest chặn nếu thiếu).

### Neutral
- Người có quyền xem rộng (HR, kiểm soát) gặp `needs_scope` thường xuyên hơn — đúng ý đồ.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Phạm vi cụ thể hơn thắng | Đoán thay người dùng — B bác bỏ 2026-10-07 |
| A2 | Mặc định theo BU người hỏi | Sai khi hỏi hộ/hỏi ngành khác; vẫn là đoán |
| A3 | Để LLM suy luận phạm vi từ câu hỏi | Non-deterministic; vi phạm harness-first §1.2 |
| A4 | Trả mọi đáp án của các BU cùng lúc | Có thể dùng như một dạng `scope_options` hiển thị tóm tắt, nhưng mặc định là hỏi lại để tránh đọc nhầm |
| A5 | Gộp phạm vi áp dụng vào quyền xem | Hai khái niệm khác nhau; gộp gây trả sai phạm vi cho người có quyền xem rộng |

## Implementation Tasks

- `services/runtime/migrations/knowledge_layer.py` — `kb_scope`, `kb_applicability`, `kb_conflict` (spec T-14, T-17).
- `services/runtime/ai/kb_scope.py` (mới) — scope resolver theo §2; chạy trước intent router.
- `services/api/routes_kb_chat.py` — `verdict=needs_scope`, `scope`, `scope_options`; lưu lựa chọn vào hội thoại.
- `services/ui-v2` — chip chọn phạm vi + nhãn "Áp dụng cho" thường trực.
- Tests: golden mơ hồ (0 lượt tự chọn), mâu thuẫn (100% abstained + conflict), quyền xem chéo BU (không lộ nội dung).

## Responsible AI Checklist

L3 — hoàn tất `docs/governance/responsible-ai-checklist.md` trước khi merge code liên quan.

## References

- Spec: `docs/specs/kb-policy-chatbot.html`
- Related ADRs: ADR-0047, ADR-0048, ADR-0049, ADR-0052, ADR-0055
- Code: `services/api/auth.py` (`Principal`, `tenant_of`)
