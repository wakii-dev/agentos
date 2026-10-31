# ui-i18n-en — Stage 2 · area `kb` (T-6)

> Spec `docs/specs/ui-i18n-en.html` · brief `stage2-brief.md` · branch `feat/1485-ui-i18n-en` · 2026-10-31 · not committed.

## Exit gate (run 2026-10-31 in `tmp/wt-1485`)

| Check | Result |
|---|---|
| `node scripts/check-fe-i18n.mjs --area kb` | exit 0 — `ids=1990 en=1990 literals=0 failures=0` |
| Literal count, every file of the group | **0** in all 136 baseline files (+ 5 new files). Total before **2,069** → after **0** |
| `npx eslint <all kb files> --max-warnings=0` | exit 0 (170 files) |
| `npx tsc --noEmit -p .` · `npm run check:e2e` | exit 0 · exit 0 |
| `npx vitest run src/components/kb src/lib/kb src/pages/Kb src/test/kb` | 69 files / 750 tests green |
| `npx vitest run` (whole tree, at time of run) | 210 files / 1961 tests green |
| `node ../../scripts/check-fe-tokens.mjs` | OK, 0 violations |
| `node scripts/lint-copy-jargon.mjs <kb files>` | OK, 0 jargon |
| File budgets | every `.tsx` ≤ 300, every `.ts` ≤ 500 (largest: `useKbChat.ts` 479, `kbFaqApi.ts` 464); no kb file is in the size baseline |

## Files

- **New:** `src/lib/kbI18n.ts` (`translatedTable`, `labelOf`, `kbLabel`), `src/lib/kbFaqLabels.messages.ts`, `src/lib/kbLabels.messages.ts`, `src/lib/kbShorthandApi.messages.ts`, `src/lib/kbQualityLabels.messages.ts`, `src/lib/kbDocLabels.messages.ts` (descriptors moved out for the size budget), `src/i18n/en/kb.json` (1,990 ids, sorted).
- **Edited:** all 136 baseline files of the group (`components/kb/**`, `lib/kb*.ts`, `pages/KbAdmin.tsx`, `pages/KbChat.tsx`, `pages/KbAdminTabs.ts`) + `data-i18n="user-content"` only in `ChatSwitchNotice.tsx`, `ScopeBanner.tsx`, `IntentCards.tsx`.
- **Tests changed:** none.
- Ids: `kb.<file-kebab>.<name>` (lib files drop the `kb` prefix: `kb.faq-labels.*`, `kb.labels.*`, `kb.doc-labels.*` …; pages: `kb.chat-page.*`, `kb.admin-page.*`, `kb.admin-tabs.*`).

## Pattern / autonomous decisions (for §Design)

1. **Label tables keep their shape and type.** `Record<code, string>` tables become `translatedTable(MSG_MAP)` (enumerable getters that call `t()` on read); `{text, cls}` tables use `kbLabel(desc, cls)`; exported objects of strings (`TIM`, `SCOPE_BANNER`, `INTENT_CARD`, `FORM_CARD`, `RUN_FOLLOW`, `CONNECTION_GUIDE`, `CHAT_SWITCH_COPY`, `METRIC_INFO`, `SETTING_INFO`, `FIXED_CHAIN`, `KB_TABS`, `DOC_VIEWS`, `GATE_LOG_TABS` …) use getters. Same precedent as stage-1 `NavItem.label`: translated at read time, never at module load; no consumer or test had to change.
2. **Exported Vietnamese constants compared by tests stay as the vi text** via `MSG.x.defaultMessage as string` (`DUP_REVIEW_LABEL`, `DERIVED_NOTE`, `CLARIFY_ESCAPE_LABEL` [also mirrors backend `kb_persona_copy`], `NO_DEPARTMENT_LABEL`, `CONFIG_READ_ONLY_TEXT`, `OCR_REDACTED_TEXT`); the UI renders `t()` (`clarifyEscapeLabel()`, `derivedNote()`, `configReadOnlyText()`, `departmentLabel()`).
3. Renamed (consumers all inside kb): `PARTIAL_NOTE` → `partialNote()`, `QMS_LINK_HINT` → `qmsLinkHint()`, `faqErrorMessage(err, fallback?)` default now `t()` inside.
4. `NO_PERMISSION_MESSAGE` → `noPermissionMessage()` in `lib/kbDocLabels.ts`; all `toLocaleString("vi-VN")` → `fmtNumber` (QualityMetricTiles, QualityReasonBars, UnansweredGroupSummary, kbLearningLabels, kbQualityLabels). **No format helper missing.**
5. Concatenated sentences became ICU messages (`{n}`, `{who}` …); optional suffixes are separate messages with the leading space kept (` · …`); rich text via `tNode` with `<b>`/`<code>`. No ICU plurals (structural equality would force a vi plural): EN uses neutral forms (`FAQs: {n}`, `{n} documents`).
6. `i18n-ignore` (2 files): `lib/kbCellCoords.ts` — 3 regex literals matching Vietnamese cell coordinates in document data; `lib/kbLabels.ts` — `TIM.name = "Tím"` (persona name, same in every language).
7. `data-i18n="user-content"` on: chat question/answer/standalone question/contact, citations (title/section/snippet), FAQ question/answer/paraphrases/history versions, document titles/codes, extracted section text, dictionary terms/meanings, unanswered/feedback questions & notes, regression case questions, notice text, option lists of server labels.

## EN terms not in the glossary (for the T-11 reviewer)

| vi | en |
|---|---|
| Kho văn bản / Văn bản | Knowledge base / Document |
| Danh mục · Phạm vi (áp dụng) · Phòng ban | Category · (Applicable) scope · Department |
| Duyệt · Gỡ · Huỷ · Khôi phục · Lưu trữ / Dùng lại | Approve/Review · Retract · Cancel · Restore · Archive / Reactivate |
| Cấp 1 / Cấp 2 · Nhân viên soạn · Trưởng bộ phận | Level 1 / Level 2 · Author · Department lead |
| Cổng bám văn bản · Vượt cổng · Cổng chặn | Grounding gate · Gate override(n) · Gate blocked |
| Mở · Chờ duyệt · Đã duyệt · Hiệu lực · Chờ hiệu lực · Bị thay thế | Open · Pending review · Approved · In effect · Pending effective date · Superseded |
| Đang tra cứu / Chưa tra cứu | In use for answers / Not in use |
| Câu hỏi đáp · Cách hỏi cùng ý | Q&A · Alternative phrasings |
| Từ điển · Viết tắt · Bộ đồng nghĩa | Dictionary · Abbreviation · Synonym set |
| Ca kiểm (hồi quy) · Lần chạy (kiểm) | Test case / Regression case · Check / Re-check (avoids banned noun "run") |
| Bảng bị giữ · Đầu mối liên hệ | Held tables · Contact person |
| Câu chưa trả lời được · Lỗ hổng nội dung | Unanswered questions · Content gaps |
| toàn tenant (vi copy) | whole legal entity |
| Kill switch · Cutover · SLA · OCR | kept as is |

Vietnamese kept inside EN on purpose: brand `Long Châu` (scope example in `kb.scopes-tab.need-label`), abbreviation examples `ksk, bhxh` (ASCII). `kb.shorthand-api.type-syn-hint` uses English example terms; `kb.document-upload-form.code-hint` uses `QD-2026-015`.

## Out of scope / notes

- Backend copy (`message_vi`, `detail`, guard texts, card titles, `done.reply`) stays Vietnamese in EN mode — rendered as-is, marked user-content where it is a whole element.
- Sub-agents were not available (concurrent limit reached), so the slice was done by this agent alone; EN was written per file in scratch parts and merged once into `en/kb.json`.
- Orchestrator: regenerate `vi.json` + baseline (`npm run i18n:extract`), then `npm run check:fe`.
