# portal-topbar-dashboard-overview — Stage 1 (T-A + T-C) done

Spec: `docs/specs/portal-topbar-dashboard-overview.html` (R-1, R-2, R-7). Issue #3262. Chưa commit, chưa push.

## Files changed (tất cả trong `services/ui-v2/src/`)

| File | Thay đổi |
|---|---|
| `components/shell/ShellPageContext.tsx` (MỚI) | Provider + hook: `ShellPageProvider`, `usePageTitle`, `useShellPageTitle`, `useHasShellPage`, `useShellFramed`, `useShellFramedValue` |
| `components/AppShell.tsx` | `AppShell` = `ShellPageProvider` + `AppShellLayout`; `<main>` thêm `lg:overflow-hidden lg:pb-0` khi `framed` |
| `components/shell/ShellTopbar.tsx` | Nhóm trái: nút thu gọn → `<h1>` (truncate, `title`, `data-i18n` nếu user content) → `PageInfoButton`; nhóm phải: chuông + avatar; `data-testid="shell-topbar"` |
| `components/ui.tsx` (`PageHeader`) | Từ `lg` trong AppShell: đẩy tiêu đề vào context, chỉ vẽ `actions` + dòng `descInline`. Ngoài provider hoặc dưới `lg`: như cũ |
| `components/PageFrame.tsx` | `useShellFramed()`; thân khung thêm `FAB_CLEARANCE_LG_CLASS` |
| `components/feedback/FeedbackButton.tsx` | Thêm `FAB_CLEARANCE_LG_CLASS = "lg:pb-24"` |
| `pages/TeachWorkflow.tsx`, `pages/TeamCreate.tsx` | Cùng lỗi cuộn đôi (tự dùng `SHELL_PAGE_HEIGHT_CLASS`): thêm `useShellFramed()` + `FAB_CLEARANCE_LG_CLASS`. Thêm vì `--shell-page-inset` đổi cho mọi nơi dùng công thức chung |
| `styles.css` | `--shell-page-inset` |
| `pages/Overview.tsx` | Viết lại theo R-7 (132 dòng) |
| Test | `AppShell.topbar.test.tsx`, `PageFrame.test.tsx`, `lib/shellLayout.test.ts`, `styles.contrast.test.ts`, `pages/Overview.test.tsx` |
| `i18n/en/shell.json` | Khoá `overview.*` (xem dưới) |

## Cơ chế context
- Hai cặp context tách nhau (tiêu đề / cờ khung) để đổi tiêu đề không render lại cây `<main>`.
- `PageHeader` dùng `useHasShellPage() && useDesktopLayout()` ("desktop" = cùng hook `useDesktopLayout` mà AppShell dùng). Đúng ⇒ `usePageTitle({title, desc (không phải descInline), titleIsUserContent, descIsUserContent})` (layout effect, cleanup xoá khi rời trang) và không vẽ `<h1>`/ⓘ. Không có provider (test trang lẻ) hoặc dưới `lg` ⇒ vẽ trong trang như cũ.
- `PageHeader` desktop mà không có `actions` lẫn `descInline` ⇒ trả `null` (không chừa khoảng `mb-7`).
- `PageFrame` / TeachWorkflow / TeamCreate gọi `useShellFramed()` ⇒ AppShell biết để bỏ cuộn + lề dưới của `<main>` từ `lg`.
- Trang Giới thiệu chung khai tiêu đề bằng `<PageHeader title={nhãn nav "Giới thiệu chung"} />` (cùng cơ chế; dưới `lg` vẽ h1 trong trang). Ô hero chuyển từ `h1` sang `h2` để mỗi trang đúng một h1.

## `--shell-page-inset`
`4.5rem` → **`2.25rem`** = `lg:pt-9` của `<main>` (`pageWidth.ts` MAIN_GUTTER). Lề dưới `<main>` bằng 0 ở trang bọc khung ⇒ khung + thanh trên = đúng 100dvh. `shellLayout.test.ts` thêm test ghim `lg:pt-9` + `lg:pb-0` để hai số không lệch nhau; `styles.contrast.test.ts` ghim 2.25rem.

## Khoá i18n EN (orchestrator chạy `npm run i18n:extract` để sinh `vi.json`)
Chỉ sửa `src/i18n/en/shell.json` (không có khoá thanh trên mới — tiêu đề lấy từ trang). Giữ thứ tự alphabet của file, EOL CRLF.

- **Thêm (11):** `overview.flow.approval.note`, `overview.flow.run.note`, `overview.flow.teach.note`, `overview.flow.worker.label`, `overview.flow.worker.note`, `overview.shortcut.approvals.sub`, `overview.shortcut.kb-chat.sub`, `overview.shortcut.runs.sub`, `overview.shortcut.teach.sub`, `overview.terms.approval.meaning`, `overview.terms.worker.meaning`
- **Đổi nội dung (giữ id):** `overview.flow.subtitle`, `overview.flow.title`, `overview.hero.desc`, `overview.hero.title`, `overview.terms.run.meaning`, `overview.terms.workflow.meaning` (check:i18n báo ~8 vì cả `overview.hero.run`, `overview.intent.heading` đi kèm khi extract)
- **Xoá (41):** `overview.flow.{badge,daily.*,learn.*,review.*,sample.*}`, `overview.guide.*` (heading, desc, how, goto, run/runs/sessions/teach desc + step-1..3), `overview.intent.{desc,run.*,runs.*,sessions.*,teach.*}`, `overview.terms.run.name`, `overview.terms.session.*`
- Giữ nguyên: `overview.flow.step`, `overview.hero.badge`, `overview.hero.teach`, `overview.terms.{lead,region}`, `overview.terms.workflow.name`.
- Tên "Dạy việc / Phiếu duyệt / Ca làm / Hỏi đáp quy định / Nhân viên số" lấy từ `NAV_ITEMS` (không khoá mới). EN tránh từ cấm "Run (noun)" (dùng "shift").

## Test + kết quả (`NODE_OPTIONS='--preserve-symlinks --preserve-symlinks-main'`, `node …/vitest.mjs run …`)
- Chạy: `components/AppShell*` (5 file), `PageFrame`, `pages/Overview`, `lib/shellLayout`, `styles.contrast`, `lib/pageWidth`, `pages/Approvals*`, `Runs*`, `Sessions*`, `TeachWorkflow*`, `TeamCreate*` ⇒ **21 file, 244 test, tất cả pass**.
- Test mới: thứ tự nút thu gọn → h1 → ⓘ → chuông → avatar, đúng một h1, `actions` ở lại trang, `descInline` ở trang không có ⓘ, `usePageTitle` cho trang tự khai, dưới `lg` như cũ; `<main>` có/không `lg:overflow-hidden lg:pb-0` theo PageFrame; PageFrame báo/bỏ cờ framed; Overview: 4 chặng, đúng 4 thẻ theo thứ tự + đường dẫn, ẩn thẻ khi nav item có cổng mà không có quyền, hiểu nhanh, một h1.
- `npm run lint`: sạch (0 warning). `npm run check:tokens`: OK (0 vi phạm). `npm run check:e2e`: sạch. `npx tsc --noEmit`: chỉ còn lỗi `@xyflow/react` (môi trường).
- `npm run check:i18n`: chỉ còn FAIL (a) `vi.json` stale (+11 −41 ~8) — chờ orchestrator `i18n:extract`; không có lỗi khác (EN đủ khoá, 0 literal).

## Chưa kiểm
- Chưa có ảnh thật: jsdom không đo layout nên "một thanh cuộn" chỉ chốt bằng class (spec đã nêu); cần B xem sau deploy trang Phiếu duyệt / Ca làm / Dạy việc / Tạo đội.
- Việc chạy `e2e` Playwright chưa chạy; đọc `e2e/*.spec.ts`: không spec nào dựa vào chữ cũ của Giới thiệu chung; `teach.spec.ts` kiểm `h1 "Dạy việc"` ở `/workflows/new` vẫn đúng (h1 nay ở thanh trên, vẫn một h1).
- TeachWorkflow/TeamCreate: thêm `lg:pb-24` làm vùng nội dung thấp hơn 6rem so với trước (trước đây phần đó nằm ở cuộn của `<main>`); cần xem thật.
- Nhánh lỗi sớm của TeachWorkflow (trước khi vào bố cục chính) cũng báo "framed" vì hook ở đầu component; nội dung ngắn nên không ảnh hưởng.
- Các tab T-B (Insights/Runs/Approvals…) do agent khác làm, không đụng.
