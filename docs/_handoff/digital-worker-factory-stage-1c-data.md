# digital-worker-factory — Stage S1c slice S1c-data (Context: step inputs, list access, for_each, pack tables, keyed reconcile, optional params) — 2026-10-25

> Worktree `tmp/wt-factory-s1` (branch `feat/digital-worker-factory-s1`). Nothing committed. No kind.
> Harness: **Context** (skill inputs grounded in named run values / pack tables) · **Validation** (install + lint fail loud) ·
> **Orchestration** (step-level `for_each` on both engines) · **Security** (tables: no person-like value, redactor recognisers).

## Files
| File | Change |
|---|---|
| `services/runtime/refs.py` | NEW `walk_path` — ONE path walk; digit segment indexes a list / a DataFrame row |
| `services/runtime/workflow_resolve.py`, `executor.py`, `specs/guard.py` | `_lookup` → `walk_path` (parity); guard `neutralize_fallbacks` also neutralises index paths for the activate-time parse |
| `services/runtime/step_for_each.py` | NEW: shape check, child `<id>[i]`, runner, Temporal + in-process adapters |
| `services/runtime/executor.py` (+2/−9 net; 613 ≤ 619 ceiling), `workflow.py` (+6, 2060 ≤ 2218) | dispatch hook for `for_each` |
| `services/runtime/dsl.py` | `WorkflowStep.for_each` field |
| `services/runtime/activities/mcp_call.py` (1 line) · `ai/mcp_step.py` (1 word) | `usage_id = inputs.usage_id or step_id` (a for_each item keeps its usage credential); `usage_id` reserved |
| `services/runtime/workforce_seed/data_flow.py` | NEW: `usage_problems`, `check_workflow`, `assert_installable`, `bind_tables` |
| `services/runtime/workforce_seed/pack_tables.py` | NEW: `table_problems`/`assert_tables`, `install_tables`, `read_table`, `person_like` |
| `services/runtime/migrations/pack_tables.py` + `migrations/__init__.py` (2 lines, registered after capability_cards) | NEW table `pack_tables` (RLS pair, idempotent) |
| `services/runtime/workforce_seed/skill_library.py` | `resolve_step`: usage `inputs` checks + `${table.X}` bound at install (`config.tables` provenance); `apply_params`: OPTIONAL params (default or omitted), optional type check |
| `services/runtime/workforce_seed/loader.py` (3 one-line hooks, 493 LOC) | tables check · tables install (before workflows) · data-flow check after resolve |
| `services/runtime/skills/versioning.py` | `infer_bump`: adding an optional input / an output = `minor` (was major) |
| `contracts/schemas/worker-pack.schema.json` + `make contracts-gen` | usage step `inputs`, `for_each` (`WorkerPackForEach`), v2 `tables` (`WorkerPackTable`) |
| `scripts/_pack_lint_workflow.py` · `scripts/pack_lint.py` (wiring) | `check_tables`, `check_data_flow` (findings `tables`, `data_flow`) |
| `packs/library-reconcile.json` + `packs/trials/library-reconcile.json` | NEW `keyed_reconcile@1.0.0` |
| `packs/library-jira-confluence.json` → 1.2.0 | `mcp_jira_confluence_jira_create_issue@1.1.0` + optional `labels` (1.0.0 kept for pins) |
| tests `test_s1c_data_{resolve,for_each,flow,params,reconcile,pilot,support}.py` | 79 tests; support = no tests |
| `test_dwf_s1_library_defs.py`, `test_dwf_library_defs.py` (orchestrator I-1 ask) | directory incl. reconcile; uniqueness per (skill_id, version); current = newest version |

## Contracts / shapes
- **Usage step** `inputs: {<definition input>: binding}` — only inputs with `source` ∈ skill/user/upload/fetch; parameters stay in `params`; MCP usages refuse `inputs`. Binding = `${wf_input}` · `${step.<declared output>[.i…]}` (step must be a `depends_on` ancestor, or earlier in array order for a linear workflow) · `${table.<name>}` (install-bound) · `${<for_each as>…}` · template string · literal nesting refs (`[{"k":"${x}"}]` = 1-row table) · `${a || ''}` fallback. Type families: table←table/array/rows · object←object · string←string · document←string/object · …
- **Fail loud** install: unknown input, parameter-as-input, bad ref, wrong type, unbound required (on steps that declare `inputs`). Lint: same + unbound required on EVERY step (shipped pilots are flagged, not broken at install).
- **for_each** `{over: "${ref}", as="item", max_items 1–200 (50), on_item_error "fail"|"continue"}`; result `{items, count, succeeded, failed, skipped, report[{index,status,error?}]}`; empty ⇒ count 0; >max ⇒ nothing runs; non-list ⇒ error; Temporal error = `ApplicationError(type=FOR_EACH, non_retryable)`. Not on approval/governance_gate. MCP child: `inputs.step_id=<id>[i]` (own idempotency key), `inputs.usage_id=<id>`.
- **pack table** `{name, version, description?, columns[{name, type∈string|number|integer|boolean}], rows ≤500}`; per tenant; one owning pack per name; same version + other rows ⇒ refused; versions only move forward; person-like cell (VN full name, mail, phone, 12-digit id) ⇒ refused.
- **keyed_reconcile** params `keys[]`, `compare_fields[]`, `tolerance`; inputs `left`, `right` (tables); output `reconciled` with `_match` ∈ match|mismatch|missing_left|missing_right.
- **Optional parameter**: `required:false` input — default if declared, else every whole-`${name}` slot is dropped (dict key / list item); embedded in text without default ⇒ refused; literal of wrong type ⇒ refused.

## Exit gate (real output)
- `test_s1c_data_*` → **`79 passed`** (pilot file `17 passed in 22.29s`). Executor runs (real `Executor`, PG :5434, published definition from `workflow_versions`): W1-02 lookup→derive→lookup→draft (pack tables), W1-01 attachments per item→extract→rule, **W1-03 3 tickets → 3 comments, 3 keys, one usage id**, W3 INC-01.1 compare→rule→lookup→rule (both mock modes), INC-13.1 rule on real mismatch list, INC-13.1 labels `["Payment"]` / omitted.
- Regression (dsl/workflow/executor/seed/lint/dwf/s1/mcp/guard/skills, 130 files, chunked): all green except: **pre-existing on clean HEAD 78d3366c** (detached worktree, removed): `test_dag_validator::test_activate_flow_strict_outputs_default_off_allows_untyped`, `test_sot_guard::test_no_raw_os_environ_outside_config_home`, `test_workflow_update_owner_gate` ×2. **Intended by this slice** (see Integration): `test_s1_w1_pack::test_the_only_lint_findings_are_the_declared_platform_gaps`, `test_s1_w3_pack::test_lint_reports_no_finding` (lint now reports the unbound inputs = G-1/P-1), `test_dwf_pack_from_template::test_checked_in_drafts_match_a_fresh_run` (drafts drift).
- ruff clean; `secret-scan.sh` new files → `BLOCK=0 WARN=0 INFO=1 CLEAN`.

## Red-on-revert (reverted, ran, restored)
walk_path index → `4 failed` · guard index neutralise → `1 failed` · executor for_each hook → `1 failed` · loader data-flow check → `2 failed` · table binding → `1 failed` · optional omit → `3 failed`.

## Orchestrator checks
- Shared-file swap by S1c-route: re-read `loader.py` (3 hooks present), `_pack_lint_workflow.py` (check_tables/check_data_flow present), `pack_lint.py` wiring present; I never edited `writers.py`/`handoff.py`. All intact.
- W1-02 golden `nan`: not reproduced — `test_s1_w1_pack` golden tests pass on the current tree.

## Integration requests
1. **Apply the pilot bindings to the packs / generator** — exact data in `services/tests/test_s1c_data_support.py` (`W1_STEPS`, `W3_STEPS`, tables, `W3_COMPARE`). Then W1/W3 lint pins go green (W3 keeps findings for INC-05.1/16.1/16.2 until the generator emits a comparison step — G-2).
2. **Regenerate drafts** (`pack_from_template.py`): W3 draft now pins `create_issue@1.1.0`; W4 `TODO_NEW_SKILL reconcile:đối chiếu` now resolves to `keyed_reconcile` (TODO_AUTHOR params).
3. Generator: emit `for_each` for list results (W1-01#1.2, W1-03#2) instead of `guard: "False"`.

## Findings / new debt
- **F-1 (P1, executor, pre-existing)** in-process `handle_approval`: an APPROVED approval without `on_approve` raises `_ApprovalRejected` (`executor_governance.py` ~L344–422) ⇒ dev runs end at every plain approval; Temporal continues. Parity bug.
- **F-2 (P2, W1 author)** W1-01 check predicates compare with `''` but extraction returns `null` ⇒ `TypeError` in `in`; bindings normalise via `${… || ''}`; better: predicates null-safe.
- **D-1 (P2)** Temporal replay: `walk_path` changes the value of `.N.` paths into lists (was None); no `workflow.patched` gate (no shipped definition used index paths on lists; they failed loud / were guarded False).
- **D-2 (P3)** for_each children run sequentially; a login-wait resume re-runs the whole step (writes keyed per item ⇒ no duplicate side effect, but repeated reads).
- **D-3 (P3)** person-like check skips foreign full names (too many product-name false positives).
- **D-4 (P3)** pack tables are bound at install (changing masterdata = new table + workflow version); a Portal admin UI over `pack_tables` is not built.
- OQ-1 spec `required` default: `infer_bump` treats a missing `required` as false, `apply_params` as true (only `required:false` is optional) — align in the spec.

## Versions
No new dependency (jsonschema, pandas, psycopg, temporalio already pinned); Context7 not used — `unverified`.
