# ui-ux-polish-wave-2 — Execution Prompt
> Plan: docs/specs/ui-ux-polish-wave-2.html (approved 2026-12-01) · Stages: 3 · Deliverables: R-A1..R-A8, R-B1..R-B2

## TASK
Dạy việc: cột phải thành 4 bước, một vùng cuộn mỗi cột, thanh dưới cố định, chip file, màn hẹp 2 tab. Phiếu duyệt: thứ tự tab, ô tìm ở Cần xử lý.

## WORKING DIR
`d:\Work\agentos\tmp\wt-2905`, nhánh `feat/2905-ui-ux-polish-wave-2` (từ origin/ci). Issue #2905.

## CONTEXT
- FE only: `services/ui-v2` (React 19.3.1, Tailwind 4.3.3, TanStack Query 5.104.5, vitest 3.2.7). Lệnh: `npm run check:fe`, `npx vitest run <path>`.
- Không đổi API, backend hay `teachReducer`.

## OWNER DECISIONS
- Không tìm phiếu duyệt theo tên quy trình. Giữ tên tab "Tất cả".
- Không thêm câu mẫu bấm gửi; giữ câu "Ví dụ: …" hiện có, chỉ đọc.

## CONSTRAINTS
G4 (đọc module + caller + mẫu trước khi sửa), G5 (tsx ≤300 dòng), P1.3 INV-1, P4 (token, i18n `t()` + EN, `npm run i18n:extract`). Không commit trong stage. Giữ nhãn vùng E2E dò: `section[aria-label="Bản nháp quy trình"]`, `"Kích hoạt quy trình"`, `"File mẫu"`, `"Trò chuyện dạy việc"`, `data-testid="lesson-panel"`.

## STAGES
### Stage 1 (song song)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| A | R-A1..R-A4, R-A8 (cột phải) | `pages/TeachWorkflow.tsx`, `components/teach/{TeachDraftSteps,teachStepModel,TeachDraftPanel,TeachStepItem,TeachRulesPanel,TeachActivatePanel,TeachOwnerPicker}*` + file tách mới trong `components/teach/`, test cạnh chúng, `TeachWorkflow.layout.test.tsx` |
| B | R-B1, R-B2 | `pages/Approvals.tsx`, `components/approvals/FailedRunsPanel*`, test cạnh chúng |
- i18n (`src/i18n/vi.json`, `src/i18n/en/*.json`): chỉ agent A chạy extract cuối stage; agent B ghi khoá EN của mình vào `src/i18n/en/work.json` và báo id — orchestrator chạy extract một lần sau cả hai.
- Exit gate: `npm run check:fe` + vitest các file đã sửa.

### Stage 2: R-A5, R-A6, R-A7 (cột trái + màn hẹp)
Files: `components/teach/TeachFileDrop.tsx`, `TeachChatPanel.tsx`, `pages/TeachWorkflow.tsx`, test.

### Stage 3: E2E selectors (4 file teach), user guide VN+EN, review, scan, commit.
