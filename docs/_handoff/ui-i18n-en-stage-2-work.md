# ui-i18n-en — Stage 2, area `work` (T-9)

> Spec `docs/specs/ui-i18n-en.html` · brief stage 2 · branch `feat/1485-ui-i18n-en` · 2026-10-31 · not committed.
> Done as 5 parallel slices (A workforce · B approvals/tasks · C devices/cowork · D sessions/connections · E workflows/runs), no shared files; EN merged by the area owner into `src/i18n/en/work.json`.

## Exit gate (run 2026-10-31 after merge)

| Check | Result |
|---|---|
| `node scripts/check-fe-i18n.mjs --area work` | **exit 0** — ids=959, en=959, failures=0 (tree literals 5688 baseline → 1557 total, other areas in flight) |
| Literal count, 88 non-test files of the group (same rule as `countLiterals`) | **0 in every file**, 0 `i18n-ignore` lines |
| `npx eslint <88 files + 3 changed tests> --max-warnings=0` | exit 0 |
| `npx tsc --noEmit` | exit 0 (whole tree, at time of run) |
| `npx vitest run` on the group dirs + `pages/admin/mcp` + `lib/permissionDenied*` | **50 files / 367 tests green** |
| `node scripts/check-fe-tokens.mjs` | OK (0 violations) |
| `node scripts/lint-copy-jargon.mjs <group files>` | OK, 0 hits |
| Size budgets (tsx 300 / ts 500) | no file over; `lib/workforceApi.ts` 499→469, `lib/approvalsApi.ts` 478, `pages/Devices.tsx` 286 |

## Files changed

- Edited: all files with literals in `components/{workforce,runs,workflows,approvals,devices,sessions,connections}/`, `pages/{Workforce,WorkforceOrgChart,WorkforceWorker,Runs,RunResult,Workflows,WorkflowDetail,WorkflowRun,ActivatedWorkflowDetail,Approvals,Tasks,Devices,DevicesDialogs,DevicesPairDialog,Sessions,MyConnections}.tsx`, `lib/{workforceApi,approvalsApi,approvalAmendments,devicesApi,deviceTestReplayApi,deviceWriteApi,mcpCredentialsApi,vendorOAuthApi,coworkDownload}.ts`.
- New: `src/i18n/en/work.json` (959 ids, sorted), `lib/workforceApi.messages.ts`, `lib/approvalsApi.messages.ts`, `components/workforce/{WorkerLifecycle,WorkerMembers}.messages.ts`, `components/approvals/ApprovalDecisionDialog.messages.ts`, `pages/Devices.messages.ts`.
- Already 0 / untouched: `lib/{ssoApi,sessionId,notifyRecipientsApi,deviceProbesApi,deviceStepApi}.ts`, `pages/workflowRunInputs.ts`, `components/runs/useRunLive.ts`, `components/workflows/workflowSettingsModel.ts`.
- Not written (orchestrator): `src/i18n/vi.json`, `scripts/.fe-i18n-baseline.tsv`.

Id count by slice: A 240 (`work.workforce.*`, `work.org-chart.*`, `work.worker.*`, `work.workforce-api.*`) · B 117 (`work.approvals.*`, `work.tasks.*`, `work.approvals-api.*`) · C 199 (`work.devices.*`, `work.cowork.*`, `work.devices-api.*`) · D 235 (`work.sessions.*`, `work.connections.*`, `work.connections-api.*`) · E 168 (`work.workflows.*`, `work.runs.*`, `work.run-result.*`).

## Literal count before → after (72 files with literals, total 1012 → 0)

`lib/deviceTestReplayApi.ts` 36→0 · `lib/approvalsApi.ts` 35→0 · `components/workforce/WorkerMembers.tsx` 32→0 · `pages/DevicesDialogs.tsx` 31→0 · `lib/workforceApi.ts` 31→0 · `pages/Devices.tsx` 30→0 · `components/workforce/WorkerPanels.tsx` 30→0 · `components/workforce/WorkerLifecycle.tsx` 28→0 · `pages/Workforce.tsx` 27→0 · `pages/Runs.tsx` 25→0 · `components/workforce/WorkerCreateDialog.tsx` 24→0 · `components/workforce/ProposalCard.tsx` 24→0 · `pages/DevicesPairDialog.tsx` 23→0 · `components/workforce/ProposeSkillTypeForm.tsx` 21→0 · `components/devices/WriteConfirmationsSection.tsx` 21→0 · `components/connections/CredentialList.tsx` 21→0 · `components/connections/ConnectionReadiness.tsx` 20→0 · `components/approvals/ApprovalDecisionDialog.tsx` 20→0 · `components/sessions/SessionDialogs.tsx` 18→0 · `components/sessions/NewSessionPanel.tsx` 18→0 · `components/sessions/LiveBrowserCapture.tsx` 18→0 · `components/runs/LoginWaitCard.tsx` 18→0 · `components/connections/VendorConnectForm.tsx` 18→0 · `pages/Approvals.tsx` 17→0 · `components/connections/CredentialRegisterForm.tsx` 17→0 · `pages/WorkflowRun.tsx` 16→0 · `lib/devicesApi.ts` 16→0 · `components/sessions/SessionCard.tsx` 16→0 · `components/sessions/RemediationPanel.tsx` 16→0 · `pages/WorkforceOrgChart.tsx` 15→0 · `pages/RunResult.tsx` 15→0 · `components/devices/StandingApprovalsSection.tsx` 15→0 · `components/connections/WorkflowConnectionsPanel.tsx` 15→0 · `lib/deviceWriteApi.ts` 13→0 · `components/workforce/ProposalDetailPanel.tsx` 12→0 · `components/sessions/sessionsModel.ts` 12→0 · `components/devices/CoworkDownloadCard.tsx` 12→0 · `components/connections/VendorConnectionTable.tsx` 12→0 · `components/workflows/ScheduleEditor.tsx` 11→0 · `pages/MyConnections.tsx` 10→0 · `lib/coworkDownload.ts` 10→0 · `components/runs/runFormModel.ts` 10→0 · `components/devices/StandingRevokeDialog.tsx` 10→0 · `components/connections/VendorConnectionsSection.tsx` 10→0 · `pages/Workflows.tsx` 9→0 · `pages/Tasks.tsx` 9→0 · `components/approvals/EgressBindingsPanel.tsx` 9→0 · `components/approvals/ApprovalAmendFields.tsx` 9→0 · `pages/WorkflowDetail.tsx` 8→0 · `pages/Sessions.tsx` 8→0 · `components/workflows/WorkflowStructure.tsx` 8→0 · `components/workflows/WorkflowParamSetsEditor.tsx` 8→0 · `components/workflows/WorkflowNotifyRecipientsEditor.tsx` 8→0 · `components/approvals/ApprovalOptionPicker.tsx` 8→0 · `lib/mcpCredentialsApi.ts` 7→0 · `components/workforce/WorkerCard.tsx` 7→0 · `components/workflows/ScheduleSummary.tsx` 7→0 · `pages/WorkforceWorker.tsx` 6→0 · `components/runs/RunLiveView.tsx` 6→0 · `pages/ActivatedWorkflowDetail.tsx` 5→0 · `components/runs/runLiveModel.ts` 5→0 · `components/approvals/TaskActionCard.tsx` 5→0 · `components/approvals/GovernanceBadges.tsx` 5→0 · `components/approvals/ApprovalList.tsx` 5→0 · `components/runs/TypedRunField.tsx` 4→0 · `components/runs/RunSummaryNumbers.tsx` 4→0 · `lib/approvalAmendments.ts` 3→0 · `components/workforce/OrgUnitTree.tsx` 3→0 · `components/sessions/useSessionsPage.ts` 3→0 · `lib/vendorOAuthApi.ts` 2→0 · `components/sessions/Modal.tsx` 1→0 · `components/runs/RunSummaryCard.tsx` 1→0 · 

## Shape changes / decisions (copy to spec §Design)

1. Exported label tables now hold descriptors, translated at render: `VISIBILITY_LABELS`, `WORKPLACE_LABELS`, `ORG_UNIT_KIND_LABELS` (workforceApi); `REASON_CATEGORY_LABELS`, `EGRESS_AUDIENCE_LABELS`, `EXTERNAL_CONTENT_LABEL/_HINT`, `OFF_SUGGESTED_LABEL`, `USE_TYPED_LABEL` (approvals; `RISK_LABELS` private → `riskLabel()`; `APPROVAL_NEEDS_YOU` replaced by two ICU messages); `CAPABILITY_LABELS`, `GRANT_MODE_LABELS`, `CONFIRMATION_MODE_LABEL`, `SENSITIVE_MASK`, `COWORK_TARGET_LABEL`, `CONFIRMATION_STATUS`/`STANDING_STATUS` = `{message, cls}` (devices); `CALLBACK_OUTCOME_LABEL` (connections); `MAP_STATUS_LABELS[].text`, `RUN_FIELD`, `NO_CHOICES_MESSAGE`, `MISSING_OPTIONS_MESSAGE` (runs). Helper functions still return strings.
2. `CREDENTIAL_STATUS_LABEL` keeps `.text` as a read-only getter (`t()` per read) + adds `.message` — same pattern as `NavItem` in stage 1, so admin's `McpCredentialsAdminPanel` (admin group) keeps working unedited.
3. `TaskActionCard`: "Mở {name}" with `t(item.message)` (stage-1 decision 1 follow-up).
4. `NO_PERMISSION_MESSAGE` → `noPermissionMessage()` in approvalsApi; none left in the group. `toLocale*` sites `ApprovalDecisionDialog.tsx:132` and `RunSummaryNumbers.tsx:11` → `fmtNumber`.
5. Counts that pluralise in EN use `{n, plural, other {# …}}` in the vi source too (structural equality); rendered Vietnamese unchanged. Two JSON-example messages escape braces with ICU quotes. RunResult rejected/failed sentences built from fragment messages; settled-approval sentence = one ICU `select`. Rendered vi identical, verified by unchanged tests.
6. Permission codes `workers.read`/`workers.publish` are a `{perm}` placeholder (literal would trip the bare-"worker" ban).
7. Glossary edge: `work.devices-api.replay.code-cancelled` (vi "Lượt chạy thử đã bị huỷ" — a device test replay, not a shift) → EN "The test shift (replay) was cancelled." to satisfy `required_extra` Lượt chạy→Shift. Reviewer: if "replay" wording is preferred, add a `glossary.allow` entry in `scripts/fe-i18n-rules.json` (not my file).
8. Local helper renames to avoid clashing with imported `t`: tenant query helper `t`→`tq` (mcpCredentialsApi, vendorOAuthApi), map var `t`→`u` (MyConnections).
9. `data-i18n="user-content"` on: worker/workflow/session/credential/vendor names, workflow descriptions + presentation, step names, run narrative, artifact/source file names, approval payload title/summary/why/ai_summary + editable input labels/notes, server usage messages, remediation description.

## EN terms not in the glossary (for review)

| vi | en |
|---|---|
| Phạm vi chia sẻ · Riêng tôi / Trong bộ phận / Toàn chuỗi / Toàn tập đoàn | Sharing scope · Only me / Within the unit / Whole chain / Whole group |
| Nơi làm việc · Máy chủ nền tảng / Máy người dùng | Workplace · Platform server / User's machine |
| Đang làm / Tạm dừng / Sắp ngừng / Đã lưu trữ | Working / Paused / Retiring soon / Archived |
| Khuôn cấu hình · Người được giao · Vòng đời · Sơ đồ tổ chức | Config template · Assigned people · Lifecycle · Org chart |
| Mức uỷ quyền · tự chạy | Delegation level · automatic |
| Phiếu duyệt (title / in sentences) · Việc chờ tôi | Approvals / approval request · My pending tasks |
| Vượt ngưỡng · Nội dung từ bên ngoài · hãng ngoài · Nhóm lý do | Over threshold · External content · external vendor · Reason category |
| Ngoại lệ quy trình · Sửa trước khi duyệt · Ngoài danh sách đề xuất · Dùng giá trị đã gõ · Mã nội dung | Workflow exception · Edit before approving · Not in the suggested list · Use typed value · Content hash |
| Tự duyệt · Thu hồi · Cấp quyền thư mục · Liên kết máy mới · máy · Phát link liên kết | Auto-approval · Revoke · Grant folder access · Link a new machine · machine · Issue link |
| Chỉ đọc / Đọc và ghi · Toàn đơn vị · mac chip Apple | Read only / Read and write · Whole organisation · Apple silicon Mac |
| Phiên · Cổng · Đơn vị · Kết nối của tôi · Mã truy cập · Thay mã · Ngắt kết nối | Session · Portal · Unit · My connections · Access token · Replace token · Disconnect |
| Văn bản ủy quyền · Gắn/Gỡ kết nối · Khắc phục · Phiên đích · Chuyển chủ · Tự làm mới · Ban công nghệ | Authorization text · Attach/Remove connection · Fix · Target session · Transfer owner · Auto-refresh · technology team |
| Worker (browser session pool) | browser service |
| lượt (map item) · Bước lặp · Danh sách chạy lặp · Lịch chạy · Tự động/Thủ công | Item · Repeating step · Repeat list · Schedule · Automatic/Manual |
| Chạy (submit) · Người chạy / Người tạo · Bị từ chối duyệt · Nhật ký · Chạy gần nhất | Start · Started by / Created by · Approval rejected · Log · Last shift |

Consistency for reviewer: "Tự duyệt các lần sau…" is rendered in both approvals (B) and devices (C) — compare the two EN strings.

## Tests changed (type change only, same strength)

- `components/approvals/ApprovalOptionPicker.test.tsx`, `ApprovalDecisionDialog.test.tsx`: compare `t(USE_TYPED_LABEL)` / `t(OFF_SUGGESTED_LABEL)`.
- `components/devices/CoworkDownloadCard.test.tsx`: compare `t(COWORK_FEED_MISSING)` / `t(COWORK_UNSUPPORTED_OS)`.

## Format helpers missing

None.

## Server-generated Vietnamese shown in these screens with no EN variant (inventory, backend NOT edited)

| Screen | API field | Backend source |
|---|---|---|
| Workforce / skill types | `GET /skill-types` `display_name`, `description` | `services/runtime/skill_types/__init__.py` (`register_skill_type`, vi only) |
| Workforce | `category_label` | `services/api/routes_workers.py:372` (`get_category_label(..., locale="vi")` hardcoded) |
| Skill-type proposals | error `detail` | `services/api/routes_skill_type_proposals.py` (73,159,206,220,307) + `str(exc)` from `skill_types/proposals.py` |
| Org chart | placeholder node "Chưa thuộc bộ phận" | `services/api/routes_org_chart.py:179` |
| Approvals | option `reason` "Không tải được danh sách: …" | `services/api/_approval_options.py:168` |
| Approvals | 422 `fields` errors · `payload.amendment_problem` | `services/runtime/approval_amendments.py` (60,155,160,356) · `services/runtime/workflow.py:1203` |
| Tasks (PAT wait) | `task.title`, `task.description` | `services/runtime/tools/mcp_person_pat.py:46,51` |
| Devices | error `detail` via `deviceErrorMessage` | `services/api/routes_device_grants.py:144-204`, `routes_device_write_confirmations.py:87,113,146`, `routes_devices.py:192,267`, `_devices_shapes.py:173`, `routes_device_test_replays.py:184`, `services/runtime/devices/capabilities.py:103-131` |
| Devices write confirmations | `summary.fields[].label` fallback "Ô {seq}" + payload errors | `services/runtime/devices/write_approvals.py:100,113,142,147,171` |
| Connections | `SkillUsage.message` | `services/runtime/tools/mcp_credentials_resolve.py:186` (`_message()`) |
| Connections | `consent.text` (MCP + personal) · vendor `consent.text` | `services/api/_mcp_credentials_view.py:27,35` · `services/runtime/tools/vendor_oauth.py:57` |
| Sessions | WS `{type:"error", message}` | `services/api/routes_sessions_ws.py:138` (`str(exc)`) |
| Runs | `run.error` (via `readableRunMessage`) | `services/runtime/devices/login_notice.py`, `devices/jobs_transitions.py:194` |
| Run result | `summary.numbers.counts` labels · `rules[].label` · `narrative` | `services/runtime/run_summary.py:64,194` · `services/runtime/ai/run_summary_narrative.py` |
| Workflow detail | `presentation.{overview,steps}` | `services/api/_v2_workflow_presentation.py` |
| Workflow run | input-options `error` · 422 `param_invalid` msg | `services/api/routes_v2_workflows.py` · `_run_start_service.py`, `routes_workflow_param_sets.py` |

Already bilingual (not a gap): canonical problem `detail`/`resolution` via `error_registry` + Accept-Language (`services/api/error_handlers.py:51-78`). Data, not copy: org-unit names (`member_label`), catalog/vendor/MCP `display_name`, step names, approval payload texts. Not found by grep: session remediation `description` source.

## Out of scope (other groups / follow-ups)

- Vietnamese still rendered in these screens from **misc**-owned helpers: `lib/labels.ts` (`fieldLabel`, `runStatusLabel`, `workflowStatusLabel`, `inputTypeLabel`, `runProgressNote`); **teach**-owned: `components/recording/paramRules.ts` (`relativeLabel`, `PARAM_REASON_LABELS`), `lib/teachRunResultApi.ts::countLabel`, `useTeachDeviceSteps.ts:161` (vi literal passed as fallback to `testReplayCreateErrorMessage`, whose fallback is now optional).
- Pre-existing, unchanged: standing approval `end_reason` shown as raw code ("Lý do: workflow_changed"); session `ttl_remaining` (seconds int) shown as bare number in "Còn {ttl}".
