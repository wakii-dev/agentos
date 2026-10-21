# kb-v2-port — S5 · T-22 senior review + self-patch (2026-10-21)

> Spec `docs/specs/kb-v2-port.html`. Branch `feat/v3-kb-v2-port` (worktree `tmp/wt-kb`). Diff base `origin/fix/v3-local-llm-h100..HEAD`.
> **Not committed. Not deployed. No kubectl writes.** The spec, the tracker and TECHDEBT were not touched; they belong to the orchestrator.
> Method: two read-only reviewers ran in parallel (security/correctness and boundary/scope), one sub-agent split `hybrid.py`, and the reviewer patched everything else here. Every finding was re-read in code before it was patched or listed.

## Verdict

- **P0:** none.
- **P1:**
  - 6 were patched and each has a test that goes red when the fix is reverted.
  - 3 remain. None can be fixed inside T-22: two need a decision from B and one needs its own task (see "Open P1").
- **P2/P3:** cheap in-scope ones were patched; the rest are ledger candidates below.

## Findings and fixes

| Sev | Where | Finding | Fix | Test (red when reverted: ✔ checked) |
|---|---|---|---|---|
| P1 | 14 × `services/api/routes_kb_*.py` (TD-0710) | KB JSON bodies echoed `tenant_id`, against R-21. Affected: facts, approval stages + warnings, scopes, categories, quarantined tables, shorthand, sources + sync runs. | One shaping point: new `services/api/_kb_response.py::KbJSONResponse`, set as `default_response_class` on every KB router. It removes `tenant_id` at any depth and projects `shared = tenant_id in (None, "")`. YAML: the 9 `Kb*` schemas now declare `shared: boolean` instead of `tenant_id`; `make contracts-gen` was run. FE types and the 4 consumers now read `shared`. | `test_kb_response_projection.py` (7) ✔. Route pin, YAML pin and HTTP checks are red when the class is removed from the parent router or from `render`. |
| P1 | `_kb_faq_db.update_manual` / `_assert_cleared_chain` (TD-0710) | PATCH, restore and acknowledge judged the row against the tolerant, tenant-wide floor chain, not the row's own category chain (`load_chain(conn, tenant)`). Two effects: (1) an HR operator could edit finance content waiting at a finance step; (2) when the tenant has no floor chain, restore published a pending row and skipped the chain. | New public `faq_approval.chain_for_row` (the strict resolver that the verdicts already use); every door now uses it. | `test_kb_faq_lifecycle_doors.py`: edit → 403 `required_role=finance.operator` ✔; restore → 409 ✔ |
| P1 | `_kb_faq_db.acknowledge` (TD-0710) | Acknowledge wrote `status='published'`, which put a retracted row back into T1 without the source-live and rival checks that restore runs. | Acknowledge now clears the flag only and leaves the status alone. | `test_acknowledge_clears_the_flag_and_never_republishes` ✔ |
| P1 | `_kb_faq_list.py` | FAQ buttons (`allowed_actions`) were computed from the floor chain, so they did not match the endpoints. | Uses the chain of each row's category (tolerant `load_chain`, cached per category). | covered by `test_kb_faq_list.py` + the doors tests |
| P1 | `faq_approval.approve_document` | A document release read the waiting rows once, capped at 500, so a larger document was released only in part. | The release now drains the stage page by page inside the caller's single transaction. SoD is checked per page before any write on that page, and a refusal rolls back the whole release. | `test_kb_approval_release_paging.py` (page size forced to 1) ✔ |
| P1 | `faq_approval.pending_for_stage`, `faq_store.list_faq`, `routes_kb_approval` `pending_total` | The queue and its badge matched `stage.id` only. FAQ still waiting on a superseded row of the same step (`alias_ids`) disappeared from the queue. | `list_faq(approval_stage_ids=…)` uses `= ANY(...)` with `stage.ids`, and the badge sums over `stage.ids`. | `test_rows_waiting_on_a_superseded_row…` ✔ |
| P1 | `ai/kb_table_detect.py:155` → `kb_table_planner.plan` (§4.6, inherited from v2) | The table planner sent the user's question to the LLM without redaction. | The question is redacted with the turn's `TurnRedaction`, and `plan(unredact=…)` restores the tool arguments. If the turn has no `red`, the planner path is skipped (fail-closed, no model call). | `test_kb_table_detect.py::TestRedaction` (2) ✔ |
| P1 (T-15 list) | `_kb_approval_db.update_stage` | PATCH to an `ord` that is already taken answered 500: the code read inside an aborted transaction. | The UPDATE now runs inside a SAVEPOINT (`conn.transaction()`), so the response is 422 with a readable message. | `test_kb_admin_write_errors.py` ✔ |
| P1 (T-15 list) | `ai/kb_shorthand_store.update_shorthand` | `{"expansion":""}` on an active row reached the CHECK constraint and answered 500. | The row is validated as it will be after the update, so the response is 422. | `test_kb_admin_write_errors.py` ✔ |
| P3 | `_kb_upload.py:227` | The 502 body echoed the Temporal exception text, which can include internal hostnames. | The body is now generic; the exception is only logged. | `test_a_failed_ingest_dispatch…` |
| P3 | `routes_kb_doc_link.py:269` | The full link URL was logged at INFO; the query string can carry a signature. | Only scheme, host and path are logged. | — (logging only) |
| P3 | `knowledge/hybrid.py` (TD-0708) | Brought under budget by deleting docstrings. | Split into `hybrid.py` (341, entry point + I/O), `_hybrid_sql.py` (103) and `_hybrid_fuse.py` (154). v2 docstrings restored; public and monkeypatch surface kept. `test_kb_retrieval_merge` now patches `_hybrid_fuse._rerank_tail`, and that name is deliberately not re-exported so an old-style patch fails loudly. | 17 retrieval files: 330 pass / 1 known red, identical before and after |

Checked and judged **by design, not changed:**
- `request_changes` and `retract` have no stage-role check. The `faq_approval` module docstring says "never gate the conservative direction harder", and `test_a_released_faq_can_still_be_retracted_and_restored` pins this.
- `/kb/conflicts/{id}/resolve` is gated by `kb.admin`. This is documented in the `routes_kb_faq` table and inherited from v2.

## Open P1 (not actionable inside T-22)

| Sev | Where | Finding | Needs |
|---|---|---|---|
| P1 | `routes_kb_approval.py:146-190` + `permissions.py` (AD-S0-1) | Writing stages (role, `sod_mode=off`, archive) needs only `kb.admin`, and `hr.operator` holds `kb.admin`. An operator can therefore weaken the chain and approve their own FAQ. Inherited from v2. | **B decision:** a separate key such as `kb.approval.configure`, or a second-person rule for SoD downgrades. |
| P1 | `knowledge/rerank.py:378` (TD-0709) | The raw question and passages go to the external Marketplace reranker without redaction. | Covered by B's decision on TD-0709 ("đi ra ngoài" was accepted). Recommendation: redact the query whenever the rerank base URL is not in-cluster, until card #2 serves the reranker. |
| P1 (R-21 scope) | `services/ui-v2/src/lib/kb*Api.ts` / `kb*Types.ts` | The FE types are hand-written. The generated `contracts/generated/ts/openapi.ts` is never imported, so the FE can drift from the YAML without failing tsc. | Its own task: ui-v2 has no import path to `contracts/` yet, and the ui-v2 Docker build context would have to include it. |

## Scope (T-1…T-18, read from code by the boundary reviewer and spot-checked here)

| Task | | Evidence |
|---|---|---|
| T-1 | ✅ | `guard/engine.py:158-166` `pf=` fingerprint in the cache key; `test_kb_guard_sampling` |
| T-2 | ✅ | KB steps in `migrations/__init__.py`; `tenants.parent_slug` in `_schema_assert`; `test_kb_v2_port_schema` |
| T-3 | ✅ | `pymupdf>=1.28.2,<2`; `agentos_kb_*` metrics; `test_s26f_kb_tier_labels` |
| T-4 / T-4b / T-5 | ✅ | `infra/helm/vllm/values-*.yaml` with pinned `--revision`; env doc §5/§8; ADRs 0074–0082 |
| T-6 | ✅ | `kb_acl_predicates.py:29` `= ANY(%(tenants)s::text[])`; `merge_formulation_hits` is gone; hybrid split done (TD-0708) |
| T-7 | ✅ | the 4 table tools are registered via `tools/builtin_tools.py:119-121` (the single registration path) |
| T-8 | ✅ | `embedding.py:211-228` fails loudly on a dimension mismatch; rerank adapters |
| T-9 / T-9b | ✅ | `etl_v2/coverage.py` `CoverageError` (fail-loud); `idmap.py` |
| T-10 | ✅ (A sign-off is still OQ-4) | `kb_golden_sanitise.py` + tests |
| T-11 | ✅ | answer path; the table planner is now redacted (above) |
| T-12 | 🟡 | The chain is correct after the fixes. **R-11 FAQ soft-delete is not wired:** `faq_delete.delete_faq` has no route, `FAQ_ACTIONS` never offers `delete`, and FE `kbFaqApi.deleteFaq` calls the non-existent `POST /kb/faq/{id}/delete`. This is dead UI and is identical in v2 @ a51e47ba. |
| T-13 | ✅ | seed fallback metered (`kb_query_norm.py:202,232`); clarify runs inside the `kb_answer` branch of the gateway |
| T-14 | ✅ | export formula guard (`routes_kb_unanswered.py:110,256`) |
| T-15 | 🟡 | 69 operations, coverage test, and R-21 tenant_id now ✅. Still missing: FE use of the generated types (Open P1) and typed `response_model` (TD-0711). |
| T-16 | ✅ | `check_parent_graph` rejects cycles; `KbSettingsPanel` wired; readers use `effective()` |
| T-17 | ✅ | 11 tabs (`KbAdmin.tsx:40-73`); vitest 972/972 |
| T-18 | ✅ | `thresholds.yaml`, `test_kb_release_gate` |

## Boundary

| Contract | Status |
|---|---|
| KB JSON ↔ YAML ↔ FE (`tenant_id` → `shared`) | ✅ Server, YAML, generated TS/Py and FE types/consumers all changed in this pass. A value was traced by `test_category_list_and_create_carry_shared_not_tenant_id` (real app, DB → JSON). |
| `KbApprovalWarning.tenant_id = ""` for shared rows | ✅ The projection maps `""` to `shared: true`, pinned in the unit test. |
| FAQ `allowed_actions` ↔ transition endpoints | ✅ Both now use the row's category chain. |
| Queue `pending_total` ↔ queue rows | ✅ Both are alias-aware. |
| SSE frames ↔ KbChat, kb-settings ↔ panel, ETL ↔ schema | ✅ (boundary reviewer). `next_step` is still dropped from the `done` frame (P3, harmless today). |
| `deleteFaq` FE ↔ API | ❌ dead (T-12 row above). |
| `KbApprovalFaqRow` YAML is narrower than the real response | P3: YAML under-declares. |
| `/admin/tenants` (`parent_slug`) not in the YAML | P3: outside the KB prefix. |

## Tech freshness

| Dep | Pinned | Latest (resolved) | Status |
|---|---|---|---|
| pymupdf | `>=1.28.2,<2` | 2.0 (`pip index versions`) | Deliberately held below 2.0 (TD-0702) |
| presidio-analyzer/anonymizer | `>=2.2` | 2.2.364 | OK |
| spaCy model | en_core_web_sm 3.8.0 | spacy 3.8.16 | OK (3.8 line) |
| ui-v2 / bff package.json | no new deps | — | — |

No new dependency was added in T-22.

## Test numbers (PG 5434, `-n 0`)

- **KB sweep** (`test_kb_*.py` + `test_gating_sse_approvals_tenant` + `test_guard_surfaces`): **4445 passed, 7 failed, 5 skipped.**
  - All 7 failures were tests asserting the old `tenant_id` echo. They now assert `shared` / no `tenant_id`: `test_kb_categories` ×4, `test_kb_quarantine_list` ×1 (now uses a table_key-prefix ownership check), `test_kb_shorthand::test_list_shape`, `test_kb_approval_chain_category` ×1.
  - The rerun of every touched or new file plus the FAQ suites: **275 passed, 0 failed.**
- **Retrieval (hybrid split):** 330 passed / 1 known red (`test_real_provider_is_not_mock`), identical before and after.
- **FE:** `npm run check:fe` green (lint, tokens 0, tsc, e2e tsc). `npm run test`: **972/972**.
- **Contracts:** `make contracts-gen` OK. `make contracts-check` is **OK against a temporary index** that includes the regenerated files.
  - ⚠ **The orchestrator must `git add contracts/` before running `make contracts-check`.** It diffs the working tree against the index.
- **Lint:** `ruff` clean on every touched `.py`. `scripts/lint-guardrails.sh` (whole repo) exit 0, **0 BLOCK** (324 WARN, as before).
- **Size:** `kb_shorthand_store.py` 500/500, `faq_store.py` 500/500, `routes_kb_faq.py` 385/400, `faq_approval.py` 418.
- **Secrets:** `scripts/secret-scan.sh` over the 56 changed or new files: CLEAN (BLOCK 0, WARN 0, INFO 1 = the fake phone number in the test fixture).

## Files changed by T-22

- **New:**
  - `services/api/_kb_response.py`
  - `services/runtime/knowledge/_hybrid_fuse.py`, `_hybrid_sql.py`
  - tests `test_kb_response_projection.py`, `test_kb_faq_lifecycle_doors.py`, `test_kb_admin_write_errors.py`, `test_kb_approval_release_paging.py`
- **API:**
  - `routes_kb_{admin,approval,categories,chat,chat_intent,doc_detail,doc_link,faq,feedback,ocr,shorthand,sources,unanswered,worklist}.py`
  - `routes_kb_faq.py` also gained a `_transition` helper: one error mapping for the lifecycle doors, which brought it back under 400 LOC
  - `_kb_faq_db.py`, `_kb_faq_list.py`, `_kb_approval_db.py`, `_kb_upload.py`
- **Runtime:** `knowledge/{faq_approval,faq_store,hybrid}.py`, `ai/{kb_shorthand_store,kb_table_detect,kb_table_planner}.py`
- **Contracts:** `contracts/openapi/agentos-core.yaml`, `contracts/generated/{ts/openapi.ts,python/openapi_models.py}`
- **FE:**
  - `lib/{kbApprovalTypes,kbDocTypes,kbShorthandTypes,kbSourceTypes,kbTypes,kbWorklistApi}.ts`
  - `components/kb/{ApprovalStagesTab,CategoriesTab,CategoryRowOwner,ScopesTab}.tsx`
  - 10 kb `*.test.tsx` fixtures
- **Tests updated:** `test_kb_{approval_chain_category,categories,quarantine_list,shorthand,retrieval_merge,table_detect}.py`

## Ledger candidates (for the orchestrator)

- **TD-0708, TD-0710:** → Done (evidence above). TD-0710's "approval checks" part is closed as patched; the request-changes/retract role check is closed as by-design.
- **P1:** the approval-stage configuration permission / SoD bypass (B decision).
- **P1:** the R-21 remainder: FE does not import the generated types (task + ui-v2 Docker context).
- **P1/B:** rerank query not redacted toward the external endpoint (append to TD-0709).
- **P2 (all inherited from v2):**
  - FAQ soft-delete has no route, and `deleteFaq` is dead UI (R-11).
  - `/kb/documents/{id}/source` does not filter on `status` for non-admins: any `kb.read` user can fetch originals of archived, superseded or failed documents by id.
  - `routes_kb_admin.py:187` and `routes_kb_shorthand.py:254` read the whole upload before the size check.
  - Shorthand `.xlsx` import is not routed through `csv_io.open_workbook`'s capped inflate (zip-bomb; unverified for calamine).
  - Auto-retract counts 👎 per message, not per user (`faq_lifecycle.py:203-226`).
  - Place-name allowlist can leave a person's name unredacted (`redactor._find_identities`).
  - KB RLS is `ENABLE` without `FORCE` and without `SET LOCAL ROLE`.
- **P3:**
  - `credential_ref` embeds the tenant slug (an opaque vault key, own tenant only).
  - KB redaction uses the policy key `finance/p2_capture_spec_gen`.
  - `metrics.KNOWN_TENANTS` literal.
  - The SSE `done` frame drops `next_step`.
  - Several tests sit at exactly 800/800 LOC.
  - The unanswered export uses its own formula guard instead of `report_delivery/cell_safety`.

## Kind lanes to re-run after redeploy (`deploy-fast.sh api worker ui-v2`)

- **Playwright `kb` + `kb-admin-wave-4`:** the JSON shape changed (`shared` replaces `tenant_id`) for categories, scopes, approval stages, sources, quarantine and dictionary.
- **Approval E2E (submit → stage 1 → stage 2 → publish, per-document release):** chain resolution, paging and alias changes.
- **KB golden (2 seeds):** the table planner now gets the redacted question (`kb_tool_calc` lane too). Hybrid was split with no behaviour change; a retrieval-bench spot check is enough.
- **Not affected:** guard R-7, ETL verify, OCR round-trip.

---

## Pass 2 (2026-10-21): orchestrator decisions on the open P1s

Constraints held: no kind, no commit, nothing staged, no ledger, spec or tracker edits. PG 5434 with `-n 0`.

| # | Decision | Change | Test (red when reverted: ✔ checked) |
|---|---|---|---|
| 1 | **Four-eyes on every forward verdict.** This closes the self-approval P1. Stage editing by hr.* stays as it is (AD-S0-1). | New `approval_chain.assert_four_eyes(row, stage, actor)` (re-exported by `faq_approval`), called in `approve` and per row in `approve_document`, before any write. It refuses with 403 `FORBIDDEN_SELF_APPROVAL` when the actor is `kb_faq.edited_by`. That field is set by manual create and by every content edit, so it covers both the author and the last content editor. The rule applies to every role, `platform.admin` included. Generated FAQs carry no human `edited_by`. The seeder approves as `seed:seed_kb_pack`, while its content carries `seed_kb_pack`, so AD-S2-1 stays green (KB sweep). | `test_kb_faq_lifecycle_doors.py::test_the_author_cannot_approve_their_own_faq_whatever_their_role` ✔ |
| 2 | **Redact the rerank query, fail-closed.** | New `rerank._redacted` uses the canonical `Redactor` with `capture_spec_policy()`, the same policy as the turn's `TurnRedaction`. It runs before the fold/wire. A redaction fault means no rerank: the fused order is kept and the fault is counted in `agentos_kb_rerank_degraded_total{reason="redaction"}` (the reason was added to both `DEGRADE_REASONS` mirrors). Passages are sent as before (TD-0709). | `test_kb_rerank.py::TestTheQueryLeavesRedacted` (2): leak test ✔; fault test checks degrade + metric + nothing sent |
| 3 | FE generated types | Not done. → P2 ledger candidate. | — |

### Two existing tests changed because the behaviour changed on purpose

- **`test_kb_faq_workflow.py::test_the_stage_approval_releases_a_fix_and_clears_the_note`.** The same director used to edit and then release. Now a second holder of the step writes the fix: `_stage_client(…, username=)` was added.
- **`test_kb_rerank_unaccented.py::TestThePayloadSentToTheReranker`.** It pins the R-6 fold rule. A class fixture now makes `_redacted` the identity, because the redactor's name heuristic masks the title-case case "Nghỉ Phép Năm" as `«name_1»`.

**⚠ Risk to watch in golden:** title-case questions now reach the reranker partly masked (the same text the composer already sees). If rerank quality drops on those turns, that is the cause. The fix would belong in the redactor's name heuristic, not in rerank.

### Numbers

- **KB sweep** (`test_kb_*.py` + gating + guard surfaces + `test_retrieval_eval`): **4479 passed, 3 failed.**
  - Failures: the 2 tests above, now fixed (rerun of 7 related files: 168 passed, 0 failed), and `test_retrieval_eval::test_real_provider_is_not_mock` (known red).
- **Lint:** ruff is clean on every touched `.py`; the 11 errors under `services/runtime/knowledge/` and `services/api/` are in files this pass did not touch. Guardrails exit 0, 0 BLOCK.
- **Secrets:** secret scan CLEAN (INFO 2, both test-fixture phone numbers).
- **Index:** nothing is staged (`git diff --cached` is empty). The orchestrator runs `contracts-check`.
- **Size:** `approval_chain.py` 444, `faq_approval.py` 421, `rerank.py` 425, `metrics.py` 492.

### Files changed in pass 2

- `services/runtime/knowledge/{approval_chain,faq_approval,rerank,metrics}.py`
- tests `test_kb_faq_lifecycle_doors.py`, `test_kb_rerank.py`, `test_kb_rerank_unaccented.py`, `test_kb_faq_workflow.py`

### Updates to pass 1

- **Open P1s:** the self-approval P1 and the rerank redaction P1 are now ✅. The R-21 FE-types item is now a **P2 ledger candidate** (orchestrator decision).
- **Kind lanes:** add **approval E2E with distinct author and approver users**. A lane where one user both creates and approves now gets a 403. The KB golden lane now also exercises the rerank query redaction.

---

## Pass 3 (2026-10-22): review of the S4 additions

**Scope reviewed:**
- ETL rounds 1–9: succession, `ref_resolve`, `vectors`, dangling-row handling, report, verify, schema privilege.
- Soft-retire: two migrations, `kb_lifecycle_sql` / `kb_acl_predicates` predicates and ~20 readers.
- TEI rerank backend; R-4 anchoring on the rerank score; `login_with_retry`; the S4 script; Playwright fixes.

**Method:** three read-only reviewers ran in parallel (ETL / soft-retire / rerank+eval+e2e); this agent then patched. Constraints held as before: no kind, no commit, nothing staged, no ledger/spec/tracker edits, PG 5434 with `-n 0`.

**Verdict:** **no P0. The one P1 reported was not reproducible (below), so 0 open P1.** Six P2s were patched, two need a decision, two are ledger items.

### Findings

| Sev | Where | Finding | Action | Test (red when reverted ✔ checked) | Runtime behaviour change? |
|---|---|---|---|---|---|
| P1 → **not reproduced** | `etl_v2/reconcile.py`, `retire.py` | Reviewer claim: a child migrated in pass 1 whose v2 parent is deleted later stays live and is counted only as "out of window". **Reproduced with a test, and the claim is false.** The parent's `etl_id_map` row persists, so the child still resolves and is re-migrated normally; it is never marked dangling. (A live scope link to a retired `kb_table` is harmless: table readers filter `status`.) | No change. My trial fix was reverted, per §13.3.1 (cannot reproduce ⇒ no fix). Ledger P3: "cascade-retire children of a retired parent", if B wants it. | — | — |
| P2 | `etl_v2/report.py`, `job.py`, `verify.py` | Rows skipped because their parent is gone from v2 appeared only in the JSON report. A dry run that collected natural-key collisions still wrote **Verdict: PASS**. | The Markdown "Rows moved" table gains a "skipped: parent gone from v2" column, with per-column detail. Reconciliation gains a "parent gone from v2" column. The verify `counts:` line names the count. `report.build(collisions=…)` fails the verdict and renders a "Natural-key collisions" section; `job` passes `id_maps.collected`. | `test_etl_v2_dangling` (Markdown) ✔; `test_etl_v2_succession::…collects_collisions…` (written report says FAIL) ✔ | report/CLI only |
| P2 | `scripts/kb-v2-port-s4.sh` | (a) The re-run idempotency check (R-26) was only an echoed instruction. (b) `S4_SRC_AS_POSTGRES=1` reads v2 as superuser, and read-only was enforced only on the client. | (a) The script now fails if the newest `*-write.json` shows any `inserted`, `updated`, `new_ids`, `succeeded`, `rekeyed` or `retired`. (b) The source DSN always carries `options=-c default_transaction_read_only=on`; the header documents the one `get secret`. | `bash -n` OK (ops script, no unit test) | ops only |
| P2 | `ai/kb_shorthand_store.py:410` | Shorthand mining read every chunk, including retired ones, so words seen only in retired content suppressed real suggestions. | Adds `AND c.status = 'active'` (line-neutral; the file is at 500/500). | `test_kb_retire_status::…reader…` ✔ | **y (admin suggestions only)** |
| P2 | `services/tests/test_kb_retire_status.py` | The contract scan accepted any `status` within 400 chars, e.g. `d.status = 'ready'` on another table. | A literal `status` now counts only when it is the read table's own column (alias-qualified, or unqualified when there is no alias); helper names still count. The scan found one more reader, `_kb_docs_db.document_dependents` (`kb_section`), which is allowlisted with its reason: it mirrors fact retract, which acts on every section. | scan red on the shorthand revert ✔ | n |
| P3 | `knowledge/rerank_adapters.py::_scores_by_index` | A NaN or inf score and a twice-reported index were accepted; a NaN poisons the sort. | `RerankWireError` (fail-loud → degrade). | `test_kb_rerank_tei.py::TestHostileBodies` (3) ✔ | y (bad body only) |
| P3 | `knowledge/rerank.py` | A malformed response body was counted as `endpoint`. | `RerankWireError` → `reason="shape"`. | `TestHostileBodies::…shape` ✔ | metric label only |
| P3 | `etl_v2/vectors.py` | The upsert's ELSE branch kept a NULL v3 vector forever. | `ELSE COALESCE(t.v, EXCLUDED.v)`. | `test_etl_v2_succession::…null_v3_vector…` ✔ | ETL only |
| P3 | `ai/eval/kb_eval_auth.py` | Login retries were silent. | Each retry is logged with its status or exception class and attempt number, never the payload. | `test_kb_eval_login_retry::…logged…` | eval only |
| P3 | `etl_v2/retire.py` docstring | Said sections and audience "cannot be retired". | Corrected. | — | n |
| P2 (doc only) | `ai/kb_followup_topic.py` `ANCHOR_SCORE_RATIO` | The 0.75 ratio was tuned on RRF scores. It is now also applied to rerank scores ([0, 1], wider spread), so anchors bind less often. Raw logits (≤ 0) would never bind. | The scale assumption is documented next to the constant; the value is **not** changed. **Needs measurement: multiturn golden with rerank on vs off.** | — | n (doc) |
| P2 — **needs decision** | `etl_v2/succession.py:132-170` | The same v2 end state is handled differently depending on history. Two live same-key rows (frt/ho fold) first seen **in one pass** fold silently, last writer wins. Seen **in different passes**, they raise `IdCollisionError`. | Not patched: this region is on its 3rd fix round (§13.3.6, its docstring says so), so the rule needs B/orchestrator. Option: one rule — a live same-key owner is a fold partner only when the key folds through `value_maps`, in any pass. | — | — |

**Checked and clean:**
- **SQL:** identifiers are quoted or from the plan/catalog; no value interpolation.
- **Dry run** writes nothing; re-runs write 0; a failed pass is reported.
- **Tenant/RLS:** no tenant crossing beyond the intentional frt→ho merge; no new query drops a tenant filter.
- **Migrations:** idempotent when run twice; CHECK vocabularies match the code.
- **Readers:** every serving reader composes the status predicate.
- **Writers:** every writer re-activates a retired row (`status = 'active'` on conflict; v3 delete+recreate paths).
- **TEI:** goes through `http_gateway` (host pin, no redirects, size cap, one jittered retry, timeouts not retried); no Bearer token; query redacted.
- **Config/charts:** no default RERANK in base `values.yaml`; no secrets in `values-local` or `host-reranker.yaml`.
- **Playwright:** no `waitForTimeout`; selectors pinned by the DOM contract test.

### Ledger candidates (pass 3)

- **P2:** the succession same-pass vs cross-pass rule (decision above).
- **P2:** multiturn golden rerank on vs off for `ANCHOR_SCORE_RATIO`.
- **P2:** a fail threshold for skipped-parent-gone rows (`--max-dangling`, default 0 with an acknowledged list). The rows are now visible but not bounded.
- **P3:**
  - `ap.status = 'active'` is pasted inline at ~13 sites instead of `row_active('ap')`, adding 13 lines over 100 chars (E501 is not enforced by ruff here). `faq_store.py` and `kb_shorthand_store.py` are at 500/500, so re-wrapping needs a split first.
  - `succession._source_where` uses a `::text` fallback for composite or non-native keys.
  - The `schema._ARRAY_ELEMENT` regex reads typmod digits.
  - New CHECKs should be added `NOT VALID` then validated (lock on `kb_chunk`).
  - Admin screens cannot show retired rows.
  - `reembed` counts `deleted`/`retracted` FAQs as eligible.
  - `kb_golden_synth_pack` intent upsert uses `DO NOTHING`.
  - Playwright: the `kb.spec.ts:248` assertion is narrowed to `faq-table`; the quality-wave-2 export date uses Asia/Ho_Chi_Minh (can flake around midnight); `kbE2eDomContract.test.tsx:72,113` and `host-reranker.yaml:46` exceed 100 chars.
  - `fact_normalize.py:40` unused import `fold` (present on HEAD).

### Tests and gates (pass 3)

- **Python:** `test_kb_*.py` + `test_etl_v2_*.py` + gating + guard surfaces + `test_retrieval_eval` + `test_migration_registry_split`: **4634 passed, 1 failed** (the known `test_real_provider_is_not_mock`), 5 skipped.
- **FE:** `npm run check:fe` green (tokens 0); vitest **979/979**.
- **Lint:** ruff clean on every touched `.py` except `fact_normalize.py:40` F401, which is on HEAD. Guardrails exit 0, 0 BLOCK.
- **Secrets:** secret scan CLEAN (INFO 5 = test fixtures).
- **Index:** nothing staged.

### Files changed in pass 3

- **Runtime:** `services/runtime/etl_v2/{report,job,verify,vectors,retire}.py`, `services/runtime/knowledge/{rerank,rerank_adapters,approval_chain}.py` (approval_chain: `__all__` wrap only), `services/runtime/ai/{kb_shorthand_store,kb_followup_topic}.py` (followup_topic: comment only), `services/runtime/ai/eval/kb_eval_auth.py`
- **Script:** `scripts/kb-v2-port-s4.sh`
- **Tests:** `test_etl_v2_{dangling,succession}.py`, `test_kb_retire_status.py`, `test_kb_rerank_tei.py`, `test_kb_eval_login_retry.py`

### Redeploy / lanes

Runtime changes that reach the deployed images:
- **api:** shorthand mining filter (admin only).
- **api + worker:** rerank wire validation and the `shape` metric label; these only matter on a malformed body.

Neither changes a golden answer on a healthy reranker; redeploy at your convenience.

**Re-run after redeploy:**
- **The S4 ETL lane with the new idempotency gate.** It now fails if the re-run writes rows.
- **`verify_kb_migration.py`** (new count text).
- **The dictionary / synonym-mining Playwright step.**
- **Optional:** multiturn golden rerank on vs off (anchoring).

**Not affected:** golden answers, guard, OCR.
