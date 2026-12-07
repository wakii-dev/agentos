# ams-sr-18-1 — stage 2 done (issue #2652)

Spec `docs/specs/ams-sr-18-1.html`. Worktree `tmp/wt-2652`, branch `feat/2652-ams-sr-18-1`, base `origin/ci` 3ae6fafa. Nothing committed, nothing pushed. Stage-1 work left as it was.

`wf_ams_sr_18_1` **1.2.7 → 2.0.0**, hand-written fragment in pack W5 (`ams-w5-customer-vaccination-data`, `pack_version` stays 1.0.0 as SR-04.2 / SR-15.1 did). Read-only on RSA. One hand-off, to W1-02. No `jira-confluence`.

## Files changed (stage 2 only)

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/authoring/fragments/wf_ams_sr_18_1.json` (new, the file kept from the interrupted run, reviewed and corrected) | the workflow + `mcp_servers` (vac-customer-read) + `external_tables` |
| `.../packs/authoring/ams-w5-customer-vaccination-data.json` | `include_workflows` + `wf_ams_sr_18_1`; the 1.2.7 authored values replaced by `{"deploy": false}` (SR-15.1 convention); one comment line in `pack._comment` |
| `.../packs/ams-w5-customer-vaccination-data.json` (finished) | `wf_ams_sr_18_1` replaced in place, server `vac-customer-read` added, one comment line (see «Deviations» 1) |
| `services/tests/fixtures/workflow_golden/wf_ams_sr_18_1.jsonl` | 13 cases (was 3) |
| `services/tests/fixtures/workflow_golden/wf_ams_sr_18_1_broken.jsonl` | 2 cases the runner must reject |
| `scripts/e2e/fixtures/pack_goldens.json` | one row `wf_ams_sr_18_1` (tenant `long_chau`) |
| `docs/specs/_tools/dwf-tool-bindings.json` | rows `SR-18.1#1` (`vac-customer-read.searchVaccineCustomer`, verdict ok) and `SR-18.1#2` (no tool, `should_not_call`); byte-identical elsewhere (CRLF kept) |
| `services/tests/test_ams_2652_sr181_pack.py` (new) | 72 tests |
| `services/tests/test_s3_w5_pack.py` | `wf_ams_sr_18_1` added to the «replaced by a fragment» set; `vac-customer-read: user` added to the token-strategy expectation |
| `docs/_handoff/ams-sr-18-1-stage-2-done.md` | this file |

Not touched: W1 packs, `library-*.json`, `vac-customer-read.json`, drafts (SR-15.1 left the draft in place with `deploy: false`; so did I), `jira-requester-read` mock fixture and `_vac_tickets.py` (the golden carries its synthetic VADS tickets inline as the SR-02.1-VAC golden does; nothing needed appending), RAI json (no test demanded it), `dwf_catalog.py` (stage 1 already lists the server).

## Final step list

| Step | Skill @ version | Notes |
|---|---|---|
| `s00a_jira_get_issue` | `mcp_jira_requester_read_jira_get_issue@1.1.0` | `jira-requester-read`, `skill_owner_secret` |
| `s00r_required_agent_comments` | `ticket_agent_comments@1.0.0` | |
| `s00l_comment_history` | `ams_ticket_required_check@1.2.0` | |
| `s00l_line_values` | `column_derive@1.0.1` | rows of `ams_required_fields` for `SR-18.1` |
| `s00r_required` | `ams_ticket_required_check@1.2.0` | gate rows image / shop_code / customer_code |
| `s00v_requester_version` | `ams_requester_version@1.1.0` | evidence pattern `…-(check\|evidence)-run_<16 hex>.png` |
| `s00b_ticket_facts` | `column_derive@1.0.1` | all LCV / TCQG codes with the gate's own pattern, keyword, Monitor email, `ready`, `lookup` (one row) |
| `s01a_search_vaccine_customer` | `mcp_vac_customer_read_search_vaccine_customer@1.0.0` | `for_each` over `lookup`, `actor_from` Monitor email, `max_items 1`, `on_item_error continue`; `vac-customer-read` = `item_actor_sso` |
| `s01b_customer_facts` | `column_derive@1.0.1` | total, codes of the customer, `bad_kinds`, `verdict`, evidence rows |
| `s02a_detect` | `rule_table_decision@1.1.0` | 7 exclusive rules, one per verdict |
| `s02c_evidence` | `table_evidence_image@1.1.0` | matched / mismatch only; `vac-customer-check-${run_id}.png`; `on_item_error continue` |
| `s02d_ticket_text` | `column_derive@1.0.1` | `ticket_note`, `reply_result/cause/action/text/greeting`, `evidence_files`, `pl`, `assignee_team`, `reply_only`, `stop_reason` |
| `s02e_handoff` | `workflow_handoff@1.3.0` → `wf_ams_w1_02` only | `single_card`, `item_key ${issue_key}:conclusion`, `item_version` from `s00v` |

No step targets `wf_ams_w1_04`, no `mcp_jira_confluence_*` skill, no approval step, no `approver_role`. `data_classes` = customer_personal_data, health_data, ticket. Inputs: `issue_key`, `project_key`, `issue_type` (derived as SR-15.1) + the shared W1-01 `handoff_only` list copied from SR-15.1 (`customer_code` and `dose_info` are optional there, see Deviations 2). Pack server `vac-customer-read`: transport aegis, `token_strategy user`, L0, `allow_tools [searchVaccineCustomer]`, mock base URL. Pack-level `jira-confluence` entry kept (other UCs use it).

## Verdict → branch

| Verdict | Condition (`s01b_customer_facts`) | `s02c` image | `s02e` hand-off to W1-02 | Run status |
|---|---|---|---|---|
| `matched` | total = 1 and every code kind on the ticket has the system code among its ticket codes (case / space blind); a kind the ticket does not write is not checked | yes | `pl Vaccine`, `assignee_team rsa_vaccine`, `monitor`, `evidence_files`, `ticket_note`, `reply_result/cause`; `reply_only false`; no epic | succeeded |
| `mismatch` | total = 1, at least one written kind differs (`bad_kinds` = mã LCV and/or mã TCQG) | yes | `reply_only true`, `reply_text`/`reply_action` naming the kind, `reply_result/cause`, `evidence_files`; `pl ''`, `assignee_team ''` | succeeded |
| `no_customer` | total = 0 | no | `reply_only true`, `reply_text`, `reply_result/cause`; no evidence, no pl | succeeded |
| `many_customers` | total > 1 | no | none (guard false) → degraded `many_customers` | degraded |
| `read_failed` | tool error / `status ≠ succeeded` / no `total` / ticket unread | no | none → degraded `read_failed` | degraded |
| `missing_info` | W1 gate not complete (image, shop, or no code) | no (0 RSA calls) | none → degraded `missing_info` | degraded |
| `no_monitor` | no Monitor email (0 RSA calls) | no | none → degraded `no_monitor` | degraded |

Guard of `s02e_handoff` = verdict in matched / mismatch / no_customer. Each degrade case carries `${…stop_reason}`, an actionable sentence.

## Handoff contract: key → W1-02 input (both sides checked by `test_w1_02_accepts_and_consumes_every_key_the_hand_off_sends`)

| `handoff_inputs` key | W1-02 input (finished W1 pack, 1.56.0) | Read by a W1-02 step |
|---|---|---|
| `issue_key`, `project_key`, `issue_type` | required inputs | yes |
| `pl` | `pl` | `s00_run_inputs` |
| `assignee_team` | `assignee_team` | `team_handover` (⇒ Assignee from `ams_team_pic`) |
| `monitor` | `monitor` | yes |
| `ticket_note` | `ticket_note` | yes |
| `evidence_files` | `evidence_files` (array) | yes |
| `reply_result`, `reply_cause`, `reply_action`, `reply_greeting`, `reply_text` | same names | `reply_run` / W1-04 hand-over |
| `reply_only` | `reply_only` (boolean) | guards of the narrative and comment steps |

`business_keys` = assignee_team, pl, monitor, reply_cause, reply_result (all present in `handoff_inputs`). No `epic`, no `labels` (W1-02 reads «no epic» as the project default). No new handoff option key.

## Golden and runner

`wf_ams_sr_18_1.jsonl`, 13 cases, all strict: `matched_lcv_and_tcqg`, `tcqg_only_matched`, `lcv_only_matched`, `two_tcqg_one_matches`, `so_23_digits_is_not_a_tcqg_code`, `code_supplied_at_run_time_wins`, `mismatch_tcqg`, `no_customer`, `many_customers`, `read_failed`, `missing_info_no_code`, `missing_info_no_image`, `no_monitor`. Every case pins `jira-confluence.jira_add_comment = 0`, `rsa-vaccine.update_customer = 0`, `writes = 0`, `human_approvals = 0`; RSA calls 1 (0 for missing_info / no_monitor); the verdict; the hand-off values.

Runner = `_golden_fake_engine.run_golden` (the one `test_s3_w5_golden.py` uses), offline, tenant `long_chau`:

- `wf_ams_sr_18_1.jsonl` → exit **0**, `decision_strict 1.0`, `evidence_rate 1.0`, `unapproved_writes 0`, `pii_hits 0`.
- `wf_ams_sr_18_1_broken.jsonl` (expects a W1-04 hand-off, `update_customer = 1`, `jira_add_comment = 1`; and a conclusion for `no_customer`) → exit **1**, `decision_strict 0.0`.

## Tests

| Run | Result |
|---|---|
| `test_ams_2652_sr181_pack.py` | **72 passed** |
| Gate list (`test_ams_2652_sr181_pack`, `test_s3_w5_pack`, `test_s3_w5_golden`, `test_ams_2655_sr151_pack`, `test_ams_2465_sr042`, `test_ams_2650_sr042_evidence`, `test_ams_2653_sr042_phone_place`, `test_ams_2652_sr181_w1`, `test_vac_customer_read_library_defs`) | 186 passed, 1 skipped, 1 failed, 1 error |
| the 1 failed | `test_s3_w5_golden[wf_ams_sr_04_2]` — red on clean `origin/ci` too (proved in a temporary worktree `tmp/wt-base2`, removed) |
| the 1 error | `test_s3_w5_pack::test_installs_and_publishes_only_once_bound` — PG / `self_hosted_llm` fixture, red on clean ci; not run offline |
| `pack_lint` W5 + W1 | rc 0, 0 findings, identical output to clean ci |
| `scripts/check_pack_versions.py --base origin/ci` | rc 0 |
| Wider offline sweep (≈60 test files touching W1 / W2 / W5 / W6 / HR packs, bindings, mocks, golden lane) | the only red that is not red on clean ci: `test_mcp_tool_contracts_doc::test_build_is_deterministic_and_committed_file_is_current` (see «Not done») |

What `test_ams_2652_sr181_pack.py` pins: fragment == shipped pack, overlay `deploy:false`, nothing of 1.2.7 left; no `mcp_jira_confluence_*`, no W1-04 anywhere in the definition, exactly one hand-off with `allowed_targets [wf_ams_w1_02]`, `single_card`, `business_keys`, `item_key`, `item_version`; strategies + pack server; skill contract keys read by `s01b` exist in the stage-1 mock contract and library skill; the W1 gate rows and **one source of the code patterns** (s00b reads the pattern from the table: changing the table row changes the facts; 5 ticket shapes + edge cases: 16 digits, SO 23 digits, duplicate code, keyword priority, typed code wins); the verdict for 19 situations through the repo's own expression engine; rule table exclusive; guards and degrade case of each verdict via `eval_guard_tristate`; requester and project texts have no «AMS», no code, no technical word, are Vietnamese; W1-02 inputs read from the W1 pack and each key checked as declared and consumed; handoff-only flags as the loader expects; golden coverage; bindings rows.

Red when reverted (run by hand): the clean-ci 1.2.7 pack → 68 of 72 fail; re-adding an `s02f_reply_handoff` to `wf_ams_w1_04` → 2 fail (`…replaces_the_draft…`, `…no_step_hands_off_to_w1_04…`). File restored afterwards (hash checked).

## Versions before / after

| Item | Before | After |
|---|---|---|
| `wf_ams_sr_18_1` | 1.2.7 | **2.0.0** |
| W5 `pack_version` | 1.0.0 | 1.0.0 |
| W1 tables / W1-01 / library-vac-sales | 1.8.0 · 1.32.0 · 1.34.0 / 1.90.0 / 1.3.0 (stage 1) | unchanged |
| `workflow_handoff`, `table_evidence_image`, `rule_table_decision`, `column_derive` | — | 1.3.0, 1.1.0, 1.1.0, 1.0.1 (as SR-04.2 / SR-02.1-VAC on ci) |

## Review of the interrupted run's fragment (what I changed)

The fragment was nearly complete and right on the spec rules. Changes:
1. `inputs`: the shared W1-01 `handoff_only` list (copied from SR-15.1) instead of two ad-hoc entries; `customer_code` / `dose_info` optional (`handoff_only` + `handoff_carried`, Deviations 2).
2. `s00b`: code lists de-duplicated (`found_raw` → `found_all`), so one code written twice is shown and counted once.
3. `s01b`: system codes now blind to spaces as well as case (`text_replace(fold_text(…), ' ', '')`), as the prompt asks.
4. `s02d`: greeting `Dear anh/chị [~name],` (the W1-04 `greeting` format INC-03.x / SR-04.2 use) instead of `Chào anh/chị`; `ticket_note` no longer repeats the ticket's own codes (tokens that are codes become «(mã trên ticket)», a code stuck to a word drops the line), and no longer says «RSA Vaccine»; the evidence image source note says «hệ thống tiêm chủng Long Châu».
5. `result_steps`: the same step id was listed twice (the loader requires distinct steps); now `s02a_detect`, `s02d_ticket_text` (two columns), `s00r_required` (`agent_comment_note`).

## Deviations from the spec / prompt, with reasons

1. **Finished pack spliced, not regenerated by `pack_from_template.py --finish`.** The tool needs the HR workbook and the filled AMS workbook (`review/DW-AMS/…template.xlsx` in the main checkout is the blank template: no «Digital worker» sheet). The repo's finish helper (`services/tests/_dwf_finish_support.finished_text`, the same `finish` + `derive_dispatch` + `widen_contracts` + `check_markers` chain) does run, but on clean `origin/ci` its output already differs from the shipped W1 and W5 packs (W1 is hand-maintained; the generator adds `shop_value` where the shipped W1-01 sends `shop_info`, `voucher_code`, `connector_code`). So I took from the finish only `wf_ams_sr_18_1` (put back in its slot), the `vac-customer-read` server and the pack comment line, dropped the spurious `shop_value`, and left every other workflow untouched. The result equals what the finish produces for this workflow (checked by `test_the_fragment_replaces_the_draft_and_is_what_the_pack_ships`) and survives `pack_lint`. The scratch script is `tmp/spec18/s2_splice.py`. A full `--check` has to be run by someone who has both workbooks.
2. **`customer_code` / `dose_info`: optional + `handoff_only` + `handoff_carried: true`** (the prompt says optional `handoff_only`). Without `handoff_carried` the generator stops adding the two inputs to every other dispatcher target (nothing requires them any more) and `test_ams_2205_sr2401_pack` goes red (it did, until I added the flag); the shipped W1-01 still hands `dose_info` and `customer_code` to every target, which the hand-off check requires every target to declare. `handoff_carried` is the existing key SR-15.1 uses for `message_date` / `channel`.
3. **Drafts left alone.** The prompt says «removed from drafts»; the newest convention (SR-15.1) keeps the draft and sets `deploy: false` in the overlay, and `test_s3_w5_pack` compares the shipped steps with the draft for every workflow not in its «replaced» set (now including SR-18.1).
4. **`ticket_note` leaves the ticket's codes out** (spec R-4 / R-5 only name requester text; I applied it to the project note as well, tighter than asked).
5. Evidence image written for `mismatch` and `matched` only, as asked; a `no_customer` reply has no image.

## Not done / needs someone else

- `docs/integrations/mcp-tool-contracts.html` is stale (`test_mcp_tool_contracts_doc::test_build_is_deterministic_and_committed_file_is_current` red; clean ci green). Cause: stage-1 catalog rows plus the binding rows of this stage. Regenerate with `docs/integrations/_tools/build_mcp_tool_contracts.py` and `docs/specs/_tools/gen-dwf-inventory.py` (spec R-9, plan xlsx/html, `mcp-requirements`); not in my write list.
- Two tests that already fail on clean ci list callers, and will need entries for SR-18.1 when their owner fixes them: `test_ams_2403_agent_comments::test_caller_inventory_is_pinned` (`wf_ams_sr_18_1` `s00l_comment_history`, `s00r_required`, in the shipped pack and the fragment) and `test_ams_2474_comment_one_conclusion::test_every_reply_and_note_handoff_into_w1_02_is_covered_here` (`ams-w5…::wf_ams_sr_18_1::s02e_handoff`).
- `test_handoff_only_inputs::test_the_shipped_packs_flag_exactly_the_widened_inputs` is red on clean ci at W1-02 `issue_type_to` (before it reaches W5); SR-18.1's own inputs obey the rule (checked in my test).
- Spec §Tasks / sheet / plan / `mcp-requirements` updates, E2E on CI (R-10), aegis tool (R-11), DPIA (R-13): later stages.
- Sandbox: no Docker, no PG: `test_installs_and_publishes_only_once_bound` and the other PG installs not run.
- `git stash` entries untouched.
