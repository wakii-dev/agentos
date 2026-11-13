# digital-worker-factory — Stage 0B · slice B-defs (factory T-0c)

> 2026-10-24 · branch `feat/digital-worker-factory` · worktree `tmp/wt-factory` · nothing committed.
> Harness: **Tool** (shared library = registry of reusable capabilities) + **Validation** (contract trial gates `mark_tested`; usage values schema-checked at bind; publish only through the maintainer review) + **Governance** (owner = installing maintainer, from the call).

## Ranking (re-derived)
`gen-dwf-inventory.py`'s `definition_keys` over both xlsx templates (read-only, scratch script, `PYTHONPATH=docs/specs/_tools`) gives **the same 25 keys and counts** as the spec Top-25 table.
- **18 library definitions built:** 17 MCP + 1 generic rule-table `detect`, which serves both `detect` keys.
- **4 platform step types:** not library rows.
- **2 deferred:** Cowork web steps.

## Files
| File | What |
|---|---|
| `services/runtime/workforce_seed/packs/library-{jira-confluence,rsa,mail,ssc,fund-report,promotion,data-warehouse,ptt-notify,rules}.json` (new, 9) | 18 definitions, pack v2 library shape, `deployment: ho_shared [fptshop, long_chau]`, all `1.0.0`, **no `owner` / `built_by`**, no secret, `spec.provenance.library_key(s)` = inventory key(s) |
| `services/tests/_dwf_library_support.py` (new) | `contract_trial` (MCP on mock), `rule_trial` / `bind_usage` / `decide` (rule table), `trial`, `mark_tested_everywhere` |
| `services/tests/test_dwf_library_defs.py` (new) | 45 tests |
| `services/runtime/workforce_seed/skill_library.py` (**A-lib's, minimal**) | (a) `validate_library_entries`: a validator error whose path is EXACTLY a whole-token declared-parameter slot (`"checks": "${rules}"`) is deferred to bind time (`_parameter_slots`); every other path still validated. (b) `seed_library_entries(..., owner_sub)`: owner = installer; missing ⇒ `LibraryError`; a pack `owner` ≠ installer ⇒ `LibraryError`. 354 LOC. |
| `services/runtime/workforce_seed/loader.py` (**A-lib's, minimal**) | `seed_worker_pack(..., owner_sub=None)`; library pack: owner = `owner_sub or maintainer_sub`, none ⇒ `PackValidationError` before any write. 493 LOC. |
| `services/tests/_dwf_lib_support.py`, `test_dwf_lib_skill_refs.py` (**A-lib's tests, minimal**) | pass `owner_sub=MAINTAINER` on the 3 library installs that had no subject |
| `services/tests/test_workforce_seed_pack.py` (**not mine, minimal**) | naming test skips `pack_kind == library` (no `worker`). Another slice also edits this file; the hunks don't overlap. |

The MCP packs come from a scratch generator (not tracked) that reads effects, levels and schemas from `tools/mcp_mock/fixtures`. If the packs drift from the fixtures, the contract test catches it.

## Contract / shape (field by field)
- **MCP:** `skill_id` = `mcp_<server family>_<tool>` (family `-`→`_`, the 5 RSA servers = `rsa`). Entry fields:
  - `skill_id`, `version`, `status:"published"`, `mcp_server`, `tools:[tool]`;
  - `credential:"required"`, `delegation_level` (= fixture), `parameters[]` (= every `spec.inputs[].name`, required).
- **MCP spec:**
  - Read ⇒ `fetch` + op `fetch {source:"mcp", server, tool, idempotency:"none", arguments}`.
  - Write ⇒ `action` + op `tool_call {server, tool, idempotency:"run_step", arguments}`.
  - `arguments[k] = "${<input>}"`; `outputs` = the tool's `output_schema.required`.
  - `provenance.library_key = "mcp:<family>.<tool>"`.
- **Rule table** `rule_table_decision@1.0.0`:
  - Entry: `skill_type: detect`, `credential:"none"`, `parameters:[rules (required)]`.
  - Inputs: `facts` (table, `source: skill`) and `rules` (array, `source: const`).
  - Op: `detect {emit:"exceptions", checks:"${rules}", input_ref:"facts"}`. Output `decisions` = matched rows + `check_id` (the decision = rule id) + `reason` + `severity`.
  - `provenance.library_keys = ["detect:kết luận pl/label/hướng xử", "detect:quyết định"]` (`library_key` = the first).
  - A rule is `{id, conditions[]+match | predicate, reason, severity}` (`params_detect`).
  - Usage: `"params": {"rules": [...]}`. `resolve_step` validates the filled spec with the ONE skill-spec validator, so a malformed or missing table ⇒ `LibraryError` (seed refused).
- **Lifecycle per row:**
  1. `seed_worker_pack(pack, owner_sub|maintainer_sub=<maintainer>)` ⇒ row `draft`, owner = maintainer.
  2. The trial runs, then `mark_tested(signature = gate_signature(spec))` ⇒ `tested`.
  3. `seed_worker_pack(..., maintainer_sub=…)` ⇒ `published`, `visibility='ho'`, same `definition_hash` in both tenants.

## Definitions
| Definition id@version | Kind / server.tool | Usages (wf) | Test |
|---|---|---|---|
| `mcp_jira_confluence_jira_add_comment@1.0.0` | action · jira-confluence.jira_add_comment (L2) | 41 (29) | `test_definition_contract_on_the_mcp_mock[mcp_jira_confluence_jira_add_comment]` |
| `rule_table_decision@1.0.0` | detect · rule table (no MCP) | 28+5 (33) | `test_rule_table_decision_decides_deterministically`, `test_a_malformed_rule_table_fails_loud[×5]`, `test_an_unbound_rule_table_fails_loud` |
| `mcp_rsa_get_order@1.0.0` | fetch · rsa-by-project.get_order | 27 (18) | `…[mcp_rsa_get_order]` |
| `mcp_jira_confluence_add_attachment@1.0.0` | action · jira-confluence.add_attachment (L2) | 24 (24) | `…[mcp_jira_confluence_add_attachment]` |
| `mcp_jira_confluence_jira_get_attachment@1.0.0` | fetch · jira-confluence.jira_get_attachment | 13 (13) | `…[mcp_jira_confluence_jira_get_attachment]` |
| `mcp_jira_confluence_jira_get_issue@1.0.0` | fetch · jira-confluence.jira_get_issue | 13 (10) | `…[mcp_jira_confluence_jira_get_issue]` |
| `mcp_mail_send_mail@1.0.0` | action · mail.send_mail (L2) | 9 (5) | `…[mcp_mail_send_mail]` |
| `mcp_rsa_get_customer@1.0.0` | fetch · rsa-by-project.get_customer | 8 (6) | `…[mcp_rsa_get_customer]` |
| `mcp_fund_report_list_fund_lines@1.0.0` | fetch · fund-report.list_fund_lines | 5 (5) | `…[mcp_fund_report_list_fund_lines]` |
| `mcp_promotion_get_voucher_status@1.0.0` | fetch · promotion.get_voucher_status | 5 (4) | `…[mcp_promotion_get_voucher_status]` |
| `mcp_mail_search_messages@1.0.0` | fetch · mail.search_messages | 4 (4) | `…[mcp_mail_search_messages]` |
| `mcp_ssc_search_tickets@1.0.0` | fetch · ssc.search_tickets | 4 (3) | `…[mcp_ssc_search_tickets]` |
| `mcp_data_warehouse_export_by_template@1.0.0` | fetch · data-warehouse.export_by_template (L3 read) | 3 (3) | `…[mcp_data_warehouse_export_by_template]` |
| `mcp_ptt_notify_list_messages@1.0.0` | fetch · ptt-notify.list_messages | 3 (3) | `…[mcp_ptt_notify_list_messages]` |
| `mcp_rsa_get_order_lines@1.0.0` | fetch · rsa-by-project.get_order_lines | 3 (3) | `…[mcp_rsa_get_order_lines]` |
| `mcp_rsa_get_return_order@1.0.0` | fetch · rsa-by-project.get_return_order | 3 (2) | `…[mcp_rsa_get_return_order]` |
| `mcp_rsa_get_vaccination_history@1.0.0` | fetch · rsa-vaccine.get_vaccination_history | 3 (3) | `…[mcp_rsa_get_vaccination_history]` |
| `mcp_ssc_get_ticket@1.0.0` | fetch · ssc.get_ticket | 3 (3) | `…[mcp_ssc_get_ticket]` |
| — `approval:role` (28) · `form_upload:file` (4) · `mapping:gắn` (4) · `notify:fpt-chat` (4) | **platform step type** (see Autonomous decisions) | | `test_platform_steps_have_no_op_and_deferred_keys_are_external` |
| — `action:thực hiện` (9) · `fetch:tra web/app fptshop` (6) | **deferred** (see below) | | same |

All 18 definitions are also covered by these PG tests:
- `test_trial_then_maintainer_review_publishes_the_18_definitions`: trial → mark_tested → publish in both tenants; equal hash; usage resolves; the rule table binds and decides; a malformed table is refused by `resolve_step`.
- `test_loading_the_library_twice_is_idempotent`.
- `test_a_library_install_without_a_maintainer_is_refused`.
- `test_a_pack_owner_other_than_the_installer_is_refused`.
- `test_an_untested_definition_is_never_published`.
- `test_every_definition_declares_its_inventory_keys`.

## Tests (real output, PG :5434 under the lock)
- `pytest test_dwf_library_defs.py -n 0` → **`45 passed in 9.04s`**.
- Neighbours, before the provenance edit: `test_dwf_library_defs, test_dwf_lib_{pack_v2,skill_refs,set_published,skill_review,shared_instances,intent_origins}, test_dwf_worker_pack_schema, test_workforce_seed_pack, test_column_flow_gate, test_skills_lifecycle, test_mcp_mock_contract, test_dwf_pack_lint, test_dwf_lib2_loader_servers` → **`361 passed in 45.35s`**.
- After adding `provenance.library_key`: `test_dwf_library_defs, test_dwf_pack_from_template, test_dwf_pack_lint, test_column_flow_gate, test_workforce_seed_pack` → `1 failed, 191 passed`.
  - The one red is `test_checked_in_drafts_match_a_fresh_run`, the expected drift: the drafts and report are regenerated by the orchestrator.
- `scripts/pack_from_template.py --template ams=… --template hr=… --check` → `drift: docs/_handoff/digital-worker-factory-stage-0b-gen-mapping.md`.
  - Fresh in-process counts (nothing written): **mapped 55 · partial 51 · needs-new 156** · approval 37 · human 6.
  - The library is read as 18 keyed definitions from 9 packs.
  - The counts equal the checked-in report, so the drift is in the report text only.
- `scripts/pack_lint.py packs/library-*.json` → 9× OK, rc 0.
- ruff clean on every changed .py file.
- `secret-scan.sh` on the packs, tests and the 2 loader files → `BLOCK=0 WARN=0 INFO=0 CLEAN`.
- R-3 grep on the packs → 0.

## Red-on-revert (each reverted, run, restored → green)
| Break | Result |
|---|---|
| parameter-slot deferral off (`errors = list(result.errors)`) | **31 failed** (the rules pack refused at load) |
| `library-rules` `emit` → `summary` | **3 failed** (`test_rule_table_decision_decides_deterministically`, publish, idempotency) |
| loader owner fallback `or 'skill-library'` | **1 failed** (`test_a_library_install_without_a_maintainer_is_refused`) |
| `library-ssc` `get_ticket` argument `ticket_id`→`ticket` (earlier pass) | **3 failed** |
| spec output the tool lacks / level below the tool | `test_the_trial_catches_a_definition_that_drifts_from_the_tool` |
| naming-test skip removed | **1 failed** (KeyError `worker`) |

## Autonomous decisions (orchestrator, 2026-10-24, for the spec)
- **Platform step types** (`approval`, `notify`, `form_upload`, `mapping`) are NOT library packs. A workflow uses the platform step type with params:
  - `approval` step (`approver_role`);
  - `notify` → `notify_send` activity;
  - upload input;
  - `mapping` step.
  - Basis: empty op-family ⇒ `gate_signature` None ⇒ the step can never pass the tested gate.
- **`detect`:** ONE generic `rule_table_decision`; the rule table is a usage parameter, schema-validated at bind. It is not one definition per rule set (§3.2).
- **Owner/maintainer** come from the install call (`owner_sub` / `maintainer_sub`). Packs carry no owner; a missing subject fails loud, and a pack owner that conflicts with the call fails loud.
- **RSA** definitions bind `rsa-by-project` (the alias server, one contract). `get_vaccination_history` exists only on `rsa-vaccine`, so it binds there.
- **`anyOf` tools** take one lookup key in v1.0.0: `get_customer`→`customer_code`, `get_return_order`→`order_code`, `get_voucher_status`→`voucher_code`. A phone-keyed variant can come later as its own definition.
- **Only required tool arguments** are declared. The binder has no "unset" for optional ones.
- **Library packs carry no `mcp_servers`.** Worker packs declare the servers (A-lib OQ-4).
- **`spec.provenance.library_key(s)`** is set on all 18 definitions, at B-gen's request.

## Deferred
- **`action:thực hiện` (9) and `fetch:tra web/app fptshop` (6):** both run through the Cowork extension on an external site. That needs one definition per EXTERNAL key, built once a recording exists (`tool_call` / `fetch` with `source: recording` + `recording_id`), so neither is built now.

## Open questions
- **OQ-D3:** the fixture declares the writes L2 (`jira_add_comment`, `add_attachment`, `send_mail`); the mcp gate still runs writes at `max(tool, L3)` behind approval. Confirm against A-mock's note that A-port's server says L3.

## Integration requests
- **T-2 / B-gen:** match on `spec.provenance.library_key(s)`. MCP ids also follow `mcp_<family>_<tool>`. Platform step types → native steps. Regenerate the drafts and the mapping report (drift expected).
- **`scripts/seed_worker_pack.py` (CLI):** it has no `--maintainer-sub`/`--owner-sub` and assumes a worker pack (`tenant_id`, worker plan). Library packs need those args before CI seeding.
- **CI seeding (final stage):** `seed_worker_pack(library-*, owner_sub=<B>)` → trial + `mark_tested` → `seed_worker_pack(..., maintainer_sub=<B>)`.

## New debt (orchestrator to ledger)
- P2: no production runner for the contract trial (it lives in tests only). It needs a maintainer CLI or route: trial on the mock (later the real server) → `mark_tested`.
- P2: seed CLI does not support library packs (see above).
- P3: the MCP pack generator lives in scratch; track it under `scripts/` if the definitions grow.
- P3: `_dwf_library_support` imports `_example` from `test_mcp_mock_contract` (a helper living in a test module).
- P3: required library `parameters` are not enforced by name at bind time. An unfilled whole-token slot still fails through the validator, but an unfilled scalar `${x}` becomes a run input (existing A-lib behaviour).

## Versions
No new dependency. jsonschema + referencing from `.venv` (as A-schema). Context7 n/a (no new library/API).
