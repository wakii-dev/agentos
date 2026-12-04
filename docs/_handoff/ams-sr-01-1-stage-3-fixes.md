# ams-sr-01-1 — Stage 3 fixes (Agent D)

Run in `d:\FRT\agentos\tmp\wt-2724`, `PYTHONUTF8=1`, `pytest --noconftest -o addopts="" -p no:cacheprovider`. Nothing is committed. Scratch scripts are in `tmp/` (gitignored: `fix_d*.py`, `add_cases*.py`).

## P2-1 W1 labels (`ams-w1-ticket-coordination.json`, rows `customer_code`, `customer_code_other`; table stays 1.10.0)
- `customer_code`: `(?<![a-z])(?:(?:ma |kh |khach hang |profile )(?:kh |khach hang |profile )?dung|can gan|nhan ma)(?![a-z])[^\n]{0,40}?(?<![a-z0-9])(lp\d{18})(?!\d)` (150 chars).
- `customer_code_other`: same shape with `(?:sai|con lai)` after the prefix, or bare `con lai|can go|xoa` (164 chars).
- The `(?<!noi )` guard is gone: a bare «dung» is no longer a label at all.
- `_comment` of the pack: label wording updated («mã KH đúng», «mã KH còn lại» / «mã KH sai»).
- Tests (`test_ams_2724_sr011_pack.py`, +2): `test_ordinary_words_are_not_a_label` («khách đang dùng mã …102, cần gắn …101» gives right = 101, other missing; «Dũng», «báo sai», «đang dùng» before a code: both fields missing; through the real gate the ticket has exactly 1 missing field) and `test_the_labels_that_are_kept_still_read_the_code` («Mã KH đúng:», «mã khách hàng đúng», «nhận mã», «Mã KH còn lại:», «mã KH sai:», «cần gỡ», «xoá»). The existing assertion that the row's `ask` does not satisfy its own row stays green.
- `tmp/prove_sr011.py` was NOT re-run: it was written for the old patterns and uses a ticket form I did not re-check; the pytest cases above and the golden replace it.

## P2-2 `t_hits` de-duplication
- `authoring/fragments/wf_ams_sr_01_1.json` and `ams-w5-customer-vaccination-data.json`, step `s00b_ticket_facts`: new derivation `t_raw` (the old `regex_findall` expression), `t_hits` = `[c for i, c in enumerate(col['t_raw']) if c != '' and c not in col['t_raw'][:i]]`. Textual insert, CRLF kept; both files still parse; the fragment == shipped steps test is green.
- Golden case `tcqg_repeated_twice` (TCQG in summary and description, ends `updated`). I did not run it against the old expression, so «red without the fix» is not shown.

## P2-3 failure branches (golden now 16 cases; ids added to `CASES`)
Mock changes (backward compatible, nothing seeded = old answers):
- `tools/mcp_mock/records.py::check_records`: a seeded record answer that is a tool error (`$tool_error`) is accepted without schema check (not for list-type readers). Test `test_mcp_mock_records.py::test_a_record_may_fail_one_object_of_a_write_tool`: one customer fails, the other answers, one write counted.
- `tools/mcp_mock/fixtures/rsa-vaccine.json`, `update_customer`: `records` (by `customer_code`) and a mode `not_reflected` + `unreflected_modes` (same convention as confluence-admin).
- `docs/integrations/mcp-tool-contracts.html` regenerated with `build_mcp_tool_contracts.py`.

Cases (all through the fake engine):
| id | how | observed / pinned |
|---|---|---|
| `write_failed_second_update` | rsa-vaccine records: OTHER update ok, RIGHT update = tool error | run `degraded`, `s06_result` `write_failed`, `partial` 1, stop text «Đã gỡ mã TCQG khỏi mã KH còn lại nhưng CHƯA gắn được…», `s09_handoff` skipped, writes 1, update calls 2, get calls 4, approvals 1; no Jira comment step exists in the workflow |
| `not_verified` | mode `rsa-vaccine.update_customer = not_reflected` | `degraded`, `not_verified`, stop text pinned, handoff skipped, writes 2 |
| `read_failed` | rsa-by-project record for RIGHT = tool error (code `upstream_unavailable`) | `degraded`, `read_failed`, approval skipped, handoff skipped, writes 0, get calls 2 |

## P2-4 `reflects.py`
- `_carries()`: a `set` template whose root argument or dotted key is absent from the write's arguments skips that field; a present null still applies; `append` is unchanged (loud); `check_reflect_targets` unchanged (unknown root argument still fails). Test `test_mcp_mock_reflects.py::test_a_write_that_does_not_mention_a_set_field_leaves_it_alone` (status change leaves `tcqg_code`, then a null removes it). I did not add a new test for the unknown-root-name failure; I relied on the existing check-targets tests staying green.

## P3-1
Stale sentence replaced in the W5 authoring overlay and the finished W5 pack `_comment`: 2.0.0 is a fragment (#2724) that removes the code from the other customer first (s04a), then assigns it to the right one (s04b), after AMS approval. The golden `_comment` also lists the four new cases.

## Results
- Golden `wf_ams_sr_01_1.jsonl`: 16/16 strict, decision_strict 1.0, unapproved_writes 0 (`tmp/run_golden.py`).
- One run of `test_ams_2724_sr011_pack, test_s3_w5_golden, test_s3_w5_pack, test_ams_2655_sr151_pack, test_ams_2652_sr181_pack, test_ams_2172_sr131_pack, test_ams_2333_required_data, test_pack_include_blocks, test_ams_2394*, test_ams_2463*, test_mcp_mock_*, test_workflow_golden_*, test_mcp_tool_contracts_doc`: 1549 passed. Failures were exactly the known baseline ones (scan_samples, 5 controls-a-mock for SR-04.2/13.1/15.1, 2 golden_run_env), PG errors (`test_s3_w5_pack` install, `test_mcp_mock_contract` registry), plus `test_mcp_tool_contracts_doc` which my fixture change had made stale. After regenerating the doc, `test_mcp_tool_contracts_doc` + `test_mcp_requirements_doc`: 12 passed (re-run on its own, not the whole set again).
- `pack_lint.py` on W5 and W1: 0 findings. `check_pack_versions.py`: exit 0; with `--base origin/ci`: exit 0. `ruff check` on `tools/mcp_mock` and the three edited tests: clean.
- Not run: `test_ams_2403*`, `test_ams_2474*` (known baseline red, not requested), PG tests, real mock pod (mock image needs a rebuild for E2E), `lint-guardrails.sh` (CRLF problem on this machine).
