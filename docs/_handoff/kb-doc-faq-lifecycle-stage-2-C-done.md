# kb-doc-faq-lifecycle — Stage 2 agent C done (T-3: serving_gate + shared serving predicate)

> Spec: `docs/specs/kb-doc-faq-lifecycle.html` R-5, R-6, D-1, D-2, OQ-1 · business doc §3.1/§3.2, BR-01, BR-06 · Date 2026-10-27 · No commit, spec not edited.
> **Exit gate: GREEN** (new tests 23/23; caller regression set: only the 20 S1-known D-3 reds, all owned by S2-B).

## Files changed
| File | Change |
|---|---|
| `services/runtime/knowledge/serving_gate.py` (149 LOC) | `recompute` implemented; contract signature kept; `ServingState` fields kept + 3 added with defaults (`lifecycle_status`, `serving_since`, `empty_faq_since`); constants `ACTIVE_FAQ_STATUSES`, `APPROVED_FAQ_STATUS`, `PROCESSING_DONE_STATUS`. Docstring line reworded (T-20 legacy-name gate flagged the word "agents"). |
| `services/runtime/knowledge/kb_acl_predicates.py` | NEW `document_serving(alias="d")`; `KB_ACL_PREDICATES` now composes it (replaces its inline status/window lines). |
| `services/runtime/ai/kb_faq_sql.py` | `FAQ_SQL` document part = `document_serving("d")` (replaces inline status/window lines); docstring. FAQ-level filters untouched. |
| `services/runtime/knowledge/_hybrid_sql.py` | docstring only — `_FILTERS` already composes `KB_ACL_PREDICATES`, so the in-document tier (vector + FTS + support probe) and the answer-cache ACL re-check (`answer_cache_acl._ACL_SQL`) inherit the predicate. `hybrid.py` not touched. |
| `services/tests/test_kb_serving_gate.py` (NEW, 23 tests) | real PG/SQL, no mocks. |

## Contract
`recompute(conn, tenant_id, document_id) -> ServingState` — call inside the caller's transaction after every event that can change the answer; never commits.
- Locks the row: `SELECT … FROM kb_document d JOIN kb_collection col … WHERE d.id=%s AND col.tenant_id=%s FOR UPDATE OF d`. Not found in tenant ⇒ `LookupError` (fail-loud).
- Counts FAQ of the document (`source_document_id`, `tenant_id`): **active** = `candidate`, `changes_requested`, `published` (rejected/retracted/archived/deleted are not active); **approved** = `published`.
- **Entry (§3.1)** when not serving: `lifecycle_status='effective'` AND active ≥ 1 AND approved = active AND `replace_confirmed IS NOT FALSE` (NULL = not a replacement) AND `status='ready'` (**processing done = `kb_document.status='ready'`**; processing/failed/ocr_review/incomplete/link_only ⇒ not done). Sets `serving=true`, `serving_since = COALESCE(serving_since, NOW())` (write-once, kept across leave/re-enter).
- **Stay/leave (§3.2)** when serving: FAQ changes never take it out; leaves iff `lifecycle_status <> 'effective'` (terminal states or `pending_effective`). Re-entry after `pending_effective` goes through §3.1 again (R-5 extra test). FAQ statuses are NOT rewritten (cascades = S3 document events); the predicate hides every FAQ + chunk in the same transaction (tested before commit).
- **BR-06(a)** `empty_faq_since`: serving & 0 published ⇒ set if NULL; ≥1 ⇒ NULL; not serving ⇒ NULL.
- `changed` = serving flag flipped. `row_version` NOT bumped (system-computed; bumping would 409 a user who changed nothing).
- Pre-lifecycle row (`lifecycle_status IS NULL`) ⇒ no-op, returns current flag, `changed=False`.

**Callers to wire in S3 (not done here, files outside this slice):** FAQ decisions (S2-B `faq_approval` / cancel / remove / manual add), document lifecycle events + replacement confirm (S3-D), daily job (S3-F).

## Predicate text (`kb_acl_predicates.document_serving("d")`)
```sql
d.status = 'ready'
AND (d.effective_from IS NULL OR d.effective_from <= CURRENT_DATE)
AND (d.effective_to IS NULL OR d.effective_to >= CURRENT_DATE)
AND (d.lifecycle_status IS NULL
     OR (d.serving AND d.lifecycle_status = 'effective'))
```
Wired: `FAQ_SQL` (T1) and `KB_ACL_PREDICATES` → `_hybrid_sql._FILTERS` (vector/FTS/support legs) + `answer_cache_acl._ACL_SQL`. Existing string assertions (`d.status = 'ready'` etc.) still hold.

## Compatibility branch (temporary) + debt note for the orchestrator to ledger
`d.lifecycle_status IS NULL` ⇒ legacy rule (ready + window), so CI's chatbot keeps answering until the deploy-time KB wipe. Proposed TECHDEBT row:
`| TD-NNNN | 2026-10-27 | P2 | worker | kb-doc-faq-lifecycle S2-C | kb_acl_predicates.document_serving keeps a legacy branch "lifecycle_status IS NULL ⇒ old ready+window rule" and serving_gate.recompute no-ops on NULL rows, so pre-lifecycle documents are served without passing §3.1 | After the deploy-time KB wipe (kb_reset --apply on CI): drop the IS NULL branch (predicate = serving AND effective + ready + window), make recompute treat NULL as not-serving, delete test_legacy_null_lifecycle_rows_keep_the_old_rule…; consider lifecycle_status NOT NULL | Open |`

Also note for S3/T-10 (not a defect): `answer_cache._cited_chunks` stamps evidence with its own `d.status='ready'` check (write side); the read-side re-check uses the shared predicate, so a non-serving document's cached answer is still refused.

## Tests (mutex :5434, `-n 0`)
- `services/tests/test_kb_serving_gate.py` → **23 passed**: full entry + serving_since; 7 blockers each flip entry (pending_effective, no active FAQ, candidate, changes_requested, replace unconfirmed, processing, failed); replacement confirmed; cancel last FAQ keeps serving + empty_faq_since set-once/cleared; new pending FAQ doesn't pull out; 6 leave cases (5 terminal + pending_effective) with both tiers dark, same-transaction check; R-5 future-then-date with a Chờ duyệt FAQ does not re-enter; one test exercising FAQ_SQL + hybrid on serving vs non-serving docs; shared fragment present in both builders; legacy NULL rows served by old rule + recompute no-op; cross-tenant LookupError; FOR UPDATE.
- Caller regression (52 test files importing kb_answer_router / hybrid / answer_cache / kb_acl_predicates / kb_faq_sql / KnowledgeRetriever): **1507 passed, 1 skipped, 20 failed** — all 20 are in the stage-1 D-3 list (18 `test_kb_faq_approval.py` + 2 `test_kb_faq_workflow.py`), owned by S2-B; none new.
- `ruff check` (5 files) → All checks passed. `lint-guardrails.sh --staged` (files staged temporarily, then unstaged) → ALL CLEAN.

## Autonomous decisions
- processing done ≙ `status='ready'`; `changes_requested` counts as active-not-approved; leaving = any non-`effective` lifecycle; `empty_faq_since` cleared when not serving; no `row_version` bump; NULL lifecycle ⇒ no-op.
