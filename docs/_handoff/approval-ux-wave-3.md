# approval-ux-wave-3 — Execution Prompt
> Plan: docs/specs/approval-ux-wave-3.html (approved 2026-12-01, rev 6) · Stages: 2 · Deliverables: 3 MR

## TASK
Ba việc độc lập trên phiếu duyệt / trang danh sách: P-A câu chữ khối "Nếu duyệt, hệ thống sẽ" (#3240), P-B đầu trang cố định + nút ⓘ (#3241), P-C quyền xem dòng lỗi + thẻ chat (#3242).

## WORKING DIR
- P-A: `tmp/wt-3240`, nhánh `feat/3240-approval-ux-wave-3`
- P-B: `tmp/wt-3241`, nhánh `feat/3241-approval-ux-wave-3`
- P-C: `tmp/wt-3242`, nhánh `feat/3242-approval-ux-wave-3`
Cả ba cắt từ `origin/ci` 27863352c (đã gồm `approval-mail-card` !1576).

## OWNER DECISIONS
- A: câu chính = `approval_text` của bước → `title` của bước → `plain` của loại việc → câu chung. Không tên hệ thống / tên công cụ ở luồng chính. Điều kiện: `approval_condition` của bước; có `guard` mà chưa khai ⇒ "Có thể không thực hiện, tuỳ dữ liệu của ticket". Kỹ thuật + tài khoản thực hiện vào "Chi tiết kỹ thuật" (gập). Phiếu cũ giữ câu cũ trong payload.
- B: khung chung cho mọi trang danh sách (B-3); mô tả trang vào nút ⓘ; khối "Xác nhận gửi biểu mẫu trên máy" gập khi rỗng.
- C: admin / lead / auditor không đổi. Người thường: Chờ duyệt + các tab đã quyết định giữ luật hiện có (chỉ thêm test). Cần xử lý: dòng lỗi chưa có Monitor ⇒ ai thuộc lĩnh vực (`domain`) của dòng thấy; có Monitor ⇒ chỉ Monitor đó. `can_act` không đổi. Thẻ chat qua cùng luật xem của danh sách. Nhân viên đã được gắn lĩnh vực trong phân quyền (B xác nhận, không cần kiểm).

## STAGES
### Stage 1 (song song, ba worktree khác nhau — không chung file)
| Agent | Deliverables | Worktree |
|---|---|---|
| A | A-1..A-3 + docs mục khối hành động | wt-3240 |
| B | B-1..B-3 + docs mục bố cục | wt-3241 |
| C | C-1..C-3 + docs mục ai thấy phiếu | wt-3242 |
- Exit gate mỗi agent: test vùng đổi xanh, `npm run check:fe` (A, B), `lint-guardrails.sh` toàn file đổi, `git diff --stat` khớp danh sách file đã khai.
- Handoff: `docs/_handoff/approval-ux-wave-3-stage-1-{pa,pb,pc}-done.md` trong worktree của mình.

### Stage 2: review (G8) → scan (G9) → commit qua hook → MR từng nhánh vào `ci` (`Closes #n`). i18n `vi.json` của MR sau được sinh lại khi gộp `ci`.

## ERROR RECOVERY
Agent về thiếu ⇒ chạy lại đúng phần thiếu; test cần PG chạy qua `scripts/test-eks.sh`, không mock hạ tầng.
