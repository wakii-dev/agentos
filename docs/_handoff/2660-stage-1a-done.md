# 2660 — stage 1a done: `write_workflow_examples` incremental

Issue #2660 (P1). Branch `fix/2660-pack-sync-after-deploy`.

## Files changed
- `services/runtime/intent/examples.py` (342 → 398 LOC)
- `services/tests/test_intent_examples_incremental.py` (new, 167 LOC)

## Design (≤10 lines)
- Root: delete-all + re-embed-all per workflow on every pack install (boot) → ~27 embeds / ~2.5 s CPU per workflow, api loop starved, liveness 137.
- Fix at the one writer: new `_sync_workflow_examples` — one SELECT of the rows `_delete_generated` targets (`tenant_id, origin='generated', owner_sub IS NULL, source_ref='workflow:<id>'`), diff against `workflow_example_texts` (label, text), embed + `_write` only missing / `embedding IS NULL`, `DELETE … id = ANY(%s)` only unwanted rows. Writes happen before deletes, so the corpus is never empty mid-sync.
- Not runnable (missing / not published / ephemeral) → `_delete_generated` as before, no embed.
- Return shape unchanged: `{"removed", "workflow", "status"}`; `INTENT_EXAMPLES_WRITTEN` still counts rows written.
- `write_workflow_examples` = thin wrapper returning the counts. `refresh_workflow_examples` calls `_sync_workflow_examples` and runs `refresh_tenant_examples` when runnable AND the wanted set is non-empty (old gate on "rows written" would be 0 for an unchanged workflow).
- No new table / flag / second path; insert still via `_write` → `events.upsert_example`. Embedding-model change stays a migration concern (`schema_ddl.py`).

## Tests (`services/tests/test_intent_examples_incremental.py`)
- `test_an_unchanged_workflow_costs_zero_embeddings`
- `test_a_rename_embeds_only_the_new_sentences_and_drops_the_old`
- `test_a_row_stored_without_an_embedding_is_embedded_again`
- `test_an_unpublished_workflow_loses_every_generated_row_without_embedding`
- `test_rows_outside_the_generated_scope_are_left_alone`
- `test_the_tenant_half_still_runs_for_an_unchanged_published_workflow` (gate of `refresh_workflow_examples`)

## Callers
- `workflow_versions/published.py` → `refresh_workflow_examples_safely` → `refresh_workflow_examples`: no code change; unchanged workflow now 0 embeds, tenant half still runs (idempotent).
- `intent/backfill.py` → `write_workflow_examples`: no code change; same shape; unchanged workflows are no-ops.
- `ai/eval/intent_golden_run.py` → `refresh_workflow_examples`: no change (fresh DB → same full write).
- Existing tests (`test_intent_chat_kinds.py` rename/unpublish, `test_capability_backfill.py`) assert the same observable results; not run (no PG locally).

## Gate results
- `uvx ruff check` on both files: All checks passed.
- `python3 -m py_compile` both files: OK.
- `scripts/lint-guardrails.sh --staged`: skips (no staged files; `add -N` is not in the cached diff). Whole-repo run prints no finding for either file (the 91 repo-wide errors are pre-existing, in other files). Size 398/500 and 167/800.

## NOT checked
- pytest (needs PG on EKS) — none of the 6 new tests or the existing intent tests were run; "RED when fix reverted" is by reasoning, not executed.
- Real-DB behaviour of the `embedding IS NOT NULL` select and `id = ANY(%s)` with psycopg list adaptation.
- Not measured: actual CPU/boot-time effect on EKS.
- Edge: a non-generated row with the same (tenant, owner NULL, label, text) would still be overwritten by the upsert's `ON CONFLICT` (unchanged from before).
