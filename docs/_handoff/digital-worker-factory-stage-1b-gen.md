# digital-worker-factory — Stage 1 slice S1b (generator + empty-cell rule + dynamic handoff) — 2026-10-25

> Worktree `tmp/wt-factory-s1`, branch `feat/digital-worker-factory-s1` @ `1d72f065` + S1a (uncommitted). Nothing committed. No kind.
> Harness: **Tool** (the generator maps rows to the library, one capability per step) · **Orchestration**
> (notify = the platform `notify_send` activity; split rows keep the DAG chain) · **Validation** (one empty-cell
> rule for both condition engines, fail-loud) · **Governance** (a dynamic handoff target only inside an explicit
> allowlist, checked at compile, bind, lint and run).

## Files
| File | Change |
|---|---|
| `scripts/_pack_from_template_steps.py` (**new**, 79 LOC) | `cover()` (row → ordered parts), `notify_step()`, `notify_channel()`, `part_ids()` |
| `scripts/_pack_from_template_build.py` (435) | `_step` → `_steps` (list of parts) + `_skill_step`; `build_pack(..., notify_channels=)`; docstring (mapping rule) |
| `scripts/_pack_from_template_config.json` | `notify_channels: {"notify:fpt-chat": "fptchat"}` (DATA) |
| `scripts/_pack_from_template_report.py` | notify status/column; step vs row totals; parts cited `WF#TT.n` |
| `scripts/pack_from_template.py` | docstring only |
| `services/runtime/workforce_seed/packs/drafts/*.json` + `docs/_handoff/digital-worker-factory-stage-0b-gen-mapping.md` | regenerated (`--check` rc 0) |
| `services/runtime/operations/_conditions.py`, `_conditions_vectorised.py` | empty-cell rule (`EMPTINESS_OPS`, `is_empty_value`) |
| `services/runtime/activities/handoff_compile.py` (132) | `allowed_targets`, `is_dynamic_target`, `ALLOWED` |
| `services/runtime/activities/handoff.py` (188) | `allowed_target()` before loop/depth; non-string target refused |
| `scripts/_pack_lint_workflow.py` (280) | `check_handoffs` |
| tests **new** `services/tests/test_dwf_s1b_gen.py` (10), `test_dwf_s1b_conditions.py` (62 incl. params), `test_dwf_s1b_handoff.py` (22) | |
| `services/tests/test_dwf_pack_from_template.py` (**minimal**) | row count via `source_ref` (`test_fifteen_drafts_cover_every_template_row`), snapshot = 3 parts, generator file count 4 → 5 |

**Edited outside my list (minimal, please review):**
- `services/runtime/triggers/workflows.py` (+8): `run_handoff_step` forwards `allowed_targets` + `target_binding` (only when the step has them — existing payload test unchanged); `HandoffTargetNotAllowed` in `NON_RETRYABLE`.
- `services/runtime/workforce_seed/pack_v2.py` (+4): `instance_view` re-points `allowed_targets` lists of a shared pack to `<id>.<tenant>` (same as `target_workflow`).
- `services/runtime/specs/schemas/operation_kinds.schema.json`: `params_workflow_call.target_workflow` accepts one `${ref}`; new `allowed_targets` (array, minItems 1, unique, id pattern); `if target is ${…} then required allowed_targets`. `filterCondition` description = the empty-cell rule.
- `scripts/pack_lint.py` (+1 call, import): wires `check_handoffs` after `resolve_usages`.
- `packs/library-workflow.json` (S1a, uncommitted 1.0.0 edited in place): `workflow_handoff` gets required param/input `allowed_targets` → op param. `packs/trials/library-workflow.json`: the one case now binds a dynamic target + allowlist; refusals add bad allowlist entry / empty allowlist.

## 1. Generator
- **Notify:** a `notify:<channel>` key in config `notify_channels` → `{"type": "activity", "activity": "notify_send", "inputs": {}, "config": {"channel": "fptchat", "recipients": ["owner"]}}` — `ACTIVITY_BY_SKILL_TYPE["notify"]` + `_mcp_compose.NOTIFY_CONFIG` (the composer's one spec; no new notify code). Owner only ⇒ no approval; extras stay the runtime R-15 gate. A configured channel ≠ `fptchat` ⇒ `BuildError`. A notify key not in the config stays "cần skill mới".
- **Split:** no single definition answers the row ⇒ parts by greedy cover (`match`'s own pick on what is left), notify keys taken out first, sorted by first key position. One part ⇒ unchanged `s<TT>_…` / `#<TT>`. Several ⇒ `s<TT>a_…`, `s<TT>b_…`, `source_ref …#<TT>.<n>`, title `"<row> (<TT>.<n>)"`, `depends_on` chain; the row's place in the chain is unchanged (so every approval ancestor). Each part: its own definition's required params, or a `TODO_NEW_SKILL` with ONLY its key + the binding tools of that key. `partial` is no longer produced (status kept for `match`).
- **Numbers (fresh regen):** 305 rows → **366 steps**: mapped **209**, partial **0**, cần skill mới **110**, notify **4**, approval 37, human 6 (before: 106 / 51 / 105 / 0 rows).
- **Pilot (12 workflows): 0 new, 0 partial.** INC-13.1#2 = `s02_notify`. Split rows: W1-01#1 (3), W1-02#6 (3), INC-05.1#2 (3), INC-13.1#1 (2), SR-09.1#5 (2), SR-06.1/07.1 #1, #4, #5 (2 each).
- `pack_lint drafts/*.json`: by check `todo 563 · mcp_tools 156 · intent 134 · skill_ref 110 · golden 67 · loader 30 · rai 9`, `handoff 0`. mcp_tools rose (19 → 156) because 103 more steps now reference MCP definitions whose args are still `TODO_AUTHOR` (141 = "does not match pattern" on a `TODO_AUTHOR` value). loader 30 = TODO-class only (`checks`/`fields`/`left_on` = `TODO_AUTHOR`). No structural finding from notify/split/handoff.

## 2. Empty-cell rule (P2 from S1a)
- **Reproduced:** `{"op":"==","value":""}` composed to `x == 0` → `[F,F,F,F]` on `["a","",None,"  "]`, and matched a numeric `0.0`.
- **Root:** `operations/_conditions.compose_one` and `_conditions_vectorised._one_mask` (both) mapped an empty value to the đối-soát `0` ("missing value defaults to 0"); `'null'` matched only null, never `""`. Why not caught: parity tests only compared the two engines with each other, never against empty cells.
- **Fix (one rule, documented in `_conditions.py` docstring + schema):** on `==`/`!=`, value absent / `None` / blank / `'null'` ⇒ "cell is empty" = null (None/NaN/NaT) or text blank after strip. Per-row: `cell_text(col).strip() == ''`; vectorised: `isna | str.strip == ""`. Ordering comparators unchanged (no value ⇒ 0).
- **Callers checked (grep):** executor paths are only `transform` keep/drop_rows and `_detect_partition` (both through `conditions_mask`) — both get the rule. `test_contract_dead_end` uses `{"op":"!=","value":""}` meaning "Mail không rỗng" — was `!= 0` (kept all rows), now correct. NOT changed (report): `ai/_intake_filter_rules._compose_filter_predicate` (predicate-STRING path: comparator with no value ⇒ `!= 0`) and `ai/filter_complement_check._canon_value` (canonicalises `""` and `null` differently — conservative detector, false-negative only).

## 3. Dynamic handoff target (OQ-S1a-1)
- Contract: `handoff.inputs = {target_workflow, inputs, item_key, allowed_targets?}`. `target_workflow` = id or ONE `${<step>.<field>}` (repo binding form; `${steps.<id>.outputs.<f>}` is not a form this resolver has). Binding ⇒ `allowed_targets` required: non-empty list, literal ids, unique; a literal target with a list must be in it. Fail loud at compile (`HandoffStepError` → `PackValidationError`), at bind (schema `if/then`), at lint (`check_handoffs`: dynamic without list; entries ⊆ the pack's own workflow ids; `TODO_*` left to the todo check), at run.
- Activity payload adds `allowed_targets` (resolved list) + `target_binding` (raw ref). Run: value in list, else its tenant instance `pack_v2.instance_id(value, tenant, True)` in list (HO-shared allowlists are re-pointed, a lookup table yields canonical ids) ⇒ that id; else **`HandoffTargetNotAllowed`** (non-retryable, no run row); binding without list ⇒ `HandoffInputInvalid`; non-string/empty resolved target ⇒ `HandoffInputInvalid`. Loop/depth/permission/inputs/idempotency unchanged and run after.
- Draft W1-01#7 now has `params.allowed_targets: TODO_AUTHOR` (required param of `workflow_handoff`).

## Tests (PG :5434, mutex, `-n 0`)
- Final: `test_dwf_s1b_{gen,conditions,handoff}.py` + `test_dwf_pack_from_template.py` + `test_dwf_handoff.py` + `test_dwf_s1_library_defs.py` + `test_dwf_pack_lint.py` → **`244 passed in 29.65s`**.
- Regression (all 33 `test_dwf_*.py` + conditions/filter/intake-rule/teach-rec rule suites, `test_contract_dead_end`, `test_skill_spec_schema_sot`, `test_sot_closeout_a1`, `test_process_ir_compile`, `test_work_chain`, `test_op_family`, `test_mcp_gate`, `test_workforce_seed_pack`, `test_seed_worker_pack_cli`, `test_skill_types_registry`, `test_routes_mcp_credentials_triggers`, `test_teach_rec_notify`, `test_step_vocab`, `test_dsl`) → **`1 failed, 1129 passed in 126.58s`**. The 1 = `test_filter_complement_check.py::TestActivateBlocks::test_activate_succeeds_on_correct_complement` (`'_FakeConn' object has no attribute 'cursor'` in `activate_flow.py:500`) — **pre-existing**: red identically on a clean detached worktree at HEAD `1d72f065` (removed).
- `pack_from_template.py … --check` rc **0**; `pack_lint.py packs/library-*.json` rc **0**; `workflow_handoff` contract trial passes; ruff clean; `secret-scan.sh` on all touched files `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## Red-on-revert (reverted, run, restored)
| Revert | Result |
|---|---|
| `EMPTINESS_OPS = frozenset()` (empty rule off, both engines) | `51 failed, 11 passed` (conditions) |
| `cover` = one step per row | `4 failed` (gen + pack_from_template) |
| notify keys not recognised | `2 failed` (gen) |
| activity without `allowed_target` | `3 failed` (instance mapping, unlisted, binding w/o list) |
| compile: binding not treated as dynamic | `2 failed` |
| lint `check_handoffs` returns [] | `2 failed` |
| `pack_v2` does not re-point `allowed_targets` | `1 failed` |

## Autonomous decisions
- Absent / `None` / `""` / `'null'` value are ONE "empty" for `==`/`!=` (task: consistent); ordering keeps the documented 0 default (no producer found relying on it changing; scope minimal).
- `allowed_targets` is a REQUIRED param of `workflow_handoff` (every library handoff names its targets; a fixed target lists itself) — a definition cannot have an optional param (`apply_params` has no defaults). The op/step contract keeps it optional for a literal target (C-run tests and stored steps unchanged).
- A multi-key row whose keys have NO definition becomes N new parts (one op per skill), not one composite "new" step.
- Notify needs no generator-added approval: owner-only send (extras are a person's later choice, gated at send).

## Integration requests / for the orchestrator
- S1a test `test_dwf_s1_library_defs.PILOT_EXCEPTIONS = {"notify:fpt-chat"}` can become `set()` (S1b test asserts it strictly).
- Spec §Design T-2: drop "dùng định nghĩa gộp" for MCP rows; describe parts `#TT.n` and the notify step. ADR-0093 (Proposed): add the dynamic target + `allowed_targets` + `HandoffTargetNotAllowed`.
- CI seeding: `library-workflow` 1.0.0 content changed (uncommitted) — seed it fresh, not over an earlier S1a install.

## New debt (orchestrator to ledger)
- **P2** `ai/_intake_filter_rules._compose_filter_predicate`: guided predicate string with a comparator and no value ⇒ `!= 0` — same silent-wrong class for text columns; align with the empty-cell rule.
- **P3** `ai/filter_complement_check._canon_value`: `""` and `null` canonicalise differently though they now mean the same (missed complement pair only).
- **P3** dev in-process `Executor` still does not run `handoff` (C-run P2) — dynamic targets tested at activity + workflow-step level only, not through a real Temporal run (no kind in this slice).

## Versions
No new dependency. pandas / jsonschema / psycopg / temporalio as pinned; Context7 not used (no new library API) — `unverified` vs latest.
