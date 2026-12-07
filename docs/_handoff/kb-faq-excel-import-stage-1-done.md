# kb-faq-excel-import — Stage 1 done (T-2 … T-5) + G8 pass 1
> Issue #2736 · branch `feat/2736-kb-faq-excel-import` · Reads: `kb-faq-excel-import.md`
> Backend detail (split of `create_manual`, kb_notify finding, R → test table): `kb-faq-excel-import-stage-1-be.md`.

## Files
| File | Lines | Deliverable |
|---|---|---|
| `services/api/_kb_faq_manual.py` (new) | 290 | T-2: `prepare_document` / `prepare_manual` / `resolve_section_path` |
| `services/api/_kb_faq_db.py` | 301 | T-2: `create_manual` = `prepare_manual` + write; `hold_for_review`, `revision_note`, `ctx` |
| `services/api/_kb_faq_import.py` (new) | 416 | T-3: parse (csv_io), preview, apply (one transaction), template |
| `services/api/routes_kb_faq_import.py` (new) | 126 | T-3: `POST /kb/faq/import`, `GET /kb/faq/import-template` |
| `services/api/routes_kb_faq_lifecycle.py` | +2 | T-3: one mount line |
| `services/tests/test_kb_faq_import.py` (new) | 385 | T-2/T-3 PG tests (R-2 … R-8, empty chain, oversize) |
| `services/ui-v2/src/lib/kbFaqImportApi.ts` (+ `.test.ts`) | 88 / 115 | T-4 |
| `services/ui-v2/src/components/kb/FaqImportDialog.tsx` (+ `.test.tsx`) | 172 / ~260 | T-4 |
| `services/ui-v2/src/components/kb/FaqImportPreview.tsx` (new) | 145 | T-4 (split to stay ≤ 300) |
| `FaqTab.tsx` / `FaqGroupTable.tsx` / `FaqTab.test.tsx` | 176 / 113 / 425 | T-4 (R-1) |
| `src/i18n/en/kb.json` (+55 keys), `src/i18n/vi.json` (generated) | — | T-5; baseline unchanged |
| `docs/guide/user-guide.html` | +32 | T-5: `#kb-admin-faq-import` (VN). No EN user guide exists in the repo. |

## Contract
As in `kb-faq-excel-import.md` §API CONTRACT, plus: row-refused `reason` ∈ {`grounding_blocked`, `refused`,
`write_failed`}; an oversize upload is 422 `FAQ_IMPORT_FILE_INVALID` (the bounded read's 413 is mapped);
the template's data sheet holds only the header row (example on sheet "Huong dan").

## Verification (commands run on this machine)
- BE: `py_compile` 6 files exit 0 · `ruff check` "All checks passed!" · pure smoke 37/37 OK (template, aliases,
  csv/BOM, file refusals incl. 301 rows / 2 MiB, xlsx line numbers, DB-free reasons, in-file repeat rule, section
  matcher) · route order: `/kb/faq/import-template` registered before `/kb/faq/{faq_id}`.
- FE (services/ui-v2): `npx vitest run FaqImportDialog.test.tsx FaqTab.test.tsx kbFaqImportApi.test.ts` 50/50 ·
  with `DictionaryImportDialog.test.tsx` + `FaqAddDialog.test.tsx` 55/55 (before the last P3 edit) · `npx tsc -b
  --noEmit` exit 0 · `npx eslint` touched files exit 0 · `npm run check:tokens` OK · `npm run check:i18n` OK.
- Versions: pandas pin `<3` (2.3.3; latest 3.1.2 = major, out of scope) · openpyxl 3.1.5 (latest) · calamine unverified.

## G8 pass 1
10 findings (2×P1, 2×P2, 6×P3), all fixed; list in spec §Reviewer Log Pass 1.

## UNVERIFIED → Stage 2
- PG tests on EKS: `test_kb_faq_import.py test_kb_faq_routes.py test_kb_faq_approval.py test_kb_faq_governance.py`.
- Browser E2E (§Verification) and the 300-row apply timing need a dev deploy (owner's step after merge).
