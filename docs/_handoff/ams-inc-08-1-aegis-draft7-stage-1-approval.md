# ams-inc-08-1-aegis (bản nháp 7) — stage 1: hộp quyết định phiếu duyệt (T-26 / R-17 / AD-59)

Issue #2008 · nhánh `feat/2008-ams-inc-08-1-aegis` · chưa commit.

## Đã làm
- Bỏ hẳn ô "Nhóm lý do" (select + state + messages + `REASON_CATEGORIES` / `ReasonCategory` /
  `REASON_CATEGORY_LABELS` + 5 nhãn `work.approvals-api.reason-*`). Không còn chỗ nào dùng
  (đã grep `src` + `e2e`; `FeedbackButtons.tsx` không liên quan, không chạm).
- Ô "Ghi chú": nhãn `Ghi chú` + `*` (aria-hidden) + "(bắt buộc khi Từ chối)"; gợi ý
  "Không bắt buộc khi Đồng ý; bắt buộc (ít nhất 10 ký tự) khi Từ chối. Chỉ lưu ở nhật ký duyệt,
  không đăng lên Jira." (`aria-describedby`). Đồng ý: không kiểm ghi chú. Từ chối với ghi chú
  trim < `REASON_NOTE_MIN` (10): không gọi `onDecide`, lỗi `role="alert"` dưới ô,
  `aria-invalid=true`, con trỏ về ô; bấm Đồng ý sau đó thì lỗi tắt.
- Giữ nguyên: Modal (Esc/focus trap), amendments, ô sửa bắt buộc, readOnly, settled.
- ADR-0104 (`docs/roadmap/decisions/0104-approval-decision-note.md`, Accepted) + dòng
  "Superseded in part by ADR-0104" trong ADR-0002.
- HDSD VN + EN: mọi đoạn "Nhóm lý do / Ghi chú lý do" đã sửa theo luật mới.

## Hợp đồng mới
- `ApprovalDecisionDialog.onDecide(status, note, amendments?)` (bỏ tham số category).
- `ApprovalDecisionVars = { id, status, note, amendments? }`.
- Thân `POST /approvals/{id}/decide`: `{ status, reason_note?, amendments? }` — `reason_note`
  chỉ khi ghi chú (đã trim) khác rỗng; KHÔNG gửi `reason_category`. Backend
  (`services/api/routes_approvals.py` `ApprovalDecision` + `decide`) giữ cả hai field optional;
  không có ghi chú ⇒ `comment` None. Không sửa backend.

## Files
services/ui-v2/src/components/approvals/{ApprovalDecisionDialog.tsx (274 LOC), .messages.ts, .test.tsx, useApprovalDecision.ts}
services/ui-v2/src/lib/{approvalsApi.ts, approvalsApi.messages.ts, approvalsApi.test.ts}
services/ui-v2/src/pages/{Approvals.tsx, Approvals.test.tsx}
services/ui-v2/src/components/kb/{ChatApprovalCard.tsx, ChatApprovalCard.test.tsx, KbChatRunResultPoll.test.tsx}
services/ui-v2/src/i18n/{en/work.json, vi.json (i18n:extract)} — baseline i18n không đổi (0 literal)
services/ui-v2/e2e/{aegis-access-grant.spec.ts, team-guide-sample.spec.ts} — bỏ selectOption nhóm lý do, điền ô theo role textbox /^Ghi chú/
docs/roadmap/decisions/{0104-approval-decision-note.md (mới), 0002-approval-reason-schema.md}
docs/guide/{user-guide.html, agentops-user-guide.html}

## Kiểm
- `npm run check:fe`: exit 0 (lint, tokens OK, i18n OK 6266 ids en=vi, tsc, tsc e2e).
- `npm run test`: 2744 passed / 2 failed (277 files). 2 đỏ có sẵn trên `ci` f10a17b3 (đã chạy ở
  checkout chính): `auditEventCatalog.test.ts` (#1675 nhãn sự kiện) và `Approvals.test.tsx`
  "có summary ⇒ dùng summary làm tiêu đề" (api.getRun bị gọi). Không do nhánh này.
- `ApprovalDecisionDialog.test.tsx`: 26 passed (thêm 6 ca R-17).
- copy-jargon trên 2 file dialog: OK.

## Chưa kiểm
- Chưa kiểm: E2E Playwright (`aegis-access-grant`, `team-guide-sample`) và hộp duyệt thật trên CI —
  tạm miễn G13 (local-overrides), sẽ chạy ở chốt chặn trước commit/MR.
- Spec `docs/specs/ams-inc-08-1-aegis.html` trong worktree chưa có R-17/AD-59/T-26 (bản nháp 7) —
  orchestrator cập nhật §Tasks.
