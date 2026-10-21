# kb-v2-port S1 · T-9 — ETL hardening v2 → v3 (done, not committed, not run against any live DB)

> Spec `docs/specs/kb-v2-port.html` T-9 (R-25…R-29) · B decisions OQ-7 (chat 90 d), OQ-8 (v2 CI after a read-only count), OQ-10 (`--retire-missing`, soft-delete only) · 2026-10-21.
> Harness components: **Validation** (coverage fail-loud, ownership guard, reconciliation, verify script), **Security** (tenant gate), **Orchestration** (plan, object copy).

## Files (all inside the T-9 boundary)
| File | Change |
|---|---|
| `services/runtime/etl_v2/spec.py` | `EntitySpec` + `dropped_columns`, `unique_keys`, `conflict_target`, `object_keys`, `retire`; `translate_object_key()` (one function for row + object). |
| `…/coverage.py` **new** | R-25: every source column mapped or `dropped_columns{col: reason}`; every v2 `kb_*`/`guard_*` table planned or in `NOT_MIGRATED`; else `CoverageError` before any write (dry run too). Report lists both, with source row counts. |
| `…/plan_knowledge_v2.py` **new** | `KB_PREREQ` (kb_category, kb_approval_stage, kb_unanswered), `KB_V2_ONLY` (category_suggestion, faq_variant, shorthand, table, table_row, gate_log), `KB_CHAT` (conversation/message 90 d, whole threads; citation), `GUARD` (guard_policy tenant rows, guard_event 90 d), `NOT_MIGRATED` (ingest_job, source, sync_run, sync_state, schema_state), gated/covered groups. |
| `…/plan_knowledge.py`, `plan_knowledge_derived.py`, `plan_workforce.py`, `plan.py` | Δ columns (kb_document ×6, kb_faq ×7), vectors carried (chunk, faq, intent_example + `embedding_folded`, faq_variant — R-28), GENERATED columns declared dropped, `unique_keys`, `retire`, `object_keys` (`kb_document.object_key` seg 1, `skill_recordings.source_key` verbatim). Order: prereq → knowledge → derived → v2-only → chat → guard. |
| `…/ownership.py` **new** | For carried serial ids: refuse to overwrite a row v3 created itself (not in `etl_id_map`); adopt a v3 seed row only if it matches every `unique_keys`; refuse same natural key under another id. Prints ids + counts only. |
| `…/tenant_gate.py` **new** | R-29: every translated source tenant of the knowledge group ∈ `tenants.slug` (∪ tenants this pass writes) ∩ Keycloak `/chains/<tenant>` (canonical `_admin_users_chain.resolve_chain_group`); unreachable Keycloak ⇒ fail closed. |
| `…/retire.py` **new** | OQ-10: rows migrated earlier whose v2 source row is gone (whole table, never the window) → `status='archived'` with `--retire-missing`; never DELETE; `dst_key_expr` now NULL-safe (shared with reconcile). |
| `…/reconcile.py` | Digest only keys in today's source scope; migrated keys outside it are classified: left window (ok) / retired (ok) / missing in v2 and live (blocker). Fixes rows aging out of the 90-day window failing a later pass (also latent for `runs`). |
| `…/objects.py` | Generalised to every `object_keys` column; source key read from v2 for migrated ids, destination key via `translate_object_key`; SHA-256 read-back verify; skip when same size + same v2 ETag (`etl-source-etag` metadata); report lists row ids, not keys. |
| `…/engine.py`, `job.py`, `report.py`, `translate.py`, `__init__.py` | Wiring: ownership guard per batch, `ON CONFLICT` expression target, coverage + tenant gate pre-flight, `retire_missing`, `chain_exists` injection, report `coverage` / `tenant_gate` / `objects` (renamed from `recording_artifacts`) / `adopted_v3_rows` / `retired`. |
| `…/verify.py` **new**, `scripts/etl/verify_kb_migration.py` **new** | Read-only both sides: counts+checksum per entity, objects v2⇒v3 (fails closed when stores unset), NULL embeddings, audience visibility, 20 random rows/entity column-by-column. Exit 0/1/2; JSON report. |
| `scripts/etl/run_etl.py` | `--retire-missing`. |
| `…/source_schema.py`, `source_schema_kb.py` **new**, `source_sample.py`, `source_sample_kb.py` **new** | Fixture = v2 @ `a51e47ba` (import-point DDL + ALTERs/CREATEs v2 added); synthetic rows per behaviour. |
| `docs/runbook/etl-v2-to-v3.md` | New pre-flight refusals, `--retire-missing`, object copy, id collisions, §9 KB order: v2 CI read-only count (SQL in a READ ONLY txn) → local rehearsal → v3 CI → cutover delta. |
| `services/tests/test_etl_v2_kb_port.py` **new** (16 tests); `test_etl_v2_migration.py` (fixture: chain lookup stub; object tests on the new API) | |

## Verification (PG 5434, `-n 0`)
- `test_etl_v2_{migration,plan,self_reference,kb_port}.py`: **61 passed**. First pass reconciles all 42 entities; second pass writes 0 rows; dry run writes 0 rows (incl. new tables).
- Red-when-reverted (each mechanism removed in turn, then restored): coverage 2 red · tenant gate 3 · ownership 2 · out-of-scope classification 3 · object-key translation 1 · SHA verify 1 · NULL-safe key 1 · retire 1 · ETag skip 1 · vectors carried 1 · seed adoption 1 · verify sampling 1.
- Dependents `test_sot_guard`, `test_config_sot_p5_clean`, `test_s3_client_metrics`: 79 passed.
- `ruff` clean on all touched files; `scripts/lint-guardrails.sh` PASSED WITH WARNINGS, none in these files; `secret-scan.sh` on them CLEAN. Sizes ≤ budget (`source_schema.py` 499, `engine.py` 474).
- **Not run** against v2/v3 local or CI (S4 T-20 / T-24).

## Autonomous decisions
1. guard_policy and kb_shorthand are keyed on their natural key (expression `ON CONFLICT`); their ids and `kb_shorthand.group_id` (derived label) are declared dropped. Platform guard default stays v3's.
2. guard_event migrates in the same 90-day window as chat; kb_unanswered and kb_gate_log are carried whole.
3. Tenant gate and table coverage apply to the `knowledge` group (identity creates tenants itself).
4. `kb_document.status ocr_review→processing` kept — it is in `contracts/naming-map.json` (not T-9's file).

## For the orchestrator (ledger is yours)
- **B decision before T-20 (likely blocker):** v3 local was used natively after the 2026-10-17 ETL (FAQs 3,802 vs 3,363, intents, 9,437 unanswered, 18 gate-log, 71 guard events). Carried ids will collide and the ETL now stops instead of overwriting. Options: rehearse on a fresh v3 KB, or build id remapping (new ETL feature). v3 CI is empty today, but must not be used before T-24.
- Contract: drop `kb_document.status ocr_review→processing` from `naming-map.json` once T-7 serves OCR review (P2).
- Real v2 @ `a51e47ba` non-KB tables were not re-introspected; coverage will name any new column on the first dry run (by design).
- Vectors: `reembed --check` is T-8's; runbook calls it after the pass; not wired as an automatic ETL exit step (P2 if wanted).
- Entities without a soft-delete column (`kb_chunk`, `kb_section`, `kb_document_audience`, `kb_applicability`, …) whose v2 rows vanish stay a manual blocker (v2 re-ingest replaces chunks) — expect it in T-25's delta (P2).
