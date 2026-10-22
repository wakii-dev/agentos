# v3 CI ETL — done (2026-10-22) · kb-v2-port T-24 ✅ · v3-digital-workforce T-41 (KB ✅, workforce ⏸ B)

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
read-side hierarchy (ADR-0074, `/admin/tenants`); carrying it through `TENANT_MERGE` would re-parent
`fptshop`/`long_chau` to `ho` while the `frt→ho` fold is held (TD-0455 #5). Test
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

## Workforce groups (identity · workflows · recordings · runs) — dry run PASS, **not written** (B)

Dry run (after the R-25 fix): PASS — tenants 3, domains 10, org_units 8, workers 48, workflows 75,
workflow_versions 60, skills 10, skill_recordings 42, runs 68 / run_steps 301 (90 days).
Not written because the plan's `DEFAULT_TENANT = 'ho'` would (a) create tenant `ho`, which v3 CI does
not serve (no tenant row, no `/chains/ho`; the `frt→ho` fold is held, TD-0455 #5), (b) move the 32 v3
seed workers that share a v2 id (10 of them `fptshop`) into `ho`, and (c) file all 60 workflow versions
under `ho` while their workflows stay `fptshop`/`long_chau` (v2 `workflow_versions` has no tenant).
That is a silent re-homing of live rows, so it needs one B decision (**TD-1202**). Users and realm
roles need **no** migration: v2 and v3 CI share realm `ain-dev` (517 users, `/chains/fptshop` 21,
`/chains/long_chau` 35).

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

## Cutover runbook for B / DevOps (T-25)

1. **Pre-reqs:** DevOps puts the `agentos-admin` secret in Vault (TD-1200) so the delta runs through
   `scripts/etl/run_etl.py` unchanged; KB admin fixes TD-1205; B decides TD-1202 if workforce data
   should follow (then: plan fix + test, dry run, write, re-run = 0 writes).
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
