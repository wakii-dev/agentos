# kb-faq-excel-import — Execution Prompt
> Plan: docs/specs/kb-faq-excel-import.html (approved 2026-12-04) · Issue #2736 · Stages: 3 · Deliverables: T-2 … T-6

## TASK
HR imports many FAQ for ONE document from an `.xlsx` / `.csv` template: preview (pure read), then
apply in one transaction. Every imported FAQ lands in Chờ duyệt (never published directly).

## WORKING DIR
`D:\Data\Work\FPT\AgentOS\agentos\tmp\wt-2736`, branch `feat/2736-kb-faq-excel-import` (cut from
`origin/ci` @ `288a4580`). MR target `ci`, description "Closes #2736". No merge.

## CONTEXT
- Single manual add = `POST /kb/faq` → `services/api/_kb_faq_db.py::create_manual` (the ONE write path).
- Import template to copy: `/kb/shorthand/import` (`routes_kb_shorthand.py` + `_kb_shorthand_import.py`)
  and `services/ui-v2/src/components/kb/DictionaryImportDialog.tsx` (+ its test).
- DB tests need Postgres (`services/tests/conftest.py`, PG-only) ⇒ run on EKS via `scripts/test-eks.sh`
  in the owner's own terminal. Pure checks run locally with `D:\Data\Work\FPT\AgentOS\tmp\venv312`.
- FE: `cd services/ui-v2 && npx vitest run <files>`, `npm run check:i18n`, `npm run i18n:extract`.

## OWNER DECISIONS (spec §Open Questions)
- OQ-1: imported FAQ ALWAYS wait (Chờ duyệt), even when the importer holds the final stage.
- OQ-2: no separation-of-duties ban: the importer may approve their own imports.
- OQ-3: no doc-less FAQ; HR uploads an "internal guidance" document and imports into it.

## T-1 FINDINGS (read before writing; also in spec §Design "T-1")
- `create_manual` callers: only `routes_kb_faq.py::create_faq` (grep `create_manual`). `doc_actions.py`
  mentions it in a docstring only.
- `faq_approval.resolve_chain(...).require()` raises `ChainStateError(STAGE_AMBIGUOUS)` (409) when a
  step cannot be resolved; it may return an EMPTY chain (a tenant that archived the shared floor:
  `_kb_faq_support.no_chain`). The migration `kb_doc_faq_lifecycle_data.converge_chain` always creates
  the shared 2-level floor (`author-review` → `lead-review`), so every tenant has a chain unless it
  archived it. Empty chain + `hold_for_review` ⇒ `candidate` with `approval_stage_id = NULL` (the
  historical no-chain review queue: restore = approve, spec v2 R-34 / D-20). Never published.
- `approval_chain.entry_after_creator(chain, roles)` returns `None` past the final stage ⇒ with
  `hold_for_review` use `chain[-1]` (R-5).
- `gate.load_sections(conn, tenant, doc_id, content)` → `{ord: {id, ord, section_path, content_hash,
  text}}`; `section_path` uses `structure.PATH_SEPARATOR = " › "` (e.g. `Chương II › Điều 5 › Khoản 1`).
  Sections whose hash diverged are skipped (cannot be cited).
- Revisions: table `kb_faq_revision` (`faq_store.add_revision(note=…)`, read by
  `GET /kb/faq/{id}/revisions`). Outcome query for G0 inv. 5 joins `kb_faq_revision.note LIKE 'nhập từ tệp%'`
  with `kb_faq.status`.
- Exact duplicate in single add only WARNS (`DUPLICATE_QUESTION`); import turns it into `skip /
  duplicate_existing` (spec R-3). Near duplicate (`near_dup_of`) is computed by `faq_derived.sync` AFTER
  the insert (embedding) ⇒ a pure-read preview cannot know it without embedding every row.
- Document not open for FAQ: `doc_actions.rule_add_faq` raises the existing 409 `DOCUMENT_NOT_ELIGIBLE`
  (shared envelope, test_kb_faq_governance pins it). Import reuses it (409, not the 422 the spec
  sketch named) — one envelope for both doors.
- `_kb_shorthand_import.safe_name` + `ImportFileError` + csv_io reading are reusable; folding uses
  `knowledge.lexical_leg._ascii_fold` (what `_kb_shorthand_import._fold` wraps). Import them, do not copy.
- Routes on `routes_kb_faq_lifecycle.router` are included BEFORE `GET /kb/faq/{faq_id}` is declared
  (routes_kb_faq.py includes the sub-routers at module top), so `GET /kb/faq/import-template` is matched
  first. `routes_kb_faq.py` is 399/400 LOC ⇒ untouched.
- XLSX writing template: `routes_kb_unanswered._xlsx_bytes` (openpyxl `Workbook`, ASCII sheet titles).
- Versions: pyproject pins `pandas>=2.2,<3`, `openpyxl>=3.1`, `python-calamine>=0.2.3`; no new library.

## CONSTRAINTS
G0 (Governance + Validation; no second FAQ write path), G4 (files below only), G5 (size budgets:
routes 400, `.tsx` 300, tests 800, other 500; no raw env; basename-only file names), G9 scan before
commit, P-section rules of `.kiro/steering/rules.md`. No commit inside a stage.
**Files this spec may touch (spec §"Song song với các spec khác"):** `services/api/_kb_faq_db.py`,
`services/api/_kb_faq_manual.py` (new, only if `_kb_faq_db.py` > 500), `services/api/_kb_faq_import.py`
(new), `services/api/routes_kb_faq_import.py` (new), `services/api/routes_kb_faq_lifecycle.py` (one mount
line), `services/ui-v2/src/lib/kbFaqImportApi.ts` (new), `services/ui-v2/src/components/kb/FaqImportDialog.tsx`
(new), `FaqTab.tsx`, `FaqGroupTable.tsx`, their tests, plus add-only shared files: `src/i18n/en/kb.json`,
`src/i18n/vi.json` (generated), the i18n baseline, `docs/guide/user-guide.html` (+ EN guide), the spec
and this handoff. Nothing of `kb-upload-form-errors` / `kb-audience-directory-picker`.

## API CONTRACT (fixed — FE and BE build against this)
```
POST /kb/faq/import   multipart: file, document_id:int (>0), dry_run:bool = true   (require_faq_edit)
200 {
  "document_id": 123, "filename": "faq-bhxh.xlsx", "dry_run": true,
  "summary": {"total": 40, "new": 35, "skip": 3, "error": 2, "warning": 4},
  "rows": [{"line": 2, "question": "…(≤120 chars)", "action": "new"|"skip"|"error",
            "reason": null | "missing_question" | "missing_answer" | "too_long" | "too_many_paraphrases"
                     | "section_not_found" | "grounding_blocked" | "duplicate_existing" | "duplicate_in_file",
            "detail": "số “24” không có trong mục văn bản nguồn …" | null,
            "warnings": ["near_duplicate"], "section_path": "Điều 4 › Khoản 1" | null,
            "faq_id": 456 | null}],
  "applied": null | {"created": 35, "faq_ids": [ … ]}
}
422 {"error": "FAQ_IMPORT_FILE_INVALID", "detail": "…", "message_vi": "…"}   extension / columns / rows / size / unreadable
422 {"error": "FAQ_IMPORT_NOTHING_TO_APPLY", "message_vi": "…"}              apply with 0 `new` rows
422 {"error": "FAQ_IMPORT_ROW_REFUSED", "line": 7, "reason": "…", "detail": "…", "message_vi": "…"}
                                                                              a row refused while writing ⇒ whole file rolled back
403 FORBIDDEN_FAQ_EDIT | ADMIN_READ_ONLY | FORBIDDEN_DEPARTMENT              same envelope as POST /kb/faq
409 DOCUMENT_NOT_ELIGIBLE | STAGE_AMBIGUOUS                                 same envelope as POST /kb/faq
422 VALIDATION_ERROR                                                         unknown document, document without scope
GET /kb/faq/import-template → xlsx, Content-Disposition attachment; filename="faq-import-template.xlsx"
```
Errors are the FAQ envelope: FE reads `detail.error` / `detail.message_vi` (as `kbFaqApi.ts` does).
`warnings` in preview is always `[]`; `near_duplicate` appears on `applied` rows (see Autonomous Decisions).
Template columns (row 1): `Câu hỏi*`, `Đáp án*`, `Mục nguồn`, `Cách hỏi khác`; one example row; sheet 2
`Huong dan` with short instructions. Header aliases (folded, no diacritics): question `cau hoi`/`question`,
answer `dap an`/`cau tra loi`/`tra loi`/`answer`, section `muc nguon`/`muc`/`section`, paraphrases
`cach hoi khac`/`paraphrases`; a trailing `*` is ignored.

## STAGES (DAG)
### Stage 1 (parallel, disjoint files)
| Agent | Deliverables | FILES TO WRITE | Template / canonical path |
|---|---|---|---|
| BE | T-2, T-3 | `_kb_faq_db.py` (+ `_kb_faq_manual.py` if needed), `_kb_faq_import.py`, `routes_kb_faq_import.py`, `routes_kb_faq_lifecycle.py` (mount), `services/tests/test_kb_faq_import.py` | `_kb_shorthand_import.py`, `routes_kb_shorthand.py`, `test_kb_faq_governance.py` |
| FE | T-4, T-5 | `kbFaqImportApi.ts` (+ `.test.ts`), `FaqImportDialog.tsx` (+ `.test.tsx`), `FaqTab.tsx`, `FaqGroupTable.tsx`, `FaqTab.test.tsx`, `src/i18n/en/kb.json`, `src/i18n/vi.json`, i18n baseline, user guide VN + EN | `DictionaryImportDialog.tsx`, `kbFaqApi.ts`, `FaqAddDialog.tsx` |
- Exit gate BE: `python -m py_compile` of the new/changed modules; local pure smoke (template round-trip
  through `csv_io`, header aliases, section matching); `bash scripts/lint-guardrails.sh --staged` clean;
  EKS: `test_kb_faq_import.py test_kb_faq_routes.py test_kb_faq_approval.py test_kb_faq_governance.py` green.
- Exit gate FE: `npx vitest run src/components/kb/FaqImportDialog.test.tsx src/components/kb/FaqTab.test.tsx
  src/lib/kbFaqImportApi.test.ts` green; `npm run check:i18n`; `npx tsc -b --noEmit` (or `npm run check:ts`);
  `npm run lint` on touched files.
- Handoff: `docs/_handoff/kb-faq-excel-import-stage-1-done.md`.

### Stage 2: E2E on dev EKS (spec §Verification) + 300-row timing → senior review (G8) → G9 scan → commit
→ rebase `origin/ci` (i18n / user-guide conflicts: keep both sides' keys, re-run `npm run i18n:extract`)
→ MR into `ci` "Closes #2736". Handoff: `docs/_handoff/kb-faq-excel-import-stage-2-done.md`.

## AUTONOMOUS DECISIONS (also in spec §Design)
- Preview does not embed questions, so `near_duplicate` is reported on the APPLY result rows (from the
  same `create_manual` warning the single add shows), not in preview. Reason: preview stays a pure read
  with no model call; single add also warns only after the write. Not a blocker either way (warning only).
- Document not open ⇒ existing 409 `DOCUMENT_NOT_ELIGIBLE` (shared envelope), not a new 422.
- Empty approval chain + import ⇒ `candidate` without a stage (historical no-chain queue), never published.
- "Mục nguồn" match: fold both sides (no diacritics, lower case, `›`/`>`/`/` as separator, collapsed
  spaces); exact path first, else the unique section whose path ENDS with the given path; none or
  several ⇒ `section_not_found` (detail says which).

## ORCHESTRATOR
Re-read the spec each stage · verify exit gates by command · FAIL ⇒ G4.3 in that stage · write handoff.
## ERROR RECOVERY
Agent returns short ⇒ rerun the missing slice · infra down ⇒ restart, no mock · long job (EKS) ⇒ owner's
terminal · freshness tool unavailable ⇒ `unverified`.
## FINAL EXIT
R/T 100% ✅ · E2E per §Verification · review 0 P0–P1 · scan CLEAN · MR opened (not merged).
