# kb-doc-faq-lifecycle v2 — Stage S7 · Agent D · T-16 done (dictionary v2 backend)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 (R-42…R-47, D-19) · ADR-0098 · ADR-0097.
> Branch `feat/kb-doc-faq-lifecycle`, worktree `tmp/wt-kb-lifecycle`. **Not committed.** New files are `git add -N`.

## Location (rules §13.1)
Harness: **Context** (query normalisation reads the sets) + **Governance** (level matrix, HITL, shared read-only, audit) +
**Validation** (one store, 409/422 rule errors). Templates: the existing `kb_shorthand_store` (one door),
`department_access` (claims → level), `_kb_faq_http` (403/409 envelope `{error, message_vi, …}`).
Canonical paths kept: one table `kb_shorthand` (no new table, ADR-0098 A3), `kb_query_norm` the only expansion path
(**unchanged**), `csv_io` the only reader, `LLMService.complete` + `Redactor` + `injection_defense` for AI suggestions
(unchanged `_ask_model`: redact before the model, invocation recorded by the gateway).

## Files changed
| File | Change |
|---|---|
| `services/runtime/knowledge/dictionary_access.py` | **new** (104) — level = highest level in ANY department from the token claims (`kb_claims.resolve`), `eval` filtered, `platform.admin` ⇒ `admin`; action matrix `propose` (all) / `add`,`review`,`bulk` (lead, admin); `DictionaryDenied` (403) |
| `services/runtime/ai/kb_shorthand_store.py` | rewritten (466) — the v2 rules + `DictionaryRuleError` (status/code/extra), `holders()` (one read for every rule), `refuse_held()`, `put_abbreviation()` (1-1, reuse rejected row, import overwrite), `update_shorthand()` (approve/reject/reuse/edit, `EXPANSION_REQUIRED`, shared check, set members delegated), `propose_rows()` (machine proposals only, never over a row / shared entry). Audit payload now `{action, before, after}`. Rows carry `group_id` + `row_version`. `write_rows`/`terms_for`/`CONFLICT_*` removed (no other caller) |
| `services/runtime/ai/kb_synonym_sets.py` | **new** (380) — sets: `write_set` (the one set writer: size 2–10, taken/shared/abbr checks, reuse rejected rows, detach dropped members, relink, audit), `create_set`, `update_set`, `transition` (approve/reject/reuse), `decide_member` (PATCH of a member), `suggest_set` (AI/sample, proposed only, idempotent), `list_sets`, `get_set`, `shape` |
| `services/runtime/ai/kb_shorthand_mining.py` | **new** (134) — "Tìm từ mới" (`candidate_terms`, `mine_proposals`, `MINE_*`) moved out of the store for the 500-LOC budget, writes via `store.propose_rows` |
| `services/runtime/ai/kb_synonym_mining.py` | pairs → `kb_synonym_sets.suggest_set` (was `write_rows` both directions); `seed_sample` same path; `_rows_for` removed; `mine_refusals` → `kb_shorthand_mining`. Provenance (`source_document_id`) kept on suggested rows |
| `services/api/_kb_shorthand_import.py` | rewritten (328) — v2 line format + pre-v2 columns, `keep`/`overwrite`, per-line `new/overwrite/skip/error` + reason, one-transaction apply through the store, rollback on any refusal |
| `services/api/routes_kb_shorthand.py` | v2 levels on every route, rule-error envelope, `my_level`, `mode` form field, synonym POST ⇒ 2-term set; includes the new sub-router (248 LOC) |
| `services/api/routes_kb_synonym_sets.py` | **new** (214) — `/kb/shorthand/synonym-sets*` + shared helpers (`require_level`, `rule_call`, `default_status`) |
| `services/tests/_kb_shorthand_fixtures.py` | test identities with KB groups (`ADMIN`=`dict.lead` kb/hr/lead, `AUTHOR`, `PLATFORM`, `NO_LEVEL`=finance.lead, `dict.eval`, `dict.other`) minted by `_hdr` |
| `services/tests/test_kb_shorthand_v2.py` | **new** — 51 cases (access matrix, 1-1, shared read-only, sets, query-norm, shared untouched, suggestions, level_of) |
| `services/tests/test_kb_shorthand_import.py` | rewritten for v2 (format + modes) + search kept |
| `services/tests/test_kb_shorthand{,_audit,_group}.py`, `test_kb_synonym_mining.py`, `test_kb_synonyms.py` | adapted to v2 (moved mining, set suggestions, new codes, before/after audit) |

**No migration needed:** `group_id` + the unique key already carry sets; `row_version` is derived
(`extract(epoch FROM updated_at)*1e6`, every write stamps `clock_timestamp()`). No `migrations/__init__.py` line.
**No `app.py` line:** `routes_kb_synonym_sets.router` is included by `routes_kb_shorthand.router` (already under `routes_kb_admin`).

## How sets are stored (so `kb_query_norm` needs no change)
Members = `kind='synonym'` rows with one `group_id` (= smallest member id — the same representative
`migrations/kb_shorthand_group` computes, so a boot never relabels; pinned by `test_the_group_migration_does_not_relabel_v2_sets`).
Each member's `expansion` is an edge: active members form a ring; pending members point at an active member (a proposed
addition never widens anything until approved). `group_id` can change when its smallest member leaves — every write
returns the set as it now is.

## API (S8: OpenAPI + TS clients) — all under RBAC `kb.admin`, then the dictionary level
Error body is always `{"detail": {"error": CODE, "message_vi": str, ...extra}}`.

| Method · path | Level | Request | 200 response |
|---|---|---|---|
| `GET /kb/shorthand?status=&kind=&q=&limit=` | any | — | `{shorthand: Row[], count: int, statuses: str[], kinds: str[], my_level: "author"\|"lead"\|"admin"}` |
| `POST /kb/shorthand` | any (author ⇒ proposed) | `{term: str≤64, expansion?: str≤200, status?: "active"\|"proposed"\|null, kind?: "abbreviation"\|"synonym", note?: str≤300}` | `Row`; with `kind=synonym` the 2-term set {term, expansion} is created and the body is `Row & {set: Set}` |
| `PATCH /kb/shorthand/{id}` | lead/admin | `{status?, expansion?, kind?}` (kind→`synonym` ⇒ 422) | `Row` (a set member decides its set; a pending addition to a live set is decided alone) |
| `POST /kb/shorthand/mine` | lead/admin | `{limit?: 0..200, lookback?: 0..5000}` | `{scanned: int, candidates: int, proposed: [{id, term, hits, example}], reasons: str[]}` |
| `POST /kb/shorthand/import` (multipart) | lead/admin | `file`, `dry_run: bool = true`, `mode: "keep"\|"overwrite" = "keep"` | `ImportPlan` (below) |
| `POST /kb/shorthand/synonyms/mine` | lead/admin | `{document_id?: int, limit?: 0..50}` | `{document_id, scanned:{chunks,chars,documents:int[]}, proposed: Suggestion[], skipped: Suggestion[], sample: Suggestion[], shorthand: <mine shape>, llm:{available: bool, model: str\|null, reason: str\|null}, admitted_pairs?, offered_pairs?}` |
| `GET /kb/shorthand/synonym-sets?status=&q=&limit=` | any | — | `{sets: Set[], count: int, my_level}` (`q` matches any member) |
| `GET /kb/shorthand/synonym-sets/{group_id}` | any | — | `Set` (own, else shared) · 404 `SYNONYM_SET_NOT_FOUND` |
| `POST /kb/shorthand/synonym-sets` | any (author ⇒ proposed) | `{terms: str[1..50], status?: "active"\|"proposed"\|null, note?: str≤300}` | `Set` |
| `PUT /kb/shorthand/synonym-sets/{group_id}` | lead/admin | `{terms: str[], status?: …\|null, row_version?: int}` — dropped members → Đã bỏ | `Set` |
| `POST /kb/shorthand/synonym-sets/{group_id}/approve` · `/reject` · `/reuse` | lead/admin | `{row_version?: int}` (body optional) | `Set` |

- `Row` = `{id: int, term: str, expansion: str, kind, status: "active"|"proposed"|"rejected", source: "seed"|"mined"|"admin", note: str, created_by: str, source_document_id: int|null, group_id: int|null, created_at, updated_at: datetime, row_version: int, shared: bool}`.
- `Set` = `{group_id: int, shared: bool, status: "active"|"proposed"|"rejected", terms: str[], members: [{id: int|null, term, status}], pending_terms: str[], row_version: int, updated_at}` (`id: null` = a pre-v2 pair endpoint without a row).
- `Suggestion` = `{action: "created"|"added_to"|"skipped", terms: str[], group_id?: int, reason?: "shared_entry"|"term_is_abbreviation"|"rejected_by_human"|"already_in_dictionary"|"touches_multiple_sets"|"set_full", group_ids?: int[]}`.
- `ImportPlan` = `{filename, mode, summary: {new, overwrite, skip, error, total: int, mode, would_write: int}, rows: [{line: int, text: str, kind: "abbreviation"|"synonym"|null, terms: str[], expansion: str, action: "new"|"overwrite"|"skip"|"error", reason: str|null ("shared_entry"|"same_meaning"|"kept_existing"|"reuse"|free text for errors), code?: str, current_expansion?: str, group_id?: int, current_terms?: str[], set_status?: str, merge_terms?: str[]}], applied: null|{written, mode, skipped, errors}, dry_run: bool}`.

| Status | `error` | extra | When |
|---|---|---|---|
| 403 | `DICTIONARY_FORBIDDEN` | `level: null` | no Cấp 1/2 in any department (incl. eval-only, role without department) and not Quản trị |
| 403 | `DICTIONARY_LEAD_REQUIRED` | `level` | Cấp 1 on a lead action, or `status:"active"` |
| 409 | `TERM_EXISTS` | `term, id` | a 2nd meaning of an abbreviation; a set term that is an abbreviation |
| 409 | `SHARED_ENTRY_READONLY` | `term` or `group_id` | shared term / member of a shared set / PATCH or PUT of a shared row/set |
| 409 | `SYNONYM_TERM_TAKEN` | `term, group_id` (import: `group_ids`) | the term belongs to another set |
| 409 | `STALE_VERSION` | `row_version` (current) | set `row_version` stale |
| 409 | `INVALID_TRANSITION` | `status` | approve without pending member / reject a rejected set / reuse a non-rejected set |
| 422 | `SYNONYM_SET_SIZE` | `size` | < 2 or > 10 terms (or < 2 live members) |
| 422 | `EXPANSION_REQUIRED` | `term` | active without a meaning (incl. blanking the meaning of an active row) |
| 422 | `VALIDATION_ERROR` | `detail`/`fields` | bad status/kind/mode, duplicate term in a set, set member edited by PATCH |
| 422 | `SHORTHAND_IMPORT_FILE_INVALID` | `detail` | file type/size/empty/unreadable/too many lines |
| 404 | `SHORTHAND_NOT_FOUND` / `SYNONYM_SET_NOT_FOUND` | `group_id` | |
| import apply race | any 409/422 above | `+ line` | whole file rolled back |

## Tests (PG :5434, mutex, `-n 0`)
```
test_kb_shorthand.py test_kb_shorthand_audit.py test_kb_shorthand_group.py test_kb_shorthand_import.py
test_kb_synonym_mining.py test_kb_synonyms.py test_kb_shorthand_v2.py test_kb_chunk_status.py test_kb_query_norm.py
test_kb_golden90_answer_formulations.py test_kb_hybrid_rerank.py test_kb_retrieve_both_wordings.py
test_kb_lifecycle_v2_schema.py  →  270 passed
```
`test_kb_shorthand_v2.py` alone: 51 passed. `ruff check` (16 changed .py): All checks passed.
`lint-guardrails.sh --staged` on a throwaway index holding the 16 files: **ALL CLEAN**.

### Reds in files I do NOT own (fix needed by their owner / orchestrator)
| Test | Why | Fix |
|---|---|---|
| `test_kb_openapi_route_coverage.py` (2) | 7 new `/kb/shorthand/synonym-sets*` routes (plus other agents' routes) not in `agentos-core.yaml` | **S8-F** contracts (table above) |
| `test_kb_response_projection.py::test_scopes_and_approval_stages_carry_no_tenant_id` | GETs `/kb/shorthand` as `finance.lead` (kb.admin, no KB level) ⇒ 403 `DICTIONARY_FORBIDDEN` (R-47) | use `_kb_shorthand_fixtures._hdr(_kb_shorthand_fixtures.ADMIN)` for `/kb/shorthand` |
| `test_upload_bounded_read.py::test_kb_shorthand_import_oversize_is_413` | same identity ⇒ 403 before the size check | same header; body may stay as is |
| `test_kb_admin_write_errors.py::test_blanking_the_expansion_of_an_active_row_is_a_422_not_a_500` | still 422, code now `EXPANSION_REQUIRED` (R-46 code) instead of `VALIDATION_ERROR` | assert `EXPANSION_REQUIRED` |
| `test_kb_admin_write_errors.py::test_patching_a_stage_onto_a_taken_ord…` · `test_kb_reset.py::test_dry_run_counts…` | not mine: `CHAIN_FIXED` (S7-B D-16) / category department | S7-B / orchestrator |

## For other agents
- **C (`kb_answer*`)**: no change needed — `kb_query_norm` / `kb_formulations` / hybrid / retrieve untouched and proven to
  read v2 sets (`TestQueryNorm`).
- **S8-F**: contracts per the API table; `POST /kb/shorthand/import` form field renamed `conflict` → `mode`
  (`keep`|`overwrite`), actions renamed `update/duplicate` → `overwrite/skip` with `reason`; PATCH shared now
  `SHARED_ENTRY_READONLY` (was `SHORTHAND_SHARED_READONLY`); `my_level` added.
- **S9-H (tab Từ điển)**: Cấp 1 button "Gửi đề xuất" = POST with `status` omitted; show `Set.pending_terms` as
  "đề xuất thêm vào bộ"; after any set write use the returned `group_id`.

## Autonomous decisions
1. **No migration**: `row_version` derived from `updated_at` (µs epoch, `clock_timestamp()`), sets = `group_id` rows.
2. **A term in ≤ 1 set of ANY status** (the unique key allows one row per term): a proposed set holding a term blocks a
   second set with it too (409 `SYNONYM_TERM_TAKEN`); a REJECTED row is free and reused (it leaves its old set).
3. **Pre-v2 pair edges count**: an own synonym row whose expansion names a term without a row puts that term "in a set"
   (shown as a member with `id: null`; writing the set materialises it). Prevents a silent merge through legacy data.
4. **Level needs a department**: a level role without any department (or only `eval`) gives no dictionary level
   (fail-closed, ADR-0097 / D-17). `platform.admin` = Quản trị.
5. **Read also needs a level** (`GET` 403 for kb.admin holders without one) — R-47 "chỉ kb.read thì 403", fail-closed.
6. **POST `kind=synonym`** kept for compatibility: it creates the 2-term set; PATCH cannot re-kind a row INTO a synonym (422).
7. **Import**: new lines → Đề xuất; overwrite keeps the row's status (live stays live = "có hiệu lực ngay"); merged
   members take the set's status; the pre-v2 column format is still read (HR's existing sheets); one audit row per
   applied line (`action` create/overwrite/reuse/import/import_merge).
8. **AI suggestion touching ONE set**: added only to a LIVE set as pending members (`added_to`); touching a pending
   proposal ⇒ `already_in_dictionary` (no change to another proposal); a human-rejected term ⇒ `rejected_by_human`.
9. **Find new terms** stays deterministic (no model) and lead-only ("công cụ").
10. `kb_synonym_mining.py` was edited (AI suggestions) — not named in my file list but it is the T-16 "suggest" file
    (spec §Vị trí sửa) and no other agent owns it.

## Open items
- `kb_query_norm._rows_to_table` still contains the AD-5 tenant-override logic; after T-13's clean-up no new override
  can be written, so it is dead for new data (kept: spec says `kb_query_norm` unchanged). Ledger candidate (P3).
- Context7 / `pip index versions` not run (no new library; pandas/openpyxl via `csv_io` unchanged) — `unverified` as in spec.
