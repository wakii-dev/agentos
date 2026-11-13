# kb-doc-faq-lifecycle v2 — Stage S8 · Agent F · T-18 done (OpenAPI contract + Portal typed KB clients)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 (R-25…R-53 · D-16…D-25 · T-18) · reads the S6-A, S6-B, S7-B…F handoffs.
> Branch `feat/kb-doc-faq-lifecycle`, worktree `tmp/wt-kb-lifecycle`. **Not committed.** Real git index NOT touched:
> 4 new FE files are untracked (orchestrator `git add`): `services/ui-v2/src/lib/kbChatSwitchApi.ts`,
> `kbChatSwitchApi.test.ts`, `kbChatSwitchTypes.ts`, `kbUnansweredTypes.ts`.

## Location (rules §13.1)
Harness boundary = **Validation** (contract ↔ server, drift gate) + the Portal's typed client (canonical path `lib/http.ts`
`call`/`qs`, types in `*Types.ts`, labels in `kbLabels.ts` / `kbFaqLabels.ts` / `kbQualityLabels.ts`). Every shape below was
read from the route / store code, not only from the handoffs (code wins). Templates: existing KB entries of
`agentos-core.yaml` (`KbErrorEnvelope`, `KbStaleVersion`, `KbForbidden` / `KbConflict` responses, cursor `{entries|items,
next_cursor, has_more}`), `kbLifecycleApi.ts` + `kbLifecycleApi.test.ts` (client + vitest style).

## Files changed
| File | Change |
|---|---|
| `contracts/openapi/agentos-core.yaml` | +14 operations, ~20 new schemas, ~40 descriptions / enums / fields updated (tables below) |
| `contracts/generated/ts/openapi.ts`, `contracts/generated/python/openapi_models.py` | regenerated (`make contracts-gen`); Rust/schemas.ts unchanged (no JSON-Schema change) |
| `services/ui-v2/src/lib/kbChatSwitchTypes.ts` · `kbChatSwitchApi.ts` · `kbChatSwitchApi.test.ts` | **new** — kill switch client (6 routes) + 8 tests |
| `services/ui-v2/src/lib/kbUnansweredTypes.ts` | **new** — the unanswered block moved out of `kbFaqTypes.ts` (500-LOC budget: 498 → 476), re-exported there, + v2 fields |
| `kbFaqTypes.ts` | `cancel_by` / `cancel_level` (`KbFaqCancelBy`, `KbFaqCancelLevel`), gate-log `department_slug` + `origin` (`KbGateLogOrigin`), `GO_LE` |
| `kbFaqApi.ts` | `listGateLog({decision, origin, limit})`, `GO_LE` doc, re-exports `faqCancelByLabel`, `faqCancelLevelCodeLabel`, `gateOriginLabel` |
| `kbFaqLabels.ts` | 23 v2 error-code messages, `GO_LE` label, cancel_by / cancel_level / gate-origin labels |
| `kbFeedbackTypes.ts` | `department_slug`, `answer_source` (`KbFeedbackAnswerSource`, `KbFeedbackSourceKind`) + `answerSourceLabel` |
| `kbWorklistApi.ts` | quarantine item `document_id`, `document_display_code`, `document_title`, `department_slug`; param `document_id` |
| `kbDocTypes.ts` | `processing_warning` (`KbDocumentProcessingWarning`), `KbDocLinkUnreadable(Reason)`, `KbDuplicateCheckInput/Result`, link docs (R-33) |
| `kbLifecycleTypes.ts` | warning kind `faq_over_sla` (+ `sla`, `count`, `faq`), `excluded_departments` on the 3 quality responses, setting keys `faq_review_sla_business_days` / `role_label_author` / `role_label_lead`, `KbLifecycleSettingWritten` (`previous_value`) |
| `kbLifecycleApi.ts` | `duplicateCheck()`, `linkUnreadableOf(err)`, `putLifecycleSetting` → `KbLifecycleSettingWritten` |
| `kbVerdict.ts` / `kbTypes.ts` | verdict `paused`, `TIER_PAUSED` (re-exported) |
| `kbLabels.ts` | `paused` verdict + tier label ("Chatbot tạm dừng"), `faq_over_sla` warning label |
| `kbQualityLabels.ts` | `SETTING_INFO` for the 3 new keys, `kind: "label"` |
| `kbShorthandTypes.ts` / `kbShorthandApi.ts` | v2 dictionary: `KbDictionaryLevel`, `my_level`, row `group_id` / `row_version`, `KbSynonymSet*`, `KbSynonymSuggestion`, `KbDictionaryImport*`; API `listSynonymSets`, `getSynonymSet`, `createSynonymSet`, `putSynonymSet`, `transitionSynonymSet`, `importDictionary` (form `mode`), `suggestSynonymSets`; labels `dictionaryLevelLabel`, `dictionaryCanReview`, `dictionaryImportActionLabel`, `dictionaryImportReasonLabel`, `DICTIONARY_IMPORT_MODES`, `synonymSkipReasonLabel` |
| tests `kbApi.test.ts`, `kbFaqApi.test.ts`, `kbLabels.test.ts`, `kbLifecycleApi.test.ts`, `kbWorklistApi.test.ts` | v2 cases (below); `HR_GO_LE` → `GO_LE` |

## Contract — new operations (all `operationId: kb_*`, 200 + 401 declared, bare paths, default `bearerAuth`)
| Method · path | operationId | Perm | Request → 200 | Errors in the entry |
|---|---|---|---|---|
| GET `/kb/chat-switch` | `kb_get_chat_switch` | kb.admin | → `KbChatSwitchState` | 403 |
| GET `/kb/chat-switch/notice` | `kb_get_chat_switch_notice` | kb.read | → `KbChatSwitchNotice` | 403 |
| POST `/kb/chat-switch/off` | `kb_chat_switch_off` | kb.config | `KbChatSwitchOff` → `KbChatSwitchState` | 422 `VALIDATION_ERROR` (`fields.*`), 409 `STALE_VERSION` / `INVALID_TRANSITION` |
| POST `/kb/chat-switch/on` | `kb_chat_switch_on` | kb.config | `KbChatSwitchOn` → `KbChatSwitchState` | same |
| PUT `/kb/chat-switch/message` | `kb_put_chat_switch_message` | kb.config | `KbChatSwitchMessage` → `KbChatSwitchState` | 422, 409 `STALE_VERSION` / `SWITCH_NOT_INITIALISED` |
| GET `/kb/chat-switch/log` | `kb_list_chat_switch_log` | kb.admin | `?limit&cursor` → `KbChatSwitchLogPage` | 400 `INVALID_CURSOR` / `OFFSET_PAGINATION_UNSUPPORTED` |
| POST `/kb/documents/duplicate-check` | `kb_duplicate_check` | kb.admin | `KbDuplicateCheckBody` → `KbDuplicateCheckResult` (items = existing `KbDocumentDuplicateWarning`) | 422 `VALIDATION_ERROR` / `DEPARTMENT_REQUIRED` |
| GET `/kb/shorthand/synonym-sets` | `kb_list_synonym_sets` | kb.admin + level | `?status&q&limit` → `KbSynonymSetList` | 403, 422 |
| POST `/kb/shorthand/synonym-sets` | `kb_create_synonym_set` | kb.admin + level | `KbSynonymSetCreate` → `KbSynonymSet` | 403/409/422 (set error list) |
| GET `/kb/shorthand/synonym-sets/{group_id}` | `kb_get_synonym_set` | kb.admin + level | → `KbSynonymSet` | 404 `SYNONYM_SET_NOT_FOUND` |
| PUT `/kb/shorthand/synonym-sets/{group_id}` | `kb_put_synonym_set` | Cấp 2 / admin | `KbSynonymSetPut` → `KbSynonymSet` | 403/404/409/422 |
| POST `…/{group_id}/approve` · `/reject` · `/reuse` | `kb_{approve,reject,reuse}_synonym_set` | Cấp 2 / admin | optional `KbSynonymSetVersion` → `KbSynonymSet` | 403/404/409 `INVALID_TRANSITION` / `STALE_VERSION`/422 |

Set error list in the entries: 403 `DICTIONARY_FORBIDDEN` / `DICTIONARY_LEAD_REQUIRED` (`level`); 404 `SYNONYM_SET_NOT_FOUND`;
409 `SHARED_ENTRY_READONLY`, `SYNONYM_TERM_TAKEN` (`term`, `group_id`), `TERM_EXISTS`, `STALE_VERSION`, `INVALID_TRANSITION`;
422 `SYNONYM_SET_SIZE` (`size`), `VALIDATION_ERROR`.

## Contract — changed entries
| Entry | Change |
|---|---|
| response `KbForbidden` | description lists `DEPARTMENT_REQUIRED`, `FORBIDDEN_DEPARTMENT` (eval refused to everyone), `DICTIONARY_FORBIDDEN`, `DICTIONARY_LEAD_REQUIRED` |
| POST `/kb/chat` + `KbChatDoneFrame` | kill-switch paragraph; `verdict` `paused`, `tier` `paused`; `KbMessage.verdict/tier` notes (paused row: verdict NULL, tier paused) |
| GET `/kb/feedback`, `/summary` | department scope; `KbFeedbackItem` + required `department_slug`, `answer_source` (new `KbFeedbackAnswerSource`) |
| GET `/kb/unanswered`, `/export` | department scope; `KbUnansweredItem` + required `department_slug`, `created_faq_id`, `created_faq_code`, `created_faq_status` |
| POST `/kb/faq/{id}/retract` · `/restore` · `/acknowledge` | 409 `RETRACT_DISABLED` / `RESTORE_DISABLED` / `ACKNOWLEDGE_DISABLED` under a chain |
| POST `/kb/faq/{id}/remove`, `KbFaqRemovalCode` | `HR_GO_LE` → `GO_LE` |
| `KbFaq` | + `cancel_by` (`AUTHOR`/`LEAD`/null), `cancel_level` (`CAP_1`/`CAP_2`/null) |
| GET `/kb/gate-log`, `KbGateLogEntry` | query `origin` (`human`/`system`); entry + required `department_slug`, `origin`; decision enum + `overridden` (was served, missing) |
| GET `/kb/approval/chain` | no-category `can_act` / `can_edit_here` = levels in any token department |
| POST/PATCH `/kb/approval/stages*` | 409 `CHAIN_FIXED` (POST gained a `409` response) |
| POST/PATCH `/kb/categories*` | permission **kb.config**; 422 `DEPARTMENT_REQUIRED` |
| POST/PATCH `/kb/scopes*` | permission **kb.config** |
| POST `/kb/documents` (`KbUploadForm`) | `effective_from` / `doc_code` required (422 `EFFECTIVE_FROM_REQUIRED` / `DOC_CODE_REQUIRED`), 403 `FORBIDDEN_DEPARTMENT` on `supersedes_id`, SHA-256 recorded |
| PATCH `…/dates`, POST `…/reupload` | 422 `EFFECTIVE_FROM_REQUIRED` |
| GET `/kb/documents` + `KbDocument` | `processing_warning` (`KbDocumentProcessingWarning`); department-scoped, file-hash-aware duplicates |
| POST `/kb/documents/link` | `link_only` removed: `mode` enum `[auto]`; 422 `QMS_UNREADABLE` (`KbDocLinkUnreadable`, `KbDocLinkUnreadableReason`); `KbDocLinkResult` = ingest-only (`reason`/`reason_text`/`document` null); `KbDocLinkAudience/Scope/Document` removed (unreferenced); `KbDocumentStatus` note: `link_only` legacy only |
| `KbWarningKind` / `KbWarningItem` | `faq_over_sla` + `sla`, `count`, `faq[]` |
| GET `/kb/quality/metrics` · `/documents` · `/breaches` | `excluded_departments` (required on the 3 schemas); OQ-16 + 403 `FORBIDDEN_DEPARTMENT` text |
| `/kb/admin/lifecycle-settings*` | keys `faq_review_sla_business_days`, `role_label_author`, `role_label_lead`; PUT → `KbLifecycleSettingWritten` (`previous_value`), schedule keys shared + 503 `SCHEDULE_UPDATE_FAILED` (`503` response added) |
| GET `/kb/tables` · `KbTableQuarantined` · `KbWorklistCounts` | query `document_id`; item `document_id`, `document_display_code`, `document_title`, `department_slug`; badges scoped |
| POST `/kb/sources`, PATCH `/kb/sources/{id}`, PUT `…/credential`, POST `…/sync` | 409 `SOURCE_SYNC_DISABLED` (409 response added where missing) |
| `/kb/shorthand` GET/POST/PATCH/mine/import/synonyms-mine | v2 levels; `KbShorthandList.my_level` (`KbDictionaryLevel`); `KbShorthandRow` + `group_id`, `row_version`; POST → `KbShorthandCreated` (`set`), status default null; PATCH 409 `SHARED_ENTRY_READONLY` (was `SHORTHAND_SHARED_READONLY`), `TERM_EXISTS`, `SYNONYM_TERM_TAKEN`, 422 `EXPANSION_REQUIRED`; import form `mode` (`KbShorthandImportMode` keep/overwrite), new `KbShorthandImportRow/Summary/Applied/Result` (actions new/overwrite/skip/error + `reason`); synonyms/mine `proposed`/`skipped`/`sample` = `KbSynonymSuggestion[]`; `KbShorthandImportConflict` + `KbSynonymSkipped` removed |

## Error codes → Vietnamese labels (`kbFaqLabels.ERROR_CODE_MESSAGES`, fallback when `message_vi` is missing)
`DEPARTMENT_REQUIRED`, `CHAIN_FIXED`, `EFFECTIVE_FROM_REQUIRED`, `DOC_CODE_REQUIRED`, `QMS_UNREADABLE`, `SCHEDULE_UPDATE_FAILED`,
`SOURCE_SYNC_DISABLED`, `RETRACT_DISABLED`, `RESTORE_DISABLED`, `ACKNOWLEDGE_DISABLED`, `LIFECYCLE_DOC_IMMUTABLE`, `TERM_EXISTS`,
`SYNONYM_SET_SIZE`, `SYNONYM_TERM_TAKEN`, `SYNONYM_SET_NOT_FOUND`, `SHARED_ENTRY_READONLY`, `EXPANSION_REQUIRED`,
`DICTIONARY_FORBIDDEN`, `DICTIONARY_LEAD_REQUIRED`, `SHORTHAND_IMPORT_FILE_INVALID`, `SWITCH_NOT_INITIALISED`, `INVALID_CURSOR`
(`FORBIDDEN_DEPARTMENT`, `STALE_VERSION`, `INVALID_TRANSITION`, `SEND_BACK_DISABLED` already existed).
Other labels: verdict/tier `paused` "Chatbot tạm dừng"; origin human "Người duyệt" / system "Hệ thống (cổng tự động)";
cancel_by AUTHOR "Nhân viên soạn" / LEAD "Trưởng bộ phận"; cancel_level CAP_1 "Cấp 1" / CAP_2 "Cấp 2"; warning `faq_over_sla`
"FAQ quá hạn duyệt"; answer source faq/document/none; dictionary level author/lead/admin; import actions/reasons; synonym skip reasons.

## Exit gate (real output)
1. `make contracts-gen`: 3 languages generated, ts typecheck ok, py import ok, rs parse ok. `make contracts-check` (run with
   `GIT_INDEX_FILE` = throwaway copy holding `contracts/` — check.sh compares worktree vs index): **"OK — contracts and generated
   clients are in sync."**
2. pytest (mutex :5434, `-n 0`): every `services/tests/*.py` matching `openapi|contract` + `services/tests/contract` +
   `test_kb_response_projection.py` + `test_rbac_deny_envelope.py`: **3 failed, 484 passed, 1 skipped**.
   `test_kb_openapi_route_coverage.py` **5/5 green** (before: 2 failed — 14 missing routes). The 3 reds are outside KB and outside
   my files (no `contracts/schemas`, `routes_v2_setup_*`, MCP doc touched): `test_mcp_tool_contracts_doc::test_build_is_deterministic…`,
   `test_run_status_contract::…chat_card_schema_is_the_python_owners_output`, `test_v2_setup_recording_contracts::test_v2_columns_and_params_exact_envelopes`
   (`AttributeError: SimpleNamespace … 'strip'` in `routes_v2_setup_recordings.py:31`). Baseline on a clean `HEAD` worktree: see "Baseline" below.
3. `cd services/ui-v2 && npm run check:fe` → exit 0 (eslint 0 warnings, fe-tokens OK, tsc, tsc e2e).
   `npx vitest run src/lib` → **33 files, 420 tests passed**. Full `npx vitest run` → **184 files, 1675 tests passed** (no component regressed).
4. `bash scripts/lint-guardrails.sh --staged` on a throwaway index holding the 26 files: **ALL CLEAN**.
   `scripts/secret-scan.sh --staged` (same index): BLOCK=0 WARN=0 INFO=0 CLEAN. Real index untouched.

### Baseline
The same 3 tests on a clean `git worktree add --detach HEAD` (`08ff800c`): **3 failed** (same assertions:
`mcp-tool-contracts.html is stale`, chat-card schema dict mismatch, `SimpleNamespace … 'strip'`) ⇒ pre-existing, not caused by
this branch; worktree removed. → orchestrator to ledger. After the last contract edit (quality permission text):
`test_kb_openapi_route_coverage.py` + `test_kb_response_projection.py` **12 passed**; `make contracts-check` OK again.

## Transitional (deprecated) exports — S9 must migrate, then delete (P2 for S9)
Kept ONLY so S9-owned components / component tests still compile (`check:fe` is a gate); each is marked `@deprecated` in code:
| Export | v2 replacement | Consumer to migrate |
|---|---|---|
| `kbShorthandApi.importShorthand` + `KbShorthandImportConflict`, `DEFAULT_IMPORT_CONFLICT`, `SHORTHAND_IMPORT_CONFLICTS`, `shorthandImportConflictHint`, `KbShorthandImport{Action,Row,Summary,Result}`, `shorthandImportActionLabel` | `importDictionary(file, dryRun, mode)`, `KbDictionaryImport*`, `DICTIONARY_IMPORT_MODES`, `dictionaryImportActionLabel`, `dictionaryImportReasonLabel` | `DictionaryImportDialog.tsx`, `DictionaryTab.tsx`, `DictionaryToolbar.tsx` (+ tests). **Runtime:** the old call sends form `conflict`, which the v2 backend ignores (defaults `mode=keep`) and answers the v2 plan shape — the old dialog would misread it. Nothing ships before S9. |
| `kbShorthandApi.mineSynonyms` + `KbSynonymMineResult`, `KbSynonymSkipped` | `suggestSynonymSets`, `KbSynonymSuggestResult`, `KbSynonymSuggestion`, `synonymSkipReasonLabel` | `DictionaryTab.tsx` (+ test) |
| `groupSynonyms()` (client-side union-find) | server sets: `listSynonymSets` / `KbSynonymSet` (`group_id` on every row) | `SynonymGroupList.tsx` |
| `KbDocumentLinkMode` still includes `"link_only"`; `KbDocumentLinkResult` fields kept `string` | backend: `auto` only, 422 `QMS_UNREADABLE` → `linkUnreadableOf(err)` | `DocumentUploadForm.tsx` (link-only toggle), `DocumentIngestOutcome.tsx`, `DocumentSourceFields.tsx`, `DocumentFilters.tsx` (status `link_only` stays valid for legacy rows) |
| `KbFaqRemovalCode` still includes `"HR_GO_LE"` (+ label) | `GO_LE` | `FaqTab.test.tsx:86`, `FaqRemoveDialog.tsx:3,63` text, `e2e/kb-lifecycle.spec.ts:280-290` (S10) |
| `KbLifecycleSettingWritten.previous_value`, `KbShorthand.group_id/row_version`, `my_level` are optional in TS | always sent by v2 | `LifecycleConfigTab.test.tsx` fixtures |
After S9: narrow the types, delete the deprecated block (grep `@deprecated` in `src/lib/kb*`).

## Backend shapes that look wrong / inconsistent (findings — NOT fixed, not my files)
1. **P3** `GET /kb/chat-switch/log` 400 `INVALID_CURSOR` body has `detail` but no `message_vi` (siblings send `message_vi`). FE label covers it.
2. Contract drift (pre-existing, fixed here): the 4 `/kb/quality/*` entries said `Requires kb.read`; the code gates `kb.admin` (`routes_kb_quality.READ`, unchanged since `08ff800c`). Descriptions aligned to the code.
3. **P3** Dictionary `row_version` is derived from `updated_at` (µs) and only the SET routes accept it; PATCH `/kb/shorthand/{id}` has no `row_version` check (D-12 says every write carries it). Flag for B/S7-D.
4. **P3** `POST /kb/shorthand` with `kind=synonym` re-reads the whole dictionary (`list_shorthand(... MAX_LIST_LIMIT)`) to find the new row — fine now, O(n) per write.
5. Gate-log `decision` enum was missing `overridden` (served since D-14) — fixed in the contract (additive).

## Not covered / open
- Spec §Tasks T-18 row and tracker are orchestrator-owned — not edited.
- No contract test asserts response BODIES against the new schemas (the coverage test checks (path, method) only); boundary trace E2E is S11.
- `KbMessage` has no `outcome` field in the contract, so `kb_message.outcome='paused'` is not described anywhere public (internal column).
