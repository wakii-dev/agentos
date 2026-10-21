# kb-v2-port S4 — ETL id-map succession after a v2 re-ingest (rules §13.3)

> Branch `feat/v3-kb-v2-port` (worktree `tmp/wt-kb`) · 2026-10-21 · not committed ·
> no kind/kubectl used · TECHDEBT / tracker / spec deliberately not edited (caller owns them).

## Failure

Dry run on kind against real v2 data:
`IdCollisionError: kb_section: v2 id 3074 has the natural key ['document_id','ord'] of v3 row
1693, which an earlier pass migrated from a different v2 row.`

## Root (layer: id map — `services/runtime/etl_v2/idmap.py::IdMaps._adopt`)

The 2026-10-17 pass mapped 2617 `kb_section` src ids. v2 re-ingest HARD-DELETES a document's
child rows and re-creates them with new ids and the same natural key; 2523 of the 2617 mapped
src ids no longer exist in v2. `_adopt` treated "natural key held by a v3 row owned by another
src id" as a collision unconditionally — it never asked whether that owner was still alive.
Generic gap: every entity with `unique_keys` (sections, categories, variants, entities …).

## Why not caught before

The T-9b suite only modelled "v2 renamed a row and reused its key" (owner alive) and
"v3-native row took the key"; no test re-created a v2 row under a new id after a pass, which
is exactly what v2 re-ingest does on every document refresh.

## Fix (one place, generic)

- New `services/runtime/etl_v2/succession.py`:
  - `alive_at_source(src_conn, spec, src_ids)` — ONE read-only query per contested batch
    against the WHOLE v2 table (not windowed), typed `= ANY(CAST(%s AS <type>[]))` for a
    single-column PK, `concat_ws` text compare otherwise; results in `etl_id_map.src_id` form.
  - `settle_contested(...)` — owner gone ⇒ succession (stale src ids dropped via
    `IdMaps.forget`); any owner alive, or no source connection ⇒ `IdCollisionError`
    (message now names the live v2 id(s): `… still exist in v2`).
- `idmap.py`: `IdMaps(..., src_conn=None)`; `owners()`, `forget()` (write: `DELETE FROM
  etl_id_map … src_id = ANY(...)` in the entity's dst transaction; dry: memory only; check
  mode never adopts, so unchanged); `_adopt` returns `(rows, succeeded)`;
  `ResolveStats.succeeded`. The new src→dst pair is persisted by the existing
  `job._migrate_one → bookkeeping.record_ids` path (no second writer).
- Plumbing: `job.run` and `engine.migrate_entity` (standalone) pass `src_conn`;
  `EntityResult.succeeded`; report key `succeeded_vanished_v2_ids`.
- Runbook `docs/runbook/etl-v2-to-v3.md` §7 "Ids": succession paragraph, report-reading
  order, error-table row updated.

One translation, two consumers: reconcile/verify use `check` mode (lookup only); after a
write-mode succession the map holds `new_src → dst` and no stale row, so both render the same
row; `retire.missing_at_source` no longer sees the stale src id (OQ-10 not tripped).

## Files

| File | Change |
|---|---|
| `services/runtime/etl_v2/succession.py` | new (89 LOC) |
| `services/runtime/etl_v2/idmap.py` | succession hook, `owners`/`forget`, stat (487 LOC ≤ 500) |
| `services/runtime/etl_v2/engine.py` | `succeeded` field + `src_conn` to standalone IdMaps (491 LOC) |
| `services/runtime/etl_v2/job.py` | `src_conn` to the pass IdMaps |
| `services/runtime/etl_v2/report.py` | `succeeded_vanished_v2_ids` |
| `services/tests/test_etl_v2_succession.py` | new, 5 tests |
| `docs/runbook/etl-v2-to-v3.md` | succession paragraph |

## Tests (PG :5434, `-n 0`)

- `test_etl_v2_succession.py`: 5 passed — (a) write succession + re-run no-op (kb_section);
  (a) dry run reports 1 succession, map untouched; (a') generic on kb_category with
  `--retire-missing` (row not archived, `retired == 0`); (b) owner still alive ⇒
  `IdCollisionError … still exist in v2`, map untouched; (c) reconcile checksum equal +
  `verify_kb_migration.main` exit 0 (`samples:kb_section`, `samples:kb_chunk` PASS).
- All ETL suites (`test_etl_v2_{idmap,kb_port,migration,plan,self_reference,succession}`):
  **73 passed**.
- `ruff check services/runtime/etl_v2 scripts/etl <new test>`: clean.
  `scripts/lint-guardrails.sh`: 0 BLOCK (PASSED WITH WARNINGS, none in touched files).

## Red-when-reverted evidence

| Revert | Result |
|---|---|
| `settle_contested` always collides (`if True:`) | 4 failed (a, a-dry, a', c), 1 passed (b) |
| `settle_contested` never collides (`if False:`) | 1 failed — (b) |
| `IdMaps.forget` skips the `etl_id_map` DELETE | 1 failed — (a) stale mapping kept |

## Not done / for the caller

- Re-run the kind dry run (and then the real pass) on the real data to confirm the 3074/1693
  class clears; the remaining stale src ids that have NO successor (sections truly removed)
  will surface as `missing_at_source` on `kb_section`/`kb_chunk` (no soft-delete column) —
  expected OQ-10 behaviour, resolve per runbook.
- Children without `unique_keys` (`kb_chunk`) cannot succeed: re-ingested chunks get new v3
  ids and the old ones are reported missing. Ledger candidate (not written — caller owns
  TECHDEBT).

---

## Round 2 (2026-10-21) — guard path, reused ids, dry-run collection

### Failure

Real-data dry run (after round 1): `IdCollisionError: kb_entity: 22 incoming row(s) share
their ['tenant_id','type','canonical_name'] with a v3 row that has a different id (v3 id(s):
18, 19, 20, …)` from `ownership.guard_batch`.

### Root

The ids listed by `guard_batch` are the INCOMING rows' assigned ids, positive in a dry run ⇒
they came from a map LOOKUP (already-mapped v2 id), not from first sight. So v2 re-derived
`kb_entity` and REUSED ids: mapped v2 id S → v3 row D, but S's natural key now names v3 row D'.
`assign_pk` only ran natural-key logic for unmapped rows, so `guard_batch` was the first
thing to see it. Second gap: a dry run stopped at the first collision, hiding the others.

### Fix

- `succession.relocate` (called from `IdMaps.assign_pk` for mapped rows of entities with
  `unique_keys`, write + dry; check mode untouched): key now held by D' owned by other v2
  ids → same `settle_contested` rule (all owners gone ⇒ S re-pointed to D'; any live ⇒
  `IdCollisionError … still exist in v2`). A v3-native holder (no owner) is left to
  `guard_batch` (still fails loud, unchanged).
- `IdMaps.orphan`: D left without any v2 owner gets `etl_id_map(src_id='etl-orphaned:<D>')`
  (write: inserted in the entity transaction; dry: memory). That reuses OQ-10 as is:
  reconciliation reports it missing at source, `--retire-missing` archives it. A later row
  that claims D's key succeeds the orphan. `alive_at_source` never queries orphan ids.
- `ownership.natural_key_hits`: one shared query for adoption and relocation (moved out of
  `_adopt`, no second rendering).
- Dry-run collection: `IdMaps(collect=True)` in a dry `job.run`; `IdMaps.collision()` raises
  in write mode, records in a collecting dry run. Wired at every data-driven collision site:
  `settle_contested`, `_adopt` two-keys-two-rows, `engine` around `guard_batch`. After all
  entities and the report, the job raises ONE `IdCollisionError` listing all + report path.
- Audit of the remaining raise sites: `IdMapError` (unknown remapped target, no sequence,
  `check_plan`) are plan/schema errors raised before or independent of data — left
  fail-fast; `MissingParentError` not a collision — unchanged.

### Files (round 2)

`succession.py` (120 LOC), `idmap.py` (500), `ownership.py` (117), `engine.py` (494),
`job.py` (252), `docs/runbook/etl-v2-to-v3.md`, `services/tests/test_etl_v2_succession.py`
(+4 tests, 9 total).

### Red-when-reverted (round 2)

| Revert | Result |
|---|---|
| relocation off (`assign_pk` skips `relocate`) | 3 failed: reused-id move, orphan retire, swapped-keys message |
| `IdMaps.orphan` no-op | 2 failed: reused-id move (successor cannot take D), orphan retire |
| dry run not collecting (`collect=False`) | 1 failed: dry-run lists kb_section + kb_entity |

### Item 3 — hard-delete variant declined

The first proposal (hard-delete migrated `kb_chunk` rows) contradicts ADR-0069 §5.3 /
rules §5.2 and was declined; the orchestrator re-scoped it to soft-retire (round 3).

---

## Round 3 (2026-10-21) — AD-S4-3: `kb_chunk` soft-retire (rules §5.2, no delete)

### Failure

Measured read-only by the orchestrator: 3934 ETL-mapped `kb_chunk` rows in v3 local, 3789 of
their v2 src ids vanished (v2 re-ingest rebuilds chunks); even with succession 1657 stale
chunks have no successor and would stay LIVE in retrieval — `kb_chunk` had no soft-delete
column, so `--retire-missing` could only report them.

### Root

Security/serving component: the chunk had no lifecycle state, so the one generic remedy
for vanished rows (OQ-10 soft-retire) could not apply, and no serving reader had a chunk
status to filter on.

### Fix

- Migration `services/runtime/migrations/kb_chunk_status.py` (template `kb_category_wave4`):
  `kb_chunk.status TEXT NOT NULL DEFAULT 'active'`, CHECK `kb_chunk_status_chk`
  (`active|archived`), partial index `idx_kb_chunk_archived (document_id) WHERE status <>
  'active'`; lock-free `schema_complete` probe; registered LAST in `migrations._apply_all`
  (+ the two registry-order tests).
- ETL plan `kb_chunk`: `unique_keys=(("document_id","ord"),)` (join only, no DB constraint),
  `constants={"status": "active"}` (a written row is backed by a live v2 row ⇒ a successor
  re-activates an archived row; vanished rows are never read so stay archived),
  `retire=("status","archived")`. `retire.retire` only touches keys from `etl_id_map` ⇒
  never v3-native chunks. The plan validator already refuses `retire` on a column the plan
  never writes, which pins the constant.
- ONE predicate: `kb_acl_predicates.chunk_servable(alias)` (identifier-checked), composed into
  `KB_ACL_PREDICATES` (⇒ both hybrid legs + `answer_cache_acl`) and reused by:
  `vector_backend` (4 queries: pgvector + brute force, with/without collection),
  `answer_cache.fetch_chunk_versions` + `_versions_current` (archived ⇒ stale),
  `kb_faq_evidence._PINNED_SQL`, `kb_synonym_mining.corpus_window`.
- `etl_v2/verify.check_vectors`: NULL embeddings counted among servable chunks only.
  Reconcile/verify counts: archived mapped chunks are classified `retired` (resolved).

Readers judged NOT serving (unchanged): `citations.get_citations` (audit of past runs),
`kb_answer_store` section-id enrichment (ids come from filtered retrieval),
`sheet_relabel` + `doc_ingest`/`kb_reingest`/`ingest` (maintenance / v3's own derived-index
replace), `eval/kb_golden_synth_pack` (eval). Not edited, flagged for the owner:
`services/api/_kb_docs_db.py` admin chunk counts (services/api is another agent's area —
counts include archived chunks) and `ai/kb_shorthand_store.py` vocab CTE (file has another
agent's uncommitted edits; archived words in vocab only suppress gap candidates).

### Files (round 3)

`migrations/kb_chunk_status.py` (new), `migrations/__init__.py`,
`knowledge/kb_acl_predicates.py`, `knowledge/vector_backend.py`, `ai/answer_cache.py`,
`ai/kb_faq_evidence.py`, `ai/kb_synonym_mining.py`, `etl_v2/plan_knowledge.py`,
`etl_v2/retire.py` (docstring), `etl_v2/verify.py`; tests `test_kb_chunk_status.py` (new, 8),
`test_etl_v2_succession.py` (+2, 11 total), `test_etl_v2_kb_port.py` (no-soft-delete example
moved kb_chunk → kb_section), `test_migration_registry_split.py`, `test_kb_v2_port_schema.py`;
runbook (§`--retire-missing`, verify line).

### Tests

KB + retrieval + answer-cache + ETL + migration-registry suites (183 files, PG :5434,
`-n 0`): **4624 passed, 6 skipped, 1 failed** — the failure is
`test_retrieval_eval.py::TestSemanticRecall::test_real_provider_is_not_mock`, an environment
assertion (needs `AGENTOS_EMBEDDING_BACKEND=local` + sentence-transformers). It touches no code
in this change (not baseline-run). Migration applied twice in `test_kb_chunk_status`. `ruff`
clean on every touched file (one pre-existing F401 in an untouched
`knowledge/fact_normalize.py` on HEAD); `lint-guardrails.sh` 0 BLOCK, all within budget.

### Red-when-reverted (round 3)

| Revert | Result |
|---|---|
| `chunk_servable` → `TRUE` | 7 failed: retrieval, pinned FAQ, cache evidence, mining corpus, vector backend ×2, verify vectors |
| `kb_chunk.retire` removed | 1 failed: retire-only-mapped-vanished + successor re-activation |
| `kb_chunk.constants` removed | plan refuses to import (`retire … column(s) ['status'] that the plan never writes`) |
| `check_vectors` filter removed | 1 failed: verify ignores archived chunk's vector |

---

## Round 4 (2026-10-21) — natural key is the identity (rules §13.3.6: analysis rewritten)

### Failure

Real-data dry run (aggregated): 19 `kb_entity` rows. v2 PERMUTED ids among live rows: v2 id
20 has the key of v3 row 22, whose owner v2 id 22 still exists but now carries another key,
and so on in a cycle over ids 20–41. Report:
`tmp/kb-v2-port-s4/20261021-232942-63504/etl-reports/etl-20261021T162948_137785Z-dry-run.md`.

### Root — the wrong assumption

Rounds 1–2 decided "owner still exists in v2 ⇒ duplicate". For an entity with
`unique_keys` the natural key IS the identity and the v2 id is not stable. A live owner is a
duplicate only if it STILL carries the same key. Rounds 1–2 were two patches on that
assumption: first-sight succession, then relocation of mapped rows. They are replaced by one
resolver, not patched a third time.

### Fix (one resolver)

- `succession.resolve_batch` replaces `_adopt` + `settle_contested` + `relocate`. It runs
  for every batch of an entity with `unique_keys` in write and dry mode; check mode stays
  lookup-only. Steps:
  1. Each row's holder H comes from the shared `natural_key_hits` query. A row whose key
     maps onto two different v3 rows is still a collision.
  2. H's other owners are classified on the source. **Vanished**
     (`alive_at_source`, batched) ⇒ stale. **Live with a different current key** ⇒
     displaced. **Live with the same key** ⇒ duplicate ⇒ `IdCollisionError … WITH THE SAME
     key` (collected in a dry run).
  3. An owner's current key comes from the batch itself when the owner is in the batch.
     Otherwise `current_holders` reads it: source row by PK over the whole table, the
     writer's `translate_row`, key `id_refs` through the map, then `natural_key_hits`. One
     rendering of "same key".
  4. A displaced owner in the batch is re-queued and resolved by its own key, which closes
     cycles; with no holder it gets a new id. A row left with no owner becomes an orphan
     (round 2). Owners that took H earlier in this pass (`seen`, same batch) are fold
     partners (frt→ho merge), not duplicates. A mapped row whose key is held by an
     UNOWNED v3 row is still left to `guard_batch`, which fails loud.
- Map updates go through `_put`, `forget` (write: `DELETE` in the entity transaction) and
  `orphan`. New ids are persisted by `record_ids` as before.
- Downstream references: `kb_fact` (#22) and `kb_relation` (#23) run after `kb_entity`
  (#21); `check_plan` enforces this order. The resolver adds `IdMaps.rekeyed`. In an
  `--incremental` pass, `job` drops the watermark of every entity whose `ref_targets`
  intersect it, so referrers are re-read in full. `ref_targets` is a new helper, shared
  with `check_plan`.
- Stats/report: `ResolveStats.rekeyed` → `EntityResult.rekeyed` → report
  `rekeyed_by_natural_key`. Outcome per row:
  - `adopted`: a new id took an unowned row;
  - `succeeded`: a new id took a row from vanished owners only;
  - `rekeyed`: a live id changed v3 row, or took one from a renamed owner.
- The orchestrator's `etl_v2/schema.py` fixes and `test_etl_v2_schema_privilege.py` were
  kept untouched.

### Tests

`test_etl_v2_succession.py` now has 13 tests. Changed and new in this round:
- a live owner with the same key ⇒ duplicate (kb_category `frt` and `ho` slug fold);
- a renamed owner yields its key and gets a new row (kb_section ord move: the round-1 (b)
  scenario, which now correctly resolves instead of failing);
- a 3-cycle permutation (kb_entity) is resolved, 3 rekeyed, and a re-run is a no-op;
- a permutation in an `--incremental` pass rewrites an untouched `kb_fact` reference;
- the dry run collects duplicates of 2 entities, while write stops at the first;
- reused-id expectations changed to rekeyed 1 + succeeded 1.

All `test_etl_v2_*` + `test_kb_chunk_status`: **92 passed**. `ruff` clean;
`lint-guardrails.sh` 0 BLOCK (idmap 466, succession 202, engine 496 LOC).

### Red-when-reverted (round 4)

| Revert | Result |
|---|---|
| old assumption (any live owner ⇒ duplicate) | 3 failed: renamed owner, 3-cycle, incremental downstream |
| same-key check off (never a duplicate) | 2 failed: true duplicate, dry-run collection |
| incremental watermark reset off | 1 failed: incremental downstream reference |

---

## Round 5 (2026-10-22) — real-data write pass: groups, roots, fixes

Diagnosis: the run log, plus v3 local READ-ONLY (port-forward `kind-agentos` only). I did
not open v2. CLAUDE.md forbids port-forwards to anything named `*agentops*`, so the v2
facts below are inferred from the v3 map + log and marked as such.

| Group | Evidence | Root (layer) | Action |
|---|---|---|---|
| A. `kb_applicability` MissingParentError `table:1…15` | v3 `etl_id_map` kb_table = src 16–27 only; v2 read 12 tables (log) ⇒ v2 ids 1–15 no longer exist (inferred) | id map, `ref_resolve`: a non-nullable reference to a row v2 hard-deleted had no outcome but "fail" | FIXED generically: dangling-in-source rule |
| B. dry PASS / write FAIL | dry `ref()` gave a placeholder id to ANY unmapped id of a pass entity | id map dry mode modelled "entity is in the pass", not "row was read" | FIXED: placeholder only for v2 ids the pass read (`IdMaps._read`) |
| C. MISMATCH kb_section / kb_document_audience / kb_conflict / kb_intent_example | stale map rows (not seen this pass) = map − read exactly: 966 / 13 / 90 / 509 (+1 orphan); all 4 entities have `retire=None` | documented OQ-10 blocker: missing at source on an entity with no soft-delete column | NOT a code bug. Decision for B (below) |
| D. no report for the failed write | `job.run` raised before `report.write` | job | FIXED: report on abort |
| E. kb_intent_example 4237/4237 "updated" | cannot tell without v2 | unknown — v2 re-derivation (new embeddings) is plausible | CHECK: an immediate 2nd write pass must show `updated=0`; if not, it is non-idempotent (open) |

Group C facts (v3, read-only):
- the 13 stale audience rows all sit on `archived` documents ⇒ no access leak;
- 627 of the 966 stale sections sit on `ready` documents, and none is referenced by a
  published FAQ or an active chunk;
- `kb_conflict` has `status ∈ {open, resolved}`, with no retire value.

Options for B: (1) add soft-delete columns, like AD-S4-3 did for chunks (sections excluded
by your decision); (2) accept them as reported items and certify by hand; (3) treat them
as derived-index rows.

### Fix

- New `etl_v2/ref_resolve.py`: the reference rewriting moved out of `idmap.py` unchanged,
  plus `_settle_hard`. Unresolved FK / NOT NULL references are batched per target and
  checked against the source with `IdMaps.dangling` (→ `succession.alive_at_source`).
  - A v2 id that is gone ⇒ the row is marked `DANGLING` and counted per column.
  - Otherwise the old behaviour: check mode gives a placeholder; write/dry fail loud.
  - Without `src_conn` nothing is ever presumed gone.
  - Applies to plain, poly and token references.
- Every consumer skips marked rows:
  - `resolve_rows`: own PK and self-references run on `live_rows` only, so a skipped row
    allocates no id;
  - `engine`: `drop_dangling` keeps raw and translated rows aligned for `record_ids`;
  - `reconcile.expected_side` + `check_maps(dst, src)` → `dangling_in_source`;
  - `verify.check_samples` → absent.
- Report:
  - `dangling_in_source_skipped` per entity and `dangling_in_source` per reconciliation;
  - `aborted: {entity, error, detail}`, where `detail` is filled for `EtlError` only (other
    errors may quote row data);
  - verdict FAIL plus a markdown line `ABORTED at …`;
  - the original exception propagates with `add_note("Report: …")`.

### Tests

New `test_etl_v2_dangling.py` (4 tests):
- (a) skipped and counted in dry, write, reconcile and verify, with 1 row landing;
- (b) a live but unmigrated parent still fails loud, while 999 is dangling (unit, write
  mode);
- (c) dry placeholder only for rows the pass read;
- (d) the report is written on abort.

All ETL + chunk suites: **96 passed**. ruff clean; guardrails 0 BLOCK (engine 500 LOC).

| Revert | Result |
|---|---|
| dangling rule off | 2 failed (a, b) |
| dry read-set off (old: any pass entity) | 2 failed (a: dry count, c) |
| reconcile without `src_conn` | 1 failed (a: MISMATCH) |
| abort evidence off | 1 failed (d) |

---

## Round 6 (2026-10-22) — AD-S4-5: soft-retire everything v2 rebuilds

**Decision AD-S4-5** (orchestrator, under B's overnight autonomy): T-20 needs
`verify_kb_migration` to exit 0. Silently stale rows and hand-certified rows are not
acceptable. The `kb_chunk` pattern is extended generically.

### Scope

The orchestrator named four tables. Its own plan-level rule then forced three more:
- **Named:** kb_section, kb_document_audience, kb_conflict, kb_intent_example.
- **Forced by the rule:** v2 @5daf8ee6 has explicit `DELETE` paths for `kb_faq_variant`
  (`faq_derived`), `kb_table_row` (`table_verify`) and `kb_applicability` (`faq_store`,
  `doc_ingest`, `_kb_db`). They can vanish, so they could not be declared append-only and
  got the same treatment.
- **Declared `append_only`, with a reason in the spec:** kb_unanswered, kb_collection,
  kb_entity_type, kb_attribute_registry, kb_category_suggestion, kb_shorthand,
  kb_gate_log, kb_message, kb_citation, kb_faq_feedback, guard_event. v2 has no `DELETE`
  path for these; I grepped static and dynamic SQL in `services/` and `scripts/`.

### Fix

**Migration `kb_retire_status`**, registered after `kb_chunk_status`:
- adds `status TEXT NOT NULL DEFAULT 'active'` + a named CHECK `active|archived` to
  section, audience, intent_example, faq_variant, table_row and applicability;
- replaces `kb_conflict`'s inline `kb_conflict_status_check` once with
  `kb_conflict_status_chk` (`open|resolved|archived`);
- uses a lock-free `schema_complete` probe and is idempotent.

**ETL specs:**
- the six tables get `constants={"status": "active"}` + `retire=("status","archived")`;
- `kb_conflict` gets `retire` only, since its status comes from v2;
- new `EntitySpec.append_only`, exclusive with `retire`.

**One predicate per table** in `kb_acl_predicates`:
- `row_active(alias)`; `chunk_servable` delegates to it;
- `conflict_live(alias)` (≠ archived).

**Serving readers now filtering:**
- audience — ACL EXISTS (retrieval + cache ACL), FAQ visibility (`kb_faq_sql`), reingest
  payload, admin doc audience;
- applicability — ACL scope EXISTS, `_hybrid_sql` scope attach, `kb_faq_sql` ×2,
  `kb_faq_evidence`, `faq_gate`, `fact_store` ×3, `table_verify`, `faq_store` ×2,
  `supersede` ×2, `kb_reingest` ×2, `_kb_docs_db` ×2, `fact_normalize`;
- intent — routing `kb_intent_sql`, gateway import `intent/events`, `intent_seed._pending`;
- faq_variant — `_BEST_FORMULATION` (T1 FAQ match) and `faq_derived.plan`;
- table_row — `_SERVED_SQL`;
- section — `faq_gate.load_sections`, `faq_rebind` candidates, admin section list and
  counts;
- conflict — admin `list_conflicts`. The answer gate reads `status='open'`, which already
  excludes archived.

**v3 writers that re-activate:**
- new `knowledge/kb_lifecycle_sql.py` holds ONE upsert per link table:
  `UPSERT_APPLICABILITY` (used by `doc_ingest`, `faq_store`, `table_verify`) and
  `UPSERT_CONFLICT`, which re-opens an archived conflict (used by `faq_publish`,
  `supersede`). This also fixed 4 file budgets.
- `intent_seed` upsert sets `status='active'`; `faq_derived.sync_variants` upsert sets
  `status='active'`.

**Unchanged:** `doc_ingest`, `_kb_db` and `table_verify` delete + re-create (v3-native
path); new rows take the default `active`.

### Tests

**New `test_kb_retire_status.py` (7):**
- migration ×2;
- CONTRACT scan: every `FROM`/`JOIN` of a retirable table in `services/` composes the
  predicate or is in a documented allowlist (eval, audit, maintenance, v3 delete path). The
  test is red for a new unfiltered reader AND for a stale allowlist entry;
- an archived audience row hides the document;
- an archived scope link drops the document from that scope;
- an archived variant is re-added by sync;
- an archived section is not a gate candidate;
- an archived conflict leaves the list and is re-opened on re-detection.

**ETL tests:**
- plan-level `test_every_kb_entity_retires_vanished_rows_or_declares_why_none_vanish`;
- `test_vanished_rebuilt_rows_are_archived_and_verify_passes`: section + audience archived,
  verify exit 0;
- the old no-soft-delete example moved to append-only `kb_unanswered`.

| Revert | Result |
|---|---|
| audience predicate | 1 failed (audience hides doc) |
| applicability predicate (ACL) | 1 failed (scope) |
| variant plan filter | 2 failed (contract, re-add) |
| section gate filter | 2 failed (contract, gate) |
| conflict re-open CASE / list filter | 1 failed each |
| new unfiltered reader (faq_rebind) | 1 failed (contract) |
| kb_section `retire` removed | 2 failed (plan-level, ETL archive + verify) |

`ruff` is clean on touched files; the only pre-existing F401 is in the untouched
`fact_normalize.py`. Guardrails show 0 BLOCK after the `kb_lifecycle_sql` extraction
(doc_ingest 496, faq_publish 498, faq_store 497). Note: some SQL string lines from the
scripted predicate insertion are >100 chars; ruff does not enforce E501 here, and wrapping
them would push `faq_store`/`fact_store` over budget.

---

## Round 7 (2026-10-22) — vector checks after the certifiable pass (§13.3)

Diagnosis: v3 local READ-ONLY (`kind-agentos` only) + the local e5 model, re-embedding
in-process. Nothing was written. v2 was not opened: CLAUDE.md forbids port-forwards to
`*agentops*`, and an agent message cannot lift that. Every v2 fact below is inferred from
the v3 rows the ETL carried verbatim (`verify samples` = byte-equal).

| Group | Evidence (v3, all rows) | Root (layer) | Fix / remedy |
|---|---|---|---|
| A. `reembed --check` / verify judged rows that are never served | kb_chunk archived 1657: 1015 drift; kb_faq 8 NULL = all `archived`; intent `embedding_folded` 510 NULL archived | `reembed.TABLES[*].eligible` predates soft-retire (AD-S4-3/5), and the drift sample ignored `eligible` entirely | FIXED: `eligible` = served rows (`row_active` for chunk/intent/variant; faq `NOT IN ('rejected','archived')`); the sample uses it; rebuild skips archived |
| B. verify `vectors:kb_faq 236 NULL · 228 rejected` | 236 = 228 rejected + 8 archived; 0 NULL among served | verify had its own rule (`NULL == rejected`), not reembed's | FIXED: `check_vectors` iterates `reembed.TABLES` with the same `eligible`, every vector column, and prints the remedy |
| C. served migrated chunks don't match the v3 contract | 3242 active migrated: 3053 ok; 139 match a body-only embed (pre-R-8 composer in v2; 14 on ready docs); 50 cos ≈ 0 on docs 342/343 "Re-ingest probe" / "Quy dinh dinh muc (trace)" (non-e5 vectors in v2) | v2 data, carried verbatim (R-28) | DATA: `reembed --table kb_chunk` (canonical; rebuilds served rows only) |
| D. v3-native chunks drift | 33/40 body-only (e.g. doc 280 KB pack, E2E docs 287/291) | current `ingest_document` uses the composer, so these rows predate it or come from an older deployed image (not verified) | DATA: same rebuild. Not ETL — report to the KB owner if new ingests keep drifting |
| E. `kb_intent_example.embedding_folded` 4401 NULL | v3-only column (R-15); v2 rows arrive NULL (3881 migrated + 10 native active) | expected | DATA: `reembed --table kb_intent_example` (the ONE vector rebuild owner, per `intent_seed` docstring) |

Answers to the orchestrator:
- The check now judges served rows only. Archived rows are excluded; v3-native rows are
  served, so they are judged too.
- The 0.013 cosine comes from docs 342/343: v2 probe documents with non-e5 vectors. It is
  not a prefix mismatch (passage prefix verified: body-only re-embed = 1.0 on the
  body-only group).
- The derived column needs the canonical rebuild, not a check exemption.

Files: `knowledge/reembed.py` (eligible + sample), `etl_v2/verify.py` (`check_vectors`).

Tests:
- `test_kb_reembed::test_an_archived_row_is_neither_checked_nor_missing_nor_rebuilt`;
- `test_etl_v2_succession::test_verify_ignores_the_vector_of_an_archived_chunk`
  (rewritten: chunk + faq archived ⇒ ok, served ⇒ FAIL with remedy);
- `test_verify_requires_every_vector_column_of_a_served_row`.

| Revert | Result |
|---|---|
| chunk `eligible` → TRUE | 1 failed (reembed archived) |
| sample ignores `eligible` | 1 failed |
| faq `eligible` back to `<> 'rejected'` | 1 failed (verify archived) |
| verify back to 2 tables | 1 failed (folded column) |

Re-run for the orchestrator:
1. `reembed --table kb_chunk` and `reembed --table kb_intent_example`;
2. then `S4_ETL_CHECKS_ONLY=1`.

---

## Round 8 (2026-10-22) — KB smoke 3/12: diagnosis (no ETL/predicate defect)

Diagnosis used v3 READ-ONLY SQL (`kind-agentos`), the API log, local e5, the dev-machine
TEI reranker, and ONE decision-tier call per case to the self-hosted gemma endpoint. v2
was not opened.

| Suspect | Check | Result |
|---|---|---|
| (a) archive predicates hide live docs | per tenant: ready docs with active chunks / active audience / active doc scope link | fptshop 72/72/72/72, long_chau 146/146/146/146; scopes 1/2/3 hold all 72 fptshop docs. NOT the cause |
| (b) vectors not comparable to the pod embedder | `KnowledgeRetriever.search` locally (same e5, same predicates) → TEI rerank → decision tier | Q1 "Nghỉ phép năm…": answer in top-5, p(YES)=1.0; "làm sao xin nghỉ phép": p=1.0. NOT the cause for the probe docs |
| (c) tenant/scope mapping | tenants fptshop/long_chau → parent frt; doc collections correct | NOT the cause |

**Root (dialog layer, R-4 anchoring — `ai/kb_followup_topic.py` + `ai/kb_evidence_admit.py`).**
1. The smoke is ONE 12-turn conversation (`kbc_4e44da0d6189`). Turn 1 answered and cited
   docs [1, 116, 280]. Doc 116 is "Câu hỏi chatbox Fshop 03.2025", the Q&A workbook
   ingested as one multi-topic document.
2. `anchor_from_rows` anchors every later turn to those DOCUMENT ids.
3. `binds` compares RRF scores (`ANCHOR_SCORE_RATIO`). RRF scores are compressed
   (0.031 vs 0.0325), and doc 116 appears in nearly every pool. Local pools: "chế độ nghỉ
   thai sản?" = docs [109 ×6, 116 ×10, 1, 34, 39, 42]; "log nghỉ phép ở đâu" = [116, 1,
   280 …].
4. So nearly every later turn "binds" and is narrowed to docs 1/116/280. The narrowed
   passages do not answer (maternity is in doc 109 "BHXH_Chế độ BHXH 2024"), and the
   decision tier says NO (p≈0) — matching the log "follow-up anchored to document(s)
   [1, 116, 280]".

**Regression evidence (kb_message history):** the same probe on v3 at 2026-10-21 05:33
answered turns 11–12 (maternity). This R-4 anchoring arrived with `6724401` (v2 retrieval
port, 2026-10-21 18:16), after that run.

**Not fixed here.** It is a design change in the dialog Context layer, outside the ETL
task and beyond a predicate patch. Options for its owner/B:
- (1) anchor on cited SECTION ids (or chunk ids), not document ids — a Q&A workbook then
  anchors only to the rows actually cited;
- (2) let `binds` compare the rerank score when present (RRF ranks are too flat to mean
  "competitive");
- (3) exclude `provenance=qa_sheet`-type catch-all documents from anchoring.

Red-when-reverted test to add with the fix: the probe's turn 1 → turn 11 chain on a
3-document fixture (leave doc + multi-topic sheet + maternity doc).

No redeploy is needed for (a)/(b)/(c). The round 7 vector work (`reembed` eligibility +
verify) is independent and still requires `reembed --table kb_chunk` / `--table
kb_intent_example` before `S4_ETL_CHECKS_ONLY=1`.

---

## Round 9 (2026-10-22) — ONE rule for vectors (verify vs canonical rebuild)

**Failure.** After `reembed --table kb_chunk|kb_intent_example`, verify FAILs:
`counts:kb_chunk` / `counts:kb_intent_example` checksum, samples `{'embedding': 17}` /
`{'embedding': 19, 'embedding_folded': 19}`. A separate item, `kb_shorthand` 2 rows edited
by the kb_admin lane after the pass, is the orchestrator's re-sync, not code.

**Root.** Two rules judged vector content:
- the reconciliation/verify compared vectors byte-exact (R-28 verbatim carry);
- `reembed` legitimately rewrites them.

There was also a third, latent defect: the writer's upsert overwrote vectors on every
update. Any later write pass (incremental, or the planned re-sync) would revert the
rebuild to v2's stale/mock vectors, and a rebuilt row would be counted "updated" forever.

**Fix — new `etl_v2/vectors.py`** (vector columns + the text each embeds, taken from
`reembed.TABLES`):
- `compared_columns(spec)` = written columns minus vectors, used by the reconciliation
  digest (`expected_side`/`actual_side`) and `verify.check_samples`;
- `upsert_assignments(spec, updatable)` drives the writer's `ON CONFLICT`: a vector is
  replaced only when its source text changed in v2 (`CASE WHEN ROW(text…) IS DISTINCT
  FROM …`), and the no-op guard ignores vectors;
- vector content stays with `reembed --check` (served rows, cosine ≥ 0.999); vector
  presence stays with `verify.check_vectors` (same eligibility);
- `engine._upsert_sql` delegates to it (engine 497 LOC).

**Tests** (`test_etl_v2_succession.py`):
- `test_a_rebuilt_vector_survives_a_re_run_and_verify_passes`: rebuilt vector, then a
  re-run gives 0 updates; another column changes in v2, the row updates and the vector is
  kept; verify exits 0;
- `test_a_vector_follows_v2_when_its_text_changes`: v2 text change ⇒ v2 vector taken.

| Revert | Result |
|---|---|
| checksum includes vectors | 2 failed |
| writer overwrites vectors | 1 failed |
| vector never follows text | 1 failed |

**Corruption is still caught:** `reembed --check` cosine (`test_kb_reembed` drift tests).

**Re-run for the orchestrator:**
1. redeploy is not needed for verify — it runs from the repo;
2. the write pass (re-sync shorthand) — it no longer reverts rebuilt vectors;
3. `S4_ETL_CHECKS_ONLY=1`.
