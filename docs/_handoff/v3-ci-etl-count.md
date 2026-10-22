# v3 CI ETL — read-only counts before the pass (2026-10-22)

> Owner KhoiPD@fpt.com · tasks `v3-digital-workforce` T-41/R-30 and `kb-v2-port` T-24 (Step 0, OQ-8) ·
> runbook `docs/runbook/etl-v2-to-v3.md` §9. Every query ran in a `default_transaction_read_only=on`
> session. Only counts, names and shapes are recorded; no credential value appears here.

## Where the two sides are

| Side | Location (verified 2026-10-22) | Role used | Notes |
|---|---|---|---|
| **v2 CI (source)** | PG (v2 CI host, see the v2 credential notes), db `agentops` (206 MB, 119 tables); object store `s3-sgn10.fptcloud.com`, bucket `ci-finops-agent`; separate cluster `fke-ci-finops-agent-*` | v2 app role (owner of the KB tables, not superuser, no BYPASSRLS; RLS is not FORCEd, so the owner reads every row) | Connection found in the v2 credential notes on this Mac (`frt-aix-bo/env-ci/`). The GitOps repos `ci-configuration/bo/ho-agentops-{api,worker}` hold the S3 endpoint/bucket but no DSN (secrets live in Vault). |
| **v3 CI (destination)** | PG (v3 CI host, `.env.ci`), db `agentos` (18.8 MB); bucket `agentos-ci`; cluster ns `agentos` | v3 app role (superuser, BYPASSRLS) | Same PG server also hosts `temporal*`, no v2 database. |
| **Identity provider** | Keycloak `ci-keycloak.frt.vn`, realm **`ain-dev` — shared by v2 and v3** | read-only admin lookups | 517 users; `/chains/fptshop` (21 members) and `/chains/long_chau` (35 members) exist; `/chains/frt` and `/chains/ho` do not. Users and realm roles do **not** need migrating: both systems already read the same realm. |

TD-0727 checks on v2 CI: no streaming replica (`pg_stat_replication` = 0, reading the primary);
every public table is readable by the role (0 without SELECT, incl. `kb_category_suggestion`);
KB tenants are only `fptshop` and `long_chau` (no lane residue like `tool_calc_lane`).

## Counts per group

`v2` = whole table; window counts use the 90-day cutoff (ADR-0069 §4, OQ-7). `v3` = destination
before the pass.

### Identity (tenant · org unit · digital worker · user→role)

| Entity (v2 table → v3 table) | v2 | v3 before |
|---|---:|---:|
| tenants → tenants | 3 (`frt`, `fptshop`, `long_chau`) | 3 (same slugs) |
| domains → domains | 10 | 10 |
| departments → org_units | 8 | 53 (v3 seed, no key overlap) |
| agents → workers | 48 | 37 (32 share a v2 id: the built-in seed of 2026-10-20) |
| user_domain_assignments | 0 | 0 |
| Keycloak users / realm roles | 517 / 5 (shared realm) | same realm |

### Workflows + versions

| Entity | v2 | v3 before |
|---|---:|---:|
| workflows | 75 (61 fptshop, 14 long_chau) | 22 (`created_by='seed'`, all 22 ids/names/tenants equal a v2 row) |
| workflow_versions | 60 | 22 (no id overlap) |

### Recordings

| Entity | v2 | v3 before |
|---|---:|---:|
| agents with a recording → skills | 10 (of 48) | 0 |
| agent_recordings → skill_recordings | 43 (42 with an owner) · 1 with an artifact key | 0 |

### Knowledge (kb-v2-port T-24)

| Entity | v2 | v3 before |
|---|---:|---:|
| kb_document | 306 (278 ready · 14 ocr_review · 9 archived · 3 failed · 2 superseded); 306 with an object | 0 |
| kb_section | 2 679 | 0 |
| kb_chunk | 3 944 | 0 |
| kb_faq | 3 996 (fptshop 1 448 · long_chau 2 548) | 0 |
| kb_faq_variant · kb_faq_revision · kb_faq_feedback | 1 861 · 1 839 · 3 | 0 · 0 · 0 |
| kb_scope · kb_collection | 5 · 2 | 0 · 0 |
| kb_category · kb_approval_stage | 11 · 3 | 10 · 3 (v3 seed) |
| dictionary: kb_shorthand | 87 | 49 (v3 shared seed) |
| kb_entity · kb_fact · kb_relation · kb_entity_type · kb_attribute_registry | 44 · 2 335 · 30 · 7 · 36 | 0 · 0 · 0 · 8 · 36 |
| kb_intent_example · kb_applicability · kb_document_audience · kb_conflict | 4 926 · 5 733 · 302 · 308 | 0 |
| kb_unanswered · kb_gate_log | 813 · 8 144 | 4 · 0 |
| kb_conversation · kb_message (90 days) | 2 652 · 8 493 (all inside the window) | 1 · 8 |
| guard_event (90 days) · guard_policy tenant overrides | 425 · 0 (the one v2 row is the platform default) | 0 · 1 |
| kb_table · kb_table_row · kb_citation · kb_category_suggestion | 0 | 0 |
| Not migrated by decision | kb_ingest_job 342 · kb_schema_state 1 · kb_source/kb_sync_run/kb_sync_state 0 | — |

### Shift history (90 days)

| Entity | v2 whole | v2 in window | v3 before |
|---|---:|---:|---:|
| runs | 108 | 68 | 0 |
| run_steps | 448 | 301 (of the windowed runs) | 0 |

## Dry runs (nothing written)

- `knowledge`: **PASS** — tenant gate passed for `fptshop, long_chau`; report
  `tmp/etl-reports-ci/etl-20261022T080504_575510Z-dry-run.md` (worktree, gitignored).
- `identity + workflows + recordings + runs`: first attempt **refused (R-25)** — v2 CI `tenants`
  gained `parent_slug`, which the plan neither moved nor explained. Fixed in the plan (declared
  dropped, reason signed in the report; see `v3-ci-etl-done.md`). Re-run: **PASS**
  (`etl-20261022T080252_833393Z-dry-run.md`).
