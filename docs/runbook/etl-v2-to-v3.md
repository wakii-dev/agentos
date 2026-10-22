# Runbook — ETL v2 → v3 and the per-department cutover

> **Owner:** KhoiPD@fpt.com · **Task:** T-41 (R-30), hardened by kb-v2-port T-9 (R-25…R-29) ·
> **Decision:** ADR-0069 §4–§5 ·
> **Delegation:** L3 — moving production data and cutting users over is not reversible by
> re-running something, so §5 (approval) is not optional.
>
> **What this job is:** a re-runnable, one-way migration from the AgentOps v2 database into
> the AgentOS v3 database, with a mandatory reconciliation (row counts **and** content
> checksums) whose failure blocks the cutover. Five groups cross over: identity
> (tenant · org unit · digital worker · user→role) · workflows + immutable versions ·
> taught recordings (+ their artifacts) · knowledge (text · chunk · FAQ · vectors · original
> files · the v2-only KB tables · unanswered queue · governance log · guard overrides ·
> **90 days** of chat history and guard events) · the most recent **90 days** of shift history.
> The KB-specific order of operations (local rehearsal → v2 CI count → v3 CI) is **§9**.
>
> **What it is not:** a sync. There is no dual-write and no reverse path (ADR-0069 §4.3).
> After a department cuts over, v2 is read-only **for that department**.

---

## 0. Before you start

| Check | How | Expected |
|---|---|---|
| You are on the right repo | `git remote get-url origin` | ends with `aix-bo/agentos.git` |
| v3 schema is current | `python -m services.runtime.migrate` | `migrate: OK` |
| Source is reachable and is really v2 | `psql $AGENTOS_ETL_SOURCE_DB_URL -c '\d agents'` | the table exists |
| Destination is really v3 | `psql $AGENTOS_DB_URL -c '\d workers'` | the table exists |
| The two DSNs differ | the job refuses otherwise | — |

Configuration — the source has **its own keys** so a long-lived v3 process can never pick
up a v2 DSN (ADR-0069 §4.4):

```bash
export AGENTOS_ETL_SOURCE_DB_URL=postgresql://…/agentops_v2   # v2, read-only
export AGENTOS_DB_URL=postgresql://…/agentos                  # v3, destination
export AGENTOS_ETL_SOURCE_S3_ENDPOINT=…                       # v2 object store (recordings, KB files)
export AGENTOS_ETL_SOURCE_S3_ACCESS_KEY=… AGENTOS_ETL_SOURCE_S3_SECRET_KEY=…
export AGENTOS_ETL_SOURCE_S3_BUCKET=…
export AGENTOS_S3_BUCKET=…                                    # v3 bucket
export AGENTOS_ETL_RUN_WINDOW_DAYS=90                         # ADR-0069 §4 default
export AGENTOS_ETL_REPORT_DIR=/var/log/agentos/etl-reports    # evidence lands here
# knowledge group only — tenant gate (R-29) asks Keycloak for /chains/<tenant>:
export AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET=…                 # realm-admin client (+ the usual
                                                              # AGENTOS_KEYCLOAK_* realm URLs)
```

Never paste these values into a ticket, a report or a chat; the job and the verify script
print names, ids and counts only.

**Database role.** The `kb_*` tables carry tenant RLS policies keyed on
`current_setting('app.tenant')`. Run the ETL as the schema **owner** or a `BYPASSRLS`
role; the report header prints the role and whether it bypasses RLS. If it does not, the
reconciliation will fail on row counts rather than silently migrating nothing — but check
the header first, it saves the investigation.

---

## 1. Rehearse (always, every wave)

```bash
python scripts/etl/run_etl.py --dry-run
```

Reads everything, writes nothing, and still produces the full report. It fails on exactly
the things that would fail a real pass: the plan disagreeing with
`contracts/naming-map.json`, a column the plan needs that the source lacks, a value v3's
`CHECK` would reject, or a reference value whose parent table the ETL does not own (see
§2). Since kb-v2-port T-9 it also refuses, **before reading a row**:

- **an unhandled v2 column or table (R-25)** — every source column must be mapped or listed
  in the entity's `dropped_columns` with a reason, and every v2 `kb_*` / `guard_*` table
  must be planned or listed in `plan_knowledge_v2.NOT_MIGRATED`. The report's
  "Not moved, by decision" section is that list, with source row counts — the approver
  signs it;
- **a tenant v3 does not serve (R-29)** — every distinct source `tenant_id` of the
  knowledge group, after `TENANT_MERGE`, must be a v3 `tenants.slug` **and** have a
  Keycloak `/chains/<tenant>` group. Unreachable Keycloak = refusal (fail closed);
- **a natural-key clash** — see §7 "Ids".

Exit code `0` = rehearsal clean, `1` = fix before touching the real pass.

For a true end-to-end rehearsal on throwaway databases, materialise the declared v2 shape
and the synthetic sample instead of pointing at production:

```python
from services.runtime.etl_v2.source_schema import apply_minimal_ddl
from services.runtime.etl_v2.source_sample import SAMPLE   # 16 entities' worth of rows
```

---

## 2. Preflight queries (run on v2 before the first real pass)

These are the three failures real data produces. Each is **fail-loud by design** — the job
stops with the entity, the column, the values and the counts — but finding them a day
early is cheaper than finding them in the window.

**a. Skill types v3 does not have.** A v2 `archetype` becomes `skills.skill_type`, which is
a real FK to `skill_types(type_id)`. Found on the real v2 schema: `governance`.

```sql
-- on v2
SELECT archetype, count(*) FROM agents GROUP BY 1 ORDER BY 2 DESC;
-- on v3: anything in the list above that is missing here must be seeded or mapped
SELECT type_id FROM skill_types ORDER BY 1;
```

Resolution is a **decision, not a code change**: either seed the missing type in v3
(preferred when the capability still exists) or have B approve a mapping to an existing
type, which then goes into the plan's `value_maps` **and** into
`contracts/naming-map.json::enum_values` so the two cannot drift.

**b. Recordings whose worker no longer exists.** v2 has no FK there; v3 does
(`skill_recordings.skill_id → skills.id`).

```sql
-- on v2
SELECT r.id, r.agent_id FROM agent_recordings r
 LEFT JOIN agents a ON a.agent_id = r.agent_id
 WHERE r.agent_id IS NOT NULL AND a.agent_id IS NULL;
```

**c. Collections that collide under the tenant merge.** A legacy `ho` folds into `frt` (B 2026-10-22: one head office, canonical slug `frt`, there is no `ho` tenant)
(ADR-0062), and `kb_collection` is `UNIQUE (tenant_id, name)`.

```sql
-- on v2
SELECT name, count(*) FROM kb_collection
 WHERE tenant_id IN ('frt', 'ho') GROUP BY 1 HAVING count(*) > 1;
```

Two legal entities' knowledge must not be merged by accident — rename one collection in v2
before the pass, or get an explicit decision to merge.

---

## 3. The passes

```bash
# first pass — long, everything
python scripts/etl/run_etl.py

# short final pass inside a department's window
python scripts/etl/run_etl.py --incremental

# one group at a time when triaging
python scripts/etl/run_etl.py --group knowledge
```

What the flags mean in practice:

- **no flag** — full scope every time. Safe to repeat: re-running writes nothing when
  nothing changed (verified by test, not by claim).
- **`--incremental`** — only rows changed since each entity's last **certified** watermark.
  The watermark is advanced only after that entity reconciled, so a failed pass can never
  teach the next pass to skip the rows that failed. **The reconciliation still covers the
  full window**, so drift in already-migrated rows is still caught. Watermarked KB entities
  (T-9b): `kb_category`, `kb_approval_stage`, `kb_document`, `kb_faq`, `kb_scope`,
  `kb_entity`, `kb_fact`, `kb_relation`, `kb_shorthand`, `kb_table`, `kb_conversation`
  (`updated_at`) and the append-only `kb_faq_feedback`, `kb_gate_log`, `kb_citation`,
  `guard_event` (`created_at`). Everything else (no timestamp that moves on update, e.g.
  `kb_chunk`, `kb_message` whose feedback is written later, `kb_conflict`) is read in full on
  every pass — an unchanged row is still a no-op write.
- **`--no-artifacts`** — rows only; recordings' and KB documents' objects stay behind (§4).
- **`--retire-missing`** (OQ-10) — a row migrated earlier whose v2 source row is now gone is
  set to `status = 'archived'`. **Never `DELETE`.** Without the flag such rows block
  certification (`missing in v2` column of the reconciliation). An entity with no
  soft-delete column (`kb_section`, `kb_document_audience`, …) stays a blocker either way:
  resolve it by hand (usually: re-run after the document is re-ingested in v2, or archive
  the parent document). A row that merely left the 90-day window is **not** missing.
- **Soft-retire for rows v2 rebuilds (AD-S4-3, AD-S4-5).** `kb_chunk`, `kb_section`,
  `kb_document_audience`, `kb_intent_example`, `kb_faq_variant`, `kb_table_row` and
  `kb_applicability` have `status active|archived`; `kb_conflict.status` also admits
  `archived`. `--retire-missing` archives a migrated row whose v2 source is gone. Only rows
  in `etl_id_map` are touched (never v3-native ones), and nothing is deleted. Archived rows
  are never served: every reader composes `kb_acl_predicates.row_active` / `conflict_live`.
  A contract test (`test_kb_retire_status`) fails when a new reader does not, unless it is
  an allowlisted maintenance reader. v3's own writers re-activate a row they assert again
  (`kb_lifecycle_sql` upserts, `intent_seed`, `faq_derived`). Every KB entity either
  declares `retire` or `append_only="<why no row vanishes>"` (`test_etl_v2_plan`). A row
  of an append-only entity that vanishes anyway stays a reported blocker.

- **Never run inside a serving pod** (`kubectl exec` into `agentos-api`): `reembed` loads the embedding model and OOMKilled an api container on v3 CI (TD-1204). Run from an operator machine or a dedicated Job with its own limits.
- **Workflows cross only through the shared converter** (TD-1206): `workforce_seed.v2_import.classify_workflows` — the same decision `scripts/v2_import.py` uses — selects the workflows (`%(kept_workflows)s`), the stored definition is the converted `skill_spec` one, a version whose label v3 already uses is appended after it (`1.0.0` → `1.0.1`), and recordings/runs follow only the crossed workflows. Dropped workflows are listed with their reason in the report section "v2 workflows through the v2_import converter"; no placeholder rows.
- **Every v3 unique index is checked in the dry run** (TD-1209, `unique_guard.py`), so a dry-run PASS means the write will not die on a `UniqueViolation`.

Exit codes: `0` certifiable · `1` mismatch or refusal (report still written) · `2` bad
configuration.

**Read the report, not the console.** Each pass writes a JSON and a Markdown pair into
`AGENTOS_ETL_REPORT_DIR`. The Markdown is what the approver signs; the JSON is what the next
wave diffs against. Check in order: `verdict` → the reconciliation table (row count +
checksum per entity) → `status_distribution` (did a vocabulary shift?) →
`source_columns_absent` (did the source lose a column?) → `adopted_v3_rows` (v3 rows taken
over by natural key, §7) → `succeeded_vanished_v2_ids` (v3 rows re-pointed to the v2 row
that replaced a deleted one after a re-ingest, §7) → `new_ids` (v2 rows that got a new v3 id this pass; `0` on a
repeat pass) → `unresolved_refs_set_null` (soft references whose target was never
migrated, §7) → `coverage` (what is NOT moved, by decision) → `objects`.

---

## 4. Object copies (recording artifacts, KB original files)

The rows and the bytes move separately. Every plan column declared in
`EntitySpec.object_keys` is copied: `skill_recordings.source_key` (key verbatim) and
`kb_document.object_key` (`kb/<tenant>/…`; the tenant segment goes through `TENANT_MERGE`
in the row **and** in the copied key — one function, so they cannot disagree). Every upload
is read back and its SHA-256 compared with the v2 bytes; a mismatch fails the step. An
object already present with the same size and the same v2 ETag (kept in its
`etl-source-etag` metadata) is not re-uploaded. When `AGENTOS_ETL_SOURCE_S3_*` is unset, the job
reports the artifact step as **skipped** with the reason — it never reports success. A
recording whose artifact did not cross over will fail at replay, so either configure the
source store before the pass, or run the pass and then re-run it with the store configured
(the copy is idempotent: an object already present with the same size is not re-uploaded).

`missing_at_source` in the report means a migrated row points at an object that does not
exist in the v2 bucket (recordings: re-record; documents: re-upload). The report lists the
first 20 **row ids** (`entity:id`) — never the keys, which are file names.

---

## 5. Per-department cutover (ADR-0069 §5)

Do this **per department**, never big-bang. One department at a time, in agreement with its
lead.

1. **Announce the window** to the department (lead + the people who run the shifts).
2. **Rehearse** — §1 dry run, clean.
3. **Freeze writes in v2 for that department only.** Everyone else keeps working in v2.
4. **Final pass** — `python scripts/etl/run_etl.py --incremental`. Exit must be `0`.
5. **Check the report** — §3. Every entity ✅ on both row count and checksum.
6. **Spot-check as a user of that department**: log in to v3, open a migrated process, open
   its version history, open a taught recording (and its artifact), search the knowledge
   base, open a shift from the last 90 days.
7. **Post-ETL steps** (§6) for that department.
8. **Switch the users over** — the department logs in to v3; v2 becomes read-only for them.
9. **Sign the evidence** — the Markdown report + the Responsible-AI checklist (L3, ADR-0069
   §5.4). Approver: A (KhoiPD). File both with the wave's record.
10. **Watch for a day** — `agentos_etl_*` metrics for the pass itself, then the department's
    normal dashboards.

After the **last** department: v2 goes read-only system-wide and stays up for **30 days**
(history lookups), then is switched off (ADR-0069 §5.2).

### Rollback for one department (ADR-0069 §5.3)

Rollback is **not** deleting the new system.

1. Re-open write access in v2 for that department.
2. Mark the rows that department wrote in v3 as `migration_rollback` — keep them, audited.
   `etl_id_map` is how you find them: `src_id`/`dst_id` per entity, with `first_seen` /
   `last_seen`.
3. Fix the cause, then include the department in a later wave's pass.

---

## 6. Post-ETL steps the ETL deliberately does not do

The job refuses to invent data. These are owned elsewhere and must be done per wave:

| What | Why the ETL leaves it | Owner |
|---|---|---|
| `workers.job_role_id` stays NULL | `job_roles` is the real organisation tree, seeded by T-1. Inventing roles from an `archetype` string would fabricate org data **and** violate the FK. | T-1 |
| `workers`/`skills` take the tenant of the v2 workflows that use them; unused ones (and ones used by several tenants, listed by id in the report section "Home tenant of tenant-less v2 rows") land in the head office `frt` | v2 `agents` has no tenant column at all (TD-1202, B 2026-10-22). `org_units` (v2 `departments`) land in `frt`; `workflow_versions` take their workflow's tenant. Review the report section and re-assign where a department needs it. | per wave |
| `workflow_versions.definition_hash` stays `''` | The column is defined as `sha256(canonical_json(definition))` but nothing in v3 computes it yet. A hash from a different canonicalisation than the one T-26 adopts would be worse than an empty one. | T-26 |
| Vectors are **carried** (kb-v2-port R-28) — same e5-base model, revision and 768 dims | Run `python -m services.runtime.knowledge.reembed --check` after the pass (cosine ≥ 0.999); on failure run the full `reembed`. If the embedding bake-off (R-7) picks another model, the full re-embed is mandatory. `verify_kb_migration.py` checks the NULL counts. | T-8 / per wave |
| `kb_document.status = 'ocr_review'` lands as `processing` | `contracts/naming-map.json` still maps it (v3 had no OCR review before kb-v2-port T-7). Fail-safe: never served. Re-open the review in v3 after T-7, or drop the contract entry first. | contract owner |
| v3 recomputes `kb_shorthand.group_id`; `guard_policy` platform default stays v3's | `group_id` is a derived label of v2 ids; the platform guard policy is seeded from `default_policy.json`. Only tenant overrides cross over. | — |
| A `ho` tenant | Never created: `frt` is the head office (B 2026-10-22). A v3 seed that still writes `ho` (`workers/org_seed.py`) is TD-1208. | TD-1208 |
| Timestamps equal to `1970-01-01T00:00:00Z` | v2 allowed NULL where v3 requires a value; the ETL fills a deterministic sentinel rather than wall-clock (which would drift on every re-run). Audit and correct where it matters: `SELECT … WHERE created_at = '1970-01-01Z'`. | per wave |

---

## 7. Troubleshooting

| Symptom | Meaning | Do |
|---|---|---|
| `ETL plan disagrees with contracts/naming-map.json` | the plan and the rename contract drifted | fix the plan (or the contract) — never the CHECK |
| `… would receive value(s) v3 does not allow` | a vocabulary shifted and no translation was declared | add it to the plan's `value_maps` **and** `enum_values` |
| `… references X(y), but these value(s) have no parent row` | §2a/b | seed/migrate the parent, or get a mapping approved |
| `row count: expected N … but holds M` | rows lost, or RLS filtered the read | check the report header's role/RLS line, then `etl_id_map` |
| `checksum: expected … ≠ actual …` | content drifted after it was migrated | compare the row against v2; do **not** re-run to "fix" it until the cause is known |
| `workflow_versions is immutable (id=…)` | a published version's definition changed in v2 | that is a v2 data problem; resolve it there |
| `CONFIG ERROR: … same DSN` | source and destination point at one database | fix the environment |
| `the ETL would silently drop v2 data — refusing to start (R-25)` | v2 has a column/table the plan neither moves nor explains | map it, or add it to `dropped_columns` / `NOT_MIGRATED` with a reason B signs |
| `source KB data belongs to tenant(s) v3 does not serve (R-29)` | tenant row or `/chains/<tenant>` group missing | create the tenant (Admin → Tenants) and its group, or get a `TENANT_MERGE` mapping approved |
| `… share their [...] with a v3 row that has a different id` | a row migrated earlier now has a natural key a v3-native row took since | decide which row survives; retire the other (§7 "Ids") |
| `… still exist in v2 WITH THE SAME key (a true duplicate)` | two live v2 rows translate to one natural key (e.g. the same slug under `frt` and a legacy `ho` after the tenant merge), one of them migrated earlier | resolve the duplicate in v2, or retire the v3 row (renames, permutations and vanished owners resolve automatically, §7 "Ids") |
| `… references kb_x v2 id(s) that were never migrated` | a FK target is outside this pass | run its group in the same pass; never edit `etl_id_map` by hand |
| `ETL plan cannot remap ids consistently` | a v3 FK to a remapped table is not in the plan's `id_refs`, or a target runs later | fix the plan (code), never the data |
| `N migrated row(s) no longer exist in v2 and are still live in v3` | v2 deleted rows after a pass | `--retire-missing`, or by hand when there is no soft-delete column |
| `object copy failed: … checksum mismatch` | an upload did not read back identical | check the destination store; re-run (idempotent) |

### Ids (`etl_id_map`, T-9b — ADR-0069 §4.1)

KB ids are **never carried verbatim** any more (they collided with rows v3 created itself).
Every KB entity with its own id goes through `etl_id_map(entity, src_id, dst_id)`
(`services/runtime/etl_v2/idmap.py`):

- **first sight** — a v2 row whose natural key (`unique_keys`: e.g. `kb_category
  (tenant_id, slug)`, `kb_entity (tenant_id, type, folded name)`) already exists in v3 is
  **adopted** (mapped onto that row, which the upsert then updates); otherwise it gets a
  **new id from the v3 sequence**. Chat ids (`kb_conversation`, `kb_message`) are random text:
  kept unless v3 already uses one, then a fresh `<prefix>_<hex>` is minted.
- **later passes** — the same v2 id is looked up, so a repeat pass writes nothing and
  allocates nothing.
- **natural key is the identity** (entities with `unique_keys`: sections, chunks,
  categories, entities …). v2 ids are not stable: re-ingest hard-deletes child rows and
  re-creates them under new ids, and re-derivation reuses ids for different rows. Each
  row lands on the v3 row that holds its natural key, and `etl_id_map` is re-pointed in
  the same transaction:
  - the previous v2 owner is **gone** from v2 → succession (`succeeded_vanished_v2_ids`);
  - the previous owner is **live but now carries another key** (rename, swap, cycle) → it
    gives the row up and is resolved by its own key, or gets a new row
    (`rekeyed_by_natural_key`);
  - the previous owner is **live with the same key** → a true duplicate, the pass stops
    (`… still exist in v2 WITH THE SAME key`).
  A v3 row left without any v2 owner gets an `etl-orphaned:<id>` mapping, is reported
  missing at source and is archived by `--retire-missing`. Downstream references follow
  the new map. In an `--incremental` pass, every entity that references a re-keyed entity
  is re-read in full (e.g. `kb_fact`/`kb_relation` after `kb_entity`). A dry run reports
  the same counts without writing the map (`services/runtime/etl_v2/succession.py`).
- **reference to a row gone from v2** — v2 keeps soft references without FKs and
  hard-deletes parents (e.g. `kb_applicability` → `table:<id>` after the tables were
  re-created). A reference that cannot be NULLed and whose target id no longer exists in
  the whole v2 table is counted in `dangling_in_source_skipped` (per column) and its row is
  skipped. The writer, the reconciliation (`dangling_in_source`) and verify skip the same
  rows, so it is never a mismatch. A target that still exists in v2 but was not migrated
  stops the pass (`MissingParentError`), as before.
- **vectors after the pass** — run `reembed --check`, then `reembed --table <t>` for every
  table it flags, then verify. On local real data (2026-10-22) this rebuilt:
  - `kb_intent_example.embedding_folded`: a v3-only column, so v2 rows arrive NULL;
  - 64 served chunks whose v2 vectors do not match the v3 text contract: 14 embedded
    body-only before the breadcrumb composer, and 50 on the v2 probe docs "Re-ingest
    probe" / "Quy dinh dinh muc (trace)" with non-e5 vectors (cos ≈ 0);
  - v3-native demo chunks embedded body-only by an older ingest.
  The check never samples, counts or rebuilds archived rows.
- **dry run = write run** — a dry run gives a placeholder id only to a v2 row the same pass
  actually read, so it fails wherever the write pass would. A write pass that stops
  mid-way still writes its report, with `aborted: {entity, error, detail}`; the console
  error ends with the report path.
- **dry run lists every collision** — a dry run does not stop at the first natural-key
  collision: it finishes all entities, writes the report, then fails once with every
  collision (all entities, all batches). A write pass still stops at the first one.
- **references** are rewritten through the target's map: plain ids, `(subject_kind,
  subject_id)` pairs, `"document:<id>"` conflict subjects (re-sorted after the rewrite) and
  `kb_message.citations[].{chunk_id,document_id,faq_id}`. A FK target that was never migrated
  stops the pass; a **soft** reference (no FK: a gate-log subject v2 hard-deleted, feedback on
  a message outside the chat window) becomes NULL and is counted in
  `unresolved_refs_set_null`.
- v3-native rows are therefore safe: the pass runs into a v3 KB that already has data, and
  per department, without stopping on ids. Rows migrated by an earlier pass that carried ids
  (identity entries in `etl_id_map`) keep their ids — the map is honoured as written.
- `kb_document.source_id` / `sync_run_id` are no longer copied: they point at
  `kb_source` / `kb_sync_run`, which stay in v2 (`NOT_MIGRATED`).
- v2 entity type `pham_vi` lands as `admin_area` (T-14 rename; the same map
  `ENTITY_TYPE_RENAMES` moves already-seeded v3 rows in migration `kb_entity_layer`).

To find "which v3 row is v2 row X": `SELECT dst_id FROM etl_id_map WHERE entity = 'kb_faq'
AND src_id = '41'`. Never edit or truncate `etl_id_map` — it is what makes the next pass
idempotent and what rollback marks against.

---

## 8. Where the code is

| Piece | Path |
|---|---|
| Plan (data, 5 groups) | `services/runtime/etl_v2/plan.py` + `plan_workforce.py` + `plan_knowledge.py` + `plan_knowledge_derived.py` + `plan_knowledge_v2.py` (v2-only KB, chat, guard, `NOT_MIGRATED`) |
| No silent drops (R-25) | `services/runtime/etl_v2/coverage.py` |
| Tenant gate (R-29) | `services/runtime/etl_v2/tenant_gate.py` |
| Id map (new ids, adoption, reference rewrite) | `services/runtime/etl_v2/idmap.py` |
| Natural-key guard | `services/runtime/etl_v2/ownership.py` |
| `--retire-missing` (OQ-10) | `services/runtime/etl_v2/retire.py` |
| KB verify script | `scripts/etl/verify_kb_migration.py` → `services/runtime/etl_v2/verify.py` |
| Engine (the only code that moves rows) | `services/runtime/etl_v2/engine.py` |
| Reconciliation (counts + checksums) | `services/runtime/etl_v2/reconcile.py` |
| Report (evidence) | `services/runtime/etl_v2/report.py` |
| Object copies (recordings, KB files) | `services/runtime/etl_v2/objects.py` |
| Naming contract check | `services/runtime/etl_v2/naming.py` |
| Audit trail / watermark | `services/runtime/etl_v2/bookkeeping.py` |
| Declared v2 source shape + sample | `services/runtime/etl_v2/source_schema.py` (+ `source_schema_kb.py`, v2 @ `a51e47ba`), `source_sample.py` (+ `source_sample_kb.py`) |
| CLI | `scripts/etl/run_etl.py` |
| Tests | `services/tests/test_etl_v2_migration.py`, `test_etl_v2_plan.py`, `test_etl_v2_kb_port.py`, `test_etl_v2_idmap.py` |

---

## 9. KB port (kb-v2-port): local rehearsal → v2 CI count → v3 CI

v2 stays the read-only source until cutover (OQ-3). Each environment runs the same five
steps; nothing here is ever run against a database you did not intend.

**Step 0 — v2 CI read-only count first (OQ-8).** Before any ETL touches v2 CI data, count
it inside a **read-only** transaction (counts only — no rows, no credentials in the output):

```sql
BEGIN TRANSACTION READ ONLY;
SELECT table_name,
       (xpath('/row/c/text()', query_to_xml(
          format('SELECT count(*) AS c FROM %I', table_name), false, true, '')))[1]::text::bigint
         AS rows
  FROM information_schema.tables
 WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
   AND (table_name LIKE 'kb\_%' OR table_name LIKE 'guard\_%')
 ORDER BY 1;
SELECT DISTINCT tenant_id FROM kb_collection ORDER BY 1;   -- tenants the gate will check
ROLLBACK;
```

Record the numbers in the wave's handoff. They are what `verify_kb_migration.py` must show
on the v3 side afterwards (minus the documented window / NOT_MIGRATED tables).

**Step 1 — rehearse locally (v2 local → v3 local, T-20).** Point the source at v2 local and
the destination at v3 local — native KB rows are fine since T-9b (see §7 "Ids"):

```bash
python scripts/etl/run_etl.py --dry-run --group knowledge     # 0 rows written
python scripts/etl/run_etl.py --group knowledge               # write pass
python scripts/etl/run_etl.py --group knowledge               # must write 0 rows
python -m services.runtime.knowledge.reembed --check          # vectors (T-8)
python scripts/etl/verify_kb_migration.py                     # exit 0
```

**Step 2 — v3 CI (T-24),** same commands with the v2 CI source (read-only role) and the v3
CI destination, after Step 0 and after A approved the dry-run report. v3 CI's KB is empty
today, so it is a clean first pass.

**Step 3 — final delta at cutover (T-25),** inside the short v2 KB read-only window:

```bash
python scripts/etl/run_etl.py --incremental --group knowledge --retire-missing
python scripts/etl/verify_kb_migration.py
```

**What "verify" checks** (exit `1` on any failure, report JSON in `AGENTOS_ETL_REPORT_DIR`):
per-entity v2 vs v3 counts + checksum · every v2 object of a migrated row present in v3
(fails closed when the object stores are not configured) · no NULL vector on any SERVED
row of `kb_chunk`, `kb_faq`, `kb_intent_example` (both columns) and `kb_faq_variant`. This
is the same `eligible` rule `reembed --check` uses: rejected FAQs and ETL-archived rows
are excluded. The remedy is printed per table: `python -m
services.runtime.knowledge.reembed --table <t>`
and `kb_faq` NULL embeddings = rejected count · every `ready` document and every published
FAQ's source document visible through `kb_document_audience` · 20 random rows per entity
re-read from v2 and compared column by column (differences are named by column, never
shown).


---

## 10. v3 CI cut-off (B 2026-10-22) — v2 CI may be retired

B decided on 2026-10-22 that CI cuts over at once: no per-department waves and no 14-day v2 read-only
window on CI. What was done on v3 CI that day (evidence: `docs/_handoff/v3-ci-etl-done.md`):

1. All five groups migrated and certified; a second pass wrote 0 rows.
2. Final KB delta `run_etl.py --incremental --group knowledge --retire-missing`: brought over the last
   v2 chat activity; nothing was missing in v2. Remaining verify failures are only (a) the two v2 data
   issues of TD-1205 and (b) rows that users or v3 itself changed in v3 after the first pass (v3 wins;
   TD-1213) — not v2 changes left behind.

**B / DevOps (not done by the ETL):**

- v2 CI (`ho-agentops-*`, separate cluster) may now be retired: scale it down, keep its database and
  bucket snapshot per retention, then decommission. The ETL never writes to v2 and never touches its
  deployments.
- Redeploy `agentos-api` **and** `agentos-worker` on the same image after MR !17 merges: the new
  migration `tenant_id_not_blank` (TD-1207/TD-1208) adds `CHECK (tenant_id <> '')`, and an older pod
  that still writes `''` would be refused during a rolling deploy; an older worker image also rewrote
  RBAC rows before TD-1211.
- Afterwards, one more `run_etl.py --dry-run` is not needed for CI (v2 retired); for a future
  environment follow §1–§9.
