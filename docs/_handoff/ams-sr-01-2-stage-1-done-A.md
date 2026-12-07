# ams-sr-01-2 — Stage 1 done, Agent A (fragment + overlay + W5 pack)
Run in `d:\private\agentos\tmp\wt-2746` (branch `feat/2746-ams-sr-01-2`), `PYTHONUTF8=1`, venv Python 3.14. Nothing committed or pushed. Scratch scripts are in `tmp/` (gitignored): `gen_sr012.py` (builds the fragment from the SR-18.1 mould), `apply_sr012.py` (overlay + pack), `sim_sr012.py` (offline run of the steps).
The working tree is CRLF (`core.autocrlf=true`, index LF); all three files were written CRLF so `git diff` stays line-based.

## Files changed (only these three + this handoff)
- `services/runtime/workforce_seed/packs/authoring/fragments/wf_ams_sr_01_2.json` (new, 11 steps, 2.0.0)
- `services/runtime/workforce_seed/packs/authoring/ams-w5-customer-vaccination-data.json` (overlay)
- `services/runtime/workforce_seed/packs/ams-w5-customer-vaccination-data.json` (finished pack)
Not touched: W1 packs, tests, spec, golden.

## Step ids (fragment == shipped workflow: `fw == pw` True, definition equal)
| id | skill | guard | depends_on |
|---|---|---|---|
| `s00a_jira_get_issue` | mcp_jira_requester_read_jira_get_issue 1.1.0 | — | — |
| `s00r_required_agent_comments` | ticket_agent_comments 1.0.0 | — | `s00a_jira_get_issue` |
| `s00r_required` | ams_ticket_required_check 1.2.0 (use_case `SR-01.2`) | — | `s00a…`, `s00r_required_agent_comments` |
| `s00v_requester_version` | ams_requester_version 1.1.0 | — | `s00a_jira_get_issue` |
| `s00b_ticket_facts` | column_derive 1.0.1 | — | `s00a…`, `s00r_required` |
| `s01a_get_person_by_lcv` | mcp_vac_person_lookup_get_vaccine_person_by_lcv_id 1.0.0 (`vac-person-lookup.getVaccinePersonByLcvId`, for_each max 1, `actor_from` Monitor email) | `s00b….ready == 1` | `s00b_ticket_facts` |
| `s01b_customer_facts` | column_derive 1.0.1 | — | `s00b…`, `s01a…` |
| `s02a_detect` | rule_table_decision 1.1.0 | — | `s01b_customer_facts` |
| `s02c_evidence` | table_evidence_image 1.1.0 | verdict in matched / already_inactive | `s01b_customer_facts` |
| `s02d_ticket_text` | column_derive 1.0.1 | — | `s02a`, `s02c`, `s01b`, `s00b`, `s00a` |
| `s02e_handoff` | workflow_handoff 1.3.0 | verdict in matched / already_inactive / no_customer | `s02d`, `s00v`, `s00a` |
No `s00l_comment_history` / `s00l_line_values`: they exist in SR-18.1 only for `(?P<line_value>…)` rows; SR-01.2 has none. Workflow-written comments are already excluded inside `ams_ticket_required_check` (`agent_comment_times`), and `s00b` reads that step's `key` / `ticket_raw` (same as SR-01.1). `external_tables`: `ams_required_fields`, `ams_reopen_statuses` (as SR-18.1, needed by `s00v`). No new table.

## Contract
Verdicts (`s02a_detect.decisions.0.check_id`, mirrored in `s01b_customer_facts.rows_derived.0.verdict`): `missing_info`, `no_monitor`, `read_failed`, `no_customer`, `already_inactive`, `matched`.
`s00b_ticket_facts.rows_derived.0`: `cc` (upper-case LP code or ''), `cc_ok`, `ticket_name` (verbatim, '' when the ticket has no `LP… - Họ tên`), `image_names`, `missing_text`, `pre_stop` (`read_failed` / `missing_info` / `no_monitor` / ''), `ready`, `lookup` (one row `{lcv_id, monitor_email}` only when ready).
- LP code: found BY FIELD NAME (`regex_match(field, '^customer.code$')`, so no `customer_code` literal reaches user text) in the W1 rules, `regex_findall(key, pattern)` then `regex_extract(match, 'lp[0-9]{7,18}', 0)`; matches that are not LP (the phone branch) are dropped. Typed `customer_code` wins. Exactly one LP code ⇒ ready; none, several, or a typed non-LP value ⇒ `missing_info` naming «mã LP của khách (…)», 0 lookups. Phone is never shown.
- Name: `regex_extract(ticket_raw, '(?i)<LP>\s*[-–—]\s*([^\n|*0-9,;()@]{2,80})', 1)`, trimmed; no digits, so no phone.
- `s01b`: reads only `lcvId`, `personId`, `isActive`. `found` ⇒ `lcv_ok` (system lcvId == ticket LP) ⇒ `matched` (isActive true) or `already_inactive` (false). A lcvId that differs, or an `isActive` that is neither true nor false ⇒ `read_failed` (no conclusion). `no_customer` = successful call with an empty person (as SR-18.1). No `nationalVaccineCode`, no name / phone / birth date field anywhere.
- `s02e_handoff.params.handoff_inputs` (key ← source): `assignee_team` ← `s02d….assignee_team` ('rsa_vaccine' only for matched); `pl` ← `s02d….pl` ('Vaccine' only for matched); `monitor` ← `s00a….monitor_name?`; `reply_result`, `reply_cause`, `reply_text`, `reply_action`, `reply_greeting`, `reply_only` ← `s02d`; `ticket_note` ← `s02d` (matched only; no name); `evidence_files` ← `s02d` (via `s02c` ref); `proof_note` ← `s02d….handoff_proof_note?`; `issue_key`, `issue_type`, `project_key` ← inputs. `business_keys`: assignee_team, pl, monitor, reply_cause, reply_result. `item_key` `${issue_key}:conclusion`, `item_version` `s00v_requester_version.rows_derived.0.version`, `single_card`, `allowed_targets` / `target_workflow` `wf_ams_w1_02`. All 15 keys are declared inputs of `wf_ams_w1_02` 1.58.1 (checked by script: undeclared = none).
- The ticket-written name goes into `proof_note` (W1-02 input «Ghi chú chứng từ trên phiếu», shown only on the AMS conclusion card `s05c_conclusion_approval`, precedent INC-19.1): «Họ tên ghi trên ticket (nguyên văn, do người yêu cầu nhập): … Ảnh trên ticket: … Cần đối chiếu họ tên với ảnh trước khi duyệt.» It is NOT in `ticket_note` (which W1-02 writes to the Jira comment for the project team) and not in the requester reply. No name on the ticket ⇒ no name line, no `missing`.
- Verdict → outcome: matched ⇒ PL Vaccine + team rsa_vaccine + image + ticket_note + «khớp» (mã LP có trên hệ thống, hồ sơ đang hoạt động; no «đã inactive», no promise); already_inactive, no_customer ⇒ `reply_only` + `reply_text`, no PL; missing_info / no_monitor / read_failed ⇒ `degrade_when_skipped` with review code, no card. Requester texts contain no LP code, no `AMS`, no phone.

## Needs from W1 (Agent B) — names read, nothing edited
- `ams_required_fields`, use_case `SR-01.2`: field `image` (`image_attachment`) and field `customer_code` (one two-branch row). Both rows are present in the tree as I read it (table 1.12.0). My `s00b` has a `cfg_ok` that fails loud if either row is missing. A `description` (mô tả lỗi) row, if B adds one, is read by the gate only; my steps do not name it.
- My code does not depend on capture groups of the `customer_code` pattern: it uses the whole match and re-extracts `lp[0-9]{7,18}` from it.
- `ams_use_case_fields`: SR-18.1 has a `VADS · SR-18.1 monitor_only` row (Monitor first, PL set by the workflow after the conclusion). SR-01.2 sends `pl` Vaccine itself, so it needs the same kind of row (monitor_only) or W1-01 sets PL before the conclusion. Not touched; B / orchestrator to decide.
- Epic: SR-18.1 sends `VADS-998` (taken from its five sample tickets). SR-01.2 has no source for an Epic, so none is sent. Open point for AMS.

## Overlay
`workflows.wf_ams_sr_01_2 == {"deploy": false}` (the old authored block, including its `data_classes` / `data_purpose` / `inputs` / `steps`, is removed, as SR-01.1 and SR-18.1). The data classes and purpose live in the fragment's workflow (`data_classes`: customer_personal_data, health_data, ticket, ticket_attachment; `data_purpose`: read, check and reply only, no RSA write, minimal data, the ticket's name copied verbatim to the card only). `include_workflows` += `wf_ams_sr_01_2` (last). One line added to the top-level `_comment` and one to `pack._comment`. Diff vs HEAD: `include_workflows`, `_comment`, `pack` (only `_comment`), `workflows` (only `wf_ams_sr_01_2`).

## Pack (finished W5) — what changed vs HEAD (semantic compare)
Top-level keys changed: `workflows`, `_comment`, `mcp_servers`. Workflows: only `wf_ams_sr_01_2` (1.2.7 → 2.0.0, same list position; list order unchanged). `mcp_servers`: only `jira-confluence.allow_tools` `[jira_add_comment, jira_get_attachment]` → `[jira_add_comment]`, because `jira_get_attachment` was only called by the old 1.2.7 and the real `finish()` derives `allow_tools` from the deployed calls (`jira_add_comment` is still used by other W5 workflows). `vac-person-lookup` entry is identical to the fragment's. `tables`, `intent_labels`, `pack_version` unchanged.
Verification against the generator: I ran the real `_pack_from_template_finish.finish(draft, overlay, library, …)` on `drafts/ams-w5-…json` + the new overlay + fragment: `wf_ams_sr_01_2` from `finish()` == the workflow in the shipped pack (True); same workflow ids; `tables` equal; servers equal as a set once `jira_get_attachment` is dropped. `finish()` returns servers / intent_labels in another order and a different `_comment`, as it already does on the HEAD overlay (checked on `git show HEAD:` inputs), so I did not copy those. I did NOT run `derive_dispatch` / `widen_contracts` over the committed packs (pre-existing drift in other workflows, as in SR-01.1 stage 1). The only text-level exception in the pack writer: `dump()` sorts keys but the committed SR-18.1 `s01b` input has `lcv_show` before `lcv_pick` (not ours); my writer keeps that order, so the pack diff has no unrelated hunk.

## Exit gate results (run in this session)
1. JSON valid: fragment, overlay, pack all `json.load` OK.
2. Fragment load: `INC.load_fragments(['wf_ams_sr_01_2'], INC.FRAGMENT_DIR, stem)` then `INC.include(...)` on the W5 pack without the old workflow: no `FinishError` (command: `tmp/apply_sr012.py`; also inside `finish()`).
3. `../../.venv/Scripts/python.exe scripts/pack_lint.py services/runtime/workforce_seed/packs/ams-w5-customer-vaccination-data.json` → `OK … (0 finding(s))`. Baseline `git show origin/ci:<path>` linted the same way → `0 finding(s)`. No new finding.
4. Pack workflow == fragment: id, version 2.0.0, status published, data_classes, data_purpose, golden, name, source_ref, intent, description, step ids, whole definition all equal. In the workflow JSON: `update_customer`, `jira_add_comment`, `s03_approval`, `s04_update_customer`, `s06a_jira_add_comment`, `"approval"`, `llm_generate`, `rsa-vaccine`, `jira-confluence`, `nationalVaccineCode`, name / phone / birth-date field names: all absent. (The substring `extract` is only `regex_extract`.)
5. `scripts/check_pack_versions.py` → exit 0; `--base origin/ci` → exit 0. W5: workflow 1.2.7 → 2.0.0, pack_version unchanged; nothing else in W5 needs a bump. W1 is B's.
6. `git status --short` (W1 and tests are Agent B's / other runs, listed only as present): ` M …/ams-w5-customer-vaccination-data.json`, ` M …/authoring/ams-w5-customer-vaccination-data.json`, `?? …/authoring/fragments/wf_ams_sr_01_2.json`, `?? docs/_handoff/ams-sr-01-2-stage-1-done-A.md`, plus the untracked `docs/_handoff/ams-sr-01-2.md`, `docs/specs/ams-sr-01-2.html`, and B's modified W1 packs and `services/tests/test_*.py`.
Offline simulation (`tmp/sim_sr012.py`, repo's own `_golden_fake_engine._interpret` on the shipped pack, real `ams_ticket_required_check`, W1 SR-01.2 rows, synthetic tool output): matched, already_inactive, no_customer, tool failure, lcvId differs, isActive missing (the last three ⇒ read_failed), missing image, no LP and no phone, phone only, two LP codes, no name on ticket, no Monitor, ticket unread, typed LP wins over ticket, typed phone ⇒ need LP, a phone written next to the name does not appear in any output. All gave the expected verdict and texts.
Related tests run (offline, `--noconftest`): `test_pack_include_blocks.py` + `test_ams_2652_sr181_pack.py` + `test_ams_2655_sr151_pack.py`: 109 passed. `test_s3_w5_pack.py` + `test_s3_w5_golden.py`: 27 passed, 1 skipped, 5 failed, 1 error. The failures are exactly the Stage 2 items (they pin the generated SR-01.2): `test_only_author_data_differs_from_the_generator_draft`, `test_the_rsa_update_follows_an_ams_approval[wf_ams_sr_01_2]`, `test_golden_is_synthetic_pii_clean_and_scripted_by_realm_approvers[wf_ams_sr_01_2]`, `test_golden_passes_and_the_broken_set_exits_non_zero[wf_ams_sr_01_2]` (old golden), `test_two_codes_of_different_customers_neither_ask_nor_write[wf_ams_sr_01_2]` (looks for `s02c_compare`). The ERROR `test_installs_and_publishes_only_once_bound` is in the BASELINE list.

## Versions verified
All 9 distinct `(skill_id, version)` pairs resolve as `published` in the library packs (grep, same pairs as SR-18.1): jira_get_issue skill 1.1.0, ticket_agent_comments 1.0.0, ams_ticket_required_check 1.2.0, ams_requester_version 1.1.0, column_derive 1.0.1, mcp_vac_person_lookup_get_vaccine_person_by_lcv_id 1.0.0 (outputs personId, lcvId, customerId, isHost, isActive (boolean), lastSyncTcqg, nationalVaccineCode), rule_table_decision 1.1.0, table_evidence_image 1.1.0, workflow_handoff 1.3.0. Context7 / `pip index` not used (no new dependency; internal components only): `unverified` for external versions, n/a here.

## Not sure / not done
- `isActive` is read as boolean text (`True`/`False` after `fold_text`); the mock fixture `tools/mcp_mock/fixtures/vac-person-lookup.json` and a real call were not run. A string `"true"` also works; anything else ⇒ `read_failed`.
- A lcvId returned that differs from the ticket LP is treated as `read_failed` (no verdict in the agreed list fits). Say if you want another rule.
- `no_customer` assumes an empty person on a successful call (same assumption as SR-18.1). The golden for Stage 2 must seed it that way.
- The name regex takes the text after `LP… -` up to a newline, `|`, `*`, digit, `,`, `;`, `(`, `)`, `@` (max 80). A ticket line like `LP… - Họ tên nhờ inactive` yields the words after the name too; AMS sees the raw text on the card and decides.
- Evidence image is built for matched and already_inactive only (as SR-18.1 builds it only after a profile was read); not for no_customer.
- Epic and W1 `ams_use_case_fields` row: see «Needs from W1».
- `scripts/test-eks.sh`, PG tests, E2E: not run (no kubeconfig).
