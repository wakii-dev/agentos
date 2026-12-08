# ams-sr-01-1 Draft 4 — Stage 1 done, agent A (fragment 2.2.0 + W5 + skill + mock)

Worktree `D:\FRT\agentos\tmp\wt-2724b`, branch `feat/2724-sr-01-1-ams-verify`, nothing committed. Python `D:\FRT\agentos\.venv\Scripts\python.exe`, `PYTHONUTF8=1`. All edits keep each file's CRLF. Scratch scripts were under `tmp/` (gitignored) and are deleted. Agent B's files (`ams-w1-ticket-coordination.json` both copies, W1 version-pin tests) were not touched.

## Files changed (mine)
| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/authoring/fragments/wf_ams_sr_01_1.json` | rewritten: `wf_ams_sr_01_1` **2.2.0**, 13 steps, read-only; table `ams_w5_tcqg_conclusions` **2.0.0**; servers `jira-requester-read`, `jira`, `vac-person-search` |
| `services/runtime/workforce_seed/packs/authoring/ams-w5-customer-vaccination-data.json` | overlay: 4 `_comment` lines about SR-01.1 (top `_comment[2]`, `pack._comment[1]`, `[2]`, `[9]`). `include_workflows` and `workflows.wf_ams_sr_01_1 = {deploy:false}` unchanged |
| `services/runtime/workforce_seed/packs/ams-w5-customer-vaccination-data.json` | finished pack: SR-01.1 workflow replaced in place (same list position), table replaced in place, server `vac-person-search` appended, 3 `_comment` lines. `pack_version` stays `1.0.0` |
| `services/runtime/workforce_seed/packs/library-vac-sales.json` | + skill `mcp_vac_person_search_search_vaccine_person_by_code` **1.0.0** (appended last), `pack_version` 1.6.0 → **1.7.0**, one `_comment` line |
| `tools/mcp_mock/fixtures/vac-person-search.json` | new mock fixture (synthetic) |
| `infra/eks/mcp-mocks.yaml` | Deployment + Service `mcp-mock-vac-person-search` (copy of the `vac-person-lookup` pair), header list |
| `docs/specs/_tools/dwf_catalog_lc_reads.py` | + `vac-person-search` row (needed: `pack_lint` fails «not in the MCP catalog» without it) |
| `docs/specs/_tools/dwf_server_notes.py` | + `vac-person-search` note |
| `docs/specs/_tools/dwf-tool-bindings.json` | `SR-01.1#1` → `vac-person-search.searchVaccinePersonByCode`; `#2 #3 #4 #6` → no tool (`should_not_call`), notes cite Draft 4 (same as cee273c2c did for SR-18.1) |
| `services/tests/test_mcp_mock_catalog.py`, `test_mcp_conformance_checker.py` | `vac-person-search` added to the two «aegis-shaped mocks» sets (otherwise `test_only_the_aegis_shaped_mocks_are_outside_the_contract` is red) |
| `services/tests/test_vac_sales_library_defs.py`, `test_vac_person_lookup_library_defs.py` | pins: library `pack_version` 1.7.0 + the new skill id in the list |

Not touched, for stage 2 / orchestrator: golden jsonl, `test_ams_2724_sr011_pack.py`, `test_s3_w5_pack.py`, `test_s3_w5_golden.py`, `docs/integrations/mcp-tool-contracts.html` (test `test_mcp_tool_contracts_doc.py::test_build_is_deterministic_and_committed_file_is_current` is red now: it must be regenerated), `mcp-requirements.*`, `scripts/e2e/fixtures/pack_goldens.json` (no SR-01.1 / SR-01.2 entry there), the spec html.

## Names
- aegis server `vac-person-search`, tool `searchVaccinePersonByCode(keyword)`, delegation L0, token strategy `user` on the server entry + `mcp_server_strategies["vac-person-search"] = "item_actor_sso"` (same as `vac-person-lookup` in SR-01.2).
- Library skill id `mcp_vac_person_search_search_vaccine_person_by_code` 1.0.0, input `keyword`, outputs `totalCount` (integer), `items` (array). Operation arguments `{"keyword": "${keyword}"}`. Credential `required`, L0.
- Mock URL (pack `base_url`): `http://mcp-mock-vac-person-search.agentos.svc.cluster.local:8000/mcp/vac-person-search`. Display name (≤ 48, `pack_lint`): `Long Châu — tìm người tiêm chủng theo mã`.
- Result path used by the workflow: `s01a_search_person.items.0.totalCount`, `.items.0.items` (aegis `items` inside the per-call `items.0`), `count`, `failed`, `report.0.status`.

## Final step list (shipped workflow == fragment on all 13 step objects)
| # | id | kind / skill | key params |
|---|---|---|---|
| 1 | `s00a_jira_get_issue` | `mcp_jira_requester_read_jira_get_issue` 1.1.0 | `issue_key` |
| 2 | `s00m_monitor_email` | `mcp_jira_jira_get_user_access` 1.0.2 | `username = ${monitor}` (as SR-01.2) |
| 3 | `s00r_required_agent_comments` | `ticket_agent_comments` 1.0.0 | `issue_key` |
| 4 | `s00r_required` | `ams_ticket_required_check` 1.2.0 | `use_case SR-01.1`, `provided {customer_code, full_name}`, `required = ${table.ams_required_fields}` |
| 5 | `s00v_requester_version` | `ams_requester_version` 1.1.0 | copy of SR-01.2 |
| 6 | `s00b_ticket_facts` | `column_derive` 1.0.1 | see «Ticket facts» |
| 7 | `s01a_search_person` | `mcp_vac_person_search_search_vaccine_person_by_code` 1.0.0 | guard `…ready == 1`; `for_each` over `lookup` (max 1, `actor_from ${cust.monitor_email}`); `keyword = ${cust.keyword}` |
| 8 | `s01b_compare` | `column_derive` | see «Compare» |
| 9 | `s02a_detect` | `rule_table_decision` 1.1.0 | 8 rules on `verdict` |
| 10 | `s02b_conclusion` | `table_lookup` 1.0.0 | `reference ${table.ams_w5_tcqg_conclusions}`, left `[use_case, project, check_id]` = right `[use_case, project, conclusion]` |
| 11 | `s02c_evidence` | `table_evidence_image` 1.1.0 | guard `verdict in [matched, mismatch, not_found]`; columns Loại mã / Mã trên ticket / Có trên hệ thống / Kết quả; no name, no phone |
| 12 | `s02d_ticket_text` | `column_derive` | pl / assignee_team / epic from the table row, `ticket_note`, `reply_*`, `team_comment`, `evidence_files`, `handoff_assignee`, `handoff_confirmed`, `stop_reason` |
| 13 | `s02e_handoff` | `workflow_handoff` 1.3.0 | `wf_ams_w1_02`, `single_card`, `item_key ${issue_key}:conclusion`, `item_version ${s00v_requester_version.rows_derived.0.version}`; guard `verdict in [matched, mismatch, not_found, need_info]`; `degrade_when_skipped` cases out_of_scope / no_monitor / ambiguous / read_failed |

All steps are `ai_generated`. No approval, no `rsa-*`, no `update_customer`, no jira write, no `extract` / `llm_generate`.

### Ticket facts (`s00b`)
- `cfg_ok` fails loud (`{}['…']`) unless the W1 rows `customer_code` and `full_name` of `SR-01.1` both exist.
- `in_scope`: the project has a row in `ams_w5_tcqg_conclusions` (as 2.0.0; non-VADS ⇒ `out_of_scope`).
- Code: pattern of the `customer_code` row found BY FIELD NAME (`^customer.code$`), `regex_findall` on the gate's folded `key`, each hit classified `lp[0-9]{7,18}` or `(?<![0-9])[0-9]{15}(?![0-9])`. LP preferred: one LP ⇒ `code_kind=lp`, no LP and exactly one TCQG ⇒ `tcqg`, several of a kind ⇒ `code_many` ⇒ `need_info`. A typed `customer_code` wins and is classified the same way.
- Name: pattern of the `full_name` row (`^full.name$`), groups 1, 2 or 3 of the first match (B's pattern has the name in group 1 or 2), or the typed `full_name`. Normalised with `join_text(split_text(fold_text(x), ' '), ' ')` (`fold_text` already does diacritics, đ→d, lower case; split/join collapses spaces). These are the functions SR-01.2 / SR-18.1 use; nothing invented.
- `pre_stop` order: `out_of_scope`, `read_failed` (ticket unread), `need_info` (missing code or name, or several codes), `no_monitor`. `lookup` = one row `{keyword, monitor_email}` only when `ready`.

### Compare (`s01b`)
- `lookup_ok = count==1 and failed==0 and status=='succeeded'`.
- `shape`: `none` (`totalCount '0'`, no items), `one` (`'1'`, one item), `many` (`totalCount` ≥ 2 or ≥ 2 items), else `bad` (call failed, `totalCount` missing, `totalCount 1` with no item).
- Candidates = the item + its `members`. `cand_code[i]` = lcvId or nationalVaccineCode equals the ticket code. `cand_name[i]` = normalised name equals the normalised ticket name. Only 0/1 flags are derived; the RSA name is in no derived column. `hit_n`, `name_ok` (some candidate has the code AND the name).
- `verdict`: `pre_stop` → `read_failed` (shape bad) → `not_found` (shape none) → `ambiguous` (many) → `matched` (name_ok) → `mismatch` (hit_n > 0) → `not_found` (one profile but it does not contain the code).
- `tcqg_rel` (same / diff / empty): ticket TCQG vs the TCQG of the person that matched the LP code; only text in the `matched` note, not a conclusion (spec «Quyết định tự chọn»).

## Table `ams_w5_tcqg_conclusions` **2.0.0** (MAJOR; old 6 rows replaced by 4)
Columns unchanged. Rows: `use_case SR-01.1`, `project VADS`, `in_masterdata true`, `labels []`, `priority null`, `pl_classify_only false`, `assignee ''`.
| conclusion | pl | team | epic | reply result / cause |
|---|---|---|---|---|
| `matched` | Vaccine | rsa_vaccine | VADS-998 | «thông tin khách hàng (mã và họ tên) trên ticket khớp với dữ liệu trên hệ thống.» / «Ticket đã được chuyển cho đội phụ trách…» |
| `mismatch` | — | — | — | «mã khách hàng trên ticket có trên hệ thống nhưng họ tên không khớp.» / ask to check the ticket info against the system |
| `not_found` | — | — | — | «hệ thống không tìm thấy khách hàng theo mã ghi trên ticket.» / same ask |
| `need_info` | — | — | — | «ticket chưa đủ thông tin để kiểm tra khách hàng.» / ask for the missing field(s) (`s02d` prefixes «Còn thiếu: …») |
`ambiguous`, `read_failed`, `no_monitor`, `out_of_scope` have no row (no handoff, degraded stop).

## Decisions (and why)
1. **Matched assignee**: SR-01.2 / SR-18.1 mechanism (`assignee_team = rsa_vaccine` + Epic `VADS-998`, W1-02 resolves the person from `ams_team_pic`), stored in the table's `team` / `epic` columns, `assignee` left empty. The old rows named a user (`Truclt`); a hard-coded username is a per-case literal and SR-01.2 matched does not send one. Say so if you want `Truclt` back.
2. **No-PL conclusions** (`mismatch`, `not_found`, `need_info`) use the SR-01.2 `need_lp` shape: ONE card, no PL, no team, `assignee = requester`, `confirmed = false`, `ticket_note` + `reply_text`. `reply_only` is not sent (SR-01.2 `need_lp` does not send it either).
3. `matched` also sends `team_comment` («Nhờ chị {assignee} hỗ trợ giúp.») and `skip_narrative = true` like SR-01.2; text follows #2812 (no UC code, no ticket number, no system name, no «ảnh đính kèm»). No `proof_note`, `reply_action`, `reply_greeting`, `reply_only` keys.
4. Evidence image is made for `matched`, `mismatch`, `not_found` (a profile or an empty answer was read); not for need_info / stops.
5. `out_of_scope` kept from 2.0.0 (non-VADS project ⇒ degraded, no handoff).
6. **Inputs**: kept `customer_code`, `customer_code_other`, `tcqg_code`, `attachment_id` as optional `handoff_carried`, **with their old labels**. `widen_contracts` copies a carried input's label to every other workflow, so a new label would change about 25 workflows in W2 / W4 / W5 / W6 / W7 packs (I measured: generator output differs from disk there). `customer_code_other` / `tcqg_code` are unused now (note says so). New input `full_name` is plain optional, NOT carried: carrying it would add `full_name` to ~25 other workflows. The gate re-reads the name from the ticket anyway; a typed `full_name` still wins in a chat run. Side effect: the label of `customer_code` («Mã KH đúng (nhận mã TCQG)») is stale for this workflow; fixing it needs a regeneration of the other packs (orchestrator call).
7. **Servers**: `rsa-by-project` / `rsa-vaccine` stay in the W5 pack: W5 SR-11.1, SR-15.1, SR-16.1, SR-18.2, SR-19.1 still call `get_customer`, `get_shop`, `get_vaccination_history`, `list_calls`. I ran the real generator over `drafts/` + overlays + fragments: its `rsa-vaccine` entry still has `update_customer` / L3, so I left the entry as is. `vac-person-search` is appended last in `mcp_servers` (disk order differs from the generator's anyway).
8. **Finished pack = generator result for SR-01.1**: I called `include()` on the committed pack (old workflow and old table removed first), then `derive_dispatch` + `widen_contracts` on all packs; the shipped workflow equals the one the generator emits (`gw == w_new: True`, table and server entry equal too). The generator's own whole-pack output differs from disk before and after my change (workflow order, `shop_value` on other workflows, W1/W3/W4/W6 workbook tables): pre-existing, same list of packs as on a clean tree. The shipped SR-01.1 carries `shop_value` + 4 PTT inputs added by `widen_contracts` (SR-01.2 shipped has the 4 but not `shop_value`; same pre-existing drift).
9. RSA name in step records: `s01a` output and the `rsa_items` input column of `s01b` hold the aegis answer (names included), as every RSA read step's record does. No derived column holds a name; `s02a/b/c/d/e` read only flags, codes and texts. Stage 2 should assert the name is in no `ticket_note`, `reply_*`, evidence row, `team_comment`, handoff payload.

## Finding for agent B / orchestrator
With B's current `full_name` pattern (`(?:^|\\\\) *…(name) *-? *lp\d{18}` + label alternative) the variant `|<Họ tên>  LP<18> - Mã TCQG đúng: <15> \\ … |` gives an EMPTY name (the name is preceded by `|`, not by `\\` or a line start), so that ticket shape ends in `need_info`. The shape `58064 \\ <Họ tên> - LP<18> - <15> \\ …` and the label form work. If the variant must work, the first alternative needs `|` in `(?:^|\\\\|\|)`.

## Commands and results
```
# fragment loads through the real include() (committed pack, old workflow+table removed first), derive_dispatch, widen_contracts, check_markers
python tmp/build2.py   ->  shipped wf == generator wf: True | table equal generator: True | server equal generator: True | written 478979   (no FinishError)
python scripts/pack_lint.py services/runtime/workforce_seed/packs/ams-w5-customer-vaccination-data.json
  -> OK services\runtime\workforce_seed\packs\ams-w5-customer-vaccination-data.json (0 finding(s))
python scripts/check_pack_versions.py --base origin/ci   -> base=3e05eb0 (origin/ci); exit 0   (W1 part is B's)
# shipped == fragment
id True; version 2.2.0 2.2.0; step ids equal True (13); steps content equal True; name/status/data_classes/data_purpose/golden/description/intent equal True;
definition keys other than inputs equal; inputs only in shipped: channel, customer_phone, message_content, message_date, shop_value (widen_contracts)
# grep in the shipped workflow JSON: 'update_customer' False, 'rsa-by-project' False, 'rsa-vaccine' False, 'jira_add_comment' False, 'llm_generate' False,
#   '"approval"' False, 'approver_role' False, 'mcp_rsa_' False; step types {ai_generated}; mcp skills: jira get_issue, jira get_user_access, vac_person_search
# every handoff_inputs key is declared by wf_ams_w1_02 in the W1 pack on disk: [] missing
pytest --noconftest -o addopts="" services/tests/test_mcp_mock_*.py test_mcp_conformance_checker.py test_vac_person_lookup_library_defs.py test_vac_sales_library_defs.py test_dwf_pack_from_template.py test_pack_lint_display_labels.py
  -> 2 failed, 1156 passed, 11 skipped, 1 error
     test_mcp_mock_scan_samples::test_every_served_image_is_a_known_scan_sample  (Windows path separator, not mine)
     test_mcp_mock_contract::test_installed_registry_rows_deep_equal_the_mock_descriptors  (needs the pg_store fixture, --noconftest)
     test_pack_lint_display_labels::test_every_shipped_pack_has_end_user_labels  (drafts/ams-w3 + ams-w4 display names, pre-existing)
```
Offline logic check of the derivations with the repo's engine (`_golden_fake_engine._interpret` on the compiled pack, scratch script, deleted): `s00b` on VADS-shaped tickets (LP + TCQG + name ⇒ `lp`, name «nguyen van mau»; label name + TCQG ⇒ `tcqg`; no name ⇒ need_info; no code ⇒ need_info; two LP / two TCQG ⇒ need_info; typed code and typed name win; non-VADS ⇒ out_of_scope; no monitor ⇒ no_monitor; ticket error ⇒ read_failed) and `s01b` (matched by LP / by TCQG / family member found under the host / member code but host name ⇒ mismatch / name mismatch / totalCount 0 / one profile without the code ⇒ not_found / totalCount 2 and totalCount 5 with 2 items ⇒ ambiguous / totalCount 1 with no item, totalCount missing, call failed ⇒ read_failed / pre_stop passed through). `s02a` returns the verdict for all 8; `s02d` texts for all 8 contain no «AMS», «RSA», «aegis», LP code, «SR-01», «ảnh đính kèm».
Mock fixture: `validate_fixture` ok; `mcp_mock.resolve_output`: `LP900000000000000011` LP person; `790000000000012` TCQG person (LP…012); `790000000000023` member ⇒ HOST profile `LP900000000000000020` with the member in `members`; `LP900000000000000008` and `790000000000008` ⇒ `{totalCount 0, items []}`; `LP900000000000000007` ⇒ totalCount 2, two profiles; `LP900000000000000009` ⇒ `$tool_error` (500); any other keyword ⇒ default complete person (`LP900000000000000000`).

Offline tests I know are red because of this change (stage 2): `test_ams_2724_sr011_pack.py` (all old-2.0.0 pins, plus its W1 row tests, which are also B's), `test_s3_w5_pack.py::test_the_only_write_tools_are_the_approved_update_and_ticket_comments` and `::test_the_rsa_update_follows_an_ams_approval`, `test_s3_w5_golden.py[wf_ams_sr_01_1]` ×2, `test_ams_approval_title_rules.py::test_scan_covers_at_least_36_ams_approval_steps` (SR-01.1's approval step is gone: `MIN_AMS_APPROVAL_STEPS` 36 needs 35), `test_mcp_tool_contracts_doc.py` (regenerate the html). Red on a clean `origin/ci` worktree too (3e05eb0 / 87e19bd, checked): `test_ams_2102_*`, `test_ams_2121_*::test_b1_f1_f2_versions…`, `test_ams_2403_*::test_caller_inventory_is_pinned`, `test_ams_2515_*` ×2, `test_ams_2731_*::test_the_w1_rows`, `test_s3_w5_pack::test_installs_and_publishes_only_once_bound`.

## Not done
- No golden, no `test_ams_2724_sr011_pack.py` rewrite, no docs/integrations regeneration, no spec html edit (stage 2 / 3).
- Real aegis not called (`verified_against: null` in the fixture, T4-6 after the aegis MR).
- Not run: PG-backed tests, EKS, E2E, full pytest.
