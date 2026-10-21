# kb-v2-port T-9b: KB ETL through `etl_id_map` + per-entity watermark (done; not committed, not deployed, not run against a live DB)

> Spec `docs/specs/kb-v2-port.html` T-9b (AD-S1-1 revised, B approved 2026-10-21) · ADR-0069 §4.1 · follows `kb-v2-port-s1-t9.md`.
> Harness components: **Orchestration** (multi-pass ETL), **Validation** (plan reference check, reconcile in v3 ids, fail-loud).
> Extra item from the orchestrator: `pham_vi` → `admin_area` (migration + ETL).

## Files
| File | Change |
|---|---|
| `services/runtime/etl_v2/idmap.py` **new** | `IdMaps` holds one map per pass and runs in three modes: `write`, `dry` and `check`. `resolve_rows` applies the same rewrite in the writer, in reconcile and in verify. On first sight a row is adopted by natural key, or gets a new id from the sequence (`serial_pk`), or keeps or mints a text id (`minted_pk`). Later passes look the id up. References are rewritten through the map: `id_refs`, `poly_refs` (kind+id), `token_refs` (`document:<id>`, re-sorted by `sorted_pair`) and `json_refs` (`citations[]`). An unmapped FK fails loud. An unmapped soft reference becomes NULL and is counted. `check_plan` stops the pass when a v3 FK to a remapped table is undeclared, or when a target is planned later. |
| `spec.py` | New fields `minted_pk`, `id_refs`, `poly_refs`, `token_refs`, `json_refs`, `sorted_pair`, `unique_match`, plus the properties `remap_column` and `ref_columns`. `serial_pk` now means "id assigned through the map". |
| `plan_knowledge.py`, `plan_knowledge_derived.py`, `plan_knowledge_v2.py`, `plan.py` | Every KB reference is declared. `kb_applicability` and `kb_faq_feedback` moved to `KNOWLEDGE_LINKS`, which runs after the chat group because their targets come later. Watermarks were added (scope, entity, fact, relation, feedback, citation). Watermarks that missed updates were removed: `kb_collection` and `kb_message` used `created_at`. `kb_document.source_id` and `sync_run_id` are now dropped because they pointed at NOT_MIGRATED tables. `kb_entity` is adopted by its folded name. `ENTITY_TYPES` (`pham_vi`→`admin_area`) is applied to `kb_entity_type.type` and `kb_entity.type`. |
| `engine.py`, `job.py`, `reconcile.py`, `verify.py`, `report.py`, `ownership.py`, `schema.py` | The resolver is wired in before the FK check, `on_rows`, dedupe and write. `IdMaps` is shared across the pass. `ownership` is reduced to the natural-key guard plus the shared `key_match_sql`. `advance_serial` was removed because ids now come from `nextval`. The report shows `new_ids` and `unresolved_refs_set_null` (`sequence_set_to` is gone). In reconcile, folding is enabled for adopted entities. |
| `services/runtime/migrations/kb_entity_layer.py` | Seeds `admin_area` instead of `pham_vi`. Adds `ENTITY_TYPE_RENAMES` and `NAME_FOLD_SQL`; the generated-column DDL is byte-identical. The new step `_rename_entity_types` is idempotent. It moves `pham_vi` rows to `admin_area`. On a folded-name clash it merges aliases, repoints `kb_relation` subject/object and `kb_fact.subject_entity_id` to the survivor, and archives the duplicate. The old type is set to `deprecated` and is never deleted. Also fixed one pre-existing ruff F541 in this file. |
| `docs/runbook/etl-v2-to-v3.md` | Rewrote §7 Ids. Updated the watermark list, the report fields, the troubleshooting rows and step 1 (native KB rows are now fine). |
| Tests | `test_etl_v2_idmap.py` is **new** (10 tests). `test_etl_v2_kb_port.py` now resolves ids through the map; the two "carried id aborts" tests were removed because the behaviour is superseded and adoption is tested instead. `test_etl_v2_migration.py` lost its "carried ids advance the sequence" test (obsolete). `test_kb_entity_layer.py` has +2 tests. |

## Verification (PG **5434**, `-n 0`)
- ETL suites, `test_kb_entity_layer`, `test_kb_entity_normalize` and `test_migration_registry_split`: **115 passed**. The ETL subset alone (migration, plan, self_reference, kb_port, idmap): 69.
- Gate tests (a)–(d), in `test_etl_v2_idmap.py`:
  - (a) A first pass into v3 that already has native rows at the SAME ids passes. The native rows are byte-identical before and after, no v2 id is carried, and the chunk, FAQ, gate-log poly reference, citation JSON and audience rows all point at the migrated parents.
  - (b) A second pass shows 0 inserts, 0 updates and 0 new ids. `etl_id_map` and the sequences are unchanged.
  - (c) An `--incremental` pass reads only the 2 changed or new FAQs and 0 rows from the watermarked entities. The new row's reference resolves through the map persisted by the earlier pass.
  - (d) Count and checksum match for every knowledge entity. Repointing a chunk at a native document fails the checksum.
- Red when reverted (each mechanism removed in turn, then restored; numbers are red tests out of 10):

  | Mechanism removed | Red tests |
  |---|---|
  | Carry ids | 4 |
  | Map lookup | 8 |
  | `kb_category` watermark | 1 |
  | Reconcile without the rewrite | 8 |
  | Type rename | 1 |
  | Adoption | 9 |
  | FK plan check | 1 |
  | JSON refs | 1 |
  | Poly refs | 1 |
  | Migration rename + seed (`test_kb_entity_layer`) | 2 |
- `ruff` is clean on all touched files. `scripts/lint-guardrails.sh` reports nothing in these files; its 17 BLOCKs are pre-existing and in other files. `secret-scan.sh` on the touched files is CLEAN.
- Largest file is `idmap.py` at 461 LOC, which is within budget.

## Autonomous decisions
1. Integer ids always get a new id on first sight, even when the v2 id is free (B: "new dst id"). Earlier identity entries in `etl_id_map` from the 2026-10-17 local pass are honoured as written.
2. Chat text ids (`kbc_…`) are kept when v3 does not use them, and minted `<prefix>_<hex12>` otherwise. This uses the app's `kb_answer_store.new_id`. Stored message content is the display text with markers stripped, so only `citations` JSON is rewritten.
3. An unmapped soft reference (no FK) becomes NULL and is counted. An unmapped FK, poly reference to a NOT NULL column, or conflict token fails loud. `guard_event.turn_id` and `kb_citation.run_id` are opaque correlation ids and are not mapped.
4. Adoption writes v2 values onto the adopted v3 row: this is the natural-key upsert. If the natural key belongs to a row an earlier pass migrated from a different v2 id, the pass fails loud and does not merge.
5. `kb_entity_type` for `admin_area` takes v2's label ("Phạm vi") when v2 has `pham_vi`. That is the upsert semantics; flagging it for B if the v3 label must win.

## For the orchestrator (ledger is yours)
- Spec §Tasks T-9b should be ✅ with this evidence (spec file not touched: other owner).
- P3: `services/runtime/ai/redactor.py:265` docstring still says type `pham_vi`. Not my file.
- P2: `contracts/naming-map.json::enum_values` should gain `kb_entity.type`/`kb_entity_type.type {pham_vi: admin_area}`. Today the plan applies it, but the contract does not require it.
- P3: other Vietnamese entity-type ids (`chuc_danh`, `cong_ty`, `van_ban`, `san_pham`, `cua_hang`, `don_vi_to_chuc`) were left as is (out of scope).
- Still not run against v2/v3 local or CI (T-20 / T-24). The B blocker from T-9 (native v3 local KB) is lifted by this task.
