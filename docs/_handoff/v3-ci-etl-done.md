# v3 CI ETL — done (2026-10-22) · kb-v2-port T-24 ✅ · T-25 (CI cut-off) ✅ · v3-digital-workforce T-41 ✅ (all five groups)

> Owner KhoiPD@fpt.com · B's order 2026-10-22 ("migrate cho dứt điểm v2"). Branch `ops/v3-ci-etl`
> (worktree `tmp/wt-etl-ci`, cut from `origin/ci` `77d9319`). Before-counts and source locations:
> `v3-ci-etl-count.md`. Evidence (gitignored, worktree): `tmp/etl-reports-ci/`, `tmp/kb-golden-ci/`.
> No credential value appears in this file or in the evidence.

## What ran, from where

- **From this Mac over VPN** (v2 PG, v3 PG, S3 `s3-sgn10`, Keycloak
  `ci-keycloak.frt.vn` all reachable). Not in-cluster: the deployed image does not carry the R-25 fix
  below, and a Job would have needed a v2 secret created inside the v3 namespace.
- Source read-only: v2 sessions opened with `default_transaction_read_only=on`; v2 S3 only `GET/HEAD`.
  Nothing written to v2; v2 deployments untouched; no `DELETE` in v3.
- Same `job.run` the CLI calls. One difference: the R-29 tenant gate's `/chains/<tenant>` lookup
  (`job.run(chain_exists=…)`, the module's injection point) was answered by a real read-only Keycloak
  query with the CI admin console account, because v3 CI has no `agentos-admin` client secret
  (**TD-1200**). Same question, different credential; result `fptshop ✓ long_chau ✓`.

## Code change (generic tier, red-when-reverted)

**Failure:** first dry run of the workforce groups refused (R-25): v2 CI `tenants` gained `parent_slug`.
**Root:** plan (`plan_workforce.py`, entity `tenants`) predates v2's own ADR-0074 port.
**Why not caught before:** the declared v2 shape (`source_schema.py`, v2 @ `a51e47ba`) has no such column.
**Fix:** declare `tenants.parent_slug` in `dropped_columns` with a signed reason — v3 seeds and owns the
read-side hierarchy (ADR-0074, `/admin/tenants`, TD-0455 #5); a v2 value must not overwrite an
admin's v3 decision. Test
`test_etl_v2_kb_port.py::test_v2_tenant_parent_column_is_explained_and_never_reparents_v3`: red when
the entry is removed (CoverageError), green with it; all ETL suites **102 passed** (PG `:5434`, `-n 0`).

## Knowledge group (T-24) — ✅ certified

| Step | Result |
|---|---|
| dry run | PASS, tenant gate `fptshop, long_chau` |
| write pass 1 | **CERTIFIABLE** — every entity ✅ on row count **and** checksum; objects 306/306 copied, read back by SHA-256, 0 missing at source |
| write pass 2 (idempotency) | **CERTIFIABLE, 0 inserted / 0 updated / 48 984 unchanged**, objects 0 copied / 306 already present |
| `reembed --check` (1st) | drift as in the local rehearsal: `kb_chunk` min cos 0.985 (v2 vectors predate the breadcrumb composer), `kb_intent_example.embedding_folded` 4 570 NULL (v3-only column) |
| `reembed --table kb_chunk` / `kb_intent_example` | exit 0 |
| `reembed --check` (2nd) | **PASS** — 4 tables, min cos 1.0, 0 NULL |
| `verify_kb_migration.py` | **67/69 PASS**; 2 FAIL = `audience:documents` 1 · `audience:faqs` 79 — **identical on v2 CI** (same check run against v2): one `ready` Long Châu document (v2 id 30) has no audience row; ETL carried it faithfully and must not invent one (**TD-1205**) |

**Counts after (v3 CI):** kb_document 306 · kb_section 2 679 · kb_chunk 3 944 · kb_faq 3 996 ·
kb_faq_variant 1 861 · kb_faq_revision 1 839 · kb_intent_example 4 926 · kb_scope 5 · kb_collection 2 ·
kb_entity 44 · kb_fact 2 335 · kb_relation 30 · kb_conflict 308 · kb_applicability 5 733 ·
kb_document_audience 302 · kb_gate_log 8 144 · kb_shorthand 87 (38 new + 49 seed adopted) ·
kb_category 11 (10 adopted + 1) · kb_faq_feedback 3 (re-counted on v3 after the golden).
Migrated into the live tables (which keep growing with traffic — the smoke + golden itself added rows):
kb_unanswered +813 (4 native before) · kb_conversation +2 652 · kb_message +8 493 · guard_event +425;
at 08:40 UTC they held 865 · 2 913 · 9 205 · 513.
Report pair: `etl-20261022T080630_949272Z-write.{md,json}` (pass 1), `…081058_099708Z-write.*` (pass 2).

## Smoke + golden on the CI ingress (`https://ci-agentos.frt.vn`)

- The API's password login is off on CI (`/api/auth/login` → 503 `login_misconfigured`, realm without
  direct grant), so both ran **through the BFF** exactly like a user: `/bff/auth/oidc/start` → Keycloak
  form → `/bff/auth/callback` → `/bff/api/kb/chat` with the CSRF header (**TD-1201**: the runner needs a
  BFF transport). The golden driver reuses `kb_golden_run`'s sampler, SSE parser, turn fold and record
  shape unchanged; `kb_golden_score` / `kb_golden_report` are the repo's.
- **Smoke:** 6 real questions (3 FPTShop, 3 Long Châu) → 6/6 `answered`, each with ≥ 1 citation.
- **Golden corpus A, seed 11, 200 conversations / 275 turns** (cold 50 discarded first), CI accounts
  per tenant, H100 vLLM, Marketplace rerank as configured:

| Metric | v3 CI | v2 (`20261021-w4-A-s200-seed11-r2`) | Δ |
|---|---:|---:|---:|
| strict verdict, overall | **0.9564** | 0.9600 | −0.36 pt (ADR ±1 pt ✓) |
| lenient, overall | 0.9564 | 0.9636 | −0.72 pt |
| strict, excl_qa_sheet (89 turns) | **0.9888** | 1.0000 | −1 turn |
| key-fact recall (answered) | 0.9216 | 0.9400 | |
| citation on answered | **1.0** | 1.0 | |
| leaks · errors · infra rate | **0 · 0 · 0** | 0 · 0 · 0 | |
| latency p50 / p95 (s) | 0.61 / 2.48 | 0.82 / 12.64 | |
| dialog gate | PASS | — | |

Wrong turns, grouped (§13.3): v3 12 vs v2 10. Same groups as v2 — answerable turns abstained on T2
(7 vs 7) and on `T1_gate` (2 vs 2). New on v3: 1 `verify_failed` (T2), 1 guard input block on a
legitimate `direct` question (`G_input`), 1 `cross_tenant` turn answered from `T2_cache` — **checked,
not a leak**: the cited document (v3 id 50 = v2 id 50) is Long Châu's own (collection and audience
`long_chau`); the golden label predates that document. Scores: `tmp/kb-golden-ci/warm-s11/scores.json`,
compare `tmp/kb-golden-ci/compare-v2-s11.txt`.

## TD-1202 — B's decision (2026-10-22) implemented

- **(b) one head office, canonical `frt`, no `ho`:** `etl_v2/spec.py` `TENANT_MERGE = {"ho": "frt"}`
  (a legacy `ho` folds into `frt`; was `frt → ho`) and `DEFAULT_TENANT = "frt"`; notes/reasons in the
  plan, sample and runbook updated. No `ho` tenant row, no `/chains/ho` group created. The naming map
  had no tenant entry (nothing to change there). Test `test_etl_v2_migration::
  test_translations_land_as_v3_vocabulary` now asserts `frt` and **0** `ho` rows in every workforce
  table — red when the two constants are reverted (4 tests fail).
- **(a) home tenant from usage:** new `etl_v2/tenant_home.py` + `EntitySpec.tenant_from_usage`
  (one SQL expression on the v2 side, used by writer, reconciliation and verify alike): a worker/skill
  takes the tenant of the v2 workflows (or published versions) whose definition mentions its id;
  unused → `frt`; several tenants → `frt` **and** listed by id in the report section "Home tenant of
  tenant-less v2 rows". `workflow_versions` keep "tenant of the parent workflow". Tests
  `test_etl_v2_tenant_home.py` (used / unused / several / legacy `ho` spelling) — red when
  `tenant_from_usage` is removed (3 fail).
- **Found on the write pass, fixed generically (red-when-reverted):** v3 renamed two built-in worker
  ids (`…_agent` → `…_worker`, `workers/bootstrap_finance.py`); the v2 row arrived as a second worker
  and hit `uq_workers_display_name_ci`. Rename now declared once in `contracts/naming-map.json::
  enum_values` (`workers.worker_id`, `skills.id`, `skill_recordings.skill_id`) and read by the plan.
  TD-1203 fixed too (R-25 coverage counts columns any plan entity handles, so `--group identity`
  runs alone). ETL suites **106 passed** (PG :5434).

## Identity group — ✅ written and certified on v3 CI

| Entity | v2 | Pass 1 | Pass 2 (idempotency) | Reconciliation |
|---|---:|---|---|---|
| tenants | 3 | 3 updated | 0 / 0, 3 unchanged | ✅ count + checksum |
| domains | 10 | 10 updated | 0 / 0, 10 unchanged | ✅ |
| org_units | 8 | 8 inserted (`frt`) | 0 / 0, 8 unchanged | ✅ |
| workers | 48 | 14 inserted · 34 updated | 0 / 0, 48 unchanged | ✅ |
| user_domain_assignments | 0 | — | — | ✅ |

Home tenants (report): workers 7 from usage (all `fptshop`) · 41 unused → `frt` · **0 used by several
tenants**; skills (dry run) 7 / 3 / 0. Effect on rows v3 already had (named, not silent): 22 workers
`''` → `frt`; 10 workers `fptshop` → `frt` (`api_einvoice_resubmit`, `automation_bi_browser`,
`automation_cqt_browser`, `automation_einvoice_browser`, `detect_anomalies_v1`, `human_approver`,
`reconcile_bi_cqt_v1`, `report_writer_v1`, `transform_bi_v1`, `transform_cqt_v1` — no v2 or v3 workflow
references them). v3 CI now: workers `frt` 41 · `fptshop` 8 · `long_chau` 1 · `''` 1 (`__unattributed__`).
**Visible consequence:** a FPTShop user's roster went from the shared `''` + `fptshop` rows to its own 8;
the platform workers now sit under the head office (runtime is unaffected — the registry loads every
worker regardless of tenant).
Reports: `etl-20261022T085401_393550Z-write.*` (pass 1, aborted later at `workflow_versions`, identity
certified) · `etl-20261022T085841_712792Z-write.*` (pass 2, identity only, CERTIFIABLE, 0 writes).

## First workflows attempt (raw copy) — stopped and repaired (history)

The same write pass inserted/updated the `workflows` entity before stopping at `workflow_versions`
(7 v2 versions share `(workflow_id, version)` with v3 seed versions of different content). Checking why,
the plan turned out to copy v2 `definition_json` **raw** (`config.agent_spec`); v3 reads only
`skill_spec` (0 readers of `agent_spec` outside the converter) and has a canonical converter,
`workforce_seed/v2_import` (`scripts/v2_import.py`, spec v3-v2-parity). Stopped there (§13.3: a design
conflict, not a bug) and **repaired what the pass had changed**, v3 only, no `DELETE`:

- **R1 — 21 seed workflows** whose `definition_json` the pass had overwritten got it back from their
  latest seed version (immutable `workflow_versions`, `published_by` `seed`/`system:seed`; for the 15
  template-backed ones that version equals `templates/*.json` byte for byte). Read-back: 22/22 seed
  workflows equal their seed version, 0 published workflows carry `agent_spec`, and the boot seeder
  recognises them as system-owned again. Metadata (name, description, version, domain, owner role)
  was unchanged. Residual risk: if a user had edited one of them in place before today, that edit is
  reverted too (not detectable after the overwrite). Restored: `bank.reconciliation.v1`, `contract_review.s4.v1`, `customer_support.s5.v1`, `finance.tax_reconciliation.v1`, `finance.tax_reconciliation.v2`, `hr.payroll_anomaly.v1`, `hr.performance_review.v1`, `hr.recruitment_screening.v1`, `longchau.cash.v1`, `longchau.cod_gsm.v1`, `longchau.ewallet.v1`, `longchau.revenue_cogs.v1`, `longchau.tax.v1`, `loss_detection.s3.v1`, `usecase1_price_intel`, `usecase2_quality_audit`, `usecase3_fx_reconciliation`, `usecase4_inventory_audit`, `usecase5_web_export`, `usecase6_browser_download`, `usecase7_api_fetch`.
- **R2 — 23 workflows the pass inserted as `published`** in the raw v2 shape were set to `archived`
  (ADR-0069 §5.3 soft rollback; 30 more came in already `archived` from v2). Ids:
  `wf_093dc535ee72`, `wf_0a958844ceea`, `wf_0b8752812a17`, `wf_12685b80edbb`, `wf_1ba4266cddeb`, `wf_2f20c2d35ab4`, `wf_34094a383252`, `wf_3ed839c34162`, `wf_6ca88dcd348b`, `wf_7243fbd76133`, `wf_7586c40418f1`, `wf_807119787d55`, `wf_8c7296533d86`, `wf_8ef4f5b32949`, `wf_9efada85d502`, `wf_a5b5712031d1`, `wf_c76d1e4cbf79`, `wf_cf54281e349f`, `wf_daffc9d7c3a3`, `wf_dc75f7c71815`, `wf_dca5c4387790`, `wf_df23a840c8c7`, `wf_fb81df233186`.
- `workflow_versions`, `skills`, `skill_recordings`, `runs`, `run_steps`: nothing written.
- `scripts/v2_import.py` dry run on v2 CI (read-only, packs written to a scratch dir outside the repo):
  16 of 75 workflows convert to packs that pass the v3 skill validator; most of the rest are rejected
  because their activities do not exist on v3 (e.g. the Long Châu reconciliations).

**B decides (TD-1206):** (a) v2 workflows go through `v2_import` packs and the ETL carries only
versions/runs whose workflow exists in v3, or (b) the ETL calls the same `convert_definition` for
`definition_json` plus a rule for the 7 version collisions. Until then the runbook says not to run
`--group workflows/recordings/runs`.

## Workflows · recordings · runs — ✅ migrated through the ONE converter (TD-1206, B 2026-10-22)

**Code (generic tier, red-when-reverted):**
- `workforce_seed/v2_import`: `classify_workflows` (skip rules, duplicate names, worker routing, v3
  activities, v3 skill-spec validator), `convert_version`, `next_patch` — the ONLY decision;
  `scripts/v2_import.py` now calls it too (re-run on v2 CI: same 16 pack / 47 skipped / 12 rejected).
- `etl_v2/workflow_scope.py` + `EntitySpec.transforms`: the pass computes the crossing set once;
  `where` clauses read it (`%(kept_workflows)s`, `%(kept_versions)s`) and `translate_row` (the one place
  writer, reconciliation, verify and succession translate through) swaps in the converted definition,
  appends a taken version label and makes runs follow it. An entity that needs the scope fails loud
  when it is not bound (no silent empty selection).
- `etl_v2/unique_guard.py` (TD-1209): the dry run checks every v3 unique index (read from `pg_index`,
  expression/partial included). On CI it caught the 7 version collisions before any write.
- Tests: `test_etl_v2_workflow_scope.py` (converter bypass, label append + idempotent, fail-loud) and
  `test_etl_v2_unique_guard.py` — each red when its piece is reverted; ETL suites 112 passed.

**Safety:** pre-write read-only snapshot of 13 tables (`workflows`, `workflow_versions`, `skills`,
`skill_recordings`, `runs`, `run_steps`, `workers`, `org_units`, `tenants`, `worker_capabilities`,
`workflow_schedules`, `etl_id_map`, `etl_watermark`) with row counts + SHA-256:
`tmp/v3-ci-snapshot-20261022T092100Z/` (gitignored). Dry run first (PASS), then write.

| Entity | Write pass | Pass 2 | Reconciliation |
|---|---|---|---|
| workflows | 16 updated (all converted `skill_spec`, `published`) | 0 writes | ✅ (59 others outside scope) |
| workflow_versions | 15 inserted (7 appended as `1.0.1`) | 0 | ✅ |
| skills | 2 inserted | 0 | ✅ |
| skill_recordings | 9 inserted (no artifact objects on these) | 0 | ✅ |
| runs / run_steps (90 days) | 27 / 81 inserted | 0 / 0 | ✅ |
| identity (5 entities) | unchanged | 0 | ✅ |

Reports: `etl-20261022T103408_697808Z-write.*` (CERTIFIABLE) · `etl-20261022T103432_426347Z-write.*`
(pass 2, CERTIFIABLE, 0 inserted/updated, 219 unchanged).

**Crossed (16):** `finance.tax_reconciliation.v1`, `usecase1_price_intel`, `usecase2_quality_audit`, `usecase3_fx_reconciliation`, `usecase4_inventory_audit`, `usecase5_web_export`, `usecase6_browser_download`, `usecase7_api_fetch`, `wf_093dc535ee72`, `wf_2f20c2d35ab4`, `wf_6ca88dcd348b`, `wf_8ef4f5b32949`, `wf_9efada85d502`, `wf_cf54281e349f`, `wf_dc75f7c71815`, `wf_dca5c4387790`. All 16 ids already existed in v3 (7 `usecase*` + `finance.tax_reconciliation.v1`
as v3 seeds, 8 `wf_*` as archived leftovers of the raw pass) and were updated in place — the converted
rows are now the real ones; the other 45 raw leftovers stay `archived`.
**Appended versions (7):** `wfv_342cc6a485e3` → `1.0.1`, `wfv_37826cdb5c91` → `1.0.1`, `wfv_3f0aace97434` → `1.0.1`, `wfv_59c126834b11` → `1.0.1`, `wfv_9c62589c2765` → `1.0.1`, `wfv_abc1617942ec` → `1.0.1`, `wfv_faac7d4ca148` → `1.0.1` (v3 seed `1.0.0` kept untouched).

**Dropped (59, not migrated, no placeholder rows):**

| outcome | reason | workflows |
|---|---|---:|
| skipped | đã lưu trữ trên v2 | 30 |
| rejected | dùng activity không tồn tại trên v3 | 12 |
| skipped | workflow kiểm thử / bản chạy thử (AD-1, OQ-2) | 12 |
| skipped | bản trùng tên (giữ bản cập nhật mới nhất) | 4 |
| skipped | demo đa miền không có bước | 1 |

<details><summary>All dropped ids</summary>

- `bank.reconciliation.v1` — rejected: dùng activity không tồn tại trên v3 (step 'load_bank': activity 'load_bank_statement' không có trên v3; step 'load_erp': activity 'load_erp_export' không có trên v3; step 'transform_bank': activity 'transform_bank_statement' không có trên v3)
- `contract_review.s4.v1` — rejected: dùng activity không tồn tại trên v3 (step 'extract_clauses': activity 'extract_contract_clauses' không có trên v3; step 'review_debate': activity 'debate_contract_review' không có trên v3; step 'generate_redlines': activity 'generate_redlines' không có trên v3)
- `cross_domain.fptshop_overview.v1` — skipped: demo đa miền không có bước
- `customer_support.s5.v1` — rejected: dùng activity không tồn tại trên v3 (step 'classify_intent': activity 'classify_support_intent' không có trên v3; step 'retrieve_knowledge': activity 'retrieve_support_knowledge' không có trên v3; step 'generate_response': activity 'generate_support_response' không có trên v3)
- `finance.tax_reconciliation.v2` — skipped: bản trùng tên (giữ bản cập nhật mới nhất)
- `hr.payroll_anomaly.v1` — rejected: dùng activity không tồn tại trên v3 (step 'transform_payroll': activity 'transform_payroll' không có trên v3; step 'detect_anomalies': activity 'detect_payroll_anomalies' không có trên v3; step 'generate_report': activity 'generate_payroll_report' không có trên v3)
- `hr.performance_review.v1` — rejected: dùng activity không tồn tại trên v3 (step 'transform_reviews': activity 'transform_reviews' không có trên v3; step 'detect_issues': activity 'detect_review_issues' không có trên v3; step 'generate_report': activity 'generate_performance_report' không có trên v3)
- `hr.recruitment_screening.v1` — rejected: dùng activity không tồn tại trên v3 (step 'transform_candidates': activity 'transform_candidates' không có trên v3; step 'screen': activity 'screen_candidates' không có trên v3; step 'generate_report': activity 'generate_screening_report' không có trên v3)
- `longchau.cash.v1` — rejected: dùng activity không tồn tại trên v3 (step 'fetch_report_bcq': activity 'longchau.cash.fetch_report_bcq' không có trên v3; step 'fetch_bravo': activity 'longchau.cash.fetch_bravo' không có trên v3; step 'transform_report': activity 'longchau.cash.transform_report_bcq' không có trên v3)
- `longchau.cod_gsm.v1` — rejected: dùng activity không tồn tại trên v3 (step 'fetch_gsm_email': activity 'longchau.cod_gsm.fetch_gsm_email' không có trên v3; step 'fetch_bravo_113': activity 'longchau.cod_gsm.fetch_bravo_113' không có trên v3; step 'transform_gsm': activity 'longchau.cod_gsm.transform_gsm_email' không có trên v3)
- `longchau.ewallet.v1` — rejected: dùng activity không tồn tại trên v3 (step 'fetch_report_quy': activity 'longchau.ewallet.fetch_report_quy' không có trên v3; step 'fetch_bravo': activity 'longchau.ewallet.fetch_bravo' không có trên v3; step 'transform_report': activity 'longchau.ewallet.transform_report_quy' không có trên v3)
- `longchau.revenue_cogs.v1` — rejected: dùng activity không tồn tại trên v3 (step 'fetch_report_sales': activity 'longchau.revenue_cogs.fetch_report_sales' không có trên v3; step 'fetch_bravo': activity 'longchau.revenue_cogs.fetch_bravo' không có trên v3; step 'transform_report': activity 'longchau.revenue_cogs.transform_report_sales' không có trên v3)
- `longchau.tax.v1` — rejected: dùng activity không tồn tại trên v3 (step 'fetch_report': activity 'longchau.tax.fetch_report' không có trên v3; step 'fetch_cqt': activity 'longchau.tax.fetch_cqt' không có trên v3; step 'transform_report': activity 'longchau.tax.transform_report' không có trên v3)
- `loss_detection.s3.v1` — rejected: dùng activity không tồn tại trên v3 (step 'ingest_normalize': activity 'normalize_transactions' không có trên v3; step 'detect_anomalies': activity 'detect_loss_anomalies' không có trên v3; step 'investigate': activity 'investigate_anomalies' không có trên v3)
- `wf_04fc18f189f2` — skipped: đã lưu trữ trên v2
- `wf_0a958844ceea` — skipped: workflow kiểm thử / bản chạy thử (AD-1, OQ-2)
- `wf_0b8752812a17` — skipped: workflow kiểm thử / bản chạy thử (AD-1, OQ-2)
- `wf_12685b80edbb` — skipped: workflow kiểm thử / bản chạy thử (AD-1, OQ-2)
- `wf_1ba4266cddeb` — skipped: workflow kiểm thử / bản chạy thử (AD-1, OQ-2)
- `wf_1da3edc96dbb` — skipped: đã lưu trữ trên v2
- `wf_1de0cf75c90f` — skipped: đã lưu trữ trên v2
- `wf_24d4d6f78241` — skipped: đã lưu trữ trên v2
- `wf_277c6ccf6f31` — skipped: đã lưu trữ trên v2
- `wf_2df8f08d9b59` — skipped: đã lưu trữ trên v2
- `wf_3207c9ee7b45` — skipped: đã lưu trữ trên v2
- `wf_33b8fcab251c` — skipped: đã lưu trữ trên v2
- `wf_34094a383252` — skipped: bản trùng tên (giữ bản cập nhật mới nhất)
- `wf_352415fc5094` — skipped: đã lưu trữ trên v2
- `wf_3d76be0648e1` — skipped: đã lưu trữ trên v2
- `wf_3ed839c34162` — skipped: workflow kiểm thử / bản chạy thử (AD-1, OQ-2)
- `wf_3f7c81a4331c` — skipped: đã lưu trữ trên v2
- `wf_4e710f1b4b2f` — skipped: đã lưu trữ trên v2
- `wf_5473fe8e2b59` — skipped: đã lưu trữ trên v2
- `wf_7243fbd76133` — skipped: workflow kiểm thử / bản chạy thử (AD-1, OQ-2)
- `wf_738bab2b2240` — skipped: đã lưu trữ trên v2
- `wf_74d441be0d24` — skipped: đã lưu trữ trên v2
- `wf_7586c40418f1` — skipped: workflow kiểm thử / bản chạy thử (AD-1, OQ-2)
- `wf_807119787d55` — skipped: workflow kiểm thử / bản chạy thử (AD-1, OQ-2)
- `wf_865820dd7e0d` — skipped: đã lưu trữ trên v2
- `wf_8c7296533d86` — skipped: workflow kiểm thử / bản chạy thử (AD-1, OQ-2)
- `wf_930219bf746c` — skipped: đã lưu trữ trên v2
- `wf_a5b5712031d1` — skipped: bản trùng tên (giữ bản cập nhật mới nhất)
- `wf_ac22ad898a5b` — skipped: đã lưu trữ trên v2
- `wf_b5b32b77cc4a` — skipped: đã lưu trữ trên v2
- `wf_b64a281f22b9` — skipped: đã lưu trữ trên v2
- `wf_bcb5ba59ad4f` — skipped: đã lưu trữ trên v2
- `wf_c4b40a024fdc` — skipped: đã lưu trữ trên v2
- `wf_c76d1e4cbf79` — skipped: workflow kiểm thử / bản chạy thử (AD-1, OQ-2)
- `wf_cab71ca13dc9` — skipped: đã lưu trữ trên v2
- `wf_cf4d18e505cc` — skipped: đã lưu trữ trên v2
- `wf_d52981a39e9e` — skipped: đã lưu trữ trên v2
- `wf_daffc9d7c3a3` — skipped: workflow kiểm thử / bản chạy thử (AD-1, OQ-2)
- `wf_df23a840c8c7` — skipped: workflow kiểm thử / bản chạy thử (AD-1, OQ-2)
- `wf_e113dda35b7f` — skipped: đã lưu trữ trên v2
- `wf_e24f990d1958` — skipped: đã lưu trữ trên v2
- `wf_ec47d78504f2` — skipped: đã lưu trữ trên v2
- `wf_f329079501bf` — skipped: đã lưu trữ trên v2
- `wf_f4b8e3ef71bc` — skipped: đã lưu trữ trên v2
- `wf_fb81df233186` — skipped: bản trùng tên (giữ bản cập nhật mới nhất)

</details>

**Smoke (BFF, FPTShop account):** `GET /workflows/usecase6_browser_download` → 200, `published`,
`skill_spec` present, no `agent_spec`; its versions `1.0.0` (v3 seed) + `1.0.1` (v2, appended);
`GET /workflows/wf_6ca88dcd348b` → 200 (`skill_spec`); `GET /runs/run_a7e4d4883e3e4ee9` (migrated run of
that workflow) → 200, `succeeded`, 10 steps; `GET /skills/report_frt_portal/recordings/rec_1b9e46d1e6ed`
→ 200, 20 recorded steps. Executing a workflow on CI was not part of the smoke (real browser/portal
side effects).

## KB final delta + CI cut-off (T-25, B: cut off now)

- `run_etl.py --incremental --group knowledge --retire-missing`: v2 had a little new activity — 1
  unanswered question, 1 conversation, 4 messages — brought over; `--retire-missing` found nothing
  missing; FAQ/abbreviation rows were not re-read (unchanged in v2), so nothing v3 users wrote was
  overwritten.
- Reconciliation now differs on `kb_faq` and `kb_shorthand` **only because v3 changed after the first
  pass** (column diff, names/counts only): 28–29 FAQs got `approval_stage_id` from v3's boot normaliser
  (`kb_quality_wave2._backfill_faq_bindings`, TD-1213); 1 FAQ edited + published and 2 more reviewed by
  users in v3 (09:12–09:28 UTC); 6 abbreviations activated in v3 (09:29 UTC). v3 wins after cut-off.
- `verify_kb_migration.py`: **63/69**. Failures: the 2 known TD-1205 audience checks (identical on v2) +
  4 checks (counts/samples of `kb_faq`, `kb_shorthand`) covering exactly the v3-side rows above. 67/69
  is reachable only by overwriting users' v3 edits — not done. One more failure found and fixed: FAQ 3995
  published in v3 without a vector (`reembed --table kb_faq`, TD-1214).
- **Cut-off:** v2 CI may be retired (B/DevOps; the ETL never touched v2). Runbook §10.

## Smoke on the CI ingress (identity + repair)

Through the BFF as the FPTShop test account: `GET /workers/cong_bao_cao_frt` and
`/workers/he_thong_bao_cao_frt` (migrated, home `fptshop`) → 200; `GET /workers/api_service` (now `frt`)
→ **404** (isolation holds); roster → 8 workers; `GET /workflows/usecase6_browser_download` → 200,
`published`, `skill_spec` present (repair visible to users). A recorded workflow could not be smoked:
recordings are part of the held groups.

## Empty tenants (`tenant_id = ''`) and the `ho` org units — ✅ fixed in code (TD-1207/TD-1208)

Before the pass v3 CI had 23 workers with `''`; 22 of them were v2 ids and are now `frt` by B's rule;
`__unattributed__` stays `''`. The column itself defaults to `''` and several writers never pass a
tenant — boot worker seed (`migrations_run._WORKER_UPSERT_PG`, `workers/registry.py`), the
`__governance__` sentinel SQL, `unattributed_worker.py`, the platform department catalog (`org_seed`,
TD-0374) — and `roster_store` reads `''` as visible to every tenant. Other `''` rows on CI: org_units 7,
worker_capabilities 33, workflow_versions 7, workflow_schedules 7, run_steps 14, audit_events 48.
**Fixed (TD-1207/TD-1208, reviewed before commit):** every writer stamps a tenant (`tenant_stamp.py`:
explicit → parent row → head office `frt`; `__platform__` was not used — it is a settings key, not a
tenant); migration `tenant_id_not_blank` backfills `''` from the parent row, re-homes every `ho` row to
`frt` (collisions soft-retired: `enabled=FALSE`, slug `retired-<id>`), drops the `''` default and adds
`CHECK (tenant_id <> '')`; `roster_store` no longer shows `''` rows to every tenant;
`ho_access.HO_TENANT = "frt"` is the one constant `org_seed` imports. Effect: chain users no longer
see system audit events or platform workers. **Not on CI yet: needs api + worker redeployed together
after merge.** Left for later: `runs`, `worker_invocations`, `worker_members` (TD-1215).

## Incident: `kb.read` lost `tenant.member` (TD-1211) — not the ETL

09:04:59 UTC the HPA scaled `agentos-worker` to 3; the new pod ran the OLD image `ci-36915` (api is
`ci-37057`), whose boot migration `kb_quality_wave2` set `rbac_permissions['kb.read']` to its old code
default, removing `tenant.member` ⇒ baseline-only users got 403 on kb-chat. Restored 10:06 UTC with the
canonical `rbac_implicit_converge` (additive, audited); full diff of 86 rows: only 8 differ from code
defaults, all `domain_pack:marketing` 2026-10-20 extensions. Fix in code: one additive converge rule
(`converge_additively`, used by both converges; test red when the old replace-style code is restored).
DevOps: roll `agentos-worker` to the api image and deploy both together.

## Incident during the run

`kubectl exec … reembed --check` inside `agentos-api` OOMKilled that container (2 G limit) at
08:13 UTC; 1/3 replicas restarted, back Ready in < 1 min; 2/3 kept serving. Re-embed then ran from
the Mac. Runbook gap → **TD-1204**.

## Follow-up after the !17 deploy (2026-10-22, branch `fix/v3-ci-etl-boot-seeds`)

Boot log on api `ci-37210` / worker `ci-37216` showed two problems; both fixed at the generic tier.

1. **Registry skipped migrated workers (TD-1218).** v2 names like "Report Frt" (and 5 empty names)
   fail v3's persona rule. **No migrated workflow is broken:** the only reference among the 16
   (`report_frt` in `wf_9efada85d502`) points at the SKILL `report_frt`, which exists.
   Fix: the identity plan translates `display_name` through the registry's own check
   (`etl_v2/transforms.py`). On CI (snapshot `tmp/v3-ci-snapshot-20261022T112106Z` in the fix
   worktree → dry run PASS → write CERTIFIABLE → second pass 0 writes): 19 workers renamed, e.g.
   "Report Frt" → "An Report Frt", "Cong Bao Cao Noi Bo Report Frt Vn" → "An Cong Bao
   CaoNoiBoReportFrtVn"; all 51 `workers` rows now pass the registry model (0 would be skipped).
2. **Usecase seed overwrote migrated data (TD-1219).** `seed_usecase_teams` overwrote the 7
   `usecase*` definitions and DELETEd their versions on every boot; the FK from a run made the whole
   seed roll back (data intact, verified). Fix: it now goes through the template seeder's single
   ownership rule (never UPDATE/DELETE a version), and the ETL stores v2's `seed` provenance as
   `v2:seed` so no v3 seed claims a migrated row (22 versions / workflows relabelled on CI).

**Smoke still pending the deploy of this MR:** boot log must show 0 skipped worker rows and no
`Usecase team seeding failed` line (the running image still has the old seeder; it keeps failing
on the FK and rolling back, which leaves the migrated data untouched).

## Debt (ledger `docs/techdebt/TECHDEBT.md`)

| ID | Sev | Status | What |
|---|---|---|---|
| TD-1200 | P1 | Open — DevOps | v3 CI lacks `AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET` (Vault `bo-ci/data/agentos-api`) |
| TD-1201 | P1 | Open | golden runner cannot log in on CI (ROPC off) — add a BFF transport |
| TD-1202 | P1 | Done | B's tenant rule (`frt`, from usage) — identity + workforce migrated |
| TD-1203 | P2 | Done | R-25 coverage over the whole plan |
| TD-1204 | P2 | Open | runbook/ops: never run reembed/verify inside a serving pod (runbook updated) |
| TD-1205 | P2 | Open — KB admin | v2 data: Long Châu document 30 without audience (79 FAQs) |
| TD-1206 | P1 | Done | one v2 workflow converter for the ETL and `v2_import` |
| TD-1207 | P1 | Done-code | no `''` tenant; **needs api + worker redeploy together** |
| TD-1208 | P1 | Done-code | `frt` head office in `org_seed`; `ho` rows re-homed by the same migration |
| TD-1209 | P2 | Done | dry run checks every v3 unique index |
| TD-1210 | P2 | Open | boot worker seed overwrites ETL-written worker columns on restart |
| TD-1211 | P1 | Done-code | one additive RBAC converge rule; **DevOps: worker image = api image** |
| TD-1212 | P2 | Open | `test_the_stage_admin_surface_is_gated_by_kb_admin` 500≠403 — red on `origin/ci` already |
| TD-1213 | P2 | Open | ETL vs v3 approval-stage normaliser on 28 FAQs (only matters if another pass runs) |
| TD-1214 | P2 | Open | a FAQ published in v3 had no vector (fixed by reembed; publish path must embed) |
| TD-1215 | P2 | Open | `runs`/`worker_invocations`/`worker_members` still default `''` |

## Cutover on CI (T-25) — done; what is left for B / DevOps

B decided on 2026-10-22: CI cuts over now, no 14-day v2 read-only window. Runbook §10.

1. ✅ All groups migrated and certified on v3 CI; second pass 0 writes; final KB delta run; verify
   63/69 with every failure explained above.
2. **DevOps:** redeploy `agentos-api` + `agentos-worker` on ONE image after MR !17 merges (migration
   `tenant_id_not_blank`; TD-1211 version skew). Check the boot log for the `tenant_id_not_blank` WARNING
   lines (per-table backfill / re-home / retired counts).
3. **DevOps:** put the `agentos-admin` secret in Vault (TD-1200).
4. **B / DevOps:** retire v2 CI (scale down, keep DB + bucket snapshot per retention, decommission).
   The ETL never wrote to v2 and never touched its deployments.
5. **KB admin (Long Châu):** assign an audience to document 30 (TD-1205).
