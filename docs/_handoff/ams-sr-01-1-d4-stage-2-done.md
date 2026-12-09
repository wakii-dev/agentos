# ams-sr-01-1 Draft 4 - stage 2 done (agent C: golden + tests)

Worktree `D:\FRT\agentos\tmp\wt-2724b`, branch `feat/2724-sr-01-1-ams-verify`, nothing committed. Scratch scripts under `tmp/` and the clean-baseline worktree `wt-base-c` (origin/ci e33d6b007) are deleted. I did NOT change the workflow, the packs or the W1 rows: no test proved a bug in them.

## Files changed (stage 2)
| File | Change |
|---|---|
| `services/tests/fixtures/workflow_golden/wf_ams_sr_01_1.jsonl` | rewritten: config + 14 cases (below) |
| `services/tests/fixtures/workflow_golden/wf_ams_sr_01_1_broken.jsonl` | rewritten: config + 3 cases that must fail |
| `services/tests/test_ams_2724_sr011_pack.py` | rewritten for 2.2.0 (710 lines, 84 tests) |
| `services/tests/test_s3_w5_pack.py` | docstring; `vac-person-search: user` in the token-strategy map; `test_the_rsa_update_follows_an_ams_approval` + `test_the_hand_written_sr_01_2_has_no_update_and_no_approval` replaced by `test_no_w5_workflow_updates_rsa_any_more` (no W5 workflow uses `mcp_rsa_update_customer`; SR-01.1 and SR-01.2 have no approval / human_task step) |
| `services/tests/test_s3_w5_golden.py` | comment only (the golden itself runs unchanged through `run_golden`) |
| `services/tests/test_ams_approval_title_rules.py` | `MIN_AMS_APPROVAL_STEPS` 36 -> 35, test renamed `..._at_least_35_...` (see Known reds: counts) |
| `services/tests/test_ams_2087_sr022_vac_pack.py` | library-vac-sales `pack_version` 1.6.0 -> 1.7.0 |
| `services/tests/test_ams_2474_comment_one_conclusion.py` | `REPLY_NOTE_HANDOFFS` entry `(W5, wf_ams_sr_01_1, s09_handoff)` -> `s02e_handoff`. Cannot run here: the module fails to COLLECT on origin/ci too (`greet_user` / `reporter_user`), so this one edit is unverified by a run |
| `services/tests/test_s3i_gen_rules.py` | `test_a_two_change_write_row_gets_two_write_parts` relied on the SR-01.1#4 binding (`update_customer`), which agent A removed (as cee273c2c did for SR-18.1). The generic rule `split_writes` is now shown on SR-01.2#4 (still bound to `update_customer`) with a config override of the rule word. Outside tests: nothing |
| `docs/integrations/mcp-tool-contracts.html` | regenerated with `docs/integrations/_tools/build_mcp_tool_contracts.py` (97 systems, 238 tools: +`vac-person-search`; SR-01.1 uses it). `mcp-requirements` doc tests were already green: not regenerated |

## Golden `wf_ams_sr_01_1.jsonl` (14 cases, offline, strict 100%)
Synthetic tickets in the three real shapes, mock = `tools/mcp_mock/fixtures/vac-person-search.json`. Every case pins: verdict (`s01b_compare` + `s02a_detect`), `run.status`, RSA calls (`vac-person-search.searchVaccinePersonByCode`), `writes 0`, `human_approvals 0`, `rsa-vaccine.update_customer 0`, `jira-confluence.jira_add_comment 0`, hand-off present / absent, and the EXACT `ticket_note`, `reply_result`, `reply_cause`, `reply_text`, `team_comment` and evidence rows (none holds a name; the golden also asserts no RSA name in any pinned text).
| id | shape | expected verdict | RSA calls | hand-off W1-02 | status |
|---|---|---|---|---|---|
| matched_by_lp | A (`58064 \\ Name - LP - TCQG \\ ...`) | matched (LP searched, TCQG note "trùng") | 1 | yes: PL Vaccine, rsa_vaccine, VADS-998, image, team_comment | succeeded |
| matched_by_lp_summary_tcqg | B (`Name  LP - Mã TCQG đúng: ...`, summary has another TCQG) | matched, code searched = the LP | 1 | yes | succeeded |
| matched_by_tcqg | C (`Họ tên:` + TCQG only) | matched, code kind tcqg | 1 | yes | succeeded |
| member_matched | C, TCQG of a family member | matched (host item, member name) | 1 | yes | succeeded |
| matched_ticket_tcqg_differs | A, ticket TCQG differs from RSA | matched, note says "khác" | 1 | yes | succeeded |
| mismatch_name | A, other name | mismatch | 1 | yes: ask requester, no PL, no team, confirmed false | succeeded |
| not_found | A, totalCount 0 | not_found | 1 | yes: ask requester | succeeded |
| ambiguous | A, totalCount 2 | ambiguous | 1 | no | degraded |
| read_failed | A, tool error 500 | read_failed | 1 | no | degraded |
| need_info_no_code | name only | need_info | 0 | yes: ask requester | succeeded |
| need_info_no_name | LP only | need_info | 0 | yes: ask requester | succeeded |
| typed_inputs_win | chat run: typed `customer_code` + `full_name` over a ticket with other code/name | matched (typed code LP...011, name normalised) | 1 | yes | succeeded |
| out_of_scope_project | project ABC | out_of_scope | 0 | no | degraded |
| no_monitor | ticket without Monitor, unknown monitor input | no_monitor | 0 | no | degraded |

Broken set `wf_ams_sr_01_1_broken.jsonl` (3 cases, all red on purpose): (1) matched ticket expecting the old behaviour (2 writes, approval, `update_customer`, Jira comment, 2 RSA calls, hand-off to `wf_ams_w1_04`); (2) mismatch expected as matched with PL Vaccine and the RSA name in the note; (3) totalCount 2 expected to pick a profile and hand off (succeeded).

## Golden numbers
```
wf_ams_sr_01_1.jsonl        exit 0  decision_strict 1.0  decision_lenient 1.0  evidence_rate 1.0  unapproved_writes 0  http_5xx 0  pii_hits 0  case_errors 0  (14 cases)
wf_ams_sr_01_1_broken.jsonl exit 1  decision_strict 0.0  decision_lenient 0.7492 (first run)  (3 cases)
```
(also run by `test_s3_w5_golden.py[wf_ams_sr_01_1]` and `test_ams_2724_sr011_pack.py::test_the_golden_passes_offline_and_the_broken_one_exits_non_zero`.)

## `test_ams_2724_sr011_pack.py` (84 tests) pins
Fragment == shipped (version 2.2.0, 13 step ids, steps byte-equal, strategies, overlay `deploy:false`, table and servers equal to the fragment, the 5 widened inputs); nothing of 2.1.0 left (no approval / update_customer / rsa-* / jira write / llm / `approver_role`; `customer_code_other` and `tcqg_code` only as declared inputs no step reads); read-only: exactly one RSA skill `mcp_vac_person_search_search_vaccine_person_by_code` 1.0.0, server `vac-person-search` L0 aegis `user`, `item_actor_sso`, no `extract` / `llm_generate`; table `ams_w5_tcqg_conclusions` 2.0.0 = exactly the 4 conclusions with their PL / team / Epic; W1 rows exactly `customer_code` + `full_name`, versions 1.18.0 / 1.104.4; the REAL required check (`services/tests/_ams_required_check.py`) on shapes A, B, C (complete), code-only / name-only / nothing (missing), typed values, a short LP; `s00b` facts on the real gate output (LP wins over a summary TCQG, label name, typed wins, two codes of one kind, out_of_scope / read_failed / no_monitor, fail-loud when a W1 row is missing); `s01b` verdict for 22 answers (code on item or member, name of that person, diacritics, 0 / 1 / 2 / 5 totals, call failed, totalCount missing); ticket TCQG vs RSA TCQG is a note, not a conclusion; no derived column holds a name; evidence table has no name / phone; `s02a` rules; `s02d` texts for all 8 verdicts (no AMS / code / name / technical / jargon word); ONE hand-off to `wf_ams_w1_02` (params, business keys, guard, degrade cases); both sides: W1-02 declares and reads every key sent, W1-01 hands over only declared keys (+ red when widened inputs removed); copy rule; golden coverage (all 8 verdicts, no write / approval, one RSA read, name never in a pinned text); and a run of the whole golden on the fake engine that scans the `s02d` row, evidence rows, `s02c` image rows and the hand-off payload of EVERY case for every RSA name (also diacritic-folded).

## Exit gate: offline pytest
```
pytest --noconftest -o addopts="" -p no:cacheprovider -q
  test_ams_2724_sr011_pack test_s3_w5_pack test_s3_w5_golden test_ams_approval_title_rules test_ams_2087_sr022_vac_pack
  test_ams_2655_sr151_pack test_ams_2746_sr012_pack test_ams_2746_sr012_w1 test_mcp_tool_contracts_doc test_mcp_requirements_doc
  test_s3i_gen_rules test_ams_2102_log_trace_followups test_ams_2403_agent_comments test_mcp_mock_*.py test_workflow_golden_*.py
=> 7 failed, 1694 passed, 11 skipped, 8 errors  (483 s)
test_ams_2474_comment_one_conclusion.py alone: collection error (also on origin/ci)
```
Per file: 2724 pack 84 passed; test_mcp_tool_contracts_doc + test_mcp_requirements_doc 12 passed; test_ams_2087 / 2655 / 2746* / s3_w5_golden all green; test_ams_2403 and test_s3_w5_pack as below.

## Known reds, compared with a clean worktree of origin/ci (e33d6b007, removed)
Red on origin/ci too (same test, same failure), NOT mine:
- `test_s3i_gen_rules.py::test_a_use_case_concluding_bước_8_also_hands_back_to_the_reply_workflow` (`TODO_AUTHOR` first target)
- `test_ams_2102_log_trace_followups.py::test_only_log_trace_references_a_soft_read_definition` + 6 errors (`wf_ams_log_trace` golden, `chưa lấy được câu lỗi`)
- `test_ams_2403_agent_comments.py::test_caller_inventory_is_pinned` (origin/ci also red on `test_all_caller_copies_bind_the_right_ticket_and_dependency`, green here)
- `test_mcp_mock_scan_samples.py::test_every_served_image_is_a_known_scan_sample` (Windows path separator)
- `test_workflow_golden_run_env.py::test_password_file_reads_both_account_shapes` and `::test_password_file_wins_over_the_env_and_needs_no_local_host`
- ERROR `test_s3_w5_pack.py::test_installs_and_publishes_only_once_bound` and `test_mcp_mock_contract.py::test_installed_registry_rows_deep_equal_the_mock_descriptors` (need `pg_store`, not available with `--noconftest`)
- `test_ams_2474_comment_one_conclusion.py`: collection error (`greet_user` expression)

Red only here:
- `test_ams_approval_title_rules.py::test_scan_covers_at_least_35_ams_approval_steps`: count 34 < 35. Reason, measured: this branch's base 4865d0e32 has 35 approval steps (and the test with MIN 36 is red there already, before our change); current origin/ci e33d6b007 has 37; removing SR-01.1's single approval gives 34 here and 36 on origin/ci. So the 36 -> 35 floor you asked for is green after the branch is rebased / merged onto current `ci` and red on this old base. Not fixable without weakening the floor to 34; I kept 35. Decision for the orchestrator: rebase first, or set 34.

## Notes for the orchestrator (outside tests, not changed)
- `rsa-vaccine` in the W5 pack still allows `update_customer` (L3) although no W5 workflow calls it any more (agent A's decision 7: generator keeps it). Consider dropping the tool from `allow_tools` in a later step; `test_no_w5_workflow_updates_rsa_any_more` pins that no workflow uses it.
- The input `customer_code` of SR-01.1 keeps the old label "Mã KH đúng (nhận mã TCQG)" (agent A's decision 6, label carried to other workflows).
- Regenerated `mcp-tool-contracts.html` diff is 187+/150- lines (one new system + changed SR-01.1 rows), nothing else.
- PG-backed tests, EKS and the real aegis were not run.
