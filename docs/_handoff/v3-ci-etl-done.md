# v3 CI ETL — done (2026-10-22) · kb-v2-port T-24 ✅ · v3-digital-workforce T-41 (KB ✅, identity ✅, workflows/recordings/runs ⏸ B — TD-1206)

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

## Workflows · recordings · runs — ⏸ NOT migrated (TD-1206, needs B)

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

## Smoke on the CI ingress (identity + repair)

Through the BFF as the FPTShop test account: `GET /workers/cong_bao_cao_frt` and
`/workers/he_thong_bao_cao_frt` (migrated, home `fptshop`) → 200; `GET /workers/api_service` (now `frt`)
→ **404** (isolation holds); roster → 8 workers; `GET /workflows/usecase6_browser_download` → 200,
`published`, `skill_spec` present (repair visible to users). A recorded workflow could not be smoked:
recordings are part of the held groups.

## Empty tenants (`tenant_id = ''`) — investigated, ledgered (outside the ETL)

Before the pass v3 CI had 23 workers with `''`; 22 of them were v2 ids and are now `frt` by B's rule;
`__unattributed__` stays `''`. The column itself defaults to `''` and several writers never pass a
tenant — boot worker seed (`migrations_run._WORKER_UPSERT_PG`, `workers/registry.py`), the
`__governance__` sentinel SQL, `unattributed_worker.py`, the platform department catalog (`org_seed`,
TD-0374) — and `roster_store` reads `''` as visible to every tenant. Other `''` rows on CI: org_units 7,
worker_capabilities 33, workflow_versions 7, workflow_schedules 7, run_steps 14, audit_events 48 →
**TD-1207 (P1)**. Also found: `workers/org_seed.py` hard-codes `HO_TENANT = "ho"` and created 8
`group-*` org units under `ho` → **TD-1208 (P1)**.

## Incident during the run

`kubectl exec … reembed --check` inside `agentos-api` OOMKilled that container (2 G limit) at
08:13 UTC; 1/3 replicas restarted, back Ready in < 1 min; 2/3 kept serving. Re-embed then ran from
the Mac. Runbook gap → **TD-1204**.

## Debt opened (ledger `docs/techdebt/TECHDEBT.md`)

| ID | Sev | What |
|---|---|---|
| TD-1200 | P1 | v3 CI lacks `AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET` (DevOps → Vault `bo-ci/data/agentos-api`) |
| TD-1201 | P1 | golden runner cannot log in on CI (ROPC off) — add a BFF transport |
| TD-1202 | P1 | **B decision**: home tenant for v2 workforce rows + keep/drop `TENANT_MERGE frt→ho` |
| TD-1203 | P2 | R-25 coverage per selected group refuses `--group identity` alone (agents feeds two groups) |
| TD-1204 | P2 | runbook: never run reembed/verify inside a serving pod |
| TD-1205 | P2 | v2 data: Long Châu document id 30 without audience (79 FAQs) — KB admin assigns it |
| TD-1202 | — | Done-partial: B's rule implemented, identity migrated; rest → TD-1206 |
| TD-1203 | — | Done (coverage per whole plan) |
| TD-1206 | P1 | **B decision**: v2 workflows via `v2_import` or one shared converter; 7 version collisions |
| TD-1207 | P1 | `tenant_id = ''` writers + roster `OR tenant_id=''` (fail-open) |
| TD-1208 | P1 | `org_seed.HO_TENANT = "ho"` — 8 org units under a tenant that must not exist |
| TD-1209 | P2 | dry run does not see v3 UNIQUE indexes the plan does not declare |
| TD-1210 | P2 | boot worker seed overwrites ETL-written worker columns on restart |

## Cutover runbook for B / DevOps (T-25)

1. **Pre-reqs:** DevOps puts the `agentos-admin` secret in Vault (TD-1200) so the delta runs through
   `scripts/etl/run_etl.py` unchanged; KB admin fixes TD-1205; B decides TD-1206 before any
   workflows/recordings/runs pass. Identity delta: `run_etl.py --incremental --group identity`.
2. **Announce** the window to FPTShop and Long Châu (KB owners + people who answer `kb_unanswered`).
3. **v2 KB read-only** (DevOps/B): stop KB uploads/edits/approvals on v2 CI. Chat may keep running —
   new conversations after this point stay in v2.
4. **Final delta** (operator machine or a dedicated Job, never a serving pod):
   `python scripts/etl/run_etl.py --incremental --group knowledge --retire-missing` → exit 0;
   then `python -m services.runtime.knowledge.reembed --check` (if it flags a table:
   `reembed --table <t>`, check again) → `python scripts/etl/verify_kb_migration.py` → 69/69.
5. **Spot-check** as one FPTShop and one Long Châu user on `https://ci-agentos.frt.vn` (3 questions each,
   answered with citations), sign the write report + RAI checklist (L3, A = KhoiPD).
6. **Switch users** to `https://ci-agentos.frt.vn` (same accounts — shared realm `ain-dev`); point any
   v2 links/bookmarks there.
7. **Keep v2 read-only for 14 days** for history lookups (conversations older than the 90-day window,
   shifts older than 90 days, `kb_ingest_job` history stay in v2 only).
8. **Retire v2** (B + DevOps): after day 14, scale v2 CI to zero, keep its DB/S3 snapshot per retention,
   then decommission. Not done by this task.
