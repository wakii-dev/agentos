# ui-i18n-en — Stage 2 · area `admin` (T-7) — done

> Spec `docs/specs/ui-i18n-en.html` · brief `stage2-brief.md` · branch `feat/1485-ui-i18n-en` · 2026-10-31 · not committed.
> Executed as 5 parallel slices (A guard/audit/proposals · B mcp · C admin shell/users/rbac/capabilities · D settings panels · E org panels + `lib/adminApi.ts`), no shared files; EN merged by the admin agent into `src/i18n/en/admin.json`.

## Exit gate (run 2026-10-31)

| Check | Result |
|---|---|
| `node scripts/check-fe-i18n.mjs --area admin` | In the live worktree it **cannot run yet**: `formatjs extract` aborts on another group's in-progress file (`components/teach/useTeachFormDraft.ts:30` non-literal `defaultMessage`; earlier `lib/coworkDownload.ts`). Run on a snapshot = `HEAD` + only the admin files + `admin.json` (`--root <snapshot>`): **OK, failures=0, ids=1035, en=1035**. |
| Literal count, every admin file | **0** (verbose grep over the group = 0 lines), **0 `i18n-ignore`** |
| `npx eslint <78 admin files> --max-warnings=0` | exit 0 |
| `npx tsc --noEmit` | 0 errors (last run; earlier runs showed errors only in other groups' files: `lib/coworkDownload.ts`, `pages/DevicesPairDialog.tsx`, `VendorConnectionsSection.tsx`, `Workforce.tsx`) |
| `npx vitest run` admin/guard/audit/pages-admin + SkillTypeProposals, adminApi, auditApi, permissionDeniedMappers, Settings, RunResult tests | **24 files / 234 tests green** |
| `check-fe-tokens.mjs` | OK (0 violations) |
| `lint-copy-jargon.mjs` (78 files + `admin.json`) | OK, 0 hits |

## Files changed (services/ui-v2/src)

Edited (66): `components/admin/{AdminPage,DepartmentsPanel,DomainCreateForm,DomainGovernancePanel,DomainsPanel,IntentSettingsPanel,KbSettingRow,KbSettingsPanel,NotifyRecipientDomainsPanel,PackTableEditor,PackTablesPanel,PolicyThresholdsPanel,RbacMatrixPanel,RolePicker,SsoProviderCreateForm,SsoProvidersPanel,TeachLessonSettingsPanel,TenantDomainsPanel,TenantFlagsPanel,TenantsPanel,UserCreateForm,UsersPanel,WorkflowOcrSettingsPanel}.tsx`, `components/audit/AuditTimeline.tsx`, `components/guard/{GuardEventsTable,GuardPolicyEditor,GuardStatsCards}.tsx`, `lib/{adminApi,adminKbSettingsApi,auditApi,capabilitiesApi,guardApi,mcpAdminApi,mcpEndpointsApi}.ts`, `pages/{Audit,GuardAdmin,SkillTypeProposals}.tsx`, `pages/admin/Admin{Capabilities,Departments,Domains,McpServers,Policies,Rbac,ReferenceTables,Settings,Tenants,Users}.tsx`, `pages/admin/capabilities/{CardEditForm,CardLangView,CardReviewItem,CardReviewPanel,CurationQueuePanel,RegistryPanel,reviewShared}.tsx`, `pages/admin/mcp/{McpCredentialsAdminPanel,McpEndpointForm,McpEndpointsPanel,McpServerCard,McpServerForm,McpServersPanel,McpToolLabelForm,McpToolsTable,VendorProfileForm,VendorProfilesPanel,mcpShared}.tsx`, `pages/admin/mcp/credentialHeaders.ts`, test `pages/admin/capabilities/capabilities.test.tsx`.
New (12, descriptors split out for the size budget): `components/admin/{Departments,DomainGovernance,Domains,KbSettings,NotifyRecipientDomains,SsoProviders,TenantDomains,Tenants}Panel.messages.ts`, `components/admin/usersRbac.messages.ts`, `components/audit/AuditTimeline.messages.ts`, `lib/adminApi.messages.ts`, `pages/admin/capabilities/capabilities.messages.ts`.
EN: `src/i18n/en/admin.json` (**1035 ids**, flat, sorted). Largest tsx now 276 LOC (AuditTimeline); `lib/adminApi.ts` 498 → 453.
Unchanged (no literals): `lib/guardTypes.ts`, `lib/admin{Intent,PackTables,TeachLesson,WorkflowOcr}SettingsApi.ts`, `components/admin/adminUi.tsx`.

## Literal count before → after (all → 0)

KbSettingsPanel 69 · auditApi 47 · TenantsPanel 41 · DepartmentsPanel 37 · VendorProfilesPanel 36 · adminApi 36 · DomainGovernancePanel 36 · PackTablesPanel 34 · UsersPanel 32 · DomainsPanel 27 · McpServersPanel 26 · McpEndpointsPanel 26 · McpEndpointForm 24 · GuardEventsTable 24 · RbacMatrixPanel 24 · CardReviewItem 23 · McpToolsTable 22 · RegistryPanel 21 · WorkflowOcrSettingsPanel 21 · TenantFlagsPanel 21 · CardReviewPanel 20 · GuardPolicyEditor 20 · SsoProvidersPanel 20 · McpServerForm 19 · McpServerCard 19 · CurationQueuePanel 19 · SkillTypeProposals 19 · AuditTimeline 19 · TenantDomainsPanel 19 · IntentSettingsPanel 19 · McpCredentialsAdminPanel 18 · guardApi 18 · GuardStatsCards 18 · PolicyThresholdsPanel 17 · NotifyRecipientDomainsPanel 16 · mcpEndpointsApi 15 · TeachLessonSettingsPanel 15 · CardEditForm 14 · PackTableEditor 14 · KbSettingRow 14 · VendorProfileForm 13 · DomainCreateForm 13 · capabilitiesApi 12 · UserCreateForm 12 · AdminPage 12 · mcpAdminApi 11 · SsoProviderCreateForm 11 · McpToolLabelForm 10 · GuardAdmin 7 · reviewShared 6 · CardLangView 6 · AdminCapabilities 6 · Audit 6 · adminKbSettingsApi 6 · credentialHeaders 4 · mcpShared 2 · 9 × `pages/admin/Admin*.tsx` 2 · RolePicker 1. **Total 1,286 → 0.**

## Shape / behaviour notes for the reviewer

- `ADMIN_SECTIONS` (read by shell `Settings.tsx`, `AppShell.tsx`) uses the stage-1 NavItem pattern: `message` + read-only `label` getter; `ADMIN_SECTION_MESSAGES` exported and reused as page titles.
- Exported functions keep `string` return (translate at call): `adminErrorMessage`, `statusLabel`, `flagLabel`, `flagDescription`, `sourceLabel`, `guardErrorMessage`, `settingInputError`, `capabilityErrorMessage`, `auditErrorMessage`. New: `actionLabel()`, `directionLabel()` (guardApi), `sortedEventTypes()` (auditApi — sorts by the current locale at call time; `KNOWN_EVENT_TYPES` is now declaration order, not pre-sorted at module load).
- Tables consumed only inside the group became descriptors: guard `CATEGORY/ACTION/DIRECTION_LABELS`, audit `EVENT_META`, mcp `EFFECTS_LABEL`, `LABEL_SOURCE_LABEL`, `TOKEN_STRATEGY_LABEL`, `SOURCE_LABEL`, `ZONE_LABEL`, `ENDPOINT_STATUS_LABEL.text`, `AUTH_METHOD_LABEL`, `UNRESOLVED_LABEL`, capabilities `CARD_STATUS_LABEL` (`{message, cls}`), `CARD_KIND_LABEL`, adminApi `FLAG_LABELS`, `FLAG_DESCRIPTIONS`, `SOURCE_LABELS`, `REDACTION_FIELD_LABELS`.
- Placeholder `{tenant}` renamed to `{entity}` wherever it appears (the banned-term check matches the word inside the EN placeholder); Vietnamese renders identically.
- Literal `<hãng>`, `<môi trường>`, `<nhãn>` in hints are ICU-quoted (`'<hãng>'`) so they are not parsed as tags; on-screen text unchanged.
- Shared id `admin.settings-shared.tenant-field` ("Chuỗi (tenant)" → "Legal entity") reused by the D panels.
- `data-i18n="user-content"` on user-typed data: guard redacted text, audit actor/payload lines, card names/purpose/keywords/examples, user/chain cells, registry names, permission labels, mcp owner/server name/tool description/override reason/vendor name/version history.
- Local loop variables named `t` were renamed so they do not shadow `t()`.

## Tests changed

- `pages/admin/capabilities/capabilities.test.tsx`: `toContainEqual({to,label,capability})` → `toContainEqual(expect.objectContaining({to,label,capability}))` because `AdminSection` gained a `message` field (type change); same three values asserted. No other test edited.

## EN terms not in the glossary (vi → en)

| vi | en |
|---|---|
| Chuỗi (tenant) / chuỗi | Legal entities / legal entity |
| Riêng tenant | "Legal entity override" (guard policy source) · "Legal entity only" (settings scope) — **two wordings, unify?** |
| An toàn nội dung | Content safety |
| Nhật ký | Audit log (page) · Log (guard tab) |
| Chặn / Cho phép / Chuyển hỗ trợ | Block / Allow / Escalate to support |
| Đầu vào / Đầu ra · Hướng / Nhóm | Input / Output · Direction / Category |
| Đề xuất loại kỹ năng | Skill type proposals |
| Chờ duyệt | Awaiting review (proposals) · Awaiting approval (audit) |
| Đã rút · Người làm · Câu (đã che) | Withdrawn · Actor · Message (masked) |
| Đầu mối hỗ trợ · Mặc định nền tảng | Support contact · Platform default |
| Phiếu duyệt · Gọi hệ thống · Phiên đăng nhập | Approval request · System call · Sign-in session |
| Kết nối hệ thống · Cổng MCP · Làm mới danh mục | System connections · MCP gateway · Refresh catalog |
| Mức uỷ quyền (tối đa) | (Maximum) delegation level |
| Nguồn nhãn · Danh sách cho phép | Label source · Allow list |
| Hồ sơ hãng ngoài · Vùng: Nội bộ / Hãng ngoài | External vendor profiles · Zone: Internal / External vendor |
| Ngưng / Bật lại · Thu hồi | Retire / Turn back on · Revoke |
| Đang gọi · Gọi chéo sang | In use · Cross-calling |
| Ngưỡng duyệt · Quyền theo vai trò | Approval thresholds · Role permissions |
| Lĩnh vực (& tuân thủ) · Nhóm nghiệp vụ | Domain(s & compliance) · Business group |
| Năng lực & thẻ mô tả · Thẻ năng lực | Capabilities & description cards · Capability card |
| Bảng tra cứu · Gói · Phát hành lại | Reference tables · Pack · Republish |
| Câu ví dụ · Không phải việc này | Example phrases · Not this task |
| Hỏi đáp quy định · Đồng bộ lại chỉ mục | Policy Q&A · Resync index |
| Sàn admin | Admin floor (**review**) |
| Mật khẩu tạm | Temporary password |
| Kho văn bản · Nạp tài liệu · Xếp hạng lại | Knowledge base · Ingestion · Reranking / Reranker |
| Cổng bằng chứng · Định tuyến ý định | Evidence gate · Intent routing |
| Ngân sách bài dạy · Lượt dạy · Lưu giữ tệp | Lesson budget · Teaching session · File retention |
| Cờ tính năng · Hành động thật · Nhạy cảm bảo mật | Feature flags · Live action · Security-sensitive |
| Ca kiểm chạy lại | Regression test cases |
| Mỗi worker (ingestion process) | Per ingestion process |
| Che (PII) / policy che dữ liệu · Ràng buộc lĩnh vực | Mask / Data masking policy · Domain binding |
| Mã (slug) · Nhãn phụ · Đang dùng / Đã tắt | Code (slug) · Sub-label · Active / Disabled |
| Tự duyệt | Standing approval / Auto-approve |
| Bộ soạn quy trình · Cổng vào | Workflow composer · Intake |
| Nhà cung cấp SSO · Miền email | SSO provider · Email domain |

## Format helpers missing

None. Only `intlLocale()` was needed (audit sort). No `NO_PERMISSION_MESSAGE` use remained except `guardApi.ts` → `noPermissionMessage()`.

## Out of scope / for the orchestrator

- The live `--area admin` gate is blocked by teach/work in-progress files (formatjs extract aborts tree-wide); rerun after all stage-2 agents finish.
- `McpCredentialsAdminPanel` reads `CREDENTIAL_STATUS_LABEL[...].text` from `lib/mcpCredentialsApi.ts` (work group, being changed) — type-checks against the current version; recheck after work lands.
- Pre-existing duplicate-key `""` React warning in PackTables tests (two empty column headers at HEAD).
