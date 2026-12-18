# approval-ux-wave-3 — Stage 1 (P-B: B-1..B-3) — done

> Spec: `docs/specs/approval-ux-wave-3.html` · Issue #3241 · nhánh `feat/3241-approval-ux-wave-3` · CHƯA commit, CHƯA push.

## Files changed

Mới:
- `services/ui-v2/src/components/PageFrame.tsx` (+ `PageFrame.test.tsx`)
- `services/ui-v2/src/components/PageInfoButton.tsx`

Sửa:
- `components/ui.tsx` (`PageHeader`), `components/devices/WriteConfirmationsSection.tsx` (+ test)
- Trang bọc khung: `Approvals`, `Runs`, `Workflows`, `Tasks`, `Templates`, `Sessions`, `Workforce`, `Devices`, `MyConnections`, `Audit`, `KbAdmin`, `SkillTypeProposals`, `MyFeedback`, `DepartmentStaff`, `WorkforceOrgChart` (`pages/*.tsx`)
- `pages/WorkforceWorker.tsx`, `pages/RunResult.tsx` (chỉ thêm `descInline`)
- i18n: `i18n/en/shell.json` (append 3 khoá), `i18n/vi.json` (sinh bằng `npm run i18n:extract`); baseline đã `git checkout` (chỉ đổi EOL)
- Test: `components/audit/AuditTimeline.test.tsx`, `pages/Approvals.test.tsx`, `WriteConfirmationsSection.test.tsx`
- Docs: `docs/guide/user-guide.html` (VN), `docs/guide/agentops-user-guide.html` (EN)

## API

`<PageFrame head={ReactNode} className?>{children}</PageFrame>`
- Từ `lg`: `flex flex-col ${SHELL_PAGE_HEIGHT_CLASS} lg:overflow-hidden` (cùng hằng với TeachWorkflow). Đầu `shrink-0`; thân `scrollbar-ui min-h-0 flex-1 lg:overflow-y-auto`. Dưới `lg` cuộn trang như cũ. `data-testid`: `page-frame`, `page-frame-head`, `page-frame-body`.
- `className` dùng để giữ `ao-rise` của các trang cũ.

`PageHeader({ title, desc?, actions?, titleIsUserContent?, descIsUserContent?, descInline? })`
- `desc` có ⇒ nút ⓘ (`PageInfoButton`) cạnh `<h1>`, mô tả hiện trong panel nổi dưới nút. Bấm mở/đóng, Esc đóng và trả focus về nút, `aria-expanded`, `aria-controls` (id từ `useId`), nhãn `t("Giới thiệu trang: {title}")`. Panel chỉ render khi mở. `descIsUserContent` ⇒ `data-i18n="user-content"` trên đoạn trong panel.
- **`descInline` (mới, ngoài yêu cầu)**: dòng `desc` là DỮ LIỆU chứ không phải mô tả trang ⇒ vẫn hiện sẵn dưới tiêu đề, không có ⓘ. Dùng ở `RunResult` ("Bắt đầu lúc …") và `WorkforceWorker` (chức danh); không có thì thông tin này bị giấu sau ⓘ (test `WorkforceWorker` đã bắt được). Mọi nơi khác có `desc` đều dùng ⓘ, gồm `WorkflowDetail`/`TemplatesRun` (mô tả do người dùng viết, `descIsUserContent`).

`WriteConfirmationsSection`: tiêu đề là nút gập (`aria-expanded`, `aria-controls="dwc-body"`, nhãn mở/gập qua `t()`); mở sẵn khi có yêu cầu chờ hoặc lỗi tải, gập một dòng khi không có; người dùng bấm thì theo người dùng. Thân dùng `hidden`. Dòng thông báo "Đã xác nhận/Đã huỷ" nằm NGOÀI thân gập (không mất khi yêu cầu cuối xong và khu tự gập).

## Trang đã áp / bỏ

Đầu cố định (head) → thân cuộn (body):
| Trang | Head | Body |
|---|---|---|
| Approvals | PageHeader+ⓘ, cảnh báo quyền, tab, bộ lọc, dòng đếm | WriteConfirmations (đưa xuống đầu vùng cuộn, vì khi có yêu cầu chờ nó cao), thông báo, danh sách, hộp quyết định |
| Runs | header, tab, toolbar lọc + CSV | lỗi/trống, bảng, phân trang |
| Workflows | header, ô tìm, bộ lọc | đếm, thẻ, tải thêm |
| Tasks | header, cảnh báo quyền | thông báo, danh sách |
| Templates | header, bộ lọc | hàng gợi ý, lưới, phân trang |
| Sessions | header + nút Tạo phiên mới | remediation, danh sách, hộp thoại |
| Workforce | header (+2 nút), cảnh báo, thông báo vừa tạo, ô tìm + lọc | danh sách, tải thêm |
| Devices | header + nút Ghép, bộ lọc | **CoworkDownloadCard (chuyển xuống dưới bộ lọc)**, danh sách, StandingApprovals |
| MyConnections | header | toàn bộ nội dung |
| Audit | header, cảnh báo quyền | dòng run_id + `AuditTimeline` |
| KbAdmin | header, cảnh báo, banner, tab | tabpanel |
| SkillTypeProposals | header, cảnh báo, tab | tabpanel |
| MyFeedback | header, nút xuất, tab | tabpanel, hộp chi tiết |
| DepartmentStaff | header | toàn bộ |
| WorkforceOrgChart | link Quay lại, header, cảnh báo, ô tìm | cây |

Không bọc (đúng spec): trang chi tiết (RunResult, WorkflowDetail, WorkforceWorker, ActivatedWorkflowDetail, TemplatesRun…), TeachWorkflow/TeamCreate (khung riêng), KbChat, Settings, Insights, GuardAdmin, Recording Studio, trang admin, WorkflowRun. Họ chỉ được nút ⓘ qua `PageHeader`.

Lưu ý ghi nhận (không bỏ trang nào vì vỡ):
- `Audit`: bộ lọc nằm BÊN TRONG `AuditTimeline`, nên hiện cuộn cùng danh sách (đầu cố định mới có tiêu đề + ⓘ). Muốn cố định cả bộ lọc phải tách `AuditTimeline` — chưa làm (ngoài phạm vi, tránh đụng component dùng chung với `/runs/:id/audit`).
- `KbAdmin`, `SkillTypeProposals`, `MyFeedback`: nội dung tabpanel tự có bộ lọc/nút riêng, ở vùng cuộn.
- `ao-rise` giữ qua `className` của PageFrame.

## Autonomous Decisions (cho §Design)
- Cách bật khung: trang tự bọc `PageFrame` (không prop trên `NavItem`) — `AppShell` không đổi, trang không bọc không đổi; `/audit` và `/runs/:id/audit` cùng `AuditPage` nên cùng được bọc.
- ⓘ là panel nổi (absolute) dưới nút, không đẩy bố cục; chưa có popover dùng chung nào trong `components/`.
- i18n: khoá mới đặt tiền tố `shell.*` ⇒ `en/shell.json` (area `shell`), không đụng `en/work.json`. Khoá: `shell.page-info.label`, `shell.write-confirmations.expand`, `shell.write-confirmations.collapse`. Ba khoá `work.*.desc` giữ nguyên.

## Test đã sửa / thêm
- Sửa: `AuditTimeline.test.tsx` ("không có run_id…": khẳng định mô tả đang ẩn, bấm ⓘ rồi khẳng định hiện). Đây là test duy nhất khẳng định chữ mô tả trang; không đụng khẳng định nào khác. E2E Playwright (`e2e/`): đã đối chiếu mọi `*.desc` trong `vi.json` với `e2e/**/*.ts` — không spec nào khẳng định chữ mô tả trang, không cần sửa.
- Thêm: `PageFrame.test.tsx` (5), `Approvals.test.tsx` (+1: đầu cố định/thân cuộn, mô tả trong ⓘ), `WriteConfirmationsSection.test.tsx` (+2: gập khi trống, mở sẵn khi có).

## Exit gate (đã chạy)
- `npm run lint` · `check:tokens` · `check:i18n` : xanh (ids=7348, en=7348, literals=0).
- `npm run check:ts`: **đỏ vì môi trường, có sẵn trên baseline**: `@xyflow/react` không có trong `node_modules` (junction) ⇒ 5 lỗi ở `IntakeFlowDiagram.tsx`/`workIntakeModel.test.ts`. Lọc bỏ các file đó: **0 lỗi**. Vì `check:fe` chạy nối tiếp nên `check:e2e` chạy riêng: xanh.
- `lint-guardrails.sh --staged` (stage tạm các file `.ts/.tsx`, rồi `git reset`): `ALL CLEAN`. Script không nhận danh sách file, chỉ `--staged`/whole-repo.
- `vitest`: junction `node_modules` làm vitest báo "failed to find the runner" ⇒ chạy với `NODE_OPTIONS=--preserve-symlinks --preserve-symlinks-main` + config tạm `resolve.preserveSymlinks` (đã xoá). Toàn bộ `services/ui-v2`: 364 file, **3941 passed / 4 failed** lúc chạy đầy đủ; sau đó đã sửa/thêm test và chạy lại các file liên quan (PageFrame, Approvals, devices, audit, WorkforceWorker, RunResult): 8/8 file xanh. Chưa chạy lại TOÀN BỘ sau lần sửa cuối (`descInline` + test mới).
  - 2 file đỏ không do thay đổi này, đã thử trên checkout `ci` (`d:\Work\agentos`) cũng đỏ: `lib/auditEventCatalog.test.ts` (đọc mã BE), `test/checkFeScripts.test.ts` (build i18n bằng formatjs CLI).
  - 2 file không nạp được: `workIntakeModel.test.ts`, `WorkIntakeShell.test.tsx` (thiếu `@xyflow/react`, môi trường).
  - 1 test (`WorkforceWorker` "chưa gán chức danh") đỏ do ⓘ giấu chức danh ⇒ đã sửa bằng `descInline`.

## Chưa kiểm
- Ảnh thật ở 1280 / 1920 / màn nhỏ: chưa chụp (không có cluster/vite). Chưa kiểm bằng mắt: chiều cao `SHELL_PAGE_HEIGHT_CLASS` có khít khi `<main>` còn padding dưới (`FAB_CLEARANCE_CLASS`) hay không (cùng cơ chế TeachWorkflow nên kỳ vọng ổn), không thanh cuộn đôi, panel ⓘ không bị cắt, thứ tự mới của `WriteConfirmations`/`CoworkDownloadCard` có chấp nhận được không. Test jsdom chỉ khẳng định class/cấu trúc, không đo layout.
- Mất `ao-rise` không xảy ra (giữ qua `className`), nhưng animation chạy trên khung mới, chưa xem.
- Docs: chỉ thêm đoạn ngắn + sửa hai câu nhắc chữ mô tả/vị trí khối xác nhận; chưa soát phần còn lại của hướng dẫn xem có chỗ nào chép nguyên mô tả trang khác.
- `git status`: 26 file sửa + 4 file mới (3 mã nguồn + file handoff này; không có file tạm; đã xoá `tmp-*.cjs`, `vitest.tmp.config.ts`, log vitest).
