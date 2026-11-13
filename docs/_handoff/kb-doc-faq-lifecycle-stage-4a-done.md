# kb-doc-faq-lifecycle — Stage S4a done (T-8 remainder: contracts + Portal typed client)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` (not edited) · 2026-10-27 · no commit · shared git index
> untouched (gates ran on a private `GIT_INDEX_FILE`). Reads: stage-1, 2-B/C/E, 3-D/F/G/H, 3W handoffs.

## Exit gate (run)
| Gate | Result |
|---|---|
| `make contracts-check` (private index holding `contracts/`) | **OK — contracts and generated clients are in sync** |
| `pytest test_kb_openapi_route_coverage.py test_kb_response_projection.py test_rbac_deny_envelope.py test_run_status_contract.py` (:5434 mutex, `-n 0`) | coverage **5/5 green** (was 2 red: 24 ops missing); 27 passed, **1 failed = `test_run_status_contract::…chat_card_schema…` — pre-existing**: same failure on clean `tmp/wt-base-check` (origin/ci `6a9d13aa`); chat-card schema/owner untouched here |
| `cd services/ui-v2 && npx vitest run src/lib` | **32 files / 366 tests passed** (+14 new); `src/components/kb` 30 files / 271 passed |
| `npm run check:fe` (lint `--max-warnings=0` + tokens + tsc + e2e tsc) | **exit 0** |
| `lint-guardrails.sh --staged` / `secret-scan.sh --staged` (private index) | ALL CLEAN / CLEAN |

## Files
| File | Change |
|---|---|
| `contracts/openapi/agentos-core.yaml` | +24 operations (all routes added on this branch), new tag `kb-lifecycle`, 6 shared query params `KbQuality*`, ~50 schemas (`KbRowVersion`, `KbStaleVersion`, `KbGateBlocked`, `KbFaqCancel/Remove/RowVersion/Created/DuplicateWarning`, `KbFaqOriginKind/SourceKind/RemovalCode`, `KbDocumentLifecycleStatus/Transition/DuplicateWarning/Dates*/Reupload*/…`, `KbReplacementConfirmResult`, `KbOcrText*`, `KbWarning*`, `KbRatio`, `KbQuality*`, `KbDepartmentMember*`, `KbCancelReason*`, `KbQualityThreshold*`, `KbLifecycleSetting*`). Changed: `KbFaqAction` (+cancel/remove/override_gate), `KbFaq` (+21 optional lifecycle cols), `KbFaqCreate` (+override), `KbFaqPatch`/`KbFaqRetract`/`KbFaqRequestChanges`/`KbApprovalDecision`/`KbApprovalReject` (`row_version` **required**, + override / reason_code / note), `KbApprovalDocumentDecision` (`row_versions` required), `KbApprovalFaqRow` (+row_version, allowed_actions), `KbDocument` (+10 lifecycle cols), `KbDocumentDetail` (+duplicate_warnings), `KbOcrReviewRequest/Result` (+row_version / lifecycle); restore/acknowledge/submit now have a `{row_version}` body; POST `/kb/faq` → `KbFaqCreated` + 409; PATCH `/kb/documents/{id}` documents 409 `USE_LIFECYCLE_ROUTE`. |
| `contracts/generated/{ts/openapi.ts, python/openapi_models.py}` | `make contracts-gen` (anonymous py classes `Kind9…` renumbered — no consumer imports them; checked) |
| `services/ui-v2/src/lib/kbLifecycleApi.ts` (NEW 199) · `kbLifecycleTypes.ts` (NEW 351) · `kbLifecycleApi.test.ts` (NEW, 12 tests) | below |
| `lib/kbFaqApi.ts` (471) · `kbFaqTypes.ts` (491) · `kbFaqLabels.ts` (211) · `kbFaqApi.test.ts` (+8) | FAQ lifecycle; `ERROR_CODE_MESSAGES` moved to `kbFaqLabels.ts` (budget) and extended |
| `lib/kbApi.ts` · `kbDocTypes.ts` (275) · `kbApi.test.ts` (+2) | document lifecycle fields, OCR review `row_version` |

## Client functions (all through `lib/http.ts::call`; base `/bff/api`)
**`kbLifecycleApi`** (`lib/kbLifecycleApi.ts`)
| Function | Method · path | Request → Response |
|---|---|---|
| `editDates(id, KbDocumentDatesInput)` | PATCH `/kb/documents/{id}/dates` | `{effective_from?, effective_to?, clear_effective_to?, row_version}` → `KbDocumentDatesResult {result:{document_id, transition\|null}, document}` |
| `removeDocument(id, {reason,row_version})` | POST `/kb/documents/{id}/remove` | → `KbDocumentTransitionResult {result: KbDocumentTransition, document}` |
| `previewReupload(id, rowVersion)` | POST `/kb/documents/{id}/reupload` (multipart, confirm=false) | → `{confirm_required:true, active_faq, manual_faq, message_vi}` |
| `confirmReupload(id, rowVersion, file)` | same (confirm=true + file) | → `{confirm_required:false, job_id, result:{cleared_faq, file_revision, row_version}}` — poll `kbApi.getJob` |
| `confirmReplacement(id, rowVersion)` | POST `/kb/documents/{id}/replacement/confirm` | → `{result:{outcome: cut_over\|deferred\|independent, old_id, new_id, new_serving, retracted_faq?}, document}` |
| `rejectReplacement(id, {reason,row_version})` | POST `…/replacement/reject` | → `KbDocumentTransitionResult` |
| `editOcrText(id, {text,row_version})` | PATCH `/kb/documents/{id}/ocr-text` | → `{document, status}` |
| `warningCounts()` / `listWarnings({kind?[], department?})` | GET `/kb/warnings/counts` / `/kb/warnings?kind=a,b&department=` | → `KbWarningCounts` / `KbWarningList {day, items: KbWarningItem[], counts}` |
| `qualityMetrics(KbQualityFilters)` / `qualityDocuments(+min_decided/limit/offset)` / `qualityBreaches(period, today?)` | GET `/kb/quality/metrics` · `/metrics/documents` · `/breaches` | → `KbQualityMetrics` (`KbRatio.value` null ⇒ "—", never 0 %) / `KbQualityDocumentPage` / `KbQualityBreaches` |
| `listDepartmentMembers` · `upsertDepartmentMember` · `patchDepartmentMember` | GET/POST `/kb/admin/department-members`, PATCH `/{id}` | `KbDepartmentMember*` |
| `listCancelReasons` · `upsertCancelReason` · `patchCancelReason` | GET/POST `/kb/admin/cancel-reasons`, PATCH `/{id}` | `KbCancelReason*` (`shared` ⇒ read-only, 409 `ROW_IS_SHARED`) |
| `listQualityThresholds` · `upsertQualityThreshold` · `patchQualityThreshold` | `/kb/admin/quality-thresholds` | `KbQualityThreshold*` |
| `listLifecycleSettings` · `putLifecycleSetting(key, {value, department_slug?})` | GET / PUT `/kb/admin/lifecycle-settings/{key}` | `KbLifecycleSetting*` (`tenant_wide_keys` refuse a department) |

**`kbFaqApi`** (`lib/kbFaqApi.ts`) — NEW `cancelFaq(id, {reason_code, note?, row_version})` → POST `/kb/faq/{id}/cancel`; `removeFaq(id, {reason, row_version})` → POST `/kb/faq/{id}/remove`. Changed (trailing optional args, existing callers still compile): `patchFaq(id, {…, row_version, override_gate?, override_reason?})`, `retractFaq(id, reason, rowVersion?)`, `restoreFaq(id, rowVersion?)`, `acknowledgeFaq(id, rowVersion?)`, `requestChanges(id, note, rowVersion?)`, `submitFaq(id, rowVersion?)`, `approveFaq(id, note, rowVersion?, {override_gate, override_reason})`, `rejectFaq(id, reason, {reason_code, note, row_version})` (alias of cancel), `approveDocument(docId, {stage, note, row_versions})`, `createFaq` → `KbFaqCreated` (`warnings[]`). `deleteFaq` kept **@deprecated** (route gone — D-13; `FaqRowActions.tsx` still references it).
**`kbApi`** — `getDocument` → `KbLifecycleDocumentDetail` (+lifecycle cols, `duplicate_warnings`); `listDocuments` rows `KbLifecycleDocument`; `reviewOcrDocument(id, decision, {row_version?, note?})` → `KbOcrReviewLifecycleResult` (+`lifecycle`).

## Error helpers + labels
- `faqErrorBody<T>(err)` (NEW, one parser for `{detail:{…}}`), `staleVersionOf(err)` → `KbStaleVersion {edited_by, updated_at, current_row_version, message_vi}` | null, `gateBlockedOf(err)` → `KbGateBlocked {reason, mismatch, message_vi}` | null (kbFaqApi); `isUseLifecycleRoute(err)` (kbLifecycleApi). Existing `faqErrorCode` / `faqErrorMessage` work for every new route (same envelope).
- `kbFaqLabels.ts`: `ERROR_CODE_MESSAGES` (+26 codes: STALE_VERSION, GATE_BLOCKED, FAQ_TERMINAL, FINAL_STAGE_ONLY, FORBIDDEN_DEPARTMENT, ADMIN_READ_ONLY, OVERRIDE_FORBIDDEN, SEND_BACK_DISABLED, NOT_PUBLISHED, DOCUMENT_NOT_ELIGIBLE, USE_LIFECYCLE_ROUTE, LEAD_ONLY, FORBIDDEN_LEVEL, DOCUMENT_TERMINAL, DOCUMENT_SERVING, NOT_LIFECYCLE_MANAGED, NOT_A_REPLACEMENT, REPLACEMENT_NOT_READY, ALREADY_CONFIRMED, REPLACEMENT_RESOLVED, REPLACEMENT_IN_PROGRESS, DOCUMENT_NOT_IN_OCR_REVIEW, EXPIRY_PASSED, SELF_GRANT_FORBIDDEN, ROW_IS_SHARED, MEMBER_ALREADY_ACTIVE) — fallback only; `message_vi` from the server wins. `faqActionLabel` + `cancel`/`remove`/`override_gate`; NEW `faqOriginKindLabel`, `faqRemovalCodeLabel` (re-exported by kbFaqApi). `KB_DOCUMENT_TERMINAL_STATES` in kbDocTypes.

## What S4b (UI) must use, per spec item
| Spec | Use |
|---|---|
| R-1 / D-1 document states | `doc.lifecycle_status` (null = pre-lifecycle: hide lifecycle buttons), `KB_DOCUMENT_TERMINAL_STATES`, `serving`, `display_code` |
| R-7 Huỷ / R-8 Gỡ FAQ | buttons from `row.allowed_actions` (`cancel`, `remove`) → `cancelFaq` / `removeFaq`; codes from `listCancelReasons` (`requires_note`, `ocr_only`) |
| R-10 / R-10b gate | catch `gateBlockedOf(err)`; show `mismatch`; offer override only if `allowed_actions` has `override_gate` → resend `approveFaq(…, {override_gate:true, override_reason})` / `patchFaq` |
| D-12 / BR-19 concurrency | pass `row.row_version` on **every** write (`row_versions` map for `approveDocument`); `staleVersionOf(err)` → "Đã được X xử lý lúc T", refetch |
| UC13 add FAQ | `createFaq` → show `warnings[]` (non-blocking) |
| UC3/UC4 OCR | `reviewOcrDocument(id, decision, {row_version})`, `editOcrText` |
| UC5/UC12, UC6, UC8, UC11 | `removeDocument`, `previewReupload` → `confirmReupload` → `getJob`, `confirmReplacement`/`rejectReplacement`, `editDates`; PATCH `/kb/documents/{id}` on a managed doc ⇒ `isUseLifecycleRoute` |
| R-22 layer 1 | `getDocument(id).duplicate_warnings` (`suggest_replacement`) |
| R-15 / BR-06 warnings | `warningCounts` (badge), `listWarnings` |
| R-19 / D-11 quality | `qualityMetrics`, `qualityDocuments`, `qualityBreaches` (show `M7.reasons[].counts_for_ai=false`, `flagged_manual_review`, `gate_overridden` apart) |
| D-5 / D-7 / D-15 config | `kbLifecycleApi.*DepartmentMember*`, `*CancelReason*`, `*QualityThreshold*`, `*LifecycleSetting*` |

## Autonomous decisions
1. `row_version` is **required** in the contract request schemas (server refuses without it) but **optional** in the legacy TS signatures so current components compile; new functions require it. → after S4b wires every caller, make the TS params required (ledger candidate).
2. Lifecycle columns are optional on `KbFaq`/`KbDocument` (contract and TS) — present on list/detail/write rows today, but `KbDocument` is shared with chat screens; `KbFaqCreated.warnings` optional in TS for the same reason (a component test mocks the old shape).
3. Document lifecycle fields live in `kbDocTypes.ts` as `KbDocumentLifecycleFields` / `KbLifecycleDocument` (no edit to `kbTypes.ts`, outside the brief).
4. `deleteFaq` kept + `@deprecated` instead of removed (a component outside this slice still references it).
5. New tag `kb-lifecycle` for warnings / quality / lifecycle config.

## For S4b / S5
- `FaqRowActions.tsx` / `FaqApprovalActions.tsx` / `FaqEditDialog.tsx` / `FaqRequestChangesDialog.tsx` call writes WITHOUT `row_version` ⇒ every one is a 422 against the current API until S4b passes it.
- `faqStatusLabel('rejected')` still says "Từ chối" (lifecycle wording = Huỷ) — UI copy decision for S4b.
