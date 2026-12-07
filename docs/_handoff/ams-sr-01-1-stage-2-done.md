# ams-sr-01-1 — Stage 2 done (Agent C: golden, pack test, existing tests, mock, contract doc)

Run in `d:\FRT\agentos\tmp\wt-2724` with `PYTHONUTF8=1`, `d:\FRT\agentos\.venv\Scripts\python.exe`, `pytest --noconftest -o addopts=""`. Nothing is committed. Scratch scripts are in `tmp/` (gitignored: `gen_golden.py`, `run_golden.py`, `redlist.py`). The baseline worktree `d:\FRT\agentos\tmp\wt-base-2724` (detached `origin/ci`, 28a26be8) was created for the red lists and removed afterwards (`git worktree list` no longer shows it).

I did not edit any Stage-1 pack or fragment file. `pack_lint` on the W5 pack and on the W1 pack: 0 findings. `check_pack_versions.py`: exit 0, and `--base origin/ci`: exit 0 (both re-run at the end of this stage).

## One change outside the stage list (needed for the golden to read back after a write)
The workflow reads both profiles after the writes and only says `updated` when the read-back shows the code in the right place. The mock `rsa-by-project.get_customer` answered every call from one canned profile (it had no `records` and no `reflects`), so the golden could not express «two different customers» or «the write is visible in the next read». Two small changes:
- `tools/mcp_mock/fixtures/rsa-by-project.json`, tool `get_customer`: added `"records": {"by_argument": "customer_code", "field": "customer_code"}` (profile per seeded code; nothing seeded ⇒ answers exactly as before) and `"reflects": [{"write": "rsa-vaccine.update_customer", "match": {"customer_code": "customer_code"}, "set": {"tcqg_code": "${changes.tcqg_code}"}}]`.
- `tools/mcp_mock/reflects.py`: a template `${…}` may now be a dotted path into an object argument of the write (`${changes.tcqg_code}`); a missing key still fails loud, a present `null` is a value. `check_reflect_targets` checks the root argument of a dotted path. Test: `test_mcp_mock_reflects.py::test_a_template_may_read_a_field_of_an_object_argument_of_the_write` (new).
This ships with the mock image: for E2E on CI the mock pods need a rebuild (Stage 3 / T-5). Not run against a real mock pod.

## Files changed in this stage
| File | What |
|---|---|
| `services/tests/fixtures/workflow_golden/wf_ams_sr_01_1.jsonl` | rewritten: 12 cases (table below), CRLF like the other goldens |
| `services/tests/fixtures/workflow_golden/wf_ams_sr_01_1_broken.jsonl` | rewritten: one deliberately wrong case |
| `services/tests/test_ams_2724_sr011_pack.py` | new, 14 tests |
| `services/tests/test_s3_w5_pack.py` | SR-01.1 added to the `replaced` set of the generator-draft comparison; the `len(updates) == 2` pin, the `SAME` guard and the `s02c_compare` (keyed_reconcile) pins are now SR-01.2 only; for SR-01.1 only «every write waits for the approval's guard» is kept; docstring of the other tests untouched |
| `services/tests/test_s3_w5_golden.py` | `test_two_codes_of_different_customers_neither_ask_nor_write` parametrised on `wf_ams_sr_01_2` only (SR-01.1 has no `s02c_compare`; its different-customer path is a golden case). The case lists need no change: `WORKFLOWS` still has `wf_ams_sr_01_1`, and the test reads the golden files |
| `services/tests/test_ams_2655_sr151_pack.py` | pack tables are `{ams_w5_conclusions, ams_w5_tcqg_conclusions}` |
| `services/tests/test_ams_2403_agent_comments.py` | `CALLER_INVENTORY` + 2 entries (`…json::wf_ams_sr_01_1::s00r_required` in the pack and in `authoring/fragments/wf_ams_sr_01_1.json`) |
| `services/tests/test_ams_2474_comment_one_conclusion.py` | `REPLY_NOTE_HANDOFFS` + `(W5, "wf_ams_sr_01_1", "s09_handoff")` |
| `services/tests/test_mcp_mock_reflects.py` | + 1 test (dotted path) |
| `tools/mcp_mock/reflects.py`, `tools/mcp_mock/fixtures/rsa-by-project.json` | see above |
| `docs/integrations/mcp-tool-contracts.html` | regenerated with `docs/integrations/_tools/build_mcp_tool_contracts.py` (see below) |

`docs/integrations/_tools/build_mcp_requirements.py` was not run: `test_mcp_requirements_doc.py` is green without it.

## Golden `wf_ams_sr_01_1.jsonl` (all data synthetic)
Codes: right `LP202612040000000101`, other `LP202612040000000102`, TCQG `790000000000101` (second code `790000000000202` for conflict), masked phone `090****131`, profile name `Ng*** V** M**`, birth year 1990. Tickets use the real VADS table text (`||*Shop*|58123|`, `||*Mô tả*|…|`, `||*Lý do*|…|`, `||*Người báo*|…|`, `||*OA*|…|`), keys `VADS-9101…9112`, `TADS-9110`; none of the real tickets (VADS-35047 …) is copied. Image row: `chung_tu_1.jpg` (id 90011, `image/jpeg`) in the Jira record's `attachments`. Profiles are mock `records` of `rsa-by-project.get_customer` keyed by `customer_code`. `thresholds.decision_strict_min` 1.0. `mock_servers`: `jira-requester-read`, `rsa-by-project`, `rsa-vaccine`. I left out `agentos-tool-invocations` (`http://ledger.test`, as SR-18.1 does): the workflow never writes a comment, and listing it makes `test_workflow_golden_run.py::test_every_golden_controls_a_mock_that_exists` red for this golden the same way it already is for SR-04.2 / 13.1 / 15.1 on baseline.

| id | kind | expected check_id | approvals / writes |
|---|---|---|---|
| `updated_after_approval` | updated_after_approval | `s06_result` `updated` (`s02b_detect` `ready_to_write`); handoff `wf_ams_w1_02`, no PL, no assignee | human_approvals 1, writes_before_approval 0, writes 2, `update_customer` 2, `get_customer` 4 |
| `rejected_no_write` | rejected | `s02b_detect` `ready_to_write` (card shown, rejected); `s04a_update_customer` and `s09_handoff` not present | human_approvals 1, writes 0, `update_customer` 0, `get_customer` 2 |
| `different_customer` | different_customer | `different_customer`; PL Vaccine, assignee Truclt; handoff W1-02 | approval step skipped, human_approvals 0, writes 0, `get_customer` 2 |
| `not_found` | not_found | `not_found` (right code returns an empty masked name); PL Vaccine, Truclt | as above |
| `conflict` | conflict | `conflict` (right code holds `…202`); PL Vaccine, Truclt | as above |
| `nothing_to_do` | nothing_to_do | `nothing_to_do`; no PL; handoff W1-02 | approval skipped, writes 0, `get_customer` 2 |
| `need_info_one_code` | need_info | `s00b` state `need_info`, `s06_result` `need_info`; assignee = requester `nv.mau24`, `confirmed` False, no PL | `get_customer` 0, writes 0, approval skipped |
| `need_info_two_unlabelled_codes` | need_info | same as above | same |
| `need_info_no_image` | need_info | same as above (no attachments) | same |
| `out_of_scope_project` | out_of_scope | project TADS: `s00b` state `out_of_scope`, `s06_result` `out_of_scope`, `run.status` `degraded` (declared), `s09_handoff` not present | no RSA call, writes 0 |
| `typed_inputs_win` | updated_after_approval | typed `customer_code`, `customer_code_other`, `tcqg_code`, `attachment_id` win over different codes/TCQG in the ticket; `s00b` `cc`/`cco`/`tcqg` = typed values; `updated` | human_approvals 1, writes 2, `get_customer` 4 |
| `masked_phone_in_no_text` | updated_after_approval | `updated`; exact `ticket_note`, `reply_result`, `reply_cause` pinned (no phone) | human_approvals 1, writes 2 |

`wf_ams_sr_01_1_broken.jsonl`: `broken_sr011_updated_after_rejection` — AMS rejects, the case expects two writes, `updated`, and the W1-02 card.

## What `test_ams_2724_sr011_pack.py` pins (14 tests)
Fragment replaces the draft (overlay `deploy: false`, shipped == fragment on id/name/version/status/data_classes/data_purpose/golden/step ids); pack declares what the fragment calls (servers, `update_customer` L3, tables == the two, `ams_required_fields` external); writes only after `s03_approval` (depends_on, order, guard, params: other code with `tcqg_code: null` first, then right code with the TCQG, `s04b` only after `s04a.succeeded == 1`); on the fake engine the MCP call order is read right, read other, update OTHER null, update RIGHT TCQG, read right, read other; a rejection makes the two reads and nothing else; no `add_comment` / `jira_update` / confluence skills, no `extract` / `llm_generate`; one `workflow_handoff` (`s09_handoff`, single_card, item_key, item_version, W1-02 only); no phone in `s03/s07/s08/s09` definitions and no phone input; the masked phone is in the read output (not vacuous) and in none of `s06/s06b/s07/s08/s09` outputs nor in the resolved approval card; table `ams_w5_tcqg_conclusions` (PL Vaccine + Truclt for the three no-write cases, none for the others, same columns as `ams_w5_conclusions`, the shared table has no SR-01.1 row); W1 `ams_required_fields` four SR-01.1 rows with unnamed-group patterns (table 1.10.0, W1-01 1.94.1) and the real skill on examples: both labelled ok («đúng/còn lại» and «cần gắn/cần gỡ»), one code / two unlabelled codes / no image missing.

## Commands and results
Golden on the fake engine (`tmp/run_golden.py`, same call as `test_s3_w5_golden.py::run_golden`, tenant `long_chau`):
- `wf_ams_sr_01_1.jsonl` → exit 0; decision_strict 1.0, evidence_rate 1.0, unapproved_writes 0, http_5xx 0, pii_hits 0, 12/12 cases strict.
- `wf_ams_sr_01_1_broken.jsonl` → exit 1; decision_strict 0.0.
Both are also asserted by `test_s3_w5_golden.py::test_golden_passes_and_the_broken_set_exits_non_zero[wf_ams_sr_01_1]` (green).

Red-list comparison. `tmp/redlist.py <tree> <out>` runs each file below separately in the tree and lists FAILED/ERROR ids: `test_s3_w5_golden`, `test_s3_w5_pack`, `test_ams_2724_sr011_pack`, `test_ams_2655_sr151_pack`, `test_ams_2652_sr181_pack`, `test_ams_2172_sr131_pack`, `test_ams_2465_sr042`, `test_ams_2333_required_data`, `test_ams_2394*`, `test_ams_2463*`, `test_ams_2403*`, `test_ams_2474*`, `test_ams_2482_handoffs_into_w1_02`, `test_pack_include_blocks`, `test_mcp_tool_contracts_doc`, `test_workflow_golden_*`, plus (because of the mock change) `test_mcp_mock_*` and `test_mcp_requirements_doc`. 33 files each.

Red on the clean `origin/ci` baseline and on this branch (the SAME 15 ids, compared by id, no id red only on the branch):
```
ERROR  test_ams_2403_agent_comments_pg.py::test_golden_rerun_loads_postgres_history_and_reaches_8b       (PG)
ERROR  test_ams_2403_agent_comments_pg.py::test_successful_comment_ledger_scope_across_writers          (PG)
ERROR  test_mcp_mock_contract.py::test_installed_registry_rows_deep_equal_the_mock_descriptors          (PG)
ERROR  test_s3_w5_pack.py::test_installs_and_publishes_only_once_bound                                  (PG)
FAILED test_ams_2403_agent_comments.py::test_caller_inventory_is_pinned
FAILED test_ams_2474_comment_one_conclusion.py::test_every_reply_and_note_handoff_into_w1_02_is_covered_here
FAILED test_ams_2474_comment_one_conclusion.py::test_the_fixed_use_cases_are_republished_with_a_changelog[ams-w4-channel-integration-check-wf_ams_inc_02_3-1.9.0]
FAILED test_mcp_mock_scan_samples.py::test_every_served_image_is_a_known_scan_sample
FAILED test_workflow_golden_run.py::test_every_golden_controls_a_mock_that_exists[wf_ams_sr_04_2.jsonl]
FAILED test_workflow_golden_run.py::test_every_golden_controls_a_mock_that_exists[wf_ams_sr_04_2_broken.jsonl]
FAILED test_workflow_golden_run.py::test_every_golden_controls_a_mock_that_exists[wf_ams_sr_13_1.jsonl]
FAILED test_workflow_golden_run.py::test_every_golden_controls_a_mock_that_exists[wf_ams_sr_15_1.jsonl]
FAILED test_workflow_golden_run.py::test_every_golden_controls_a_mock_that_exists[wf_ams_sr_15_1_broken.jsonl]
FAILED test_workflow_golden_run_env.py::test_password_file_reads_both_account_shapes
FAILED test_workflow_golden_run_env.py::test_password_file_wins_over_the_env_and_needs_no_local_host
```
Not red on the branch that is red on baseline: none. Red on the branch only: none (after the fixes below). Two inventory tests (`2403 caller inventory`, `2474 handoff inventory`) are red on baseline because the SR-15.1 / SR-18.1 / SR-17.1 / INC-02.2 owners did not add their entries (2403 baseline: SR-18.1 ×4, SR-17.1 ×2 added; 2474 baseline: INC-02.2, SR-15.1, SR-18.1 added). I added only the SR-01.1 entries; the tests stay red for the baseline reasons (checked on the assertion messages after my entries went in: the leftover «added» list of 2403 is exactly the 6 baseline ids, SR-18.1 ×4 and SR-17.1 ×2; the leftover extras of 2474 are exactly INC-02.2 / SR-15.1 / SR-18.1; no SR-01.1 id is left in either). I did not add the other owners' entries.

What was red on the branch before the fixes in this stage (all now green): `test_s3_w5_pack.py::test_only_author_data_differs_from_the_generator_draft` (expected), `test_ams_2655_sr151_pack.py::test_the_pack_declares_what_the_fragment_calls` (expected), `test_s3_w5_golden.py::test_two_codes_of_different_customers…[wf_ams_sr_01_1]`, `test_s3_w5_pack.py::test_the_rsa_update_follows_an_ams_approval_on_the_same_condition[wf_ams_sr_01_1]`, `test_mcp_tool_contracts_doc.py::test_build_is_deterministic_and_committed_file_is_current`, `test_workflow_golden_run.py::test_every_golden_controls_a_mock_that_exists[wf_ams_sr_01_1*.jsonl]` (cured by dropping the ledger mock, see above).

Final per-file results on the branch: `test_s3_w5_golden` 24 passed; `test_s3_w5_pack` 8 passed, 1 skipped (workbook), 1 PG error; `test_ams_2724_sr011_pack` 14 passed; `test_ams_2655_sr151_pack` 8; `test_ams_2652_sr181_pack` 63; `test_ams_2172_sr131_pack` 70; `test_ams_2465_sr042` 19; `test_ams_2333_required_data` 84; `test_ams_2394_inc211_required_fields` 27; `test_ams_2463_sr051_required_fields` 21; `test_ams_2482_handoffs_into_w1_02` 9; `test_pack_include_blocks` 21; `test_mcp_tool_contracts_doc` 4; `test_workflow_golden_run` 366 passed + 5 baseline reds; `test_workflow_golden_score` 37; `test_workflow_golden_attribution` 6; `test_mcp_mock_*` all green except the 2 baseline reds (reflects: 11 passed after my added test; the red-list run itself saw 10 because the test was added after it started — re-run alone: 11 passed). Test counts differ from the baseline in a few files (e.g. SR-18.1 test 66 vs 63, `test_s3_w5_golden` 25 vs 24) because `origin/ci` is 9 commits ahead of the branch's merge-base (a378b972) and because SR-01.1 left a parametrisation; the red ids are identical.

## Contract document delta
Built with `python docs/integrations/_tools/build_mcp_tool_contracts.py` (it rewrites `docs/integrations/mcp-tool-contracts.html`). Baseline test is green, so the committed file == baseline output; the diff (58 insertions, 46 deletions, word diff checked) is only what this change causes: `jira_get_issue` «Dùng bởi 19 workflow» (was 18), the SR-01.1 step rows (`s00a…s05b` replace `s01/s02a/s02b/s02c/…`), the `wf_ams_sr_01_1/…` step references. `mcp_get_customer` / `update_customer` field tables unchanged apart from SR-01.1 step names.

## Not verified / limits
- `not_found` is modelled as the profile with an empty `full_name_masked` (what `s02a_compare` treats as not found, Stage-1 design). I did not check what the real `rsa-by-project.get_customer` returns for an unknown code (a 404 tool error would end in `read_failed`, not `not_found`).
- The durable engine, Temporal, the real hub, PG tests (`test_s3_w5_pack` install/publish, `test_ams_2403_agent_comments_pg`), E2E through W1-01 on CI: not run. The fake engine does not store approval payloads, so the card text is checked by resolving the compiled step's payload on the run variables (`_card_text` in the test).
- The mock change is not deployed anywhere; a mock image rebuild is needed before the CI E2E (T-5).
- `scripts/lint-guardrails.sh` could not run here (bash on this machine chokes on its CRLF line endings: «syntax error near unexpected token `{\r`»); `ruff check` on every changed Python file: clean. No secret scan run (nothing committed).
- The `tmp/` scratch scripts are not part of the change.
- Baseline is `origin/ci` as the local ref stood (28a26be8), not the branch's merge-base; the red ids are identical anyway.
