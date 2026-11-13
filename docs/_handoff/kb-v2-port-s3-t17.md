# kb-v2-port S3 · T-17 — KbAdmin 6 → 11 tabs, KbChat deltas, guides

> Spec `docs/specs/kb-v2-port.html` T-17 (R-20) · v2 `frt-aix-bo` @ `a51e47ba` · 2026-10-21 · not committed, not deployed, Playwright not run (S4).
> Harness components: Governance (approval chain, OCR review, feedback review, worklist), Context (document store, dictionary, categories), Validation (held "could not verify" state shown, never the unverified text).

## Method
Three-way merge per file: `git merge-file <v3> <fork base 4588cb94> <v2 a51e47ba>`. v3 files equal to the fork base take v2 as is; v2-only files are copied; conflicts are resolved by hand (below). The v3-only behaviour is kept: `IntentCards` + `resendWithIntent` + `kbApi.confirmPlan` (Intent Gateway), `kbIngestRefresh`, `CitationList openable` (Cowork), `formatApiError` in `useKbChat`, and every path built from `BASE` (`/bff/api`, ADR-0068).

## Not ported (B / spec)
- `LeaveRequestCard*`, `leaveRequestForm.ts`, `KbChat.nextStep.test.tsx`, and `next_step` in `KbDone` / `KbMessage` / `ChatBubble`. v3 `DONE_FIELDS` has no `next_step` (`_kb_chat_contract.py`), and `kb_intent_guards.leave_next_step` always returns `None`.
- The `T0_action` turn keeps its label "Việc cần thao tác" and shows no card. `ChatBubble.test.tsx` was rewritten to pin this.

## Files (all owned)
- **Page:** `pages/KbAdmin.tsx`. It has 11 tabs as data (`TAB_PANELS`) and one worklist badge query. `KbAdmin.test.tsx` is new.
- **Page:** `pages/KbChat.tsx`. It passes `tier` and drops `nextStep`/`intent`.
- **New components (`components/kb/`):** `ApprovalStagesTab`, `CategoriesTab`, `CategoryRowOwner`, `CategorySuggest`, `DictionaryTab`, `DictionaryFlatTable`, `DictionaryToolbar`, `DictionaryImportDialog`, `Document{ContentView,DetailPanel,Filters,IngestOutcome,MetaForm,Picker,RetireDialog,SourceFields,SourcePreview}`, `DocumentsTab`, `FaqApprovalActions`, `FaqApprovalBar`, `FaqDupBadge`, `FaqFilters`, `FaqParaphraseSuggest`, `FaqRequestChangesDialog`, `FaqRowActions`, `FeedbackDetailDialog`, `FeedbackSummaryCards`, `FeedbackTab`, `OcrReviewActions`, `QuarantineTab`, `ShorthandForm`, `ShorthandRowActions`, `SynonymGroupList`, `UploadCategoryPicker`, `Linkify` (moved from v2 `components/Linkify`).
- **New libs:** `lib/kb{ApprovalTypes,CellCoords,DocTypes,FaqLabels,FeedbackApi,FeedbackTypes,ShorthandApi,ShorthandTypes,Verdict,WorklistApi}.ts`, plus three moved or split files:
  - `lib/kbLinkify.ts` (was v2 `lib/linkify`);
  - `lib/kbDebounce.ts` (was v2 `lib/useDebouncedValue`);
  - `lib/kbCardTypes.ts` (split out of `kbTypes.ts` for the 500-LOC budget and re-exported, so callers did not change).
- **Merged:** `ChatBubble`, `CitationList`, `ClarifyOptions`, `ConversationList`, `DocumentUploadForm`, `DocumentsTable`, `FaqEditDialog`, `FaqTab`, `FeedbackButtons`, `GateLogTab`, `SourceCreateForm`, `SyncRunReport`, `UnansweredTab`, `useKbChat`, `kbApi`, `kbFaqApi`, `kbFaqTypes`, `kbLabels`, `kbTypes`.
- **Small v3 fixes:**
  - `DocumentsTab` refreshes through `refreshAfterIngest` (TD-0288).
  - `FaqApprovalBar` wraps `rows` in `useMemo` to satisfy the eslint `exhaustive-deps` rule.
  - The ported tests drop v2's `stubLocalStorage`, because the v3 jsdom env already provides storage.
- **E2E:** `e2e/kb-admin-wave-4.spec.ts` and `e2e/kb-quality-wave-2.spec.ts` (ported).
  - `e2e/helpers/kb.ts` gains `loginAs` (v3 exact-label login), `api` (over `helpers/api.ts::apiCall`, using the BFF cookie + CSRF, no bearer), `HR_USERS`, `openTab`, and the w2 fixtures.
  - The HR roles log in themselves in `beforeEach`.
  - W2-C3 now asserts "no invented day count, no leave card".
- **Guides:** `docs/guide/user-guide.html` gains a new group "Kho văn bản & hỏi đáp" (`#kb-chat`, `#kb-admin`), plus TOC entries and the screen-map rows. `docs/guide/agentops-user-guide.html` gains `#s6c` (`#s6c-chat`, `#s6c-admin`).
- T-16's handoff was not present when this task finished, so no T-16 guide paragraphs were merged.

## Tabs → routes (checked against the v3 route decorators in `services/api`)
| Tab | Routes |
|---|---|
| documents | `GET/POST /kb/documents`, `GET/PATCH /kb/documents/{id}`, `…/content`, `…/dependents`, `…/source`, `POST /kb/documents/link`, `POST …/{id}/ocr-review`, `GET /kb/jobs/{id}`, `GET /kb/categories`, `POST /kb/categories/suggest` |
| faq | `GET/POST /kb/faq`, `GET/PATCH /kb/faq/{id}`, `…/revisions`, `…/request-changes`, `…/paraphrase-suggestions`, `…/retract\|restore\|acknowledge`, `GET /kb/approval/chain\|queue`, `POST /kb/approval/faq/{id}/submit\|approve\|reject`, `POST /kb/approval/documents/{id}/approve` |
| approval-stages | `GET/POST /kb/approval/stages`, `PATCH /kb/approval/stages/{id}` |
| feedback | `GET /kb/feedback`, `/kb/feedback/summary` |
| dictionary | `GET/POST /kb/shorthand`, `PATCH /kb/shorthand/{id}`, `POST /kb/shorthand/import\|mine\|synonyms/mine` |
| categories | `GET/POST /kb/categories`, `PATCH /kb/categories/{id}`, `POST /kb/categories/suggest` |
| quarantine | `GET /kb/tables?status=quarantined` |
| unanswered | `GET /kb/unanswered`, `GET /kb/unanswered/export?format=xlsx\|csv` (blob through `http.call`, cookie session) |
| gate · scopes · sources | unchanged |
| badges | `GET /kb/worklist/counts` |
| chat | `POST /kb/chat` (`section_id` = `CLARIFY_ESCAPE_SECTION_ID` for the escape option), `POST /kb/chat/confirm`, `POST /kb/messages/{id}/feedback` `{value, reason, note}` |

## Gates (run 2026-10-21)
- `npm run lint`: 0 warnings.
- `check:tokens`: OK (259 files, 0 violations).
- `tsc --noEmit`: 0 errors. An intermediate run showed `TenantMeta.parent_slug` errors in `components/admin/*.test.tsx`; those belong to T-16, which was editing in parallel, and they were gone by the final run.
- `check:e2e`: clean.
- `npm run test`: **102 files / 972 tests passed**. The KB subset is 38 files / 387 tests before the ChatBubble rewrite and the debounce/linkify tests were added.
- Both guides parse with balanced tags (html.parser check).
- `scripts/lint-guardrails.sh`: no ui-v2 file is blocked; every `.tsx` is ≤ 300 lines. The 3 BLOCKs belong to other tasks: the legacy-name `[agent]` hits in `kb_golden_synth_split.py`, `test_kb_golden_run_password.py` and `test_kb_retrieval_bench.py`.

## For S4 (commands)
**IR-1 (orchestrator):** `playwright.config.ts` is outside T-17's files. Add one project, otherwise the ported specs do not match any project's `testMatch`:
```ts
{ name: "kb-admin", testMatch: /kb-(admin-wave-4|quality-wave-2)\.spec\.ts/, dependencies: ["kb-auth"], use: { ...devices["Desktop Chrome"] } },
```
Then:
```bash
cd services/ui-v2
PLAYWRIGHT_BASE_URL=https://agentos.test:8443 npm run e2e:kb
PLAYWRIGHT_BASE_URL=https://agentos.test:8443 npx playwright test --project=kb-admin
```
The quality-wave-2 lane needs Keycloak users `hr.operator`, `hr.lead` and `hr.approver` (tenant `fptshop`, password `demo`) in realm `agentos`.

## Ledger candidates
- **P2:** `kbFaqApi.deleteFaq` posts to `/kb/faq/{id}/delete`. No such route exists in v2 or v3, and `faq_delete.delete_faq` has no HTTP caller. The button only renders when the server lists `"delete"` in `allowed_actions`, which `faq_actions` never does, so it is dead but harmless. Either wire the route (R-32) or drop the FE method.
- **P3:** `e2e/kb-quality-wave-2.spec.ts` is 502 LOC (test budget 800). It is fine, but there is no room left for helpers.
- **P3:** confirm that the BFF proxy streams the binary `xlsx` export unchanged in S4. The unit test covers only the FE path.
