# ADR-0098 — Từ điển KB v2: viết tắt 1-1, bộ đồng nghĩa không có từ chuẩn (mỗi từ thuộc tối đa một bộ đang dùng), mục dùng chung chỉ đọc

**Status:** Accepted (B, 2026-10-27, cùng `approve spec kb-doc-faq-lifecycle` v2) · Responsible AI Checklist ký 2026-10-28 (khoipd)
**Date:** 2026-10-27
**Decider:** B (Builder), 2026-10-27, theo yêu cầu v2 của team HR (`Workflow-VanBan-FAQ_v2.html` BR-23, §10.5; ghi chú bàn giao mockup §4.2, tiêu chí nghiệm thu §6 #8–#11). B đồng ý sửa ADR-0078 (spec `kb-doc-faq-lifecycle` OQ-10).
**BMAD Delegation Level:** L3 (đổi luật dữ liệu đồng nghĩa ảnh hưởng mọi câu hỏi đi qua chuẩn hoá truy vấn; bỏ quyền ghi đè của tenant)
**Affected pillars / streams:** Pillar 04 — Harness component **Context** (chuẩn hoá câu hỏi trước 2 tầng trả lời) + **Governance** (HITL cho đề xuất, quyền theo vai)
**Related:** spec `docs/specs/kb-doc-faq-lifecycle.html` R-42…R-47, D-19, T-16, T-21 · ADR-0078 (nhóm đồng nghĩa `group_id`) · ADR-0097 (quyền từ hệ thống định danh)
**Amends:** ADR-0078 — Decision mục 1 (bao đóng nhóm, giữ), mục 3 (union-find, chỉ còn là migration lịch sử), mục 4 (AD-5 ghi đè theo tenant — **bỏ**), cách gộp nhóm khi thêm cặp (tự gộp — **bỏ**).
**Reuse strategy:** **ADOPT** bảng `kb_shorthand`, khoá duy nhất `(coalesce(tenant_id,''), term)`, cột `group_id`, CHECK `kb_shorthand_active_expansion_chk`, `kb_query_norm.py` (đường mở rộng câu hỏi duy nhất), `csv_io` (đường đọc tệp duy nhất) · **EXTEND** `kb_shorthand_store` (ghi cả bộ, luật mục dùng chung, luật trùng bộ), `_kb_shorthand_import` (định dạng v2, chế độ Giữ / Ghi đè) · **AVOID** bảng bộ đồng nghĩa riêng, đường mở rộng câu hỏi thứ hai, mọi đường tự gộp bộ

---

## Context

Từ điển KB hiện có (ADR-0078) lưu mỗi từ một dòng trong `kb_shorthand` (`term`, `expansion`, `kind` = `abbreviation` / `synonym`, `status` = `active` / `proposed` / `rejected`, `source`, `group_id`). Dòng có `tenant_id IS NULL` là từ điển dùng chung (seed).

ADR-0078 có hai luật mà yêu cầu v2 của team HR đi ngược:

- **AD-5 — tenant ghi đè mục dùng chung:** tenant tạo dòng cùng `term` để thay nghĩa seed cho riêng mình. v2 (BR-23): "Mục dùng chung (seed) chỉ đọc, không sửa / bỏ / ghi đè được."
- **Bắc cầu tự động:** đồng nghĩa là bao đóng; thêm một cặp chạm hai nhóm thì hai nhóm tự gộp (union-find). v2: "Mỗi từ chỉ thuộc một bộ đang dùng; trùng thì chặn lưu / chặn duyệt, yêu cầu sửa bộ đang có." Gộp chỉ xảy ra khi người dùng chọn nhập tệp ở chế độ Ghi đè.

v2 còn thêm: viết tắt 1-1, bộ đồng nghĩa khai báo cả bộ 2–10 từ ngang nhau (không có từ chuẩn), Cấp 1 chỉ đề xuất, nhập tệp có xem trước và hai chế độ, gợi ý từ kho bằng AI và tìm từ mới chỉ tạo đề xuất.

Rủi ro mà luật cũ để hở: một cặp sai (do người hoặc do AI) nối âm thầm hai cụm thành một, và mở rộng câu hỏi kéo nhiễu trên cả hai cụm cho mọi nhân viên (ADR-0078 RR-1). Một tenant ghi đè seed làm cùng một từ có hai nghĩa tuỳ tenant mà người quản trị seed không thấy.

## Decision

1. **Viết tắt là quan hệ 1-1.** Một từ viết tắt có tối đa một nghĩa đang dùng trong một tenant. Khoá `(coalesce(tenant_id,''), term)` giữ nguyên nên ràng buộc này là cấu trúc. Thêm nghĩa thứ hai MUST bị từ chối (409 `TERM_EXISTS`); muốn đổi nghĩa thì sửa dòng đang có (có audit) hoặc nhập tệp ở chế độ Ghi đè.

2. **Bộ đồng nghĩa là tập 2–10 từ ngang nhau, không có từ chuẩn.** Bộ là các dòng `kind='synonym'` cùng `group_id`. Mở rộng câu hỏi vẫn là bao đóng của bộ qua `kb_query_norm` (giữ ADR-0078 mục 1). Tạo hoặc sửa bộ MUST ghi **cả bộ trong một transaction**. Bộ dưới 2 hoặc trên 10 từ MUST bị từ chối (422 `SYNONYM_SET_SIZE`).

3. **Mỗi từ thuộc tối đa một bộ đang dùng; trùng thì chặn, không tự gộp.** Tạo, sửa, duyệt hay dùng lại một bộ chứa từ đã thuộc một bộ đang dùng khác MUST trả 409 `SYNONYM_TERM_TAKEN` kèm mã bộ đang giữ từ đó. Không đường ghi nào được tự gộp hai bộ. Luật "thêm cặp chạm hai nhóm thì tự gộp" của ADR-0078 bị bỏ; union-find của ADR-0078 mục 3 chỉ còn là migration lịch sử, không chạy lại.

4. **Mục dùng chung (seed, `tenant_id IS NULL`) chỉ đọc với mọi vai qua API, kể cả Quản trị.** Tenant MUST NOT tạo dòng có `term` trùng một mục dùng chung đang dùng, kể cả khi `term` đó nằm trong một bộ đồng nghĩa dùng chung (409 `SHARED_ENTRY_READONLY`). AD-5 của ADR-0078 bị bỏ. Đổi nghĩa seed = sửa seed qua migration (ops), có review như mọi thay đổi code.

5. **Dọn ghi đè cũ một lần, không xoá.** Migration v2 chuyển các dòng tenant đang ghi đè mục dùng chung đang dùng sang `rejected` (Đã bỏ), ghi chú lý do và audit, in số dòng. Lý do: `kb_reset` không xoá từ điển nên CI vẫn có thể còn các dòng này.

6. **Nhập hàng loạt có hai chế độ, không bao giờ chạm mục dùng chung.**
   - Định dạng dòng: `từ | nghĩa` là viết tắt, `từ ; từ ; từ` là bộ đồng nghĩa. Tệp CSV / XLSX đọc qua `csv_io` (đường đọc duy nhất, rules §6.4).
   - Xem trước từng dòng với kết quả thêm mới / ghi đè – gộp / bỏ qua / lỗi, kèm lý do; chỉ ghi khi người dùng xác nhận.
   - Dòng mới vào **Đề xuất**.
   - **Giữ** (mặc định): dòng trùng nghĩa đang dùng bị bỏ qua.
   - **Ghi đè**: viết tắt đổi nghĩa; bộ đồng nghĩa được gộp thêm từ của dòng nhập, vẫn ≤ 10 từ và không được nối hai bộ đang dùng (dòng như vậy là "lỗi"). Có hiệu lực ngay, ghi nhật ký từng dòng. Đây là **đường gộp duy nhất**, do người chọn.
   - Dòng chạm mục dùng chung luôn là "bỏ qua — mục dùng chung", ở cả hai chế độ.

7. **AI và tìm từ mới chỉ tạo đề xuất (HITL).** Gợi ý đồng nghĩa từ kho (`kb_synonym_mining`) và tìm từ mới từ câu chưa trả lời được MUST chỉ ghi `status='proposed'`; không dòng nào do máy tạo được vào Đang dùng nếu không có người duyệt (Cấp 2 hoặc Quản trị). Giữ posture fail-closed của ADR-0078 mục 7. Quét lại MUST idempotent (so cả bộ, không tạo bản trùng). Bộ gợi ý chạm đúng một bộ đang dùng được ghi thành đề xuất "thêm vào bộ X"; chạm từ hai bộ trở lên thì bỏ và ghi lý do vào kết quả quét. Từ mới chưa có nghĩa không duyệt được (422 `EXPANSION_REQUIRED`; CHECK `kb_shorthand_active_expansion_chk` là lưới cuối).

8. **Quyền theo ma trận v2.** Cấp 1 (`kb.author` ở bất kỳ phòng ban nào) chỉ gửi đề xuất. Cấp 2 (`kb.lead`) và Quản trị thêm (vào thẳng Đang dùng), duyệt, bỏ, sửa, dùng lại mục Đã bỏ, dùng công cụ hàng loạt. Từ điển dùng chung toàn tenant, không theo phòng ban. Cấp đọc từ token theo ADR-0097. Quản trị quản lý từ điển là ngoại lệ có chủ ý của spec D-15 (Quản trị chỉ xem văn bản / FAQ).

9. **Một store, một đường mở rộng.** Mọi lối ghi (form, nhập tệp, gợi ý AI, tìm từ mới) MUST đi qua `kb_shorthand_store`, nơi giữ các luật 1–7. `kb_query_norm` vẫn là đường duy nhất mở rộng câu hỏi; ADR này không đổi cách mở rộng. Mọi thay đổi ghi audit (BR-14).

## Consequences

### Positive
- Cụm đồng nghĩa không còn bị nối âm thầm: muốn gộp phải có người chọn Ghi đè hoặc sửa bộ, và có nhật ký. Đóng RR-1 của ADR-0078 cho đường ghi tay và đường AI.
- Một từ có đúng một nghĩa trong một tenant, và seed có đúng một nghĩa cho mọi tenant. Người đọc nhật ký và người quản trị seed nhìn thấy cùng một sự thật.
- Đề xuất AI và từ mới luôn qua người duyệt, đo được tỷ lệ duyệt / bỏ.

### Negative / residual risk
- Tenant không còn tự đổi được nghĩa seed; phải đề nghị ops sửa seed. Chậm hơn nhưng nhất quán.
- Cấp 2 của **một** phòng ban sửa từ điển dùng chung toàn tenant, ảnh hưởng mọi phòng. v2 chấp nhận; giảm thiểu bằng audit đầy đủ và golden KB chạy lại sau thay đổi lớn.
- Chế độ Ghi đè có hiệu lực ngay; một tệp sai có thể đổi nhiều nghĩa một lúc. Giảm thiểu: xem trước bắt buộc, mặc định là Giữ, nhật ký từng dòng để lần lại.
- Dòng ghi đè cũ bị chuyển Đã bỏ: tenant từng dựa vào nghĩa riêng sẽ dùng nghĩa seed. Migration in số dòng để kiểm tra trước khi deploy CI.

### Neutral
- Khoá `(coalesce(tenant_id,''), term)` và cột `group_id` giữ nguyên; không có bảng mới.
- Bộ có từ trùng mục dùng chung không tạo được ở tenant; muốn mở rộng một bộ dùng chung thì sửa seed.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Giữ AD-5 (tenant ghi đè seed) | Trái BR-23 ("không sửa / bỏ / ghi đè được"); cùng một từ có nghĩa khác nhau theo tenant mà không ai thấy |
| A2 | Giữ tự gộp bộ khi thêm từ chạm hai bộ | Trái BR-23 ("trùng thì chặn"); chính là đường nối cụm âm thầm của ADR-0078 RR-1 |
| A3 | Bảng `kb_synonym_set` + bảng nối từ ↔ bộ | Nguồn sự thật thứ hai cho dữ liệu đã nằm trong `kb_shorthand` (`group_id`); khoá `(tenant, term)` đã bảo đảm "một từ một bộ" |
| A4 | Có "từ chuẩn" trong mỗi bộ | v2 ghi rõ các từ ngang nhau; từ chuẩn tạo một chiều không có trong dữ liệu |
| A5 | Cho AI ghi thẳng vào Đang dùng khi điểm tin cậy cao | Trái luật harness: độ tin cậy đến từ HITL + kiểm deterministic, không từ "AI đúng hơn" (rules §0) |

## Implementation

Spec `kb-doc-faq-lifecycle` v2: T-13 (migration: dọn ghi đè cũ), T-16 (`kb_shorthand_store`, `routes_kb_shorthand`, `_kb_shorthand_import`, `kb_synonym_mining`, `knowledge/dictionary_access.py`), T-21 (tab Từ điển), T-25 (Playwright tiêu chí §6 #8–#11). Test bất biến ở spec §Verification v2.

## Responsible AI Checklist

L3 ⇒ A ký Responsible AI Checklist (`docs/governance/responsible-ai-checklist.md`) trước merge MR `kb-doc-faq-lifecycle` (ghi lại người ký và ngày khi ký). Rủi ro phải nêu: (1) Cấp 2 một phòng sửa từ điển chung ảnh hưởng mọi phòng; (2) chế độ Ghi đè có hiệu lực ngay; (3) đề xuất AI luôn qua người duyệt; (4) golden KB chạy lại sau khi bật luật mới (spec T-26).

**Đã ký 2026-10-28** — khoipd (KhoiPD@fpt.com), A + B, CTO, đại diện BOD. Thẩm quyền: B trong chat 2026-10-25 (nguyên văn) *"khoipd full quyền cả tổ chức, CTO incharge, đại diện BOD ký hết các yêu cầu"*; lệnh ký trong chat 2026-10-28: *"approve ADR"*. Ký sau khi MR !81 đã merge và deploy CI (B merge trước, ký sau; ghi lại đúng thứ tự).

| Rủi ro | Cách giữ | Bằng chứng |
|---|---|---|
| (1) Cấp 2 một phòng sửa từ điển chung, ảnh hưởng mọi phòng | Mục dùng chung (seed) chỉ đọc với mọi vai; ghi của tenant có audit từng dòng | spec R-42, R-47; `test_kb_shorthand_v2.py` (ma trận quyền, mục dùng chung chỉ đọc) |
| (2) Chế độ Ghi đè có hiệu lực ngay | Xem trước bắt buộc, mặc định Giữ, nhật ký từng dòng | spec R-44; nghiệm thu §6 #10 (Playwright T-25, `kb_lifecycle` 27/27 ×2) |
| (3) Đề xuất AI phải qua người duyệt | Máy chỉ ghi `status='proposed'`; CHECK `kb_shorthand_active_expansion_chk` là lưới cuối | ADR này mục 7; spec R-45, R-46; `test_kb_synonym_mining.py`, nghiệm thu §6 #11 |
| (4) Golden KB sau khi bật luật mới | T-26 chạy qua ingress: không-qua-intent 0,9674 trung bình (T-10 trong ±1 điểm), 0 leak | spec T-26 ✅ 2026-10-28 |

## Decision record

| Date | Status | By | Note |
|---|---|---|---|
| 2026-10-27 | Accepted | B | Cùng `approve spec kb-doc-faq-lifecycle` v2 (OQ-10). |
| 2026-10-28 | RAI signed | khoipd | Ký Responsible AI Checklist (L3) theo thẩm quyền nêu trên; không đổi nội dung quyết định. |

## References

- Yêu cầu: `Workflow-VanBan-FAQ_v2.html` BR-14, BR-23, §10.5; `ghi-chu-ban-giao-mockup.md` §3, §4.2, §6.
- Spec: `docs/specs/kb-doc-faq-lifecycle.html` (v2: R-42…R-47, D-19, OQ-10).
- ADR: `0078-kb-synonym-group.md`, `0097-kb-authorization-from-identity-provider.md`.
- Code: `services/runtime/ai/kb_shorthand_store.py`, `services/api/_kb_shorthand_import.py`, `services/runtime/ai/kb_synonym_mining.py`, `services/runtime/ai/kb_query_norm.py`, `services/runtime/migrations/kb_shorthand.py`, `services/runtime/migrations/kb_shorthand_group.py`, `services/runtime/csv_io.py`.
