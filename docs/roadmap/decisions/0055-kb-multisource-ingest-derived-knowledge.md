# ADR-0055 — Ingest KB đa nguồn qua document-ingestion + connector khai báo; tự sinh FAQ + dữ kiện, xuất bản tự động qua cổng deterministic

**Status:** Accepted — B (KhoiPD) duyệt 2026-10-08
**Date:** 2026-10-07
**Decider:** KhoiPD (B — Builder)
**Author (M — Maker):** agent (Kiro)
**Approver (A):** KhoiPD · ✅ duyệt 2026-10-08
**BMAD Delegation Level:** **L3** (hệ thống tự xuất bản nội dung cho người dùng, không có người duyệt từng mục — cần B duyệt ADR + Responsible AI checklist)
**Affected pillars / streams:** Pillar 04 — Harness components **Context**, **Validation**, **Orchestration**, **Tool**
**Related plan(s):** `docs/specs/kb-policy-chatbot.html` (R-19, R-24, R-25, D-18, D-19, T-15…T-17)

---

## Context

Độ chính xác của chatbot phụ thuộc chủ yếu vào chất lượng dữ liệu nạp vào. Yêu cầu của B: tự băm tài liệu từ nhiều nguồn (upload, QMS và nhiều hệ thống tương tự qua integration), tự sinh FAQ hoặc dạng hỏi–đáp có cấu trúc để trả lời chuẩn xác. B xác nhận 2026-10-07: QMS chỉ là ví dụ — có nhiều hệ thống như vậy; **không có ai duyệt, hệ thống tự làm**.

Đã có trong repo (đã đọc 2026-10-07):
- **document-ingestion Part A** — `content_formats.classify_content` (registry định dạng: đuôi → content-type → sniff), `document_content.materialize_document` (DocumentEnvelope Markdown), `activities/document_fetch.py` qua `tools/http_gateway.py` (SSRF-pinned, giới hạn byte, chính sách redirect), metric `DOCUMENT_FETCH_*`.
- **Part B + C** — trích xuất có schema qua AI gateway + cổng deterministic `verify_span` (field `verified/empty/unverified`, giá trị bịa bị hạ về `null`).
- `knowledge/ingest.py` hiện không dùng các phần trên.

## Decision

### 1. Một pipeline cho mọi nguồn, connector khai báo
- Nguồn = `kb_source(kind ∈ {upload, url, connector})`. Mọi nguồn MUST đi qua Part A để ra DocumentEnvelope Markdown; không mở đường parse thứ hai.
- **Connector khai báo** cho hệ thống REST/JSON: cấu hình (validate bằng JSON Schema) gồm endpoint liệt kê, phân trang, tham số `updated_since`, ánh xạ trường (`external_id`, tiêu đề, nội dung hoặc URL file, ngày sửa, cờ xoá), tham chiếu credential, webhook tuỳ chọn, `default_scope_ids`. Thêm hệ thống mới = thêm cấu hình, không viết code.
- **Adapter code** chỉ khi hệ thống không theo REST/JSON (SOAP, export file, DB view). Cùng hợp đồng `list_changes(since) -> [ExternalRef]`, `fetch(ref) -> bytes + metadata`.
- Hệ thống đã publish qua **Kong** ⇒ `base_url` MUST là route Kong (ADR-0056), không gọi tắt backend.
- Chạy trong Temporal (retry, backoff có jitter); gọi HTTP qua `tools/http_gateway.py` với allowlist host theo nguồn; credential qua vault/Secret; mỗi lần gọi ngoài có metric latency + error counter.

### 2. Đồng bộ tăng dần, idempotent, có lineage
- `kb_sync_state(source_id, external_id, external_version, content_hash)`; `kb_section(section_path, content_hash)`.
- Chỉ mục có hash đổi mới chunk/embed lại; chạy sync 2 lần liên tiếp ⇒ lần 2 không thay đổi gì.
- Nguồn xoá/thu hồi ⇒ `archived`, lan xuống chunk/FAQ/dữ kiện sinh từ nguồn đó.
- Lineage: nguồn → văn bản → mục → chunk → FAQ/dữ kiện. Mỗi lần sync có báo cáo (thêm/sửa/xoá, số FAQ/dữ kiện sinh, cờ mâu thuẫn, lỗi).

### 3. Tri thức có cấu trúc sinh từ văn bản — xuất bản tự động qua cổng (không có người duyệt)
Sau khi văn bản `ready`, cho từng mục:
1. **Phạm vi** = `default_scope_ids` của nguồn (deterministic). Part B trích metadata (mã, ngày hiệu lực, đơn vị ban hành, phạm vi ghi trong văn bản) — phạm vi trích được chỉ để **đối chiếu**; khác cấu hình ⇒ chặn.
2. **Đề xuất** qua Part B: FAQ (câu hỏi chuẩn + cách hỏi khác + **đáp án là danh sách span** của mục) và dữ kiện `kb_fact{attribute, value, unit, value_type, section_id, evidence_span}`.
3. **Cổng xuất bản tự động** — MUST qua đủ 5 điều kiện, không thì `rejected` + `reject_reason`:
   1. đáp án FAQ = 1..n đoạn **trích nguyên văn** của mục (`verify_span` khớp chính xác sau chuẩn hoá khoảng trắng); không có chữ do model viết trong đáp án hiển thị;
   2. dữ kiện: `value` (+ `unit`) nằm trong `evidence_span`, đúng `value_type` (số/ngày/thời lượng/tiền);
   3. phạm vi trích được (nếu có) khớp `default_scope_ids`;
   4. không mâu thuẫn với nội dung đang `published` cùng phạm vi + cùng thuộc tính/câu hỏi (nếu có ⇒ `kb_conflict`, chặn cả hai ở phạm vi đó);
   5. văn bản nguồn `ready` và đang hiệu lực.
4. Qua cổng ⇒ `published` (`published_by = gate:<version>`, audit). Câu hỏi sinh ra (kể cả cách hỏi khác) chỉ làm **khoá tìm kiếm**, không hiển thị như khẳng định.
5. **Tự gỡ:** mục nguồn đổi/văn bản hết hiệu lực ⇒ `retracted` rồi chạy lại cổng; FAQ nhận ≥ N 👎 trong cửa sổ cấu hình ⇒ `retracted` khỏi T1 (vẫn trả được ở T2).
6. **Giám sát:** quản trị KB (đội vận hành) xem nhật ký cổng (published/rejected/retracted + lý do), gỡ/khôi phục thủ công (audit). Không có hàng chờ duyệt.
6b. **Màn hình sửa FAQ** (amendment B 2026-10-08): mặc định FAQ do hệ thống tự sinh; người có quyền `kb.faq.edit` (mặc định = `kb.admin`, mở thêm được cho đầu mối phòng ban) có thể sửa câu hỏi/đáp án, thêm FAQ thủ công, hoặc gỡ. Bản đã sửa thành `origin='manual'`, ghi `edited_by/edited_at` + lịch sử phiên bản; **bắt buộc giữ liên kết tới mục văn bản nguồn** (căn cứ). Đáp án sửa tay không phải trích nguyên văn nhưng: con số/ngày trong đáp án vẫn phải có trong mục nguồn (cùng kiểm định như verifier) — không đạt thì cảnh báo và không cho lưu. Lần sinh lại tự động **không ghi đè** bản `manual`; nếu mục nguồn đổi, bản `manual` bị đánh dấu "cần xem lại" và tạm gỡ khỏi T1 tới khi người sửa xác nhận.
6c. **Ngưỡng tự gỡ theo phản hồi:** ≥ 3 lượt 👎 trong 30 ngày (B duyệt 2026-10-08); cấu hình được.
7. Golden eval chạy nightly trên nội dung `published`; tỉ lệ rejected theo lý do là metric để chỉnh cổng.

## Consequences

### Positive
- Câu hỏi dạng bao nhiêu / khi nào / ai phê duyệt được trả từ dữ kiện đã qua cổng — deterministic, không cần LLM, không cần người duyệt.
- Thêm hệ thống nguồn mới chủ yếu bằng cấu hình.
- Câu hỏi sinh ra giúp tìm đúng đoạn cho cả các câu hỏi diễn đạt khác.
- Tài liệu mâu thuẫn được phát hiện ngay khi nạp, không đợi người dùng hỏi trúng.
- Tái dùng hạ tầng đã có kiểm SSRF, giới hạn kích thước, metric.

### Negative
- Tốn LLM ở lúc nạp (một lần cho mỗi mục thay đổi) — cần trần chi phí cho job sinh.
- Không có người duyệt ⇒ chất lượng phụ thuộc hoàn toàn vào cổng; đáp án T1 chỉ là trích nguyên văn nên có thể dài/khô hơn câu do LLM tóm tắt (T2 vẫn bù).
- Lỗi trong chính văn bản nguồn được xuất bản nguyên trạng — trách nhiệm nội dung thuộc đơn vị ban hành; câu trả lời luôn ghi nguồn.
- Hệ thống không theo REST/JSON vẫn cần adapter riêng.

### Neutral
- Bảng biểu trong văn bản giữ dạng bảng Markdown; dữ kiện từ bảng vẫn phải qua `verify_span`.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Viết parser/fetch riêng cho KB | Trùng Part A; bỏ mất SSRF gateway + format registry |
| A2 | Sinh FAQ với đáp án do LLM viết rồi xuất bản không duyệt | Chữ do model viết tới tay người hỏi mà không ai kiểm — vì vậy đáp án tự xuất bản chỉ được là trích nguyên văn |
| A2b | Hàng chờ người duyệt | Không có người duyệt (B 2026-10-07) |
| A2c | Viết adapter code cho từng hệ thống | Nhiều hệ thống; connector khai báo phủ phần lớn trường hợp REST/JSON |
| A3 | Không sinh FAQ, chỉ RAG | Mọi câu đều tới LLM; đắt và nhiều rủi ro hơn (ADR-0048) |
| A4 | Re-ingest toàn bộ mỗi lần sync | Tốn embed + gỡ/xuất bản lại cả nội dung không đổi |

## Implementation Tasks

- `services/runtime/knowledge/ingest.py` — nhận DocumentEnvelope từ Part A thay cho chuỗi text (spec T-15).
- `services/runtime/knowledge/sources/` (mới) — `upload`, `url`, `declarative` connector + JSON Schema cấu hình (T-15, T-16).
- `services/runtime/knowledge/derive.py` (mới) — metadata/FAQ/fact qua Part B; `publish_gate.py` (mới) — 5 điều kiện, gộp trùng, conflict, tự gỡ (T-17).
- `services/runtime/migrations/knowledge_layer.py` — `kb_source`, `kb_sync_state`, `kb_section`, `kb_fact`, `kb_conflict`.
- `services/api/routes_kb_admin.py` — `/kb/sources`, `/kb/derived` (nhật ký cổng, gỡ/khôi phục).
- `services/ui-v2` — màn nguồn + nhật ký cổng xuất bản.
- Tests: idempotent sync; sửa 1 mục ⇒ 1 mục re-embed; đáp án/giá trị không có nguyên văn ⇒ rejected; phạm vi lệch cấu hình ⇒ rejected; mâu thuẫn ⇒ conflict + chặn; ≥N 👎 ⇒ retracted; connector khai báo với mock REST (phân trang, updated_since, xoá).

## Responsible AI Checklist

L3 — hoàn tất `docs/governance/responsible-ai-checklist.md` trước khi merge code xuất bản tự động.

## References

- `docs/specs/document-ingestion/README.md` (Part A/B/C)
- Code: `services/runtime/{content_formats,document_content}.py`, `services/runtime/activities/document_fetch.py`, `services/runtime/tools/http_gateway.py`
- Spec: `docs/specs/kb-policy-chatbot.html`
- Related ADRs: ADR-0047, ADR-0048, ADR-0050, ADR-0054
