# ui-ux-polish-wave-1 — Execution Prompt
> Plan: docs/specs/ui-ux-polish-wave-1.html (approved 2026-12-01) · Stages: 3 · Deliverables: 14 (U-1..U-7, R-B1..R-B7)

## TASK
Phần A: 7 sửa giao diện ở primitive/trang (U-1..U-7). Phần B: `/runs` + `/v2/runs` lọc phía server, `Runs.tsx` bỏ lọc client.

## WORKING DIR
`d:\Work\agentos\tmp\wt-2612`, branch `fix/2612-ui-ux-polish-wave-1` (cut from `origin/ci` 1413b9a5). Issue #2612 (claimed).

## CONTEXT
- FE: `services/ui-v2` (React 19.3.1, Tailwind 4.3.3, TanStack Query 5.104.5, vitest 3.2.7). Lệnh: `npm run check:fe`, `npx vitest run <path>`.
- BE: FastAPI (cài 0.136.3), psycopg sync, không ORM. Pytest chỉ chạy trên EKS: `bash scripts/test-eks.sh <paths> -o addopts=''` (Git Bash: `"C:\Program Files\Git\bin\bash.exe"`).
- Không có PG local, không docker compose (G13).

## OWNER DECISIONS
- Không đụng tab "Cả nhóm" (không gửi `mine`).
- Mặc định Ca làm 7 ngày.
- Rút: nhãn Priority/Project, nút Báo lỗi.

## CONSTRAINTS
G0, G4 (đọc module + caller + mẫu trước khi sửa; không mở đường thứ hai), G5 (ngân sách file: tsx 300, route 400, test 800, khác 500), P2.3, P4 (token, typed client, i18n `t()` + bản EN, `npm run i18n:extract`). Không commit trong stage.

## STAGES (DAG)
### Stage 1 (song song)
| Agent | Deliverables | FILES TO WRITE | Mẫu |
|---|---|---|---|
| A | U-1..U-7 | `components/ui.tsx`, `components/TextInput.tsx`, `components/SearchBox.tsx`, `components/admin/adminUi.tsx`, `components/kb/LifecycleConfigShared.tsx`, `styles.css`, `styles.contrast.test.ts`, `pages/Sessions.tsx`, `components/devices/CoworkDownloadCard.tsx`, `components/devices/WriteConfirmationsSection.tsx`, `components/teach/TeachOwnerPicker.tsx`, `pages/Devices.tsx`, test cạnh từng file, `src/i18n/en/*.json`, `src/i18n/vi.json` | `PlannedActionsPanel` (details), `useApprovalFilters` |
| B | R-B1, R-B2, R-B3, R-B7 | `services/runtime/store.py`, `services/api/routes_runs.py`, `services/api/routes_v2_runs.py`, `services/tests/test_store.py`, `services/tests/test_runs_list_filters.py` (mới) | `routes_v2_runs` reconciliation (list Query) |
- Exit gate A: `npm run check:fe` + `npx vitest run` xanh.
- Exit gate B: `bash scripts/test-eks.sh services/tests/test_store.py services/tests/test_runs_list_filters.py -o addopts=''` xanh.
- Handoff: `docs/_handoff/ui-ux-polish-wave-1-stage-1-done.md`.

### Stage 2: R-B4, R-B5, R-B6 (+ U-1 ở Runs)
Files: `lib/api.ts`, `pages/Runs.tsx`, `lib/useWorkflowNames.ts`, `src/pages/Runs*.test.tsx`, i18n. Đọc handoff stage 1.
Exit gate: `npm run check:fe` + `npx vitest run` xanh. Handoff `-stage-2-done.md`.

### Final stage
Hướng dẫn người dùng (T-5) → deploy dev EKS + E2E (T-6) → senior review (G8) → scan (G9) → commit sau khi B xác nhận.

## ERROR RECOVERY
Agent về thiếu ⇒ chạy lại phần thiếu. EKS lỗi ⇒ khởi động lại Job, không mock. Freshness tool không có ⇒ ghi `unverified`.
