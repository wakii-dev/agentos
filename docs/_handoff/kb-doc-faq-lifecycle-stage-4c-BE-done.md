# kb-doc-faq-lifecycle — Stage S4c-BE done (server truth for the Portal + OCR data-loss guard)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` R-2, R-4, R-12, R-20, R-21, R-24, D-12, D-15 ·
> 2026-10-27 · no commit, spec not edited, shared git index untouched (gates on a private
> `GIT_INDEX_FILE`). Reads: stage-4b-I1/I2/I3 "API gaps", 3-D, 3-H, 3W, 4a handoffs.

## B decision received mid-stage (2026-10-27) — authorization data leaves AgentOS
Department membership + level will come from the identity provider (SSO/IAM claims →
Keycloak roles/groups → later another authz system); a separate agent replaces
`kb_department_member` / `department_access` next. This stage complies:
- **every permission decision goes through the existing public functions of
  `knowledge/department_access.py`** (`scope_roles`, `visible_departments`, `load_faq`,
  `LEVEL_RANK`) or through doors that already call them (`doc_lifecycle_actions.acting_level`,
  `faq_actions.actions_for_rows`). No new code queries `kb_department_member`
  (`grep kb_department_member` over the new/changed runtime + api files: none).
- **no new endpoint or field about department members.** (`department_slug` on document
  rows = the category's owner department, not a membership.) Tests still create members
  through the existing `test_kb_doc_lifecycle.member()` helper — the swap agent replaces
  that helper with its identity fixture.

## What changed (API)
| Endpoint | Change |
|---|---|
| `GET /kb/documents` | NEW query params `lifecycle_status` (comma list, unknown ⇒ 422), `serving` (bool), `department` (owner dept slug), `needs_my_review` (bool), `empty_faq_warning` (bool, BR-06 a ∪ b). Rows + `department_slug`, `allowed_actions: KbDocumentAction[]`, `faq_counts: KbDocumentFaqCounts`. Page + `actions` (vocab). `total` uses the SAME `_filters` (lifecycle clauses appended there). |
| `GET /kb/documents/{id}` | + `allowed_actions`, `faq_counts`, `department_slug` (same stamp as a list row). |
| `GET /kb/faq` + `GET /kb/approval/queue` rows | + `review_state` (`open|pending|approved|cancelled|removed|null`), `display_code` (`VB-YYYY-NNNNN-Fnnn`), `document_display_code`, `display_seq`, `gate_override`, `cancel_by_level`, `cancel_stage`, `cancel_note`, `cancel_revision`, `cancel_edited_before`, `removal_note` (+ existing `origin_kind`, `source_kind`, `cancel_reason_code`, `removal_code`). One place: `faq_actions._CONTEXT_SQL` / `actions_for_rows`. |
| NEW `GET /kb/faq/{id}/history` (kb.read) | `KbFaqHistory {faq_id, revisions[], journal[], journal_truncated}`; journal line = `{id, decision, reason_code, detail, actor, actor_role, approval_stage_id, stage_key, stage_label, document_id, at}` (newest first, ≤ 500). Scope as `/kb/warnings`: member depts / platform admin all / unowned category only for `kb.admin`. 403 `FORBIDDEN_DEPARTMENT`, 404 `FAQ_NOT_FOUND`. |
| NEW `GET /kb/documents/{id}/ocr-text` (kb.admin + Cấp 1/2) | `KbOcrTextOriginal {document_id, row_version, text, chars, redaction_placeholders}` = `kb_document.content`. Non-member admin 403 `ADMIN_READ_ONLY`, other dept 403 `FORBIDDEN_DEPARTMENT`, not at Chờ duyệt OCR 409 `DOCUMENT_NOT_IN_OCR_REVIEW`. Audited `audit_events kb.document.ocr_text.read` `{document_id, chars, redaction_placeholders}` — text never logged/audited. |
| `PATCH /kb/documents/{id}/ocr-text` | body containing the redactor's placeholder `«TYPE_N»` (`ai.redactor._TOKEN_PATTERN` via `Redactor.validate_no_leftover_tokens`) ⇒ **422 `OCR_TEXT_REDACTED`**, nothing written. |
| NEW `GET /kb/quality/facets` (kb.read) | `KbQualityFacets {model_versions, prompt_versions, source_kinds, departments}` — distinct values over first-decided FAQ in the caller's visible departments; departments = owner slugs of tenant/shared categories ∩ visible. |

### `allowed_actions` vocabulary for documents (`doc_actions.DOC_ACTIONS`)
`dates` (PATCH …/dates) · `remove` · `reupload` (preview + confirm) · `replacement_confirm` ·
`replacement_reject` · `ocr_approve` / `ocr_reject` (POST …/ocr-review ready/archived) ·
`ocr_edit` (GET + PATCH …/ocr-text) · `add_faq` (POST /kb/faq with this source document).
Each verdict calls the SAME rule the door runs: new `doc_lifecycle_actions.rule_dates /
rule_remove / rule_reupload / rule_ocr / rule_ocr_approve`, `replacement.rule_replacement /
rule_confirm / rule_reject` (+ BR-09 other-in-progress), `doc_actions.rule_add_faq` (moved
from `_kb_faq_db._assert_document_open_for_add`, which now delegates) + the create door's
who-rule (department scope, not admin read-only) + "document has applicability". The doors
were refactored to call these rules (behaviour unchanged — existing lifecycle tests green).

| state \ caller | Cấp 1 (hr) | Cấp 2 (hr) | other-dept lead / platform admin |
|---|---|---|---|
| Hiệu lực / Chờ hiệu lực, not serving | dates · add_faq | dates · remove · reupload · add_faq | — |
| serving | add_faq | dates · remove · add_faq | — |
| Chờ duyệt OCR | dates · ocr_approve · ocr_reject · ocr_edit | + remove · reupload | — |
| OCR, expiry passed | dates · ocr_reject · ocr_edit | + remove · reupload | — |
| replacement, ready / waiting | dates · add_faq | + remove · reupload · replacement_confirm (ready only) · replacement_reject | — |
| failed, own upload | dates · remove | dates · remove · reupload | — |
| terminal | — | — | — |
| pre-lifecycle (legacy) | add_faq | add_faq | — |

### `faq_counts` / `review_state`
`faq_counts = {open, pending, approved, cancelled, removed, unresolved, served, total}` — ONE
grouped query per page (`doc_actions.faq_counts`, `GROUP BY document, status, stage`) folded
with `faq_review_state.review_state` per category chain (cached). `served` = `published` FAQ
of a document passing `kb_acl_predicates.document_serving`. `unresolved` = in flight under a
STAGE_AMBIGUOUS chain (never guessed). `review_state`: published→approved, rejected→cancelled,
retracted/archived/deleted→removed, candidate/changes_requested→`open` at the chain's first
step (alias ids + archived-step fallback via `faq_approval.pending_stage`) or with no
stage/chain, else `pending`; `null` only when the chain is ambiguous. `needs_my_review` =
documents with ≥ 1 FAQ whose `actions_for_rows` verdict contains `approve` (scan of in-flight
FAQ in the caller's visible departments, no page cap).

## Files
NEW runtime: `knowledge/doc_actions.py` (285), `knowledge/faq_review_state.py`,
`knowledge/faq_history.py`, `knowledge/faq_quality_facets.py`.
Changed runtime: `faq_actions.py` (context SQL + stamp), `doc_lifecycle_actions.py` (454: rules,
`RedactedText`/`CODE_OCR_TEXT_REDACTED`, `redaction_placeholders`, `ocr_text_read`),
`replacement.py` (rules).
NEW api: `_kb_doc_list.py` (list/detail assembly, `lifecycle_clauses`). Changed api:
`_kb_docs_db.py` (499: `department_slug` col, `lifecycle=` through `_filters`/list/count),
`routes_kb_admin.py` (400: list/detail delegate), `_kb_faq_db.py` (BR-18 rule delegated),
`routes_kb_ocr.py` (370: GET ocr-text), `routes_kb_doc_lifecycle.py` (`doc_errors` keeps an
exception's `code`), `routes_kb_faq_lifecycle.py` (history route), `routes_kb_quality.py`
(facets).
Contracts: `contracts/openapi/agentos-core.yaml` (+3 paths, list params, schemas
`KbDocumentAction`, `KbDocumentFaqCounts`, `KbFaqReviewState`, `KbFaqHistory*`,
`KbOcrTextOriginal`, `KbQualityFacets`; `KbDocument`/`KbDocumentPage`/`KbFaqListItem`/
`KbApprovalFaqRow` extended) + `make contracts-gen`.
FE lib (no component changes): `kbDocTypes.ts` (filters, `KbDocumentAction`,
`KbDocumentFaqCounts`, row fields), `kbFaqTypes.ts` (497: `review_state`, `display_code`,
`document_display_code`), `kbLifecycleTypes.ts` (`KbFaqReviewState`, `KbFaqHistory*`,
`KbOcrTextOriginal`, `KbQualityFacets`), `kbLifecycleApi.ts`.
Tests: NEW `test_kb_doc_actions_matrix.py` (360), `test_kb_lifecycle_reads.py` (11); vitest
+4 (`kbLifecycleApi.test.ts`) +1 assertion block (`kbApi.test.ts`).

## Client functions (FE agent)
- `kbApi.listDocuments({..., lifecycle_status, serving, department, needs_my_review, empty_faq_warning})`
  → rows with `allowed_actions`, `faq_counts`, `department_slug`; `kbApi.getDocument` same.
- `kbLifecycleApi.readOcrText(id)` → `KbOcrTextOriginal` (pre-fill the OCR edit box from THIS,
  send its `row_version`; `redaction_placeholders > 0` ⇒ warn, a save will 422).
- `kbLifecycleApi.faqHistory(faqId)` → `KbFaqHistory`.
- `kbLifecycleApi.qualityFacets()` → `KbQualityFacets`.
- FAQ rows: render `review_state` / `display_code` (drop `useFaqStateOf` / `faqDisplayCode`
  derivation and the per-document `listFaq` count fan-out in `DocTreeState.ts`).

## Exit gate
| Gate | Result |
|---|---|
| NEW `test_kb_doc_actions_matrix.py` (:5434 mutex, `-n 0`) | **360 passed** (10 states × 4 callers × 9 actions: offered ⇒ 2xx, withheld ⇒ 4xx; list = detail verdict) |
| NEW `test_kb_lifecycle_reads.py` | **11 passed** (counts = row classifier, one count query per page, filters + total, needs_my_review, FAQ row facts, history + scope, OCR read/audit/403/409, OCR_TEXT_REDACTED, facets scope) |
| Mutation check | offering `dates` unconditionally / dropping the placeholder guard / `review_state` always `open` ⇒ **7 red**; restored |
| All 205 `services/tests/test_kb_*.py` + `test_rbac_matrix` + `test_etl_v2_kb_port` in 4 chunks (incl. `test_kb_faq_actions_matrix`, `test_kb_doc_lifecycle*`, `test_kb_openapi_route_coverage`, `test_kb_faq_routes`, `test_kb_faq_list`, `test_kb_response_projection`) | **1755 + 1235 (4 skipped) + 1370 + 1332 (1 skipped) passed, 0 failed** — no pre-existing red to prove on `tmp/wt-base-check` |
| `make contracts-gen` → `make contracts-check` (private index) | **OK — in sync** |
| `npx vitest run src/lib` / `npx tsc --noEmit` / eslint on changed lib files | **32 files / 373 passed** / exit 0 / exit 0 |
| `ruff check` changed .py | clean |
| `lint-guardrails.sh --staged` + `secret-scan.sh --staged` (private `GIT_INDEX_FILE`) | **ALL CLEAN** / **CLEAN** |
| Sizes | routes_kb_admin 400 · routes_kb_ocr 370 · _kb_docs_db 499 · doc_lifecycle_actions 454 · kbFaqTypes.ts 497 (all within budget) |

## Autonomous decisions
1. `add_faq` also requires the document to have applicability (the create door refuses
   otherwise) — a button that always 422s would break "offered ⇒ accepted".
2. `faq_counts.unresolved` added (ambiguous chain) instead of guessing Mở/Chờ duyệt.
3. `served` counts at document level (published FAQ of a serving document), not the FAQ's own
   window.
4. History scope = `/kb/warnings` rule (kb.read; unowned category only for kb.admin).
5. OCR read is audited after the read, fail-loud (audit error ⇒ 5xx, no unaudited 200).
6. `GET /kb/documents/{id}/ocr-text` returns `kb_document.content`; in a redacting namespace
   (hr/finance ingestor namespace) that column is itself redacted — `redaction_placeholders`
   tells the screen; the original then exists only as the source file (see TD proposal 4).

## TECHDEBT proposals (not written to TECHDEBT.md)
1. P2 ui/api — quality metrics time series (12-week chart with threshold line) — no endpoint.
2. P2 ui/api — M7 / M9 drill-down lists (FAQ by `cancel_reason_code`, manual-add list).
3. P2 api — mark an already-uploaded document as a replacement (`supersedes_id` only at upload).
4. P2 runtime — redacting ingest namespaces store `kb_document.content` post-redaction, so
   no original OCR text survives for those namespaces; keep the unredacted OCR text in a
   protected column/object if OCR editing is needed there.
5. P3 api — `faq_review_state`/`display_code` are not on `GET /kb/faq/{id}` detail rows yet
   (list + queue only); add via `_kb_faq_db.detail` when the FE needs it.
6. P3 — department-member swap (B decision above): replace `member()` test helper +
   `department_access` internals; this stage's code needs no change if the public functions keep
   their signatures.
