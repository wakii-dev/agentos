# kb-faq-admin-restore — Senior review, pass 1 (2026-10-22)

> Reviewer: senior architect, run as a sub-agent (rules §8.2–8.8). Scope: `git diff origin/ci...HEAD`
> (95a11b5, 304ebeb, 7ba1d57), plus the uncommitted ready/T-15 files (`scripts/kb-uat-ready.sh`,
> `ai/eval/kb_uat_ready.py`, `test_kb_uat_ready.py`, `docs/_handoff/kb-v2-v3-diff-data.md`).
> Spec: `docs/specs/kb-faq-admin-restore.html`.
> Files I did not edit, because other agents are working in them: `kb_settings_store.py`, `kb_faq_golden_run.py`,
> `test_kb_faq_golden_score.py`, the spec HTML, `TECHDEBT.md`, `tracker.md`.
> I did not touch kind or CI. I did not commit and did not stash.

## Verdict

**0 open P0–P1.** I found and patched one P1 and one P2, and fixed one P3. Each fix has a test that goes red when
the fix is reverted. T-11, T-14 and T-16 are still pending, as planned. They are not gaps, but the spec is not 100% ✅
yet, so it is **not ready to ship** until those three are done.

## Scope

| R / T | Code | Wired | Tested | Status |
|---|---|---|---|---|
| R-1 / T-1, T-2 golden FAQ (build/run/score/report, thresholds) | ✅ | ✅ runner via ingress | ✅ build + score | ✅. The 20-doc measurement is T-11 (pending) |
| R-2 context (`faq_gen_context`) | ✅ | ✅ `_llm_section` + gate share one builder | ✅ | ✅ |
| R-3 gate `answer_heading_only` / `question_missing_qualifier` | ✅ | ✅ `verify_proposal` in `_gate_one_faq` | ✅ red-when-reverted | ✅. The revise retry now uses the same check (F-2) |
| R-4 hold near-duplicates in the same document | ✅ | ✅ `publish_derived` | ✅ | ✅ after F-1 (the hold now survives a re-derive) |
| R-5 variants as data (settings + gateway per-call `extra_body` / `max_tokens`) | ✅ | ✅ | ✅ | Code ✅. Choosing the variant is T-11 ⬜ |
| R-6 regen (`faq_regen` + CLI → `KbDeriveKnowledgeWorkflow`) | ✅ | ✅ | ✅ | Code ✅. Running it on kind is T-14 ⬜ |
| R-7 URL stub → `incomplete`/job `failed` + max_tokens metric | ✅ | ✅ | ✅ | ✅ |
| R-8 OCR (value_map_check, status reconcile, repair CLI) | ✅ | ✅ | ✅ | ✅ (already applied on CI per T-15) |
| R-9 `sod_mode=no_self_edit` (migration, chain, API, OpenAPI, FE select) | ✅ | ✅ | ✅ | ✅ |
| R-10 menu at position 3 | ✅ | ✅ | ✅ vitest + UAT-10.1 | ✅ |
| R-11 UAT pack + `kb-uat` lane | ✅ | ✅ e2e-local | 15/15 on kind (stage 3) | ✅ |
| R-12 `kb-uat-ready.sh` | ✅ | ✅ | ✅ `test_kb_uat_ready` | Code ✅. The CI run is T-15 🔄 |
| R-13 BFF username trim | ✅ | ✅ | ✅ | ✅ |
| R-14 doc corrections | `kb-v2-v3-diff-data.md` ✅ | — | — | TECHDEBT/tracker are in the T-16 ⬜ batch |
| R-15 "compared with v2" rows | spec | — | — | ✅ in the spec |

## Findings

| # | Sev | file:line | Description | Action |
|---|---|---|---|---|
| F-1 | **P1** | `knowledge/faq_derived.py` `hold_batch_duplicates` | **The R-4 hold did not survive the next derivation of the same document.** This covers re-ingest, OCR approval and `faq_regen`'s own re-derive. On a re-derive, the kept FAQ comes back unchanged and goes into `duplicate_faq_ids`, so it is outside the batch. The held twin (`candidate`, `approval_stage_id` NULL) is not `is_pending`, so `_publish_faq` rewrites it into the chain's entry state, which means it is inside the batch. The batch was compared only with itself (`len(ids) < 2 ⇒ []`), so the twin was **released into the approval chain**. A tenant with no chain gets it as `published`, i.e. served at T1. Reproduced on PG: after the second `publish_derived`, row 2 went to `candidate`/stage 1. | **Fixed at the generic tier.** The batch is now compared with the document's other live FAQs, used as *anchors* that are always kept (`_ANCHORS_SQL`; rows that are already held are excluded). `select_batch_holds(rows, pairs, tau, anchors=())` is the single policy. `faq_regen._duplicate_selections` now reuses it with the human-owned rows as anchors (DRY; its separate copy of the logic is removed). Test: `test_a_re_derive_never_releases_a_held_near_duplicate` (red before the fix). |
| F-2 | P2 | `knowledge/faq_revise.py` `revise_proposal` · `faq_publish.py:316` | R-3 added `answer_heading_only` / `question_missing_qualifier` to `REVISABLE_REASONS`, but the R-12 loop still judged a retry with `verify_spans` alone. A retry that copies the heading again is verbatim, so it was metered `accepted`, the second round was never used, and the outer gate then rejected the FAQ. The result was a misleading metric and lost recall. | Added an optional `verify=` callable (keyword-only, default = the old span check). `_gate_one_faq` passes `gate.verify_proposal`, the same check it runs itself. `faq_publish.py` stays at exactly 500 LOC. Test: `test_the_revise_retry_is_judged_by_the_full_gate_not_the_span_check_alone` (red when `verify` is ignored). |
| F-3 | P3 | `ui-v2/src/lib/kbFaqLabels.ts` | `kb_gate_log.reason_code = 'etl_ocr_status_repair'` (written by `repair_ocr_status`, already on CI for 14 rows) had no VN label, so the "Nhật ký cổng" tab showed the raw code. | Label added. A vitest pins all three new reason codes (`kbLabels.test.ts`). |
| F-4 | P3 | `ai/eval/kb_faq_golden_metrics.py:111,123` | The golden's `qualifier_context` / `missing_qualifiers` get no `scopes`, so the `scope` category (business units) is measured only by the gate, not by the golden. Offline there are no tenant scopes, so this is a small, documented divergence. | Not fixed. Proposed TD below. |
| F-5 | P3 | `faq_gate.verify_proposal` / `_qualifier_scopes` / `faq_gate_text._min_words_setting` | For every proposal (and every revise round) the gate runs `list_visible_scopes` (1 query), reads a `kb_settings` value (1 query) and rebuilds `document_text` (O(sections)). Per document that is O(N·sections), which is fine at today's sizes. | Not fixed. Proposed TD (cache per `publish_derived` call). |
| F-6 | P3 | `knowledge/faq_regen.py` `select` | `faq_store.list_faq(..., limit=500)`: a document with more than 500 FAQs would be cut off silently. No document comes near that today (the maximum per document is far lower). | Not fixed. Proposed TD (page through, or raise on truncation). |
| F-7 | P3 | `scripts/kb-uat-ready.sh` check 4 | The read-only `kb-admin` subset depends on the `kb-auth` setup, which logs in `finance.lead` / `finance.auditor` / `admin.platform`. If those accounts do not exist on the CI realm, check 4 FAILs. That fails safe, but needs `E2E_*_USER` overrides or the HR accounts. Separately, a crash in a Python helper shows as `FAIL` rather than `NOT_CHECKABLE` (also fail-safe). | Note for T-15: the operator sets `E2E_LEAD_USER` etc. Not a code change. |

### §8.2-5 must-answer questions

- **(a) Symptom patch or a growing special case?** No. F-1 is fixed in the one R-4 policy function, and both callers (publish and regen) now share it. The gate's vocabulary is data (`faq_qualifier.fixture.json` + scope needles). The URL stub markers are a data tuple. No per-document `if`.
- **(b) Drift (anything not traceable to the spec)?** No. Every changed file maps to an R-x/T-x. My patches touch R-3/R-4/R-6/R-8 only.
- **(c) Unconfirmed symbols?** All grep-confirmed:
  - `_EXTRA_BODY_RESERVED` and `LLMService._invoke_openai_compat(tier_cfg=…)` (keyword signature).
  - `ToolCallOutcome.usage['output_tokens']` (openai_compat maps `completion_tokens`).
  - `job_status_for(incomplete) = failed` matches `negative_refused_statuses: [failed]`.
  - `_DOC_SQL` carries `scope_ids`.
  - `EtlConfigError` and `assert_distinct_endpoints` exist.
  - Lane test titles W4-W1/W2/W3/D1 exist in `kb-admin-wave-4.spec.ts`.
- **(d) Template and canonical path?** Yes:
  - Model calls go through `gateway.call_tool` + `LLMService` (per-call subclass; shared tier config never mutated).
  - Settings go through `kb_settings_store` + the `/admin/kb-settings` audit.
  - SoD is data in `kb_approval_stage`, audited via `stage_written`.
  - Regen uses the same workflow/id/queue as the OCR approval (`routes_kb_ocr`).
  - ETL work goes through `plan` + `reconcile`.
- **Temporal sandbox:** no new module-level prometheus import.
  - `faq_gen` imports `metrics_extra` inside the function (activity thread).
  - `worker.py` imports it in `_start_metrics_endpoint`, outside any workflow.
  - `kb_derive_workflow` still imports only temporalio + stdlib.
  - The existing module-level import `faq_revise → metrics_extra` is on `origin/ci` already and is not imported from a workflow module.
- **Tenancy / SQL:**
  - Every new SQL statement is parameterised and tenant-filtered (`_BATCH_*`, `_ANCHORS_SQL`, `HUMAN_DECISION_SQL`, `_DOCS_SQL`).
  - Cross-tenant selection happens only in the operator CLIs (`faq_regen_cli`, `repair_ocr_status`), on the canonical pooled connection, which is the same pattern as `kb_reingest`.
  - Identifiers interpolated into ETL SQL come from the plan through `quote()`.
- **Auth default-deny:** there are no new routes. `sod_mode` validation stays in `_kb_approval_db` against `chain.SOD_MODES`.
- **LLM safety:**
  - A reserved key in a per-call `extra_body` raises.
  - `reasoning_effort` is not a reserved key.
  - There is no provider switch: Anthropic ignores `extra_body`, and there is no external fallback.
  - The gate still verifies spans against `section_text` only, so context is never used as evidence.

## Tech freshness

| Dependency | Pinned | Latest (`npm view`/Context7, 2026-10-22) | Status |
|---|---|---|---|
| @playwright/test | 1.60.0 (resolves; installed 1.60.0) | 1.64.1 | OK. The setup project + `dependencies` + per-role `storageState` pattern matches Context7 `/microsoft/playwright` auth docs. Upgrading is out of scope. |
| fastify (BFF, no API change) | 5.12.7 | 5.12.7 | Latest |
| vLLM `reasoning_effort` | — | per spec §Design-9 (Context7 checked by the stage-1 agent) | API OK. The server version on the H100 is still `unverified` |
| psycopg / FastAPI / TanStack / react-router | lockfile | — | No new API or library. `unverified` (no change needed) |

No new libraries in the diff.

## Boundaries (read on both sides, field by field)

| Contract | Side A | Side B | Result |
|---|---|---|---|
| Gate reason ↔ journal ↔ FE | `faq_gate.REASON_ANSWER_HEADING_ONLY`/`…MISSING_QUALIFIER`; `repair_ocr_status.REASON_CODE`; `faq_derived`/`faq_regen` write `duplicate` + `superseded` | `kb_gate_log.reason_code` (TEXT) → `GateLogTab` `gateReasonLabel` / `gateDecisionLabel` (`kbFaqLabels.ts`) | ✅ after F-3. All codes are labelled, and `superseded`/`restored` decisions are labelled. Unknown codes still show raw (by design). |
| `sod_mode` | `kb_sod_self_edit.SOD_MODES` = CHECK `kb_approval_stage_sod_mode_chk` (off/no_prev_actor/no_self_edit); wave3 adds its 2-value CHECK only IF NOT EXISTS and never narrows it | `_kb_approval_db` validates against `chain.SOD_MODES` and returns `sod_modes`; OpenAPI `KbApprovalSodMode` enum (3); generated py/ts; `kbApprovalTypes.KbApprovalSodMode`; `StageSodSelect` options from `sod_modes`, labels for all 3 | ✅ Names and types match. `max_length 20` ≥ `no_self_edit` (12). `contracts-check` OK. |
| KB settings keys ↔ panel | 5 `kb.faq.*` `SettingDef`s (enum choices A/B, none/low/medium; int bounds; bool), group `ingest`, `env_key=""` → `env_source("")` = `default` | `KbSettingsPanel.COPY` has all 5 keys; `KbSettingRow` renders `kind: enum` from `choices` | ✅ |
| Gateway override ↔ LLMService ↔ vLLM | `derive_options().extra_body={"reasoning_effort":…}`, `max_tokens=kb.faq.max_tokens` → `call_tool(extra_body, max_tokens)` | `with_extra_body` subclass merges over `tier_cfg["extra_body"]` → `invoke_openai_compat(extra_body=…)` (`**extra_body`, gateway keys win); `complete_with_tool(max_tokens)` also on the TD-0310 recover path | ✅ A reserved clash raises. Usage `completion_tokens → output_tokens` drives the max_tokens metric. |
| `scores.json` ↔ release step | `kb_faq_golden_score.overall` keys: `v2_coverage`, `heading_only_rate`, `self_contained_rate`, `intra_doc_duplicate_rate`, `grounded_rate`, `negative_rejected` (float 1.0/0.0), `max_tokens_hits` | `kb_release_check_faq.grade` → the scorer's own `gate_rows` over shipped `thresholds.yaml: kb_faq_golden.gates` (`*_min`/`*_max`) | ✅ Same function on both sides. A missing metric is NOT_CHECKABLE and therefore FAIL. A bool would read as NOT_CHECKABLE, but `negative_rejected` is a float. |
| Negative doc ↔ ingest | golden `negative_refused_statuses: [failed]` on `job_status` or `document_status` | `doc_quality` stub → doc `incomplete` / `incomplete_empty_text`; `job_status_for(incomplete) = failed` | ✅ |
| Regen ↔ `is_protected` ↔ derive workflow | `faq_regen_cli` starts `KbDeriveKnowledgeWorkflow` with `{tenant_id, document_id, actor}`, id `kb-derive-<t>-<d>`, `TASK_QUEUE`, `build_data_converter` | Same shape as `routes_kb_ocr` / `app._get_temporal_client`. `faq_publish._gate_one_faq` asks `faq_regen.is_protected(existing)` (`find_existing` rows carry origin/status/edited_by/published_by) | ✅ The F-1 fix keeps R-4 holds across that re-derive. |

## Patches (files changed by this pass)

- `services/runtime/knowledge/faq_derived.py`:
  - `_ANCHORS_SQL`, `_LIVE`;
  - `select_batch_holds(..., anchors=())`;
  - `hold_batch_duplicates` compares the batch with the anchors (F-1).
- `services/runtime/knowledge/faq_regen.py`: `_duplicate_selections` reuses `select_batch_holds` with the protected rows as anchors (F-1, DRY, −20 LOC).
- `services/runtime/knowledge/faq_revise.py`: `revise_proposal(..., *, verify=None)` (F-2).
- `services/runtime/knowledge/faq_publish.py`: passes `verify=verify_proposal` (F-2). Still 500/500 LOC.
- `services/tests/test_kb_faq_gate_wiring.py`: 2 new red-when-reverted tests (F-1, F-2).
- `services/ui-v2/src/lib/kbFaqLabels.ts`: `etl_ocr_status_repair` label (F-3).
- `services/ui-v2/src/lib/kbLabels.test.ts`: label pin for the 3 new reason codes (F-3).

Proof of red-when-reverted:
- F-1: the new test failed on the unpatched code (`assert [] == [1]` first, then row 2 re-entered stage 1).
- F-2: with `verify` disabled by sed: `1 failed, 3 passed`. The file was then restored and the run went back to 4 passed.

## Test results (real output, this pass, after the patches)

- `pytest -n 0 services/tests/test_kb_faq*.py`: **452 passed** (PG 5434).
- `pytest -n 0 test_kb_approval* test_kb_release_check* test_etl_v2* test_kb_doc_quality* test_kb_settings* test_kb_uat_ready test_ai_gateway test_kb_ocr* test_kb_reingest_no_scope`: **469 passed, 1 failed**. The failure is `test_kb_approval_chain_category.py::test_the_stage_admin_surface_is_gated_by_kb_admin`, which is already red on origin/ci (TD-1313, Reviewer Log Pass 1). No new red.
- `ruff check` on every changed `.py`: All checks passed.
- `ui-v2`:
  - `npm run check:fe`: exit 0.
  - `npx vitest run`: **111 files / 1061 passed**.
- `bff npm run check`: **14 files / 261 passed**.
- `make contracts-check`: "OK — contracts and generated clients are in sync" (nothing in `contracts/` changed by this pass, so the real index was not touched).
- `bash -n` + `shellcheck -S warning scripts/kb-uat-ready.sh`: clean.
- `scripts/secret-scan.sh` on the 7 files I touched: **BLOCK=0 WARN=0 INFO=0, CLEAN**.
- LOC: every changed hand-written file is within budget (`faq_publish.py` 500/500, `faq_derived.py` 466, `faq_regen.py` 295).

## Proposed TD (orchestrator assigns ids)

| Sev | Area | Description | Proposed fix |
|---|---|---|---|
| P3 | eval | The FAQ golden's self-contained metric ignores business-unit (`scope`) qualifiers. The gate checks them, but offline scoring has no tenant scopes (F-4). | Snapshot the eval tenant's visible scopes into `variant.json` and pass them to `missing_qualifiers`. |
| P3 | worker | `verify_proposal` re-reads visible scopes, the `answer_min_words` setting and the joined document text once per proposal and once per revise round (F-5). | Resolve them once per `publish_derived` call (a per-call memo passed down). |
| P3 | worker | `faq_regen.select` reads at most 500 FAQs per document, and a cut-off would be silent (F-6). | Page through `list_faq`, or raise when the limit is reached. |
| P3 | worker | A held R-4 twin that is re-proposed gets a new revision and a new `superseded` journal line on every re-derive (now held again correctly, but noisy). | Treat parked rows like `is_pending` in the "unchanged" shortcut of `_gate_one_faq` (needs LOC room in `faq_publish.py`, which is at 500). |
| P3 | ops | `kb-uat-ready.sh` check 4 depends on the `kb-auth` accounts (`finance.*`, `admin.platform`) existing on the target realm (F-7). | Document `E2E_*_USER` overrides for CI in the script help, or switch the subset to the HR setup. |

## Still pending (not gaps)

- T-11: the variant matrix on the H100 through the ingress.
- T-14: regen on kind, then measure the golden again.
- T-15: mirror the chosen variant to CI, run golden chat on CI, run `kb-uat-ready.sh --target ci`.
- T-16: docs/tracker/TECHDEBT, full E2E, final review, scan.
