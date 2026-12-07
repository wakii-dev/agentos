# ams-sr-18-1 — senior review (G8), pass 1 — 2026-12-03

Scope: the full uncommitted change in `tmp/wt-2652` (branch `feat/2652-ams-sr-18-1`, #2652, base `467ab71b`; `git diff HEAD` plus untracked files). Spec `docs/specs/ams-sr-18-1.html` (bản 5). House rules: `docs/specs/ams-use-case-contract.html` (R-3, R1–R10) and `docs/guide/ams-use-case-playbook.md`. I formed this view from the code before reading the stage handoffs; afterwards I checked their claims (13 + 2 golden cases, 72 → now 73 pack tests, pack_lint 0, versions rc 0). The claims hold.

**Verdict: APPROVED.** No P0 or P1 findings. I found and patched two P2s and two P3s. Two P3s stay open as notes. Nothing was committed or pushed.

## Scope per requirement

| R | Status | Evidence |
|---|---|---|
| R-1 no jira-confluence | ✅ | The fragment has no `mcp_jira_confluence_*` step; s02a and its approval are gone. `test_the_workflow_never_uses_jira_confluence_writes_or_asks_for_an_approval`, `test_nothing_of_the_old_definition_is_left`. The pack-level jira-confluence entry stays for the other workflows (test pins it). |
| R-2 Bước 4 gate | ✅ | Three `ams_required_fields` 1.8.0 rows: image (`image_attachment`), shop_code, and customer_code as ONE alternation `lp\d{18}` OR a 15-digit code that is not part of a longer digit run (AD-14). Asks contain none of the pattern words. s00b reads the codes with the gate row's own pattern (`rules` from s00r; #2398 one source). Tests: all 5 sample shapes pass the gate; each missing field asks once; changing the table row changes s00b (one source); mutation `w1_shop_row_pattern` → 11 failures. |
| R-3 Bước 4.1 lookup + verdicts | ✅ (mock) | aegis `vac-customer-read.searchVaccineCustomer`, `item_actor_sso` as the Monitor, `max_items 1`. All 7 verdicts have a golden case and a unit case. `update_customer = 0`, `human_approvals = 0`. Mutations on lcv_ok, tcqg_ok and many_customers are all caught. |
| R-4 evidence image | ✅ | `table_evidence_image@1.1.0` only for matched / mismatch. Rows hold kind / ticket code / system code / result. The image goes through `evidence_files`; when it can't be drawn, the hand-off still happens (test). |
| R-5 one hand-off to W1-02 | ✅ | `target_workflow = allowed_targets = [wf_ams_w1_02]`, `single_card`, business_keys as SR-02.1-VAC, `item_key ${issue_key}:conclusion`, `item_version` = s00v version. No step targets W1-04. Stops degrade with a review code. Requester text has no «AMS» and no codes (test with TECHNICAL regex). Mutations on item_key and single_card are caught. |
| R-6 keywords | ✅ | Five VADS rows with weight 2. The 5 samples route to SR-18.1. SR-14.1 / SR-01.x regression samples are unchanged. Sheet phrase «Gỡ mã TCQG trên profile KH» still → SR-01.1. Ties: see P3-A. |
| R-7 fields row | ✅ | VADS · SR-18.1 · pl/epic/assignee empty · monitor_only, the same as INC-11.1 / SR-02.1-VAC. `rsa_vaccine` exists in `ams_team_pic` 1.6.0 (VADS → AnhBLV1). `Vaccine` exists in `ams_pl_tenant` (VADS, long_chau). |
| R-8 business card confirmed by AMS | ❌ (T-2) | Not done; this is a human step and does not block the code. |
| R-9 versions / docs | ✅ / partly | wf 2.0.0 in fragment = finished pack; overlay `deploy: false`; `check_pack_versions --base origin/ci` rc 0 (base had moved to b51759e at the final run); pack_lint W1 + W5 0 findings. MCP docs regenerated. AMS sheet and test guide still open (T-9, recorded). |
| R-10 E2E | sau merge | T-8. |
| R-11 aegis tool | sau merge | T-3. The fixture comment marks `customerId` as UNVERIFIED, and `verified_against` stays null. |
| R-12 skill + fixture | ✅ | `mcp_vac_customer_read_search_vaccine_customer@1.0.0` in library-vac-sales 1.3.0. The fixture uses the aegis wire (no annotations on the wire, no outputSchema), and every output is optional/nullable. `test_vac_customer_read_library_defs.py` passes. |
| R-13 real-data gate | sau merge | The workflow runs on the mock base_url only. |

## Boundary table

| Contract | Side A | Side B | Match? |
|---|---|---|---|
| s02e `handoff_inputs` ↔ W1-02 inputs | assignee_team, evidence_files, issue_key, issue_type, monitor, pl, project_key, reply_action, reply_cause, reply_greeting, reply_only, reply_result, reply_text, ticket_note | W1-02 declares all 14 (types: reply_only boolean, evidence_files array, the rest string) | ✅ (also `test_w1_02_accepts_and_consumes_every_key_the_hand_off_sends`) |
| reply_only value | s02d derives Python `True/False` | boolean input | ✅ |
| evidence_files shape | `[{ref, filename}]`, empty list when there is no image | the SR-04.2 shape W1-02 consumes | ✅ |
| epic | not sent | W1-02 treats an absent epic as «no Epic» (SR-04.2 precedent sends it; SR-02.1-VAC does not) | ✅ |
| assignee_team `rsa_vaccine` | s02d constant on matched | `ams_team_pic` VADS rsa_vaccine → AnhBLV1 | ✅ |
| monitor | `s00a.monitor_name?` | same source as SR-02.1-VAC / SR-04.2 / SR-15.1 | ✅ |
| item_version | `s00v_requester_version.rows_derived.0.version` | SR-02.1-VAC pattern (content version, not Jira `updated`) | ✅ |
| skill outputs ↔ fixture ↔ s01b | outputs total (number), items (array) | fixture output_schema total, items[{customerId, lcvId, nationalVaccineCode, isSearchTcqg}] | ✅ (s01b reads `items.0.total`, `items.0.items.0.lcvId / nationalVaccineCode`, the for_each frame as in SR-02.1-VAC) |
| tool error ↔ read_failed | fixture `$tool_error` (500) for LP…009 | s01b `lookup_ok` needs count 1, failed 0, status succeeded, total present | ✅ (golden `sr181_read_failed`) |
| gate pattern ↔ s00b extraction | W1 `ams_required_fields` SR-18.1 customer_code row | s00b `cc_pattern` = that row's pattern via `s00r_required.rows_derived.0.rules`; no regex copy in s00b / s00l / s00r (test asserts it) | ✅ one source (#2398) |
| keyword case | gate runs on folded text (`lp…`) | `upper_text` for the keyword, so the RSA call gets `LP…` | ✅ |
| `ams_requester_version.evidence_file_pattern` ↔ evidence file name | `(?i)^[a-z0-9-]+-(check\|evidence)-run_[0-9a-f]{16}[.]png$` | `vac-customer-check-${run_id}.png` | ✅ (our own image does not bump the content version) |
| mock pod ↔ pack base_url | `infra/eks/mcp-mocks.yaml` Deployment/Service `mcp-mock-vac-customer-read` with the aegis label | `http://mcp-mock-vac-customer-read.agentos.svc.cluster.local:8000/mcp/vac-customer-read`, the same as vac-order-check-read | ✅ |

## Findings

| ID | Sev | Where | Finding | Action |
|---|---|---|---|---|
| P2-1 | P2 | fragment `wf_ams_sr_18_1.json` s02d `request_clean` (l.1151) + finished W5 pack, same expr | `ticket_note` (the project comment) copies the «Mô tả» line of the ticket after it replaces whole-word LP/TCQG codes. Other long digit runs pass through untouched: a phone number, an ID card number, a 23-digit SO. AD-15 says the note does not re-write ticket data, and the pack_lint ticket_note list does not catch digits. | **Fixed:** the line is dropped when any run of 9+ digits remains (`lp[0-9]{18}\|[0-9]{9,}`). A shop code (5 digits) stays. Test added in `test_matched_goes_to_the_project_team…` (phone-, ID- and order-shaped synthetic values). It is red when the fix is reverted (checked). |
| P2-2 | P2 | fragment s01b `verdict` (l.874) + finished pack | When the lookup answers `total = 1` with no code at all (items missing or both fields absent; GJSON omits missing fields, and every field is optional by contract), the verdict was `mismatch`. That sends the requester «mã … không khớp», which is wrong at the boundary (G0 inv. 4). | **Fixed:** `total_n == 1` with both system codes empty ⇒ `read_failed` (neutral stop for a person). The case where only one kind is empty is still `mismatch` (intended: the customer exists and has no code of that kind). A new parametrized case is red when the fix is reverted (checked). |
| P3-1 | P3 | `authoring/ams-w1-ticket-coordination.json` _comment l.3 | The comment said «W1-01 1.90.0», but the version is 1.91.0 (AD-16). | **Fixed.** |
| P3-2 | P3 | `library-vac-sales.json` _comment[0] | Broken sentence «…aegis !220). and vac-customer-read…». | **Fixed** (`; vac-customer-read`). |
| P3-A | P3 | `ams_use_case_keywords` SR-18.1 rows | A text with both an SR-01.1 word and an SR-18.1 word scores 2 : 2 and ties. Examples: «gỡ mã TCQG … mã (bị) trùng» (SR-01.1 2.0 vs SR-18.1 2.0), «LSTC» with «đồng bộ mũi tiêm / cổng TCQG» (SR-19.1), «đẩy mũi tiêm» (SR-11.1), «lịch sử tiêm» (SR-14.1). A tie leaves the route empty, so AMS chooses by hand (degrade-to-resolvable). No ticket is stolen, and all 5 SR-18.1 samples plus the regression samples route correctly. The stage-1 handoff already names the risk. | Not changed (keyword weights are decided by sample scoring, R-6/OQ-6). Watch the real routing at T-8. |
| P3-B | P3 | s00b `keyword` | When the ticket has several LCV codes, only the first is looked up (the description's LCV first). A second LCV is still compared (`sys_lcv in lcv_list`). For VADS-34688 (old LCV in a comment, new LCV in the description) the new one is looked up. The design says «tra theo LCV rồi TCQG», and this behaviour matches it. | Note only. |

No other findings: there is no per-case `if` in platform code (all changes are pack data, a fragment, a fixture, a mock manifest and docs); no feature beyond the spec; no write tool, no approval, no W1-04 target; requester and project texts are Vietnamese, contain no «AMS» and no codes (test); the evidence image has only the allowlist fields.

## Mutation check (tests red when the line is reverted)

| Mutation | Result |
|---|---|
| tcqg_ok always 1 | 5 failed |
| lcv_ok always 1 | 2 failed |
| `many_customers` branch removed | 3 failed (incl. golden) |
| item_key `:conclusion` → `:reply` | failed |
| single_card false | 59 failed |
| pl Vaccine on every verdict | 9 failed |
| W1 shop_code pattern emptied | 11 failed |
| W1 `LSTC` keyword broken | 1 failed (routing of the 34855 sample) |
| P2-1 fix reverted | 1 failed |
| P2-2 fix reverted | 1 failed |

All files were restored after each mutation, and the diff stat is unchanged.

## Freshness of skill versions (published on ci vs used)

| Skill | Used | Latest published | Newest AMS fragments (SR-15.1 2.0.0 / SR-04.2 2.5.1 / SR-02.2-VAC) | Verdict |
|---|---|---|---|---|
| workflow_handoff | 1.3.0 | 1.7.0 | 1.3.0 / 1.3.0 / 1.3.0 (SR-05.1, SR-17.1: 1.6.0) | OK. 1.4.0–1.7.0 only add optional inputs (rerun_limit, on_no_handback) that SR-18.1 does not need. It matches its template. |
| table_evidence_image | 1.1.0 | 1.3.0 | 1.0.0 / 1.1.0 / 1.1.0 + 1.2.0 | OK. It uses `info` + `highlight` (1.1.0). 1.2.0 (group_by) and 1.3.0 (show_source_line) are optional and not needed. |
| column_derive | 1.0.1 | 1.1.0 | 1.0.1 everywhere in the W5 / VAC fragments | OK (same as its templates) |
| rule_table_decision | 1.1.0 | 1.1.0 | 1.1.0 | latest |
| ams_ticket_required_check | 1.2.0 | 1.3.0 | 1.2.0 | OK. 1.3.0 only adds the `template_attachment` source (#2613), which SR-18.1 does not use. |
| ams_requester_version | 1.1.0 | 1.1.0 | 1.1.0 | latest |
| ticket_agent_comments | 1.0.0 | 1.0.0 | 1.0.0 | latest |
| mcp_jira_requester_read_jira_get_issue | 1.1.0 | 1.1.0 | 1.0.1 / 1.1.0 / 1.1.0 | latest |
| External libraries | none added | — | — | N/A |

## Test results (after patches)

- Requested set (`--noconftest`, 10 files): **669 passed, 1 skipped, 1 failed, 1 error**. The failed test is `test_s3_w5_golden[wf_ams_sr_04_2]` and the error is `test_s3_w5_pack::test_installs_and_publishes_only_once_bound`; both are known reds on clean ci.
- `test_ams_2652_sr181_pack.py` alone: 73 passed (72 + the new P2-2 case; the P2-1 asserts are in an existing test).
- Every modified test file (`git diff HEAD --name-only -- services/tests`, 43 files, `-n 8`, before P2-2): 1683 passed, 16 failed, 10 errors. I ran all 26 failing ids on a clean detached worktree at `467ab71b`, and all 26 are red there too, so the branch adds no new red. The temporary worktree is removed.
- `scripts/check_pack_versions.py --base origin/ci`: rc 0.
- `scripts/pack_lint.py` W5 + W1: 0 findings each, rc 0.
- Not run here: `scripts/test-eks.sh` (pytest with the conftest on EKS, T-7), the real E2E (T-8), and the AMS sheet sync (T-9).

## Files patched in this review

- `services/runtime/workforce_seed/packs/authoring/fragments/wf_ams_sr_18_1.json` (P2-1, P2-2)
- `services/runtime/workforce_seed/packs/ams-w5-customer-vaccination-data.json` (P2-1, P2-2: the same two expressions)
- `services/tests/test_ams_2652_sr181_pack.py` (P2-1 asserts, P2-2 case)
- `services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json` (P3-1, comment only)
- `services/runtime/workforce_seed/packs/library-vac-sales.json` (P3-2, comment only)

The version stays 2.0.0. The workflow is new at 2.0.0 in this unmerged MR, and check_pack_versions passes.
