# digital-worker-factory — Stage S1d `gen`: finished packs reproducible from the generator — 2026-10-25

> Worktree `tmp/wt-factory-s1`, branch `feat/digital-worker-factory-s1`. Nothing committed. No kind.
> Harness: **Orchestration** (hand-off / hand-back / dispatch generated, one input contract per hand-off) ·
> **Context** (workflow inputs and tenant scope from the template, route + masterdata as pack tables) ·
> **Validation** (lint `handoff` contract check, comparison step, finish fails loud on structure in an overlay).

## Result
- **Finished pack = generated draft + authoring overlay**, merged by `scripts/pack_from_template.py --finish`
  (`_pack_from_template_finish.py`). Overlays live in `packs/authoring/<stem>.json` and hold ONLY authored values.
  `--check` compares drafts, the mapping report AND the 4 finished packs. **Real output: `rc=0`.**
- Lint on the 4 finished packs: **W3 `[]`; W1, W6, W7 only `rai`** (A's checklist / B's ADR, as declared).
- Goldens of the 4 workers are green on the shared fake engine with **no test-side wiring left**: the engine now runs
  the pack's own `inputs`, `for_each` and `${table.*}` bindings (W1 `BINDINGS` and W3 `WIRING`/`facts_*` deleted).
  W1-01's former pinned red (G-3) is gone.
- PG :5434: install + gated publish (refused → bind → published) green for W1 (`test_s1_w1_seed`), W3, W6, W7.
- **W1 → W3/W6/W7 hand-offs carry the required inputs**: `test_s1c_route_handoff` now runs W1-01's INSTALLED
  hand-off (its own input mapping, not a test override) on the real in-process executor → `check_declared_inputs`
  accepts it and mints one child run for `wf_ams_inc_01_1`, `wf_ams_sr_09_1`, `wf_ams_sr_06_1` on `long_chau`.

## Generator rules (generic tier — `_pack_from_template_flow.py` + `_parts.py`, all values in the config)
| Gap | Rule | Config |
|---|---|---|
| **G-a** | an attachment part (`attach_keys`) only after a step whose definition outputs a `producer_outputs` name, or a NEW part; never the row's only part | `evidence` |
| **G-b** | workflow `definition.inputs` from the use-case cell "Thông tin đầu vào cần có trên ticket": ticket envelope (`issue_key`, `project_key`, `issue_type`) + one input per mapped phrase; `{skip}` = not a run input; `{not_ticket}` = no envelope; unmapped phrase ⇒ `todo_input_<sha8>` with `TODO_AUTHOR` | `templates[].inputs`, `workflow_inputs` |
| **G-c** | `deployment.workflow_tenants` for a workflow scoped to fewer tenants than the pack (template Project → tenant); `--finish` narrows `tenants` to the deployed workflows | — |
| **G-d** | a `notify` row whose system names a chat channel also gets the `notify_send` part | `notify_systems` |
| **G-e** | `[before, after]` key pairs reorder parts (field discovery before the update) | `part_order` |
| **G-f** | a row naming a workflow (`→ WF-…`) gets a `workflow_handoff` part to it (`target_workflow` + `allowed_targets` generated) | `handback` |
| **G-g** | a handoff with no named target gets a `table_lookup` route part first + table `<team>_use_case_routes` (ticket-started use-case workflows, template ids); target bound to `${<route>.rows_mapped.0.workflow_id}` | `dispatch` |
| compare | leading read rows (`fetch`/`reconcile`) over ≥ 2 systems that ask for a match (a `reconcile` row or a Bước "Điều kiện" with `khớp`) ⇒ one `keyed_reconcile` part after the last read row | `compare`, `templates[].conditions` |

`--finish` generic consequences: `deploy:false` drops the workflow, its intent label and the MCP tools only it used;
`widen_contracts`: every target of a dispatcher declares the union of the targets' required inputs (own ones
required, others optional/advanced) — so one dynamic hand-off can satisfy `check_declared_inputs` for all targets.

## Overlays (authored values extracted from the old finished packs, none lost; id remap applied)
Only these old values were dropped, by design: W6/W7 inert `s05b_add_attachment` (G-a), W1-01 `target_workflow =
${…use_case}` (now the generated route binding), W1-01/W1-02 json masterdata inputs (now pack tables), W3 predicate
rules over test-computed facts (re-authored on the comparison). New authored values:
- **W1**: `s01b` for_each; `s02_detect` document + 2 fields (`requester_email`, `requested_scope`); `s03_evaluator`
  facts + checks in `conditions[]` (rule_check_summary@1.1.0, S1c-fix F-2) + 2 checks; `s07a_route` rows + guard;
  `s07b_action` dispatcher contract (13 keys, `?` refs); W1-02 tables `ams_assignee_by_pl`, `ams_pl_tenant`,
  bindings, `transition_name` optional + `s07` guard/degrade (OQ-W1-3); W1-03 per-ticket for_each + notify guard.
- **W3**: comparison params/bindings; exception-only decision → order-level via `${…decisions.0.check_id || '<default>'}`;
  tables `inc_01_1_pl_label`, `inc_05_1_pl_label`; INC-16.2 `return_order_code`; INC-13.1 `labels ["Payment"]`;
  hand-backs to W1-02 (`issue_key, project_key, issue_type, pl`); INC-05.1 hand-back guarded on the Bravo voucher.
- **W6/W7**: hand-back to W1-04 `{issue_key}`.

## Files
- **Generator (owned):** `scripts/pack_from_template.py` (`--finish`), `_pack_from_template_build.py` (480), `_source.py`,
  **new** `_flow.py` (200), `_parts.py` (97), `_finish.py` (232), `_config.json`.
- **Lint (owned):** `scripts/_pack_lint_workflow.py::check_handoffs` (contract: required ⊆ passed ⊆ declared; target
  shares a tenant), `_pack_lint_context.py` (`workflow_inputs`, per-workflow scope).
- **Data (owned):** `packs/drafts/*.json` + mapping report (regenerated), **new** `packs/authoring/ams-w{1,3,6,7}-*.json`,
  `packs/ams-w{1,3,6,7}-*.json` (written by `--finish`), goldens `wf_ams_{w1_0*,inc_*,sr_0*}*.jsonl` (ids/inputs/expectations).
- **Outside my list (minimal, please review):**
  - `contracts/schemas/worker-pack.schema.json` (+ `make contracts-gen`): `WorkerPackDeploymentHoShared.workflow_tenants`.
  - `services/runtime/workforce_seed/pack_v2.py` (446): `workflow_tenants`, `workflow_scope`; `instance_view` leaves
    out-of-scope workflows (+ labels) out; `check_tenant_scoping` per workflow scope.
  - `services/runtime/operations/reconcile.py`: an EMPTY side gets the key/compare columns (INC-16.2 rejected return
    failed `left missing key columns`); a side with rows lacking a key still fails loud.
  - `services/tests/_golden_fake_engine.py` (486): tables bound like install, pack `inputs` → real interpreter, `for_each`.
  - Tests adjusted to the new ids/tenants/folded bindings: `test_s1c_data_{support,pilot,flow}.py`,
    `test_s1c_route_handoff.py`, `test_s1c_conditions_in.py`, `test_s1c_golden_levels.py`, `test_s1c_fix_approval.py`,
    `test_dwf_s1b_handoff.py` (fixture declares its input), `test_dwf_pack_from_template.py` (snapshot + 8 files).
- **Tests new:** `test_s1d_gen.py` (14), `test_s1d_finish.py` (18), `test_s1d_platform.py` (10), `test_s1d_handoff_contract.py` (8).

## Tests (PG :5434, mutex, `-n 0`)
- `test_s1d_*` → **`50 passed in 4.99s`**.
- Regression (every `test_s1*`, `test_dwf_*`, `test_workflow_golden*`, `test_workforce_seed*`, `test_seed_worker*`, 70 files)
  → **`912 passed, 1 skipped`**. Reconcile/interpreter/process-ir users (48 files) → `1435 passed, 1 failed`: the 1 =
  `test_er2_operation_provenance::test_concat_join_and_reconcile_union_all_contributing_sources` — **pre-existing**,
  red identically on a clean detached worktree at HEAD (fails in `merge` concat, before reconcile; worktree removed).
- `--check` rc 0; ruff clean; `secret-scan.sh` on all touched files `BLOCK=0 WARN=0 INFO=1 CLEAN`.

## Red-on-revert (reverted, ran, restored → 50 passed, `--check` rc 0)
G-a off → 1 failed · G-b off → 2 · G-c off → 3 · G-d off → 1 · G-e off → 1 · G-f off → 1 · G-g off → 1 ·
compare off → 3 · lint contract check off → 2 · pack_v2 scope filter off → 2 · reconcile empty side off → 3 (incl. W3
golden) · finish structure guard off → 4 · widen_contracts off → 3.

## Autonomous decisions
- `for_each`, step `inputs`, guards stay AUTHORED (overlay): which list to iterate / which output feeds a skill is a
  binding the template does not state; the generator emits the structure (route, comparison, hand-back, scope).
- One dispatcher hand-off (loud refusal on an unknown/undeployed target) + union contract, not one part per target
  (id scheme ≤ 26 parts; per-target parts would silently skip unrouted tickets).
- W3 conclusions are order-level via "first exception or default" (`|| '<id>'`); per-line decisions alone would make the
  hand-back PL ambiguous. INC-05.1 compares RSA ↔ BCQ per line; the Bravo leg is NOT compared — a missing Bravo
  report **degrades** the hand-back for AMS instead of concluding (golden case pinned).
- Lint target-tenant rule relaxed to "shares a tenant" (G-c leaves e.g. fptshop without INC-01.1; refused there).
- W1-02 `transition_name` optional (template names none); hand-backs omit `labels` (table cells are strings, W1-02 wants an array).

## Open questions / new debt (orchestrator to ledger)
- **P1** 3-way comparison (order ↔ BCQ ↔ Bravo, INC-05.1) needs two comparison parts + an aggregate, or a multi-source reconcile.
- **P1** INC-16.1 4.1 "RSA line double" is not expressible on `keyed_reconcile` output (duplicate keys join cartesian) — needs a duplicate-count capability; no mock mode either (M-1).
- **P2** Conclusion PLs of INC-13.1/16.x (template values, not masterdata codes) reach W1-02 as decision ids → W1-02 flags `left_only`, AMS resolves at its approval (degrade, OQ for AMS: PL codes).
- **P2** Hand-back `labels`: needs array-valued table cells or a split derivation.
- **P2** W7 `requester_email` and W6 `scope` are extracted by W1 (new fields) — template lists neither; confirm with AMS.
- **P3** `widen_contracts` adds unused optional inputs to targets (visible as advanced inputs); a per-target mapping primitive would avoid it.
- **P3** Mapping report counts generated parts (route/compare/hand-back) as "đã ánh xạ"; no separate column.
- The dispatcher `allowed_targets` (8 pilots) is authored; route rows for undeployed use cases are refused at run (loud).

## Versions
No new dependency; Context7 not used (no new library API) — `unverified`.
