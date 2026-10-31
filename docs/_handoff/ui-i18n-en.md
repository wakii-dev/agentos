# ui-i18n-en — Execution Prompt
> Plan: docs/specs/ui-i18n-en.html (B duyệt 2026-10-31) · Stages: 3 · Deliverables: 13 (T-1..T-13) · Issue #1485

## TASK
Đưa i18n vào Portal `services/ui-v2`. Tiếng Việt là bản gốc (`defaultMessage`), tiếng Anh là bản dịch đầy đủ, đổi ngôn ngữ ở Cài đặt có hiệu lực ngay.

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos/tmp/wt-1485`, nhánh `feat/1485-ui-i18n-en` (tách từ `origin/ci` f236e9c3). Đã chạy `npm ci` trong `services/ui-v2`.

## CONTEXT
- Baseline trước khi sửa (2026-10-31): `npm run check:fe` xanh; `npx vitest run` cho 208 file, 1941 test xanh.
- Có 4.957 chuỗi literal tiếng Việt trong 390 file (không tính test, không tính comment).
- Locale hiện lưu ở localStorage `agentos-v3.locale` (`lib/authToken.ts`) và đi vào `Accept-Language` (`lib/http.ts:157`, `lib/sse.ts:96`).
- Backend đã đọc `en*` (`services/api/error_handlers.py::_language`).

## QUYẾT ĐỊNH B
Duyệt cả spec, 6 OQ theo phương án mặc định trong spec:
- OQ-1: M soạn, agent độc lập rà, B/team đọc khoảng 50 chuỗi mẫu.
- OQ-2: lưu ở localStorage.
- OQ-3: mặc định `vi`.
- OQ-4: `en-GB`.
- OQ-5: chỉ đổi ngôn ngữ ở trang Cài đặt.
- OQ-6: Cowork ngoài phạm vi.

## CONSTRAINTS
- G4: đọc trước khi viết; không vẽ vời.
- P4: dùng token, router, typed client; copy không dùng jargon.
- G9: scan trước khi commit.
- G13: không chạy hạ tầng local. npm và vitest local được phép.
- Không commit trong stage, không push. Orchestrator commit ở ranh giới stage.
- Chuỗi tiếng Việt giữ đúng từng ký tự (R-7). Test cũ không được nới assertion.

## API CHUNG (Stage 1 tạo, Stage 2 dùng)
`src/lib/i18n.ts`:
- `t(msg, values?)` → `string`
- `tNode(msg, values)` → `ReactNode`, cho chuỗi có phần tử JSX
- `useLocale()`
- `setLocale(l)`
- `currentLocale()`
- `defineMessages` (re-export)

Quy ước:
- Message descriptor bắt buộc có `id` dạng `<area>.<screen>.<name>`, cùng `defaultMessage` tiếng Việt và `description`.
- Bảng hằng số giữ descriptor, được dịch lúc render.
- File EN: `src/i18n/en/<area>.json`, phẳng, dạng `{id: "English"}`.
- `src/i18n/vi.json` do extract sinh ra; chỉ orchestrator ghi file này.
- Kiểm tra theo nhóm: `node ../../scripts/check-fe-i18n.mjs --area <area>`. Lệnh này không ghi file nào; nó kiểm id thuộc nhóm có trong `en/<area>.json` và số chuỗi cứng không tăng.

## STAGES (DAG)

### Stage 1: nền — 1 agent
| Agent | T | FILES TO WRITE |
|---|---|---|
| foundation | T-1..T-5 | `src/lib/i18n.ts`(+test), `src/main.tsx`, `src/App.tsx`, `src/lib/{authToken,http,sse,format,nav}.ts`(+test), `src/components/{AppShell,ErrorBoundary,NoPermission,ui,DatePicker,SelectOverlay}.tsx`, `src/components/datePickerModel.ts`, `src/pages/{Settings,Login,Overview}.tsx`(+test), `src/i18n/**`, `package.json`, `package-lock.json`, `eslint.config.js`, `src/vite-env.d.ts`, `scripts/check-fe-i18n.mjs`, `scripts/.fe-i18n-baseline.tsv`, `src/test/checkFeScripts.test.ts`, `.githooks/pre-commit`, `docs/roadmap/decisions/0100-ui-i18n-shared-intl.md`, `docs/conventions/frontend-architecture.md`, `.kiro/steering/rules.md` (chỉ P4 dòng i18n) |

- **Exit gate:** `npm run check:fe` (gồm `check:i18n`) + `npx vitest run` xanh; `node scripts/check-fe-i18n.mjs --area shell` exit 0; `--selftest` đỏ đúng chỗ.
- **Handoff:** `docs/_handoff/ui-i18n-en-stage-1-done.md`

### Stage 2: chuyển theo nhóm — 5 agent song song (file không trùng)
| Agent | T | Phạm vi file (kèm test cùng thư mục) |
|---|---|---|
| kb | T-6 | `components/kb/**`, `pages/{KbAdmin,KbChat}.tsx`, `pages/KbAdminTabs.ts`, `lib/kb*.ts`; ghi `i18n/en/kb.json` |
| admin | T-7 | `components/{admin,guard,audit}/**`, `pages/admin/**`, `pages/{GuardAdmin,Audit,SkillTypeProposals}.tsx`, `lib/{admin*,mcpAdminApi,mcpEndpointsApi,guardApi,guardTypes,auditApi,capabilitiesApi}.ts`; ghi `en/admin.json` |
| teach | T-8 | `components/{teach,wizard,recording}/**`, `pages/{TeamCreate,TeachWorkflow,RecordingStudio,RecordingStudioEdit,RecordingStudioReview}.tsx`, `lib/{teach*,recording*,setupTypes,useBrowserStream}.ts`; ghi `en/teach.json` |
| work | T-9 | `components/{workforce,runs,workflows,approvals,devices,sessions,connections}/**`, `pages/{Workforce,WorkforceOrgChart,WorkforceWorker,Runs,RunResult,Workflows,WorkflowDetail,WorkflowRun,ActivatedWorkflowDetail,Approvals,Tasks,Devices,DevicesDialogs,DevicesPairDialog,Sessions,MyConnections}.tsx`, `pages/workflowRunInputs.ts`, `lib/{workforceApi,approvalsApi,approvalAmendments,device*,devicesApi,mcpCredentialsApi,vendorOAuthApi,ssoApi,notifyRecipientsApi,coworkDownload,sessionId}.ts`; ghi `en/work.json` |
| misc | T-10 | `components/{insights,templates,trust}/**`, `pages/{Insights,Templates,TemplatesRun}.tsx`, `lib/{insightsApi,templatesApi,labels,api,types,useCapability,useSelectOverlay,v2ResourceUrl,runtimeConfig,queryClient}.ts`, và mọi file còn lại trong baseline không thuộc nhóm nào; ghi `en/misc.json` |

- **Exit gate:** mỗi nhóm `--area <a>` exit 0, số chuỗi cứng của các file trong nhóm = 0 (trừ file có `i18n-ignore` kèm lý do); `npm run check:fe` + vitest xanh.
- **Handoff:** `docs/_handoff/ui-i18n-en-stage-2-done.md` (orchestrator gộp từ báo cáo của 5 agent)

### Stage 3: gộp, kiểm, E2E
- **T-11:** sinh lại `vi.json` + baseline; agent độc lập rà bản EN theo glossary; lane Playwright `i18n-en`.
- **T-12:** bật `no-literal-string-in-jsx`; user guide VN/EN; tracker.
- **T-13:** merge vào `ci` → E2E trên EKS → senior review → scan → MR `Closes #1485`.

## ORCHESTRATOR
- Đọc lại spec mỗi stage, kiểm exit gate bằng lệnh.
- FAIL ⇒ quy trình G4.3.
- Ghi handoff và cập nhật §Tasks của spec.

## ERROR RECOVERY
- Agent trả thiếu ⇒ chạy lại phần thiếu, phạm vi hẹp.
- Việc lâu ⇒ chạy nền.

## FINAL EXIT
- R/T 100% ✅.
- Lane `i18n-en` đạt 0 lọt; `parity`, `kb`, `teach` xanh.
- Review 0 P0–P1, scan CLEAN, MR.
