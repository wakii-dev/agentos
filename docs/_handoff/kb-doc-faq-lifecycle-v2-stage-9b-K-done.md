# kb-doc-faq-lifecycle v2 — stage 9b-K done (fold S9 per-tab lib files · drop S8 @deprecated · import-mode labels)

> Spec: `docs/specs/kb-doc-faq-lifecycle.html` (T-19..T-23 follow-up). Pure FE refactor + label alignment.
> Worktree `tmp/wt-kb-lifecycle`, branch `feat/kb-doc-faq-lifecycle`, uncommitted. No backend / contracts / KbAdmin.tsx / docs/guide edits.

## 1. Where every old export went

Rule: if the shared lib file that owns the domain had room under the 500 LOC lib budget the export went there;
otherwise a new shared file named by domain (labels file that would overflow `kbLabels.ts` 478 LOC).

| Old file (deleted) | Export(s) | New home |
|---|---|---|
| `kbDocumentsUi.ts` | `docWarnings`, `DocWarning`, `DocWarnTone`, `partialWarningText`, `PARTIAL_NOTE`, `servingView`, `ServingView`, `activeFaqCount`, `canReviewOcr`, `formatDay`, `effectText`, `docFaqStats`, `DocFaqStats`, `DocView`, `DOC_VIEWS`, `KB_DOC_VIEW_PARAM`, `parseDocView`, `QMS_LINK_HINT`, `sha256Hex`, `uploadErrorMessage`, `missingUploadField`, `DOC_LIST_STATES` | **new `lib/kbDocLabels.ts`** (kbLabels.ts would exceed 500) |
| `kbDocumentsUi.ts` + `kbReadTabsUi.ts` | `kbQuarantineSearch` (was DUPLICATED in both, identical output) | `kbDocLabels.ts` — one copy, built from `KB_QUARANTINE_TAB` + `KB_QUARANTINE_DOC_PARAM` |
| `kbReadTabsUi.ts` | `KB_QUARANTINE_DOC_PARAM`, `KB_QUARANTINE_TAB`, `parseDocumentIdParam` | `kbDocLabels.ts` |
| `kbReadTabsUi.ts` | `NO_DEPARTMENT_LABEL`, `departmentLabel`, `readScopeNote`, `excludedDepartmentsNote`, `ANSWER_SOURCE_CAPTIONS`, `answerSourceCaption`, `ConfigSectionId`, `CONFIG_SECTION_LABELS`, `CONFIG_READ_ONLY_TEXT`, `ROLE_LABEL_KEYS`, `RoleLabelKey`, `isRoleLabelKey`, `FixedChainStep`, `FIXED_CHAIN`, `ROLE_LABEL_MAX` | `kbQualityLabels.ts` (next to `SETTING_INFO`) |
| `kbReadTabsUi.ts` | `GateLogTabId`, `GateLogTab`, `GATE_LOG_TABS`, `gateLogRowLabel` | `kbFaqLabels.ts` (next to `gateOriginLabel`) |
| `kbFaqUi.ts` | `FaqSubTab`, `FAQ_SUB_TABS`, `FaqRoleLabels`, `roleLabelsFor`, `cancelByText`, `subTabText` | `kbFaqLabels.ts` |
| `kbFaqUi.ts` | `FAQ_PAGE_LIMIT`, `faqStateOf`, `inLevel1`, `inLevel2`, `inSubTab`, `FaqStateFilter`, `DEFAULT_FAQ_STATE_FILTER`, `FaqViewFilters`, `isDisplayCodeTerm`, `serverFaqFilters`, `overSlaIds`, `matchesViewFilters`, `FaqDocGroup`, `groupByDocument`, `PARAPHRASES_SHOWN` | **new `lib/kbFaqFilters.ts`** (kbFaqLabels 443 / kbFaqApi 458 would exceed 500) |
| `kbDictionaryUi.ts` | `SYNONYM_SET_MIN/MAX`, `DICTIONARY_TYPES`, `dictionaryTypeLabel`, `DICTIONARY_STATUS_FILTERS`, `normalizeTerms`, `setLiveTerms`, `setPendingMembers`, `setMatchesStatus`, `DictionarySetMeta`, `setMetaByGroup`, `dictionarySourceLabel`, `DictionaryRuleError`, `dictionaryRuleErrorOf`, `DictionaryShowSet`, `DictionaryShowSetContext`, `mineNote`, `suggestNote` | `kbShorthandApi.ts` (fits after the deprecated removal: 393 LOC) |
| `kbDictionaryUi.ts` | `DICTIONARY_MODE_HINT` | **merged** into `kbShorthandApi.DICTIONARY_IMPORT_MODES[].hint` (that `hint` field existed but was unused — two hint texts for one choice). `DictionaryTools` reads `.find(...).hint`; rendered text identical. |
| `kbChatSwitchUi.ts` | `CHAT_SWITCH_KEYS`, `CHAT_SWITCH_REASON/MESSAGE/CONTACT_MAX`, `CHAT_SWITCH_STATE_LABEL`, `CHAT_SWITCH_LOG_ACTION_LABEL`, `CHAT_SWITCH_COPY` | **new `lib/kbChatSwitchLabels.ts`** (kbLabels would exceed 500; not in `kbChatSwitchApi.ts` because `pages/KbChat.paused.test.tsx` mocks that module without `...actual`, so `CHAT_SWITCH_KEYS` would be undefined there) |
| `kbChatSwitchUi.ts` | `isPausedTurn` | `kbLabels.ts` |
| `kbChatSwitchUi.ts` | `PAUSED_TURN_LABEL` | **removed** — `verdictLabel` now returns the paused label itself (identical text + cls) |

Tests moved: `kbDocumentsUi.test.ts → kbDocLabels.test.ts`, `kbFaqUi.test.ts → kbFaqFilters.test.ts` (role-label cases import from `kbFaqLabels`), `kbDictionaryUi.test.ts → kbShorthandApi.test.ts`. `DocumentUploadForm.test.tsx` `vi.mock` path → `@/lib/kbDocLabels`.

**Files deleted (plain `rm`, never in the index):** `src/lib/{kbDocumentsUi,kbFaqUi,kbDictionaryUi,kbChatSwitchUi,kbReadTabsUi}.ts` + the three `*.test.ts` above (moved).
Imports rewritten in 48 component/test files under `src/components/kb/` (script-rewritten, merged into existing imports from the same module; eslint clean).

## 2. isPausedTurn folded into kbLabels (S9-I finding)

`verdictLabel(verdict, tier)` now checks `isPausedTurn` FIRST, so `verdictLabel(null, "paused")` → "Chatbot tạm dừng" (before: `null`). `ChatBubble` uses `verdictLabel` for the badge and `isPausedTurn` (from `kbLabels`) only for `refused`/no-👍👎 — behaviour identical, its tests untouched and green. Side effect (intended, same finding): `FeedbackDetailDialog` now also labels a reopened paused row. New assertions added to the existing `kbLabels.test.ts` paused case (`verdictLabel(null, TIER_PAUSED)`, `isPausedTurn` true/false).

## 3. @deprecated exports removed (S8 list)

| Removed | Where |
|---|---|
| `"link_only"` in `KbDocumentLinkMode` (now `"auto"`) | `kbDocTypes.ts` |
| `"HR_GO_LE"` in `KbFaqRemovalCode` + its label | `kbFaqTypes.ts`, `kbFaqLabels.ts` |
| `KbShorthandImport{Action,Row,Summary,Result}`, `KbSynonymSkipped`, `KbSynonymMineResult` | `kbShorthandTypes.ts` |
| `KbShorthandImportConflict`, `DEFAULT_IMPORT_CONFLICT`, `importShorthand`, `mineSynonyms`, `groupSynonyms` + `KbSynonymGroup`, `SHORTHAND_IMPORT_CONFLICTS`, `shorthandImportConflictHint`, `shorthandImportActionLabel` | `kbShorthandApi.ts` |

No remaining consumer in `src/`. e2e: `e2e/kb-lifecycle.spec.ts` UC10 — `HR_GO_LE` → `GO_LE` (assertion line 290 + the same symbol in the test title line 280); no other e2e edits.
Not touched (not `@deprecated`-marked, not in brief): the "always sent by v2" optional fields (`previous_value`, `group_id/row_version`, `my_level`); legacy `link_only` *status* label in `kbLabels` (legacy rows) and the `kbApi.ts` doc comment that mentions it.

## 4. Import-mode labels = mockup

Mockup `mockup-kb-quan-tri_v2.html` select `#dDup` "Khi trùng nghĩa đang dùng": `keep` = **"Giữ nghĩa đang dùng"**, `overwrite` = **"Ghi đè bằng nghĩa mới"** (also used verbatim in the import dialog "Khi trùng: …"). `DICTIONARY_IMPORT_MODES` labels changed from "Giữ mục đang có" / "Ghi đè bằng tệp". Test updated: `DictionaryImportDialog.test.tsx:71` expects "Ghi đè bằng nghĩa mới".

## 5. Exit gate (outputs)

- `npx tsc --noEmit -p .` → exit 0 (no output).
- `npm run check:fe` → lint (`eslint src --max-warnings=0`) clean · `check:tokens` "violations=0 … OK" · `check:ts` clean · `check:e2e` clean → exit 0.
- `npx vitest run src/components/kb src/lib src/pages src/components` → **187 files / 1754 tests passed**.
  kb+lib+pages only (`src/components/kb src/lib src/pages`) → **107 files / 1128 tests passed** (same as before; 3 test files renamed, new paused assertions added inside an existing test).
- `ls services/ui-v2/src/lib/kb*Ui.ts` → `no matches found`. `grep -rn "@deprecated" services/ui-v2/src/lib/kb*` → no match (exit 1).
- lint-guardrails `--staged` on a throwaway index with all 64 touched files → File Size PASS … **ALL CLEAN**, exit 0.

LOC after: kbDocLabels 235 · kbChatSwitchLabels 62 · kbFaqFilters 167 · kbFaqLabels 443 · kbQualityLabels 237 · kbShorthandApi 393 · kbShorthandTypes 236 · kbLabels 488 · kbDocTypes 345 · kbFaqTypes 466.

## 6. Findings (not fixed — out of brief)

- P3: now-unused exports `SHORTHAND_KINDS`, `shorthandKindLabel` (`kbShorthandApi.ts`) and `KbShorthandRow` (`kbShorthandTypes.ts`) — pre-v2 leftovers superseded by `DICTIONARY_TYPES`; candidates for the ledger / next cleanup.
- P3: `kbLabels.ts` is at 488/500 LOC — next label addition there needs a split.
