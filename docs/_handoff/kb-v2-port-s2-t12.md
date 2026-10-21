# kb-v2-port S2 · T-12 — FAQ lifecycle + approval chain as data

> Spec `docs/specs/kb-v2-port.html` T-12 (R-11, R-12) · v2 `frt-aix-bo` @ `a51e47ba` · 2026-10-21 · not committed, not deployed.
> Harness components: Governance (approval chain = data per category, RBAC consistency, SoD), Validation (FAQ gate / grounding / unservable invariant), Context (FAQ evidence T1, variants), AgentOS (gauges + `audit_events`).

## Method
Same as T-7: v2 files copied verbatim, then `scripts/codemod/apply_naming_map.py` (16 brand + 4 env renames). Every v3 copy of a shared file (`_kb_faq_db`, `routes_kb_faq`, `fact_store`, `faq_clean/gate/promote/publish`) had only the init codemod (checked with `git log`), so v2 replaces it with no loss. `faq_lifecycle` / `faq_store` replace T-7's partial port with the full v2 file (T-7's `sync/restore_for_document` and `log_gate(approval_stage_id, actor_role)` are identical in v2). `supersede.py` / `supersede_cascade.py` were already byte-identical to v2 and were not touched.

## Files (owned)
- **New (v2):** `knowledge/{approval_chain,approval_consistency,faq_actions,faq_approval,faq_aspects,faq_conflict_store,faq_delete,faq_derived,faq_rebind,faq_revise,faq_tone_unflag,faq_unservable}.py` · `ai/kb_faq_{evidence,gate,grounding,paraphrase,sql}.py` · `api/{_kb_approval_db,_kb_faq_http,_kb_faq_list,routes_kb_approval}.py`.
- **v2 delta:** `knowledge/{fact_store,faq_clean,faq_gate,faq_gen,faq_lifecycle,faq_promote,faq_publish,faq_store}.py` · `api/{_kb_faq_db,routes_kb_faq}.py`.
- **v3 edits on top of v2:**
  - `faq_gen`: v3 TD-0287 kept (`DERIVE_EMPTY_SECTIONS` on a zero-proposal section). 499 LOC.
  - `approval_consistency`, `faq_revise`, `faq_unservable`: the 4 inline gauges/counters are imported from `knowledge.metrics_extra` (T-3 owns them; v2 inline copies raised `Duplicated timeseries`).
  - `faq_tone_unflag` CLI: `psycopg.connect` replaced with `db_pool.pooled_connection` (guardrail "DB via db_pool").
  - `_kb_faq_http.stage_written`: every approval-stage create/patch writes `audit_events` (`event_type="kb.approval_stage.write"`, actor, tenant, stage fields) after the commit and before the R-12 check. This is the v3 admin-write trail, as `routes_rbac` does. FAQ verdicts stay journalled in `kb_gate_log` (actor + `actor_role` + `approval_stage_id`), which is how v3 `routes_kb_faq` already audited.

## Wiring outside the owned list (additive, disclosed)
| File | Change | Why |
|---|---|---|
| `knowledge/reembed.py` (T-8) | `VectorTable.context_col` property + v2 `rechunk()` (delegates to `kb_reingest`, which calls `faq_rebind`) + `--rechunk/--apply/--tenant/--limit` inside the existing connection | 4 of the 14 gate tests (`test_kb_chunk_article`) call `reembed.rechunk`; T-8 had dropped it. 406 LOC. |
| `api/permissions.py` | `_KB_HR_GROUP` + `_KB_AUTHORING_GROUP`; `kb.admin` and `kb.faq.edit` default to it | AD-S0-1 / R-12: the code default must match the converge row, otherwise HR stages are unactionable on a fresh DB. Done here rather than in T-16 because R-12 tests need it now. |
| `tests/test_rbac_matrix.py` | expected defaults for those 2 keys | follows the line above |
| `api/routes_rbac.py` | `_warn_if_approval_chain_broken` after a watched RBAC write: 422 `VALIDATION_ERROR`, `applied: true` + `warnings` (v2 call site 2) | R-12 |
| `api/_app_bootstrap.py` | `run_kb_governance_checks(store)` called from `seed_registries`: `faq_unservable.startup_check` + `approval_consistency.startup_check`, non-fatal | R-11 / R-12 boot call site |

## API for T-15 / T-17
Paths have no `/api` prefix. Everything is mounted through `routes_kb_faq.router`, which includes `routes_kb_approval` and T-14's `routes_kb_feedback`. READ = `kb.admin`. EDIT = `kb.faq.edit` through `require_faq_edit` (the same `authz_evaluator`; a denial is 403 `{error:"FORBIDDEN_FAQ_EDIT", required_permission, message_vi}`). A validation error is 422 `{error:"VALIDATION_ERROR", detail, message_vi}`.

| Method · path | Perm | Body / query | Response |
|---|---|---|---|
| GET `/kb/faq` | READ | `status, origin, needs_review, document_id, category_id, q` (text or bare id), `needs_dup_review, limit` | `{faq:[row+allowed_actions], retract_threshold, retract_window_days, statuses, actions}`; unknown status ⇒ 422 |
| GET `/kb/faq/{id}` · `/kb/faq/{id}/revisions?limit` | READ | — | row (+`source_section_label`) · `{revisions:[…]}` |
| POST `/kb/faq` | EDIT | `FaqCreateBody{question, answer, source_document_id, section_id?, paraphrases[≤10], source_unanswered_id?}` | row (enters the chain) |
| PATCH `/kb/faq/{id}` | EDIT | `FaqPatchBody{question?, answer?, paraphrases?, effective_from?, effective_to?}` | row (`origin='manual'`) |
| POST `/kb/faq/{id}/request-changes` | EDIT | `{note}` | row |
| POST `/kb/faq/{id}/paraphrase-suggestions` | EDIT | — | `{faq_id, suggestions:[…], model}` (saves nothing) |
| POST `/kb/faq/{id}/retract` · `/restore` · `/acknowledge` | EDIT | retract `{reason}` | row |
| GET `/kb/facts` · `/kb/gate-log` · `/kb/conflicts` | READ | `status, document_id` · `decision` · `include_resolved` (+`limit`) | `{facts}` · `{entries}` · `{conflicts}` |
| POST `/kb/conflicts/{id}/resolve` | READ | — | `{ok, conflict_id, status:"resolved"}` |
| GET `/kb/approval/stages?include_archived` | READ | — | `{stages, total, warnings, granularities, statuses, sod_modes}` |
| POST `/kb/approval/stages` | `kb.admin` | `StageBody{stage_key, label, role, category="", granularity="per_question", can_edit=false, ord=10, sod_mode="off", status="active"}` | stage row; **422 + applied** if a step becomes unactionable; audited |
| PATCH `/kb/approval/stages/{id}` | `kb.admin` | `StagePatch` (same fields, all optional; `status:"archived"` = soft delete, no DELETE) | row · 404 · 409 `STAGE_IS_SHARED`; audited |
| GET `/kb/approval/chain?category=` | READ | — | `{stages:[…+pending_total, can_act, can_edit_here, is_final], final_stage_key, granularities, category_slug, ambiguous:[…], warnings}` |
| GET `/kb/approval/queue?stage=&category=&document_id=&limit=` | READ | — | `{stage:{…, can_act, can_edit_here, is_final}, faq, total}` · 404 `STAGE_NOT_FOUND` |
| POST `/kb/approval/faq/{id}/submit` · `/approve` · `/reject` | EDIT + stage role | approve `{note}` · reject `{reason}` (required) | row · 403 `FORBIDDEN_SOD` · 409 `WRONG_GRANULARITY` |
| POST `/kb/approval/documents/{id}/approve` | EDIT + stage role | `{stage, note}` | per-document release |
| PUT `/admin/rbac-permissions/{key}` (existing) | — | — | now 422 `{code:"VALIDATION_ERROR", applied:true, permission, warnings}` when `kb.faq.edit`/`kb.admin` leaves a stage unactionable |

## Tests (PG 5434, `-n 0`)
- **Gate:** `test_kb_chunk_article`, `test_kb_doc_quality`, `test_kb_reingest_no_scope`: **50 passed** (all 14 S1 reds are green).
- **Ported (18 v2 files):** `test_kb_{approval_chain_category,approval_consistency,faq_approval,faq_aspects,faq_delete,faq_derived,faq_evidence,faq_lifecycle_invariant,faq_list,faq_near_dup,faq_paraphrase_near_exact,faq_rebind_by_span,faq_variants,faq_workflow,tone_observe_only}`, plus the v2 delta of `test_faq_clean`, `test_kb_faq_gate`, `test_kb_faq_routes`. **New:** `test_kb_governance_boot_wiring` (3) and `test_a_chain_write_is_audited_like_every_v3_admin_write`.
- Owned suites + `test_rbac_matrix`, `test_kb_ocr_supersede`, `test_kb_supersede_dates`, `test_kb_reembed`, `test_kb_silent_zero_metrics`: **634 passed, 1 failed**. The failure is deferred, `test_kb_faq_derived::test_tau_is_not_in_the_release_gate_thresholds_file`, which reads `ai/eval/thresholds.yaml`. That file is created by T-18 in S3.
- **Test adaptations (no assertion loosened):**
  - `test_kb_approval_chain_category`: v2's 3 "rewind R-13 columns, then lift" migration tests are not ported. T-2 creates `kb_approval_stage` in its final shape, so no v3 DB can be in that state. The final shape is pinned by `test_kb_v2_port_schema`.
  - `test_kb_faq_derived`: the comment pin reads `kb-harness-hardening R-11` instead of `kb-harness-wave-4 T-9`, because T-3 reworded the constant comment. The 0.9372 / TD-0580 / OQ-25 / `thresholds.yaml` pins are unchanged.
- **Red when reverted (checked):** `faq_rebind` removed ⇒ 10 red · `rechunk` removed ⇒ 3 · permissions widening reverted ⇒ 9 · RBAC-write hook off ⇒ 1 · boot call off ⇒ 1 · stage audit off ⇒ 1.
- **Regression:** `pytest services/tests -k "kb or knowledge or faq or approval or rbac or perm or supersede or reembed or bootstrap"` gave **4690 passed, 19 failed, 9 skipped** (shared worktree, while T-11/T-13/T-14 were still editing).
  - 2 were mine (`test_kb_pack_seed`). They are fixed by AD-S2-1 below.
  - 17 come from modules this task does not own:
    - `test_kb_display` ×6: T-11 (`kb_display` / `kb_golden_dialog`).
    - `test_kb_number_grounding` ×6: T-11 / T-18 (`kb_golden_score.figure_check`, `tool_grounded`).
    - `test_kb_scope_resolver` ×4: T-13 (`kb_clarify`'s extra "Không phải mấy trường hợp trên" option and the label).
    - the thresholds file: T-18.

## Gates
- ruff: clean on every touched file.
- `scripts/lint-guardrails.sh`: PASSED WITH WARNINGS, none of them in a touched file. The 2 `psycopg.connect` BLOCKs (in `faq_tone_unflag` and the `reembed` rechunk path) were fixed.
- Size: every production file ≤ 500. `faq_store`/`faq_publish` are at 500 and `faq_gen`/`faq_lifecycle` at 499, so the next change to them must split first.

## AD-S2-1 — the pack seeder walks the approval chain
- **Files (T-12 owns them for this change):**
  - `services/runtime/knowledge/approval_seed.py` (**new**): `release_through_chain(conn, tenant, document_id, faq_ids, *, actor)` and `seed_actor()`.
  - `services/runtime/knowledge/kb_pack.py`: `_publish_curated_faq` commits the gated `candidate` rows, then calls `release_through_chain`. 500 LOC; I trimmed docstrings to stay at budget.
  - `services/tests/test_kb_pack_seed_chain.py` (**new**, 4 tests).
- **How the release works:**
  - Each pending FAQ goes through `faq_approval.approve` (per_question stages) or `faq_approval.approve_document` (per_document stages), stage by stage. This is the same engine the HTTP routes use.
  - The approver is `actor="seed:<actor>"` (`seed:seed_kb_pack`), acting as the stage's role. Every step is in `kb_gate_log` with stage, `actor_role` and decision; the last decision is `published`.
  - There is no bypass flag and no direct status write.
- **Fail-loud:** a stage the seed cannot pass (SoD `no_prev_actor`, role refusal, a chain that does not converge) raises `ChainRoleError` / `SeedReleaseError`. The rows stay `candidate` (committed), so a human can resolve them.
- **Tests:** `test_kb_pack_seed` 19 + `test_kb_pack_seed_chain` 4 = **23 passed**.
- **Red when reverted:** replacing the walk with a direct `update_faq(status='published')` turns 3 tests red, including `test_published_is_written_only_by_the_approval_engine` and the per-stage journal test. Removing the walk turns the 2 `test_kb_pack_seed` T1 tests red.

## Debt / notes for the orchestrator
- **RESOLVED, AD-S2-1 (orchestrator): demo KB pack vs. R-12.** v2 `faq_publish` sends every gate-passed FAQ into the first stage of the chain as `candidate`. The v3 golden-2 pack therefore left its 2 FAQ unpublished. The fix is option (a); see the AD-S2-1 section below.
- P2: `faq_store`, `faq_publish`, `faq_gen` and `faq_lifecycle` sit at the 500-LOC budget, as in v2. Split them in T-22.
- P3: `test_kb_faq_derived` thresholds pin waits on T-18 `ai/eval/thresholds.yaml`.
- T-16: `permissions._KB_AUTHORING_GROUP` is now the code default (AD-S0-1 is closed in code). The `/admin/rbac` UI shows HR roles for `kb.admin` / `kb.faq.edit`.
- T-17: the approval-stages tab must render the 422 `applied:true` + `warnings` body as "saved, but…", not as a failure (the same holds for the RBAC matrix screen).
