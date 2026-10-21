# kb-v2-port S1 · T-7 — ingest + OCR + table layer + tools + `kb_reingest`

> Spec `docs/specs/kb-v2-port.html` T-7 (R-1, R-2, R-3) · v2 `frt-aix-bo` @ `a51e47ba` · 2026-10-21 · not committed, not deployed.
> Harness components: Context (ingest, OCR, tables), Tool (4 table tools in the registry), Governance (OCR review), Orchestration (ingest/derive workflows).

## Method
v2 files are copied verbatim and then renamed with `scripts/codemod/apply_naming_map.py` (`contracts/naming-map.json`). The changes below are the v3-specific edits on top of that. v3's copies of the shared files had only the init codemod (checked with `git log`), so the v2 version replaces them with no loss.

## Files
**Owned (T-7):** 21 `knowledge/` modules (new: `chunk_pack`, `doc_ingest_validate`, `doc_quality`, `ingest_job_status`, `kb_reingest`, `kb_reingest_cli`, `pdf_ocr`, `pdf_pages`, `pdf_text`, `sheet_relabel`, `table_{explode,grid,header,ingest,verify}`, `text_repair`; v2 delta: `doc_ingest`, `ingest`, `sheet_markdown`, `source_parse`, `structure`) · `activities/kb_ingest.py`, `activities/kb_derive.py` · `kb_ingest_workflow.py`, `kb_derive_workflow.py` (new) · `tools/kb_table_tools.py` (new) · `api/_kb_upload.py`, `api/routes_kb_ocr.py` (new).

**v3 edits on top of v2:**
- Metrics: the inline `Counter`/`Histogram` in `pdf_ocr`, `pdf_pages`, `table_verify` and `kb_table_tools` are replaced by imports from `knowledge.metrics_extra` (T-3).
- OCR knobs: `pdf_ocr` and `source_parse` read `kb_ocr_*` from `config_tunables`.
- `table_verify`: `TABLE_STATUSES` and `QUARANTINE_REASONS` are imported from `migrations.kb_table`. The `STATUS_*`/`REASON_*` aliases stay and are pinned to the owned tuples.
- Excel: `sheet_markdown` opens workbooks only through the new `csv_io.open_workbook` (rules §6.4), which adds the inflated-size zip-bomb guard. An oversized workbook gives `oversize`.

**Wiring outside the owned list (additive, disclosed):**
| File | Change | Why |
|---|---|---|
| `tools/builtin_tools.py` | `register_table_tools(reg)` | R-3 registry entry: the 4 tools show in `/tools`, `/mcp` and the `tool_catalog` seed |
| `worker.py` | registers `KB_DERIVE_WORKFLOWS` | derive after OCR approval |
| `worker_activities.py` + new `activity_slots.py` | memory-bound slot for `kb_ingest_document` / `kb_derive_knowledge` (v2 R-4, `get_kb_ingest_max_concurrency`) | split out because of the 500-LOC budget; names re-exported |
| `api/routes_kb_admin.py` | `include_router(routes_kb_ocr.router)` | makes `POST /kb/documents/{id}/ocr-review` reachable (T-14 owns the rest of this file in S2) |
| `document_content.py` | `DocumentHasNoText` (v2) | a scan goes to OCR instead of `parse_failed` |
| `ai/image_fetch.py` | `can_deliver_image` (v2) | OCR fails loud when the image host is not allow-listed |
| `_csv_io_xlsx.py`, `csv_io.py` (same LOC, ceiling 1078) | `open_workbook` | the one Excel door, with the guard |
| **T-12/T-14 files, ported ahead (AD-T7-1)** | `knowledge/supersede.py` (full v2: TD-0374 live-actor guard, parent precedence, journal), new `supersede_cascade.py`, new `doc_lifecycle_journal.py`, `faq_lifecycle.py` + `sync_for_document`/`restore_for_document` (verbatim, additive), `faq_store.log_gate` + `approval_stage_id`/`actor_role` | Every ingest calls these. Without them each ingest raises ImportError and S1 is untestable. All their dependencies already exist in v3. **T-12/T-14 must start from these files, not re-port them.** |

## Tests (PG 5434, `-n 0`)
- Ported: 24 v2 test files (`test_kb_{chunk_article,doc_ingest_dedup,doc_quality,gate_log_document,ingest_interrupted,ocr_faq_trigger,ocr_per_page,ocr_review,ocr_supersede,ocr_wiring,pdf_clean,pdf_ocr,reingest_no_scope,sheet_labels,sheet_markdown,slides_source,structure,structure_annex,supersede_dates,table_grid,table_schema,table_tools,table_verify,text_repair}`).
- New: `test_kb_v2_port_ingest_wiring.py`, 8 tests.
- **Result: 582 + 8 = 590 passed, 22 failed, 1 skipped.** Every one of the 22 failures depends on an S1/S2 module this task does not own (table below).
- Test adaptations (no assertion loosened):
  - `gate_log_document::TestMigration`: rewritten to the T-2 verify-only semantics. A narrow CHECK now raises.
  - `table_tools`: v3 has no `requires_confirmation` facet, so the HITL check reads it with `getattr` (default False). The planner-counter pin now checks `metrics_extra` identity.
  - `pdf_ocr`: imports changed to `config_tunables`.
  - `sheet_labels`: the `kb_cell_coords` (T-11) and `kb_clarify.is_spreadsheet_row` (T-13) cross-checks are removed. Their owners re-add them from v2 `services/tests/test_kb_sheet_labels.py`.
- Red when reverted (checked): builtin registration → 23 red · worker derive registration → 2 · OCR sub-router → 9 · memory wrap → 4 · `DocumentHasNoText` → 7 · `can_deliver_image` → 2 · `sync_for_document` live branch → 28 · supersede live-actor guard → 13 · shared metric object → 1.

| Deferred failure | Count | Needs |
|---|---|---|
| `faq_rebind` (kb_reingest plan/apply) + `faq_store.insert_faq(section_ord)` | 10 | T-12 |
| `faq_lifecycle.STATUS_WRITER_MODULES` | 1 | T-12 |
| `reembed.rechunk`, `VectorTable.context_col` | 4 | T-8 (in progress this stage; re-run at the stage gate) |
| `_kb_db` PATCH guard during `ocr_review` (409), `provenance` projection, `/kb/jobs` `document_status` via `ingest_job_status` | 6 | T-14 |
| `source_store.archive_document(actor=…)` + journal | 1 | **unowned** (no task lists `source_store.py`); orchestrator to assign |

Still forward references: `kb_reingest` → `faq_rebind` (T-12); `_kb_upload.validate_link_url` → `_kb_db._EXTERNAL_URL_RE` (T-14). Both are lazy imports and fail loud.

## Gates
- ruff: clean on every touched file.
- `scripts/lint-guardrails.sh`: PASSED WITH WARNINGS. Size budgets pass. No warning is in a touched file.
- Regression: 94 existing v3 test files that import the touched modules → **1754 passed, 2 failed**.
  - `test_config_owner_split_4p` is pre-existing (TD-0703).
  - `test_kb_ingest_retrieve::test_writes_document_sections_chunks` failed because R-8 section packing (v2 `chunk_pack`) cites at the article level now. That one assertion was changed to v2's `"Chương II › Điều 5"`, a single line in a file T-6 is also editing. The file now gives 72 passed.

## For the orchestrator
- R-2 config: the MinIO host must be in `AGENTOS_IMAGE_HOST_ALLOWLIST` and the vision tier must be a VL model (values/env.ci: T-4/T-24). The kind round-trip is T-21.
- R-1 "re-ingest ±2 %" and the R-3 `kb_tool_calc` lane are measured in S4 (T-20/T-18). They are not measured here.
- Ledger candidates:
  - P2: `source_store` has no owner (v2 delta: journal + `sync_for_document` on archive/restore).
  - P3: `csv_io.py` is at its ceiling, so `open_workbook` shares an import line.
