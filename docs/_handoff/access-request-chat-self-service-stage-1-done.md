# access-request-chat-self-service — Stage 1 done (T-1, T-2, T-3, T-4, T-13) — 2026-10-28

> Spec `docs/specs/access-request-chat-self-service.html` · nhánh `feat/access-request-chat-self-service` (từ `ci` 86ca2793) · chưa commit, chưa deploy, chưa E2E.

## Gate (orchestrator, real output)
27 test files (PG, `-n 0`, `PYTEST_XDIST_WORKER=gate1`): **928 passed, 2 skipped, 7 failed** — all known:
5× `test_s1c_route_handoff` (TD-2199, red on clean ci), `test_guard_surfaces[intent]` (TD-2064),
`test_atlassian_aegis_library_defs::test_the_granted_actor_is_found_by_name_never_guessed` (T-13 mock data ⇒ T-14 fixes).

## Delivered
- **T-1 (R-3):** `HANDOFF_ONLY_KEY = "handoff_only"` in `intent/slots.py`; `widen_contracts` sets it; `spec_from_input` ⇒ no slot; `pack_checks.check_input_flags` (bool) called from `loader._validate_workflow`. Packs W2–W7 regenerated (+1464 lines, all the flag). SR-10.1: 34 flagged inputs. Full run form unchanged (advanced) — B 2026-10-28.
- **T-2 (R-1/R-2/R-15):** `chat_cards.form_from_definition(only=…)` (new `ai/chat_card_form.py`: `missing_form`, `value_problems`); Portal `_missing_inputs` ⇒ `[form, link "Mở biểu mẫu đầy đủ"]`; `ChatBody.form = {of_turn, form_id, values}` (≤32); Cowork shows only missing (OQ-10) + `of_turn` passed by `routes_chat_gateway`; R-15 held card on confirm without `runs.trigger`.
  Card: `{"card":"form","form_id":"workflow:<id>","turn_id","plan_hash","title","submit_label":"Tiếp tục","fields":[{name,type,label,required,value,source,note?,min?,max?,max_length?,values?}],"advanced":[]}`; `/kb/chat/confirm` data may be `{run_id:null, card:{card:"held",…}, reply}`.
- **T-3 (R-4/R-5):** `slot_values` url kind; `intent/slot_derive.py` (`x-agentos-derive`: `from_url{hosts_config,path[],query?}`, `from_tool[{server,tool,args,take,verify?}]`, never `{principal.*}`); called in `gateway_turn` after `slot_options.prepare`; config `intent.derive_hosts.<name>` per tenant (unset ⇒ nothing derived); metric `agentos_intent_slot_fill_total{source="link",…}`.
- **T-4 (R-14, TD-2219):** `loader._seed_workflow` keeps a newer current version (`_newer_current`); lower pack version only recorded in `workflow_versions`. Autonomous decision ⇒ spec §Design.
- **T-13 (R-6):** mock `jira_list_groups`, `jira_list_projects`, `confluence_list_groups`, `confluence_list_spaces`; generic `fixture_filter` (answers.py/contract.py); TADS roles Administrators 10002 / Developers 10001 / Project Developers 10200 (4 groups) / Users 10000; MAUUSR (no group actor), MAUONE (1 group). New `test_mcp_mock_list_tools.py`. **kind: rebuild `mcp-mock:dev`.**

## Carry-overs for Stage 2+ (verbatim notes)
- T-14: test_atlassian_aegis_library_defs.py:212 asserts _actors('tads-developers') in jira_get_project_role default; after T-13 default (Developers 10001) = users only ⇒ red. Fix in T-14: use fixture_overrides['10200'] (Project Developers), e.g. _actors('bo-longchau').
- After T-4: move pack_checks.check_input_flags(definition) call into loader._validate_workflow, remove from check_option_sources (T-1 hidden coupling).
- Stage-1 gate must also run the W1→SR-10.1 hand-off golden (R-3 acceptance).
- DONE (orchestrator): check_input_flags moved to loader._validate_workflow.
- Ledger (T-10): test_s1c_data_pilot.py 11 red pre-existing on clean ci 86ca2793 ('mcp_jira_jira_get_issue@1.0.0 is not in the library of tenant long_chau') — not this branch.
- Ledger (T-10): version collision — republish/Publish takes next minor; pack later bumping to same number with different definition ⇒ loader fails loud "already published with a DIFFERENT definition".
- Spec §Design Autonomous Decision (T-4): keep newer current version; record lower pack version in workflow_versions only; pack follows again once it ships a higher version. Untested branch: newer current is `tested` + pack declares published.
- TD-2219 → Done after commit (T-10).
- VERIFIED LIVE (orchestrator probe 2026-10-28): unknown project on aegis jira_list_project_roles ⇒ tool error isError=true, text 'call failed, status: 404, response: {"errorMessages":["No project could be found with key \'TADS\'."],"errors":{}}' (same shape as the user-lookup 404) ⇒ T-14/T-8: declare x-agentos-absent-on [404] on mcp_jira_jira_list_project_roles contract + mock override for an unknown key (e.g. NOPE) with "$tool_error" → project_found=false. Mock file is tools/mcp_mock/fixtures/jira.json (T-13 done; T-14 may edit for this).
- VERIFIED LIVE: jira_list_groups total = count of MATCHES (query "bo" ⇒ total 9, 9 groups). Live role URLs use numeric project id (…/project/10317/role/10200); mock uses key — role_id parsing must take the last path segment only.
- T-13 added MAUONE (one group: mau-trien-khai) for chat_single_candidate golden; MAUUSR has no group actors.
- Kind needs rebuilt mcp-mock:dev image.
- OWNER 2026-10-28: Confluence host = confluence.frt.vn; sample link https://confluence.frt.vn/pages/viewpage.action?pageId=308347355&spaceKey=TOS&title=... ⇒ T-8 overlay: space_key from_url also `query: "spaceKey"` (first), then pageId → confluence_get_page; config intent.derive_hosts.jira=reqs.frt.vn, intent.derive_hosts.confluence=confluence.frt.vn (per tenant; seed/env.ci). pageId 9 digits ⇒ redactor keeps it (T-3 probe); 10–12 digits masked ⇒ T-16.
- T-2 follow-ups: FE must branch /kb/chat/confirm data.card.card (held vs run_status); shared pytest/vitest card fixture (T-6); value_problems imports private slots._pattern_ok (make public in Stage 2 slots owner); prior_turn_text could move to intent/events.py; chat_cards AUTO_FILLED_SOURCES needs "link" + label "em suy ra từ link" (T-3 note).
- T-3 follow-ups: SlotSpec could carry `derive` (Stage 2 slots owner) to avoid re-reading definition_json; pack_checks could call slot_derive.parse at seed (fail loud).
- Pre-existing red: test_guard_surfaces::test_input_only_surfaces_make_no_model_call[intent] = TD-2064.
