# ui-i18n-en — Stage 3 cleanup (T-11/T-12 phần dọn) — 2026-10-31

> Spec `docs/specs/ui-i18n-en.html` · nhánh `feat/1485-ui-i18n-en` (worktree `tmp/wt-1485`) · chưa commit.
> Không chạm `services/ui-v2/e2e/**`, `playwright.config.ts`, `scripts/e2e-local.sh` (agent lane `i18n-en` làm song song).

## Từng mục

| # | Việc | Kết quả |
|---|---|---|
| 1 | `glossary.allow` cho replay | `scripts/fe-i18n-rules.json` → `glossary.allow["work.devices-api.replay.code-cancelled"]` (lý do: chạy thử thiết bị không phải ca làm). EN `work.json`: "The test replay was cancelled." Không thêm code đặc biệt — script đọc `allow` sẵn có. |
| 2 | Hai câu "trợ lý" (R-1) | VI đổi "trợ lý" → "nhân viên số" (theo `copy_jargon.banned[trợ lý].replacement` và câu cùng ngữ cảnh đang có `teach.step3-build-trial.intro` "Nhân viên số đọc dữ liệu… và mô tả cách tính"): `teach.describe-columns-table.intro` ("Nhân viên số mô tả cách tính từng cột…"), `teach.step3-build-trial.fix-intro` ("…để nhân viên số tự sửa rồi đối chiếu lại…"). EN: "The digital worker describes…", "…to let the digital worker fix it…". Đã bỏ 2 marker `lint-copy-jargon-ignore`. Không test nào so câu cũ → không sửa assertion. Đây là chỗ DUY NHẤT tiếng Việt đổi chữ. |
| 3 | `WorkflowNotifyRecipientsEditor` `saveNote` | Đã xong từ stage 2 (kiểm lại code): truyền `t(MSG.saveNote)`, id `work.workflows.notify.save-note`, có EN. Không sửa gì. |
| 4 | `PageHeader` user content | `components/ui.tsx`: thêm prop tuỳ chọn `titleIsUserContent` / `descIsUserContent` → `data-i18n="user-content"` trên `<h1>` / `<p>`. Dùng ở: `TemplatesRun` (tên + mô tả mẫu), `WorkflowDetail` (tên; mô tả khi có), `ActivatedWorkflowDetail` (tên quy trình), `WorkforceWorker` (tên nhân viên số), `RunResult` (tên quy trình khi có, không đánh dấu chữ dự phòng). `WorkflowRun` không đánh dấu: tiêu đề là message có biến `{name}` (copy + tên). `desc` thêm vì cùng vấn đề (mô tả do người dùng nhập) — một prop, không thêm gì khác. |
| 5 | ESLint `formatjs/no-literal-string-in-jsx` | Bật `error` cho `src/**` trong `eslint.config.js`; tắt cho `*.test.*`, `*.spec.*`, `src/test/**`, `__tests__/`, `__fixtures__/`. Rule gốc không có tuỳ chọn "pattern cho phép" cho text JSX nên bọc rule gốc (cùng id `formatjs/...`) và lọc báo cáo bằng một regex dữ liệu `NOT_COPY = /^[^\p{L}]*$/u` (chữ không có chữ cái nào = ký hiệu trình bày, không phải copy). |
| 6 | Hướng dẫn | `docs/guide/user-guide.html` (§Cài đặt cá nhân): sửa bước sai "Tải lại trang để áp dụng ngôn ngữ mới" → áp dụng ngay; tên thẻ đúng "Ngôn ngữ & giao diện" (h3 + mẹo ở §Đăng nhập); thêm callout "Chọn ngôn ngữ giao diện" (lưu trên trình duyệt này; chữ ứng dụng + thông báo máy chủ đổi, văn bản/câu trả lời/tên do người dùng đặt giữ nguyên). `docs/guide/agentops-user-guide.html` §10: thêm `h3#s10-language` "Choosing the interface language" cùng nội dung. |

## Mục 5 — số vi phạm theo nhóm

Bật rule gốc (chưa lọc): **307 vi phạm / 124 file**.

| Nhóm | Số | Cách xử lý |
|---|---|---|
| Ký hiệu trình bày không có chữ cái (`—`, `·`, `/`, `→`, `#`, `( )`, `“ ”`, `✓`, emoji, template chỉ ghép biến với `·`/`—`) | 278 | Lọc bằng `NOT_COPY` trong config (không sửa code) |
| Copy thật → descriptor + EN | 17 | `v{n}` ×7 → `fmtVersion()` mới trong `lib/format.ts` (id `shell.format.version`, một descriptor cho mọi màn); kb ×7 (`kb.faq-add-dialog.created-status` (tNode `<strong>`), `kb.faq-row-actions.action-aria`, `kb.feedback-detail-dialog.tier`, `kb.quality-tab.model-version`, `kb.quality-tab.prompt-version`, `kb.regression-run-report.latency`, `kb.warnings-list.supersedes` — "Thay cho:" là tiếng Việt không dấu nên ratchet cũ bỏ sót); teach ×2 (`teach.step2-read-data.file-badge` "File", `teach.portal-source-card.portal-badge` "Portal"); số được truyền dạng `String()` để chữ VI giữ y nguyên (không thêm dấu nhóm nghìn) |
| Không phải copy → `eslint-disable-next-line … -- <lý do>` | 12 vi phạm / 11 dòng | Thương hiệu "AgentOS" + chữ logo "A" (AppShell ×2, Login ×2 trên 1 dòng), mã vai trò `platform.admin` ×2, slug mặc định `general`, ký hiệu công thức `ƒx` ×2, mã chỉ số `M8`/`M3a`/`M7`, URL ví dụ trong placeholder |

Sau sửa: `eslint src --max-warnings=0` sạch.

## Files

Đổi: `scripts/fe-i18n-rules.json`, `services/ui-v2/eslint.config.js`, `src/components/ui.tsx`, `src/lib/format.ts`, `src/i18n/en/{shell,kb,teach,work}.json`, `src/i18n/vi.json` (extract), `src/components/{AppShell}.tsx`, `src/components/admin/{DepartmentsPanel,DomainCreateForm,DomainGovernancePanel}.tsx`, `src/components/kb/{FaqAddDialog,FaqListRow,FaqRowActions,FeedbackDetailDialog,QualityDocumentList,QualityMetricTiles,QualityReasonBars,QualityTab,RegressionRunReport,WarningsList}.tsx`, `src/components/recording/{RecordingLibraryTable,RecordingVersionsPanel}.tsx`, `src/components/wizard/RecordingSetupPanel.tsx`, `src/components/wizard/steps/{DescribeColumnsTable,PortalSourceCard,Step2ReadData,UnderstandingTable}.tsx`, `src/components/wizard/steps/{PortalSourceCard,Step3BuildTrial}.messages.ts`, `src/pages/{ActivatedWorkflowDetail,Login,RunResult,TemplatesRun,WorkflowDetail,WorkforceWorker}.tsx`, `src/pages/admin/capabilities/CardReviewItem.tsx`, `src/pages/admin/mcp/VendorProfilesPanel.tsx`, `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html`. Mới: file này.
Không file `.tsx` nào vượt 300 LOC.

## Exit gate (chạy 2026-10-31)

- `npm run i18n:extract`: `vi.json` 5.529 id (+10), baseline 0 file / 0 chuỗi.
- `npm run check:fe`: exit 0.
- `npx vitest run`: **210 file / 1.961 test xanh** (bằng stage 2; không assertion nào đổi).
- `node ../../scripts/check-fe-i18n.mjs`: ids=5529, en=5529, literals=0, failures=0 → OK.
- `lint-copy-jargon.mjs` trên 38 file đổi từ `7a92fb8d` (`… | xargs node ../../scripts/lint-copy-jargon.mjs`; lưu ý zsh không tách `$(...)` có xuống dòng nếu gán biến): OK, 0 jargon. Cả cây: OK.
