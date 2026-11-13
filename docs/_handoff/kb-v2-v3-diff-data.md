# KB chatbot data — v2 vs v3 inventory (for migration planning)

> Read-only analysis, 2026-10-21. No database, cluster, bucket or repo was modified.
> Code refs: v2 `frt-aix-bo` `origin/ci` @ `a51e47ba`; v3 `agentos` `origin/ci` @ `aa9f6bb`.
> Column schemas were **introspected from the live local DBs** (`information_schema`), not read off DDL text;
> v2-only features were then confirmed present in v2 `origin/ci` and absent in v3 `origin/ci` by `git grep`.
> Only counts, names and sizes are printed — no row contents, no credentials.

## Summary

- v3 holds **31 KB/guard tables**; v2 holds **37**. The **30 shared tables are column-identical** (same name, type, nullability) **except 6**, where v2 has extra columns. v3 has **no** column or table that v2 lacks.
- The embedding model, revision and dimension are **the same** on both sides: `intfloat/multilingual-e5-base` @ `d128750…`, `vector(768)`, HNSW cosine `m=16`. The passage/query prefixes are also the same for `kb_chunk`, `kb_faq` and `kb_intent_example`.
- The v3 ETL (`services/runtime/etl_v2`, ADR-0069) already moves **17 KB entities**. It has **already been run on v3 local** (2026-10-17). It does **not** move:
  - the original KB files in MinIO;
  - chat history, the unanswered queue or guard data;
  - the six v2-only tables;
  - the extra v2 columns.
- ~~v3 CI KB is empty (0 documents, 0 FAQs).~~ **Outdated — corrected 2026-10-22 (spec `kb-faq-admin-restore` R-14).**
  That was true on 2026-10-21 when this file was written. The v2 CI KB has since been migrated to v3 CI:
  - **What CI holds now:** 308 documents, 4,007 FAQs, 11 categories, 3 approval steps, 87 abbreviations
    (read-only count of 2026-10-22 in `kb-v3-regression-rca.md` §3.1, line 138). Right after the ETL, before new
    uploads, it held 306 documents and 3,996 FAQs (`v3-ci-etl-done.md`, "Counts after").
  - **Who ran it:** the v3 ETL session owned by KhoiPD@fpt.com, on B's order of 2026-10-22 ("migrate cho dứt điểm
    v2"). It ran from the owner's Mac over VPN with the repo's `job.run` (not as an in-cluster Job). The v2 side was
    opened read-only (`default_transaction_read_only=on`, S3 GET/HEAD only). Source: `v3-ci-etl-done.md` §"What ran,
    from where". Branch `ops/v3-ci-etl`, commit `77b5980` (2026-10-22 15:32 +07).
  - **When:** knowledge group pass 1 = report `etl-20261022T080630_949272Z-write.*`; idempotency pass 2 =
    `…081058_099708Z-write.*`. Both are 2026-10-22 around 08:06–08:11 UTC. Before-counts were taken the same day
    (`v3-ci-etl-count.md`).
  - **How it was verified** (`v3-ci-etl-done.md`, "Knowledge group (T-24)"):
    - pass 1 CERTIFIABLE: every entity matches on row count **and** checksum; 306/306 objects copied and read back by SHA-256;
    - pass 2: 0 inserted, 0 updated, 48,984 unchanged;
    - `reembed --check` PASS;
    - `verify_kb_migration.py` 67/69 PASS. The 2 FAILs are audience rows and are identical on v2 CI (TD-1205);
    - smoke 6/6 answered with citations through `https://ci-agentos.frt.vn`;
    - golden corpus A seed 11 (200 conversations): strict 0.9564 vs v2 0.9600.
  - **Gap that verify missed:** it compared counts and checksums but not the status distribution. The ETL mapped
    v2 `ocr_review → processing`, so 14 OCR documents (ids 236, 280–289, 291, 292, 294, `long_chau`) were stuck in
    "Đang xử lý" (RCA §3.1 A). **Repaired on CI 2026-10-22** by the coordinator with
    `etl_v2.repair_ocr_status --apply`: `processing → ocr_review`, 14 `kb_gate_log` rows `restored`, and a re-run of
    the dry run returned 0 (`kb-faq-admin-restore-stage-1-done.md` §3). The reconcile now also compares the per-status
    distribution (T-4).
  - **Not found:** any CI-side record (Jenkins job, DevOps ticket or `env.ci` change) of the run. The read-only
    v2 account that `docs/devops-deployment/ci-v3-round-4-after-mr-11-14.md:306` asked DevOps for was not used.
    The pass used the v2 app role from the owner's notes instead (`v3-ci-etl-count.md`, "Where the two sides are").
    I also found no record of who ran the `repair_ocr_status --apply` beyond "coordinator".

---

## (a) Table-by-table schema diff

Legend: **=** identical columns · **Δ** v2 has extra columns · **v2-only** table missing in v3.
"ETL" means it is in `PLAN` (`plan_knowledge.py` / `plan_knowledge_derived.py`).

| Table | v2 | v3 | Difference | Migration action |
|---|---|---|---|---|
| kb_collection | 6 cols | 6 | = | ETL ✅ (`UNIQUE(tenant_id,name)`, tenant map) |
| kb_document | 30 | 24 | **Δ** v2 adds `provenance, allow_download, external_url, category_id, quality_flags, broken_space_ratio` | ETL ✅ for the 24 shared columns. The 6 extra columns are **dropped silently**: decide whether to port them (download link, quality flags) or record them as an accepted loss. `status ocr_review→processing` is mapped. **Objects are not copied** (see c). |
| kb_section | 6 | 6 | = | ETL ✅ |
| kb_chunk | 10 | 10 | = (`embedding vector(768)`, `tsv` generated) | ETL ✅ text only, then re-embed (see e) |
| kb_document_audience | 4 | 4 | = | ETL ✅ (RBAC-in-SQL; without it the KB answers nothing) |
| kb_faq | 33 | 26 | **Δ** v2 adds `review_note, approval_stage_id, section_ord, source_unanswered_id, near_dup_of, near_dup_score, needs_dup_review` | ETL ✅ for the 26 shared columns. The extra columns are lost: the approval-stage linkage, near-duplicate review and the FAQ ordering inside a section. |
| kb_faq_revision | 15 | 15 | = | ETL ✅ |
| kb_faq_feedback | 6 | 6 | = | ETL ✅ |
| kb_scope · kb_entity_type · kb_attribute_registry · kb_entity · kb_applicability · kb_fact · kb_relation · kb_conflict | = | = | = | ETL ✅ (derived group) |
| kb_intent_example | 9 | 7 | **Δ** v2 adds `text_folded` (generated) + `embedding_folded vector(768)` and its HNSW index | ETL ✅ for `id, tenant_id, intent, text, origin, created_at`. The folded (no-diacritic) router path does not exist in v3. |
| kb_conversation | 8 | 8 | = | **Not in ETL**. Chat history: decide whether to carry it or keep it read-only in v2. |
| kb_message | 21 | 15 | **Δ** v2 adds `feedback_reason, outcome, outcome_reason, next_step, category_id, department_codes` | **Not in ETL** (133 MB in v2 local) |
| kb_citation | 5 | 5 | = | Not in ETL (0 rows) |
| kb_unanswered | 9 | 8 | **Δ** v2 adds `category_id` | **Not in ETL**. This is the curation backlog (7,223 rows in v2 local). |
| kb_gate_log | 14 | 12 | **Δ** v2 adds `approval_stage_id, actor_role` | Not in ETL (audit trail) |
| kb_ingest_job | 12 | 12 | = | Not in ETL (job history; can be dropped) |
| kb_source · kb_sync_run · kb_sync_state | = | = | = | Not in ETL (0 rows everywhere) |
| kb_schema_state | 3 | 3 | = | v3-owned. Do not migrate. |
| guard_policy | 11 | 11 | = | Not in ETL. Both sides hold only the seeded platform default (1 row, `tenant_id NULL`). Tenant overrides: none. |
| guard_event | 14 | 14 | = | Not in ETL (redacted audit; 3,555 rows in v2 local) |
| approvals | 17 | 17 | = | Not in ETL as a KB table (it is the generic HITL table) |
| **kb_approval_stage** | 13 | — | **v2-only** (multi-step FAQ approval chain) | Needs a v3 feature decision; v3 has no chain. 3 rows (platform-wide). |
| **kb_category** · **kb_category_suggestion** | 10 · 9 | — | **v2-only** (document/question categories) | Feature not in v3. 13 + 0 rows. |
| **kb_faq_variant** | 7 | — | **v2-only** (one embedded row per approved paraphrase; HNSW) | v3 keeps paraphrases only in `kb_faq.paraphrases`. Can be rebuilt from that column if the feature is ported. 2,292 rows / 19 MB. |
| **kb_shorthand** | 13 | — | **v2-only** (shorthand/dictionary expansion) | Feature not in v3. 90 rows: 41 `fptshop`, 49 platform-wide. |
| **kb_table** · **kb_table_row** | 14 · 9 | — | **v2-only** (structured tables extracted from documents) | Feature not in v3 (v3 `kb_table` hits are tests/docs only). 12 + 1,171 rows. |

**Tenancy:**
- `tenant_id` is present on every shared table **except** `kb_document`, `kb_chunk`, `kb_citation`, `kb_entity_type`, `kb_attribute_registry` and `kb_schema_state`. The first three inherit tenancy through `kb_collection`.
- RLS is enabled on 30 of 34 `kb_*` tables in v2 and 23 of 27 in v3.

**Indexes:**
- v3 has **no index that v2 lacks**.
- v2-only indexes on shared tables belong to the extra columns: `idx_kb_document_category/_held`, `idx_kb_faq_stage/_section_ord/_source_unanswered/_needs_dup_review`, `idx_kb_gate_log_stage`, `idx_kb_intent_embedding_folded`, `idx_kb_message_category/_feedback/_turn_open`, `idx_kb_unanswered_category`.
- The vector indexes are identical: HNSW cosine on `kb_chunk`, `kb_faq` and `kb_intent_example` (plus `kb_faq_variant` and the folded index in v2).

## (b) Live counts per environment

Rows (distinct tenants). v2 local = kind `kind-ho-agentops`, DB `agentops`. v3 local = kind `kind-agentos`, DB `agentos`. v3 CI is read through the `agentos-api` pod on a READ ONLY transaction.

| Table | v2 local | v3 local | v3 CI | v2 CI |
|---|---|---|---|---|
| kb_collection | 4 (2) | 2 (2) | 0 | not checked |
| kb_document | 317 | 289 | 0 | not checked |
| kb_section | 2,432 | 2,646 | 0 | not checked |
| kb_chunk | 3,242 (50 MB) | 3,963 (46 MB) | 0 | not checked |
| kb_document_audience | 314 | 286 | 0 | not checked |
| kb_faq | 3,363 (32 MB) | 3,802 (33 MB) | 0 | not checked |
| kb_faq_revision / _feedback | 685 / 26 | 570 / 10 | 0 / 0 | not checked |
| kb_fact / applicability / conflict | 1,837 / 4,603 / 194 | 2,187 / 5,314 / 284 | 0 | not checked |
| kb_entity / relation / scope | 41 / 29 / 5 | 44 / 30 / 6 | 0 | not checked |
| kb_intent_example | 4,237 (38 MB) | 4,762 (40 MB) | 0 | not checked |
| kb_conversation | 62,203 (27 MB) | 9,931 | 0 | not checked |
| kb_message | 169,025 (133 MB) | 19,891 | 0 | not checked |
| kb_unanswered | 7,223 | 9,437 | 0 | not checked |
| kb_gate_log / kb_ingest_job | 5,644 / 343 | 18 / 9 | 0 / 0 | not checked |
| guard_policy / guard_event | 1 / 3,555 | 1 / 71 | 1 / 0 | not checked |
| approvals | 2 | 169 | 0 | not checked |
| v2-only: approval_stage / category / category_suggestion / faq_variant / shorthand / table / table_row | 3 / 13 / 0 / 2,292 / 90 / 12 / 1,171 | — | — | not checked |

**Status mix:**
- v2 local `kb_faq`: published 2,416 · candidate 521 · rejected 228 · retracted 198.
- v3 local `kb_faq`: published 2,721 · candidate 620 · rejected 275 · retracted 186.
- `kb_faq.embedding IS NULL` equals the rejected count on both sides (by design). `kb_chunk` has 0 NULL embeddings on both.

**Tenants:**
- v2 and v3 KB data use `fptshop` and `long_chau`. v3 `tenants.slug` = `fptshop`, `frt`, `long_chau`.
- The ETL `TENANT_MERGE = {"frt": "ho"}` does not touch these KB tenants.

**Where v3 local's KB came from:**
- The ETL bookkeeping (`etl_watermark`, 19 entities; `etl_id_map`, 24,144 rows) shows a run on **2026-10-17 09:21**: 17 KB entities, status `ok`, last pass `rows_written=0` (idempotent re-run).
- The `rows_read` values (for example chunk 3,934, FAQ 3,788) do **not** match today's v2 local. The source v2 snapshot is therefore not today's v2 local DB (not identified). The extra v3 rows have been created in v3 since then.
- v3 `kb_conversation`, `kb_message` and `kb_unanswered` are v3-native (not ETL'd).

**v2 CI:** not checked. No v2 CI credentials were obvious, so none were searched for, per the brief.

Side note (debt): v2 local Postgres holds roughly 900 leftover test databases (`agentops_t_*`, `agentops_flip_*`, `agentops_tmpl_*`).

## (c) Object storage

| | v2 | v3 |
|---|---|---|
| Bucket setting | `AGENTOPS_S3_BUCKET` = `agentops-artifacts` (chart; regional `-eu/-jp/-us/-vn`) | `AGENTOS_S3_BUCKET` = `agentos-artifacts` (chart); **CI pod: `agentos-ci`** |
| KB key layout | `kb/<tenant>/…/<file>` (from `kb_document.object_key`) | same layout `kb/<tenant>/…` |
| Local DB keys | 307 docs with `object_key` (154 `kb/fptshop`, 153 `kb/long_chau`), 10 without | 288 with key (127 `kb/fptshop`, 161 `kb/long_chau`), 1 without |
| Local MinIO objects under `kb/` | ~371 objects (`xl.meta`): fptshop 188 (27 MB), long_chau 183 (137 MB), about 164 MB total | **9 objects (116 KB), fptshop only** |
| CI | not checked | not counted (KB tables empty) |

⇒ **Gap:** on v3 local, about 279 of the 288 `kb_document.object_key` values point at objects that do not exist. The ETL moved the rows but not the files: `etl_v2/objects.py` copies only `skill_recordings.source_key`. Original-file download, preview and re-ingest from source will fail for migrated documents.

Other v2 prefixes in the bucket (`kb-memprobe`, `kb-restore-drill`, `diag`, `runs`, `temporal-payloads`, `tenants`, `fptshop`, …) are not KB documents. Only `kb/` matters for this migration.

## (d) Golden and eval sets (item counts)

| Set | v2 | v3 | Note |
|---|---|---|---|
| KB golden conversations (`data/knowledge-base/golden/conversations.jsonl`) | **3,074 conversations / 5,050 turns** (1,206 with key facts). By kind: paraphrase 1,562, multiturn 898, direct 378, tone 120, out_of_scope 60, injection 48, cross_tenant 8. By tenant: fptshop 1,798, long_chau 1,276. Plus `conversations.multiturn.jsonl` (900) and `baseline_v1/`, `pre-c8`. | **absent**: v3 has no `data/` directory | Local, gitignored, contains real-document Q&A. v3 handoffs still point `--golden` at the v2 path. It has to be carried into v3 (still gitignored) for the KB gate. |
| KB synth golden `kb_golden_synth/` | cases 22 · retrieval 12 · intent 2 · documents **14** · scopes 8 | cases 22 (identical) · retrieval 12 · intent 2 · documents **13** · scopes 8 | 1 synthetic document differs |
| Retrieval bench held-out `kb_retrieval_bench/heldout.yaml` | 92 cases · 66 retrieval | **absent** | port |
| KB feedback regression `kb_feedback_regression/cases.yaml` + `eval-baselines/feedback-regression-seed{11,23}.json` | 10 cases / 8 requirements, plus 2 baselines | **absent** (and no `kb_feedback_lane.py`) | port with the lane |
| KB release-check dialog `kb_release_check/dialog.json` | 1 probe / 9 asserts | absent (module `kb_release_check.py` exists in v3) | port |
| Guard golden `guard_golden/golden.json` | 60 in / 12 out | 60 in / 12 out (same size) | — |
| Guard held-out `guard_golden/heldout.json` | **170** in / 31 out | **148** in / 31 out | v2 grew by 22 inputs after the split |
| PII held-out `pii_heldout/places.json` | 50 persons / 40 places | absent | port if the redactor eval is wanted in v3 |
| Intent golden `intent_golden/` | absent | seed 360 · golden 330 · held-out 135 (15 labels) · `chat_routes.json` 70 | v3-native |
| Intent held-out (e2e) | absent | `chat_routes_heldout.json` 62 · `_2.json` 55 | v3-native |
| `golden2_leave/` | absent | intent_examples 8 golden / 4 seed-contract · kb_expectations (3 citation · 2 faq · 4 must-contain) | v3-native |

v2-only eval modules: `kb_feedback_lane`, `kb_golden_followup`, `kb_golden_quota`, `kb_golden_synth_{guard,parse,split}`, `kb_golden_tiers`, `kb_tool_calc`, `kb_eval_auth`, `kb_eval_db`.

## (e) Re-embedding

- **Same model on both sides**: `intfloat/multilingual-e5-base`, HF revision `d128750597153bb5987e10b1c3493a34e5a4502a`, dimension 768. This is set in both api and worker Dockerfiles; the v3 CI pod env shows the same model and 768.
- `knowledge/embedding.py` differs between v2 and v3 only in env-name strings. The `reembed.py` prefix contract is the same for chunk (passage), FAQ (query) and intent (query).
  ⇒ v2 vectors **are numerically portable**. The ETL nevertheless chooses not to carry them (ADR-0069 §4) and relies on `python -m services.runtime.knowledge.reembed` (all three tables; `--check` reports cosine drift).
- **v2-only vectors with no v3 home:** `kb_intent_example.embedding_folded` and `kb_faq_variant.embedding`.
- **Volume to embed** (v2 local; CI not checked):
  - 3,242 chunks (passages);
  - about 3,135 non-rejected FAQ questions;
  - 4,237 intent examples;
  - about 10.6k texts in total.
- **Time estimate** (not measured, an assumption): e5-base on a CPU pod, batch 32.
  - Short queries: about 40–80 texts/s. FAQs + intents take about 2–3 minutes.
  - Chunks (up to 512 tokens): about 8–15 texts/s, so about 4–7 minutes.
  - HNSW maintenance during the writes adds some overhead.
  - Total: **about 10–15 minutes per environment**, and under 2 minutes on a GPU.
- **Cheaper alternative:** carry the vectors in the ETL, then gate them with `reembed --check`, which must show cosine ≈ 1.0. Re-embed only when the check fails.

## (f) Existing v3 ETL — coverage and gaps

Code: `services/runtime/etl_v2/` (`engine.py`, `plan*.py`, `spec.py`, `reconcile.py`, `objects.py`, `bookkeeping.py`). CLI: `scripts/etl/run_etl.py` (`--dry-run`, `--group`, `--no-artifacts`). Bookkeeping: `migrations/etl_bookkeeping.py` (`etl_watermark`, `etl_id_map`). Runbook: `docs/runbook/etl-v2-to-v3.md`. ADR: `docs/roadmap/decisions/0069-agentos-new-deployment-etl-from-v2.md`. Handoff: `docs/_handoff/v3-chang1-w1-etl-done.md`. Env: `AGENTOS_ETL_SOURCE_DB_URL`, `AGENTOS_ETL_SOURCE_S3_{ENDPOINT,ACCESS_KEY,SECRET_KEY,BUCKET,REGION}` (commented out in the chart values).

**What it already does:**
- A data-driven plan in dependency order.
- Upsert by key, so re-runs are idempotent.
- `serial_pk` handling with an id map, and self-references (`supersedes_id`) handled by streaming in id order.
- A watermark per entity, advanced only after that entity reconciles.
- Reconciliation of row counts and checksums.
- Tenant value map `frt→ho`.
- Fail-loud on a collision in `kb_collection(tenant_id,name)`.
- `status ocr_review→processing` so OCR-pending documents are never served.
- It never deletes.

**KB entities covered (17):** kb_collection, kb_document, kb_section, kb_chunk (text only), kb_document_audience, kb_faq (no embedding), kb_scope, kb_entity_type, kb_attribute_registry, kb_entity, kb_applicability, kb_fact, kb_relation, kb_conflict, kb_faq_revision, kb_faq_feedback, kb_intent_example (no embedding).

**Gaps:**

1. **KB files not copied.** `objects.py` copies recordings only, so `kb_document.object_key` is left dangling. This is already visible on v3 local (9 of about 288 objects).
2. **Stale column provenance.** The plan was introspected against v2 at `54d9eed`. Since then v2 has added the 6 `Δ` column sets and the 6 v2-only tables (section a). The engine copies only mapped columns, so these are **dropped without a report line**. That is silent loss at the boundary (rules §0 invariant 4).
3. **Not in the plan:**
   - `kb_conversation`, `kb_message`, `kb_unanswered` (the curation backlog);
   - `kb_gate_log`, `kb_ingest_job`;
   - `guard_event`, `guard_policy` tenant overrides (none today).
4. **Embeddings are a manual post-step.** It is not wired into `run_etl.py`, and nothing proves that `reembed` ran before the KB is served.
5. **Soft-delete deltas are not propagated.** The ETL never deletes. A v2 FAQ retracted after the first pass is updated by `updated_at` (good). A v2 row that is hard-deleted after a pass stays in v3 (not checked whether v2 hard-deletes any KB rows).
6. **The tenant map covers only `frt→ho`.** It has no explicit assertion that every migrated KB `tenant_id` exists as a v3 `/chains/<tenant>` group and `tenants.slug`.
7. **Golden data is not part of the ETL.** It has to be moved as a separate file artifact.

## (g) Proposed data-migration approach

Extend the existing ETL. Do **not** build a second migrator (rules §13.1.3).

1. **Refresh the column provenance:**
   - Re-introspect v2 `origin/ci` against v3 and regenerate the column maps.
   - Add a **fail-loud "unmapped source column" check**: each source column is either mapped or listed in an explicit `dropped_columns={col: reason}` on the `EntitySpec`, and the report prints that list.
   - This turns gap 2 into a reviewed decision instead of a silent drop.
2. **Tenant gate (pre-flight):**
   - Before any write, assert that `SELECT DISTINCT tenant_id` over every KB source table, after `TENANT_MERGE`, is a subset of v3 `tenants.slug` **and** of the Keycloak `/chains/<tenant>` groups (via the existing `_admin_users_chain` lookup).
   - If not, abort. Never map an unknown tenant to a default.
   - Run under a role that RLS lets write each tenant, as the runbook already notes.
3. **Add the KB entities that matter:**
   - `kb_unanswered` (curation backlog).
   - `kb_conversation` + `kb_message`, limited to a window (the same `--cutoff` as `runs`, for example 90 days), or a B decision to keep them read-only in v2.
   - `kb_gate_log` (audit).
   - `guard_policy` tenant rows.
   - v2-only tables only after a B/ADR decision to port the feature: approval chain, category, shorthand, faq_variant, tables. Until then, list them as `not migrated` in the report.
4. **KB object copy:**
   - Generalise `objects.py` from "recordings `source_key`" to a list of `(dst_table, key_column)` pairs, adding `kb_document.object_key`.
   - Same source and destination clients, same idempotent "skip if same size", `missing_at_source` reported.
   - Keep the same `kb/<tenant>/…` key and translate the tenant segment if `TENANT_MERGE` changes it.
5. **Soft-delete semantics:**
   - Carry `status` (retracted, rejected, archived, superseded) as-is. Never hard-delete in v3.
   - For source rows that disappeared, the reconcile step should report `present_in_dst_missing_in_src` and offer an opt-in `--retire-missing` flag that sets `status='archived'` / `'retracted'` instead of deleting. This needs a B decision because it is a new flag.
6. **Dry-run:**
   - `run_etl.py --dry-run --group knowledge` prints, per entity: rows to insert or update, dropped columns, the tenant set, the object keys to copy or already present, and the count of texts to embed.
   - Zero writes; it is the rehearsal gate.
7. **Run:**
   - Upsert by key (idempotent), watermark per entity, then the objects.
   - Then the embeddings: either carry the vectors and run `reembed --check` (requires cosine ≥ 0.999), or run `reembed` and wire the check as an ETL exit step.
8. **Verify (it must fail loud):**
   1. Reconcile row counts and checksums per entity, which already exists.
   2. Count of `kb_document.object_key` values whose v3 object exists equals the number of keys.
   3. `kb_chunk.embedding IS NULL` = 0, and `kb_faq` NULL embeddings = rejected count.
   4. Every published FAQ and ready document is visible through `kb_document_audience` for its tenant.
   5. **KB golden** (`kb_golden_run` → `kb_golden_score` → `kb_golden_report --compare` against the last v2 run) through the v3 ingress with the real model, per rules §7.1. Strict accuracy must be within ±1 point of v2, with 0 leaks and 100% citations.
   6. Guard bake-off held-out must pass R-7.
9. **Golden and eval sets:**
   - Copy `data/knowledge-base/golden/` into v3 as a gitignored local artifact (it holds real-document Q&A; do not commit it).
   - Port the tracked v2-only fixtures (`kb_retrieval_bench`, `kb_feedback_regression` + baselines, `kb_release_check`, `pii_heldout`), plus the 22 newer guard held-out inputs, with their runners.
10. **Order per environment:** v3 local, then v3 CI (empty today, so a clean first pass), then prod.
    - v2 stays read-only as the source until cutover.
    - Re-running the ETL is a no-op, which proves idempotency (as `rows_written=0` already shows on v3 local).
