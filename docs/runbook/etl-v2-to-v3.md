# Runbook — ETL v2 → v3 and the per-department cutover

> **Owner:** KhoiPD@fpt.com · **Task:** T-41 (R-30) · **Decision:** ADR-0069 §4–§5 ·
> **Delegation:** L3 — moving production data and cutting users over is not reversible by
> re-running something, so §5 (approval) is not optional.
>
> **What this job is:** a re-runnable, one-way migration from the AgentOps v2 database into
> the AgentOS v3 database, with a mandatory reconciliation (row counts **and** content
> checksums) whose failure blocks the cutover. Five groups cross over: identity
> (tenant · org unit · digital worker · user→role) · workflows + immutable versions ·
> taught recordings (+ their artifacts) · knowledge (text · chunk · FAQ) · the most recent
> **90 days** of shift history.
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
export AGENTOS_ETL_SOURCE_S3_ENDPOINT=…                       # v2 object store (recordings)
export AGENTOS_ETL_SOURCE_S3_ACCESS_KEY=… AGENTOS_ETL_SOURCE_S3_SECRET_KEY=…
export AGENTOS_ETL_SOURCE_S3_BUCKET=…
export AGENTOS_S3_BUCKET=…                                    # v3 bucket
export AGENTOS_ETL_RUN_WINDOW_DAYS=90                         # ADR-0069 §4 default
export AGENTOS_ETL_REPORT_DIR=/var/log/agentos/etl-reports    # evidence lands here
```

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
§2). Exit code `0` = rehearsal clean, `1` = fix before touching the real pass.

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

**c. Collections that collide under the tenant merge.** `frt` folds into `ho`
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
  full window**, so drift in already-migrated rows is still caught.
- **`--no-artifacts`** — rows only; recordings' objects stay behind (see §4).

Exit codes: `0` certifiable · `1` mismatch or refusal (report still written) · `2` bad
configuration.

**Read the report, not the console.** Each pass writes a JSON and a Markdown pair into
`AGENTOS_ETL_REPORT_DIR`. The Markdown is what the approver signs; the JSON is what the next
wave diffs against. Check in order: `verdict` → the reconciliation table (row count +
checksum per entity) → `status_distribution` (did a vocabulary shift?) →
`source_columns_absent` (did the source lose a column?) → `recording_artifacts`.

---

## 4. Recording artifacts

The rows and the bytes move separately. When `AGENTOS_ETL_SOURCE_S3_*` is unset, the job
reports the artifact step as **skipped** with the reason — it never reports success. A
recording whose artifact did not cross over will fail at replay, so either configure the
source store before the pass, or run the pass and then re-run it with the store configured
(the copy is idempotent: an object already present with the same size is not re-uploaded).

`missing_at_source` in the report means a migrated recording points at an object that does
not exist in the v2 bucket. Those recordings need re-recording after cutover; the report
lists the first 20 keys.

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
| `workers`/`skills` land in tenant `ho` | v2 `agents` has no tenant column at all. `ho` is the surviving aggregate entity after the ADR-0062 merge; re-assign to the department's home tenant as part of its wave. | per wave |
| `workflow_versions.definition_hash` stays `''` | The column is defined as `sha256(canonical_json(definition))` but nothing in v3 computes it yet. A hash from a different canonicalisation than the one T-26 adopts would be worse than an empty one. | T-26 |
| `kb_chunk.embedding` / `kb_faq.embedding` not carried | The vector dimension belongs to the serving model, so v3 re-embeds (ADR-0069 §4). Chunk **counts** are reconciled. | KB ingest |
| v3's own seeded `tenants.slug = 'frt'` row | The ETL never deletes. Folding the v3 **seed** `frt` → `ho` is T-23's. | T-23 |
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

---

## 8. Where the code is

| Piece | Path |
|---|---|
| Plan (data: 16 entities, 5 groups) | `services/runtime/etl_v2/plan.py` + `plan_workforce.py` + `plan_knowledge.py` |
| Engine (the only code that moves rows) | `services/runtime/etl_v2/engine.py` |
| Reconciliation (counts + checksums) | `services/runtime/etl_v2/reconcile.py` |
| Report (evidence) | `services/runtime/etl_v2/report.py` |
| Artifacts | `services/runtime/etl_v2/objects.py` |
| Naming contract check | `services/runtime/etl_v2/naming.py` |
| Audit trail / watermark | `services/runtime/etl_v2/bookkeeping.py` |
| Declared v2 source shape + sample | `services/runtime/etl_v2/source_schema.py`, `source_sample.py` |
| CLI | `scripts/etl/run_etl.py` |
| Tests | `services/tests/test_etl_v2_migration.py`, `test_etl_v2_plan.py` |
