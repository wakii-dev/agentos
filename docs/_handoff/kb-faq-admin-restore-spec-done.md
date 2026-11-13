# kb-faq-admin-restore: bản nháp spec đã xong (chờ `approve spec kb-faq-admin-restore`)

> Owner KhoiPD@fpt.com · 2026-10-22 · worktree `tmp/wt-kb-restore`, nhánh `fix/v3-kb-faq-admin-restore`
> (từ `origin/ci` `574bac9`) · **chỉ có spec, chưa có code, chưa commit.**

## File

- `docs/specs/kb-faq-admin-restore.html`: spec mới. Có đủ 9 mục theo thứ tự, sơ đồ dùng inline SVG, html.parser báo sạch, không có mermaid.
- `docs/_handoff/kb-v3-regression-rca.md`: chép từ checkout chính; đây là đầu vào của spec.
- File này.

## Exit gate (đã chạy)

- `python3` + `html.parser`: 0 thẻ lệch, 0 thẻ chưa đóng.
- Các `h2` theo đúng thứ tự Changelog · Context · Requirements · Design · Tasks · Verification · Open Questions · References · Reviewer Log.
- Không có mermaid. Không ghi trạng thái duyệt.

## Nội dung

Spec có 15 yêu cầu (R-1…R-15) và 16 task (T-1…T-16), chia thành 4 stage. File của các task trong cùng stage không trùng nhau.

**A. Chất lượng FAQ**

| R | Nội dung |
|---|---|
| R-1 | Golden FAQ làm cổng phát hành. |
| R-2 | Context cho bộ sinh: tên văn bản, chuỗi tiêu đề, câu dẫn. |
| R-3 | Gate mới `answer_heading_only` và `question_missing_qualifier`. |
| R-4 | Chặn câu trùng gần trong cùng văn bản. |
| R-5 | Ma trận biến thể trên H100, chọn bằng dữ liệu trong `kb_settings_store`. |
| R-6 | Chính sách sinh lại: không ghi đè FAQ mà người đã sửa hoặc duyệt. |
| R-7 | Trang stub URL thất bại to tiếng; thêm metric chạm `max_tokens`. |

**B. Quản trị**

| R | Nội dung |
|---|---|
| R-8 | OCR (U-1). |
| R-9 | "4 mắt" (U-2, OQ-1). |
| R-10 | Menu (U-3). |
| R-11 | UAT pack và lane `kb-uat` (U-5). |
| R-12 | Golden chat và cổng sẵn sàng UAT (U-4). |
| R-13 | BFF cắt khoảng trắng username (U-6). |

**C. Tài liệu và quy trình**

| R | Nội dung |
|---|---|
| R-14 | Sửa tài liệu lệch thực tế. |
| R-15 | Mọi hành vi trong port phải có phép so với v2. |

## Fact đã kiểm trên code khi viết (origin/ci 574bac9)

- `assert_four_eyes` nằm ở `approval_chain.py:414-431` và được gọi ở `faq_approval.py:294,333`. `sod_mode` hiện có hai giá trị (`off`, `no_prev_actor`), được CHECK trong `kb_governance_wave3.py:170` và đã có trên UI ở `ApprovalStagesTab.tsx`.
- `plan_knowledge.py:47` vẫn map `ocr_review → processing`; `naming-map.json` có map này ở **dòng 159**, không phải dòng 156 như RCA ghi. `DOC_STATUSES` (`knowledge_policy_kb.py:46`) có `ocr_review`. `POST /kb/documents/{id}/ocr-review` đã tồn tại.
- `faq_gen.py:370-373` chỉ gửi payload `{section_path, section_text}`.
- `kb_derive` dùng tier `light` (`llm_feature_tier.py:34`); tier đổi được qua `llm.feature_tier.kb_derive`.
- `values-local.yaml` và `values-prod-selfhost.example.yaml` cho mọi tier text dùng **cùng model Gemma 26B-A4B trên cùng endpoint H100**. Vì vậy so "light vs standard" thực chất chỉ là so cấu hình thinking (§Design-6). `env.ci` **chưa kiểm**.
- `nav.ts`: KB admin ở vị trí 14 trên 19 mục.
- Bộ UAT v2 có **41** dòng đánh số trong 9 mục, không phải 65 như RCA ghi.
- Đã chạm ngân sách LOC: `faq_gen.py` 499, `engine.py` 500, `kb_release_check_steps.py` 500, `faq_publish.py` 498. Vì vậy cần file mới (AD-2).
- Đổi stage chỉ có `logger.info`; **chưa xác định được đường audit chuẩn**. T-7 phải xác minh trước khi code.

## Context7

- `@playwright/test`: đang pin 1.60.0; bản mới nhất là 1.64.1 (`npm view`). Khuôn setup project + `storageState` theo vai khớp với lane hiện có.
- vLLM: `reasoning_effort` `low|medium|high` bật thinking, `none` tắt, đã xác nhận với Gemma 4. Phiên bản vLLM chạy trên H100 là `unverified`.
- Không thêm thư viện mới.

## Open Questions cho B

| OQ | Câu hỏi | Khuyến nghị |
|---|---|---|
| OQ-1 | Quy tắc "4 mắt": (a) bỏ, (b) chuyển thành dữ liệu theo từng bước (`sod_mode=no_self_edit`, có UI và audit), (c) giữ nguyên. | **(b), mặc định tắt.** |
| OQ-2 | Sửa 14 văn bản OCR trên CI bằng cách nào? | Lệnh sửa khoá theo trạng thái v2 qua idmap, chạy dry-run trước, B duyệt, DevOps chạy. Không dùng migration chạy ở mọi pod. |
| OQ-3 | Dữ liệu golden lưu ở đâu? | Chỉ commit manifest và khía cạnh held-out đã sạch PII. Nội dung để ở bucket eval MinIO. |
| OQ-4 | Nếu thinking thắng, bật bằng cách nào? | Setting `kb.faq.reasoning_effort` override theo từng lời gọi qua gateway; không đổi tier dùng chung. |
| OQ-5 | Vị trí menu và lối tắt từ "Phiếu duyệt"? | Đưa KB admin lên vị trí 3. Chưa làm lối tắt. |
| OQ-6 | Sinh lại FAQ trên CI thế nào? | Chỉ sinh lại FAQ máy sinh mà chưa ai chạm, đưa vào chuỗi duyệt dưới dạng candidate. |
| OQ-7 | Đưa R-15 thành luật trong `rules.md` §1 và template? | Có. Script so tương đương v2/v3 ghi ledger P2. |
| OQ-8 | Có chấp nhận gate chặt hơn v2 (D-7) không? | Có, với điều kiện 0 false-block trên FAQ v2-Sonnet. |

## Bước tiếp theo

1. B trả lời OQ-1…OQ-8 rồi gõ `approve spec kb-faq-admin-restore`.
2. Viết `docs/_handoff/kb-faq-admin-restore.md` (orchestrator).
3. Chạy Stage 1 song song: T-1…T-8, T-10.
