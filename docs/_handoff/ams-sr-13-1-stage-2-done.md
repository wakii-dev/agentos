# ams-sr-13-1 — Stage 2 done (T-5 workflow, T-6 golden)

Branch `feat/2172-ams-sr-13-1` (worktree `tmp/wt-2172`), nothing committed.

## Files changed
- `scripts/_pack_from_template_finish.py`, `scripts/_pack_from_template_include.py` — a fragment may take the id of a draft workflow **only** when the overlay holds that draft back with `deploy: false` (before: every draft id was refused). Why: the draft 13_1 has the 6 fixed steps of the xlsx (not on this machine) and R-1…R-9 need more steps.
- `services/runtime/workforce_seed/packs/authoring/fragments/wf_ams_sr_13_1.json` — new, 2.0.0 (9 steps + the generated notice approval).
- `services/runtime/workforce_seed/packs/authoring/ams-w2-order-payment-investigation.json` — `wf_ams_sr_13_1: {"deploy": false}`, `include_workflows` + `wf_ams_sr_13_1`, `ams_w2_conclusions` 1.19.0 → 1.20.0 (+2 rows SR-13.1 `not_sent` TADS / VADS → PL2.3, VietHQ3), one `_comment`.
- `services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json` — finished pack: the generator's delta applied to the checked-in file (see "Generator drift" below): 13_1 replaced and moved to the end (fragments come last), intent label order, the 2 table rows + version.
- `services/tests/fixtures/workflow_golden/wf_ams_sr_13_1.jsonl` (7 cases) + `_broken.jsonl` (1 case).
- `services/tests/test_ams_2172_sr131_pack.py` — new (10 tests).
- `services/tests/test_s1d_finish.py` (+1 test: replacement only after `deploy: false`), `services/tests/test_s3_w2_pack.py` (SR-13.1 is a last fragment, table 1.20.0, `own` rows, the #2068 "no assignee" pin widened by exactly the two SR-13.1 rows).
- `docs/integrations/mcp-tool-contracts.html`, `mcp-requirements.html`, `mcp-requirements.xlsx` — regenerated (carry other MRs' drift too, as announced in stage 1).
- `docs/specs/ams-sr-13-1.html` — Changelog, §Tasks, Autonomous Decisions.

## Workflow `wf_ams_sr_13_1` 2.0.0
`s00_scope` (column_derive: project in scope = has an SR-13.1 row in `ams_w2_conclusions`; date present; window) → `s01_jira_add_comment` (+ notice approval) when the date is missing → `s02_list_messages` (list_messages **1.1.0**, `date_from` / `date_to` = the window edges from `s00_scope`) → `s02b_count` (count + message lines) → `s03_detect` (out_of_scope / missing_info / system_sent / not_sent) → `s04_conclusion` (table_lookup into `ams_w2_conclusions`) → `s05_text` → `s06a_handoff_requester` (→ WF-W1-04, `result` = message list) | `s06b_handoff_project` (→ WF-W1-02, `ticket_note`, `pl`, `assignee`).
- Window: date + `message_time` HH:MM ⇒ ±2h; date only ⇒ 00:00:00–23:59:59 (VN time); crossing midnight works (23:10 ⇒ 21:10 … next day 01:10).
- Inputs: `customer_phone` required, `message_date` optional (missing ⇒ asks), new `message_time` optional (pattern `^([01]?[0-9]|2[0-3]):[0-5][0-9]$`), `pl` removed.
- PTT error ⇒ the `s02` step fails and the run is `failed` (fail loud, never `not_sent`).

## Measured
- `test_s3_w2_golden.py -k sr_13_1` → 3 passed (both tenants + broken exits 1). 7 cases: with time + 6 msgs · date only + 1 msg · no msg TADS · no msg VADS 23:10 · missing date · out of scope (FADS) · PTT error.
- `test_ams_2172_sr131_pack.py` 10 passed; `test_s3_w2_pack.py`: 28 passed + 1 skipped; remaining red = `test_the_finished_pack_is_the_draft_plus_the_overlay` and 2 PG errors, **identical on a clean worktree at 44897127** (`tmp/wt-base-2172`).
- `test_s1d_finish.py`: 55 passed, 4 failed — the same 4 fail on the clean baseline.
- Regression set (`test_mcp_tool_contracts_doc`, `test_s1_w1_pack`, `test_s3_w5_golden`, `test_mcp_mock_contract`, `test_ams_2090_sr222_pack`, `test_mcp_requirements_doc`): new tree 4 failed vs baseline 5 failed; the only difference is `test_mcp_tool_contracts_doc` now green after the regeneration. No new red.
- `test_dwf_library_defs.py`, `test_dwf_s1_library_defs.py`, `test_handoff_only_inputs.py`, `test_ams_2121*`, `test_ams_2126*`: same result as baseline.

## Decisions (also in the spec)
- SĐT is a required input of the run and never enters a derive step: a derive echoes its input rows into the run record and the golden PII gate (`pii_hits`) caught it (2 hits) before the change.
- PL2.3 + VietHQ3 in `ams_w2_conclusions`, **W1 table `ams_assignee_by_pl` untouched** (VietHQ3 is already there for TADS · PL2.3; W1-02 gets `assignee` explicitly). VADS row has `in_masterdata: false` because W1 has no VADS · PL2.3 — **AMS to confirm** (answer sr-13.1-Q-2b said same PL).
- Project scope is data (rows in the conclusions table), not a literal in a step (`test_scope_pl_and_assignee_are_data_not_code_in_the_steps`).

## Generator drift (important)
The checked-in finished packs do not equal what the generator emits on this machine even at the clean baseline (`finished_is_draft_plus_overlay` red on ci; e.g. every W2 workflow lacks the widened `shop_value` input). So the finished W2 pack was NOT overwritten with generator output: only the 13_1 delta was applied (script logic: replace workflow, move label, set table version + rows). On a CI that regenerates, the 13_1 body is identical and the stale parts of the other workflows are not mine.

## Open points
- EKS run (`scripts/test-eks.sh`, PG tests + `test_s3_w2_golden.py` fully) not done: no `~/.kube/agentos-eks-dev.yaml` on this machine.
- T-1…T-3 and T-7 still wait for the Budibase key (OQ-3); OQ-4 (B signs the "phone + date only" divergence) still open.
- `message_time` is not extracted by W1-01 (it hands over what the target's inputs declare; chat slot extraction reads the declared input). Check on the E2E (T-7) that the chat / W1-01 path fills it for TADS-67171 (09:33).
- Temporary helper files in the worktree root (`tmp_*.py`, `tmp_*.json`) and `tmp/wt-base-2172` are removed before the next stage.
