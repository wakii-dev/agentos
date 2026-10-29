# access-request-chat-self-service — Senior review Pass 2 (Stage 3: T-18 + T-8 + version bumps) — 2026-10-28

> Spec `docs/specs/access-request-chat-self-service.html` · reads `-stage-2-done.md` (Carry-overs, T-8 MUST),
> `-review-pass-1.md` (P1-1). Scope: uncommitted Stage-3 delta. The owner is testing on kind against the
> deployed build ⇒ nothing that needs a redeploy was changed; the only patch is a NEW test file (no image
> change). Context7 not available ⇒ tech freshness `unverified`; no new dependency (stdlib `subprocess`
> in a test; `temporalio` APIs used — `workflow.patched`, `workflow.execute_activity`, `activity.defn` —
> are the ones the module already uses).

## VERDICT: CHƯA SẴN SÀNG — 0 P0 · 1 P1 open (R-13, needs a decision) · Pass-1 P1-1 FIXED

Pass-1 P1-1 (Temporal `for_each` parent row) is fixed correctly by T-18 (determinism, retry idempotency and
row shape verified; red-when-removed proved). T-8 data matches the MUST list except **R-13**: a notify
failure fails the run after the grants, and only the run owner is addressed (open P1, a contract decision
— not self-applied). Version bumps are version-only and complete (42/42). Patched: one NEW generic guard
test (no redeploy). 4 P2 + 5 P3 → ledger / orchestrator.

## Findings

| Sev | file:line | Finding | Action |
|---|---|---|---|
| ✅ P1-1 (Pass 1) | `runtime/step_for_each.py:268` `_record_parent_row`, `activities/step_row.py`, `worker.py:394` | Temporal now writes the parent `for_each` row: one `record_step_row` activity after `collect()` (succeeded + collected result incl. `gather`) or before raising the terminal `FOR_EACH` error (failed + the same message the dev executor stores), behind `workflow.patched("for-each-parent-row-v1")`. **Determinism:** the marker gates the only new command; an old history replays `False` (no activity) — proved by the existing recorded fixture `test_s1c_fix_replay.py::test_a_run_recorded_after_the_change_replays` (green on the new code) + `test_a_run_recorded_before_the_parent_row_patch_schedules_no_activity`; `patched` is memoised per run, so the second call (amendment re-run) is consistent. **Retry idempotency:** `step_started` UPSERTs on `UNIQUE(run_id, step_id)` (`xmax = 0` audit once), `step_finished` is one UPDATE ⇒ a retried activity or an amendment re-run rewrites the same row. **Shape:** `(status, step_type, outputs)` = dev `_run_step` (succeeded + `run_for_each_in_process` result / failed + `str(ForEachError)`); registered on the `agentos-default` worker (the workflow's own queue). Real `WorkflowEnvironment` test: the readers (`skip_notice` R-8, `suggested_values` R-11) see `${parent.groups}` from the rows. | **Closed.** |
| **P1** | `packs/authoring/ams-w6-access-config-admin.json` s05b (finished pack `config: {channel: fptchat, recipients: ["owner"]}`) ↔ `activities/notify_send.py:356-378` | **R-13 (Must) not met on the real engine.** (a) "Thông báo lỗi không làm lượt chạy lỗi (cấp quyền đã xong vẫn là xong)": `notify_send` RAISES on `NOTIFY_NO_RECIPIENT`, `NOTIFY_SEND_FAILED` (after the activity retries), `NOTIFY_DIRECTORY_UNAVAILABLE` ⇒ step failed ⇒ the run ends **failed AFTER the grants were written** (user + AMS read "lỗi" although access was granted). There is no step-level "tolerate failure" in the engine (grep `on_error`/`continue_on_error`: none). (b) Recipients: R-13 says requester + grantee (if different, has an address) + approver; the overlay sends to the run owner only (the binding note says so: "người nhận = người chạy lượt") — a scope narrowing not recorded in §Design Autonomous Decisions / Changelog. (c) Golden `chat_notify_fail` (spec §Verification) and `chat_on_behalf` notify assertion do not exist (fake engine records `notify_send` as always-OK). **On kind today** (repo values, not live-checked): `AGENTOS_FPTCHAT_ENABLED` unset ⇒ channel off ⇒ the step succeeds as `skipped` (receipt `{status: skipped}`, `notify.send.skipped` audit, `agentos_notify_send_total{outcome=disabled}`) — visible, not silent, run not failed. If a tenant switches `integrations.fptchat_enabled` on and the stub is unreachable ⇒ run FAILED after the grant. | **Open — decision (B/orchestrator), needs redeploy; NOT self-applied** (changes the notify contract: rule 10 of `notify_send` is "fail loud"). Proposed generic patch (opt-in per step, data): notify step config `"on_failure": "report"` (enum `fail`=default \| `report`, declared in the `notify` skill-type `config_schema`); in `notify_send`, when `report` and the failure is definite (`no_recipient`, final attempt of `send_failed` via `activity.info().attempt >= max`, `directory_unavailable`): settle the ledger row `failed`, `count_send(channel, <outcome>)`, audit `notify.send.failed`, `logger.warning`, and RETURN `_receipt("failed", error=<code>)` instead of raising; overlay s05b `config.on_failure = "report"`; golden fake honours it; tests: `chat_notify_fail` (send refused ⇒ run `succeeded`, receipt `failed`, metric +1) red-when-removed. Recipients (b): either B accepts "owner only" for this release (record in §Design + ledger) or add `notify_recipients` extras — the approver/grantee are run-time people, which the extras table (static rows) cannot express ⇒ needs design. |
| P2 | spec §Tasks / §Changelog | T-18 (`for-each-parent-row-v1`, Pass-1 P1-1 decision) is not in §Tasks nor §Changelog; T-8 row still ⬜; R-13 recipient narrowing (above) not recorded. §13.4: spec must match what was done. | Orchestrator (spec owner): add T-18 row + Changelog line + T-8 status/evidence. Not edited here (Reviewer Log only). |
| P2 | overlay `s03_approval.editable_inputs[space_key]` `x-agentos-options-from.search = "space_key"` ↔ `confluence_list_spaces` contract (`space_key` = exact filter, pattern `^[A-Za-z0-9~][A-Za-z0-9_~-]{0,63}$`) | The approval-card picker sends what the AMS types as `space_key`: a prefix ("MAU") finds nothing (exact match), a space NAME with a blank or Vietnamese letters violates the input pattern ⇒ `reason: "Không tải được danh sách: …"`. The picker works only for an exact key. | Ledger (data fix, reseed): drop `search` for this source ⇒ `_approval_options._tool_choices` loads the list and filters by value/label server-side (same as `group`); watch the 100-item `MAX_OPTIONS` cap (carry-over "Confluence group list > 100"). |
| P2 | `step_for_each._record_parent_row` | The whole collected result (all `items` = every child result) goes into ONE activity argument ⇒ one Temporal payload; children were each < the 2 MB blob limit, their sum may not be (50 items × table outputs). Today SR-10.1 has ≤ 9 small items. | Ledger: bound it (e.g. store `items` only when under a size budget, else `items: null` + `report`) or document the cap next to `max_items`. |
| P2 | OQ-7 (`issue_key` never filled from a pasted business ticket) | Deterministic fill is proved (`test_sr10_a_pasted_ticket_never_fills_the_request_ticket…`). With `intent.slot_model_fill` on, the only thing keeping a model from putting `TADS-65703` into `issue_key` is the input's `note` (prompt text) — "make the LLM right" tier; the confirm card is the HITL backstop. | Ledger: a declarative "never filled from chat" flag on the input (or `issue_key` excluded from model fill when a derive took the link) — Validation tier, not prompt. |
| P3 | `step_for_each.run_on_temporal` | Row order differs: dev writes the parent row first (`step_started` before children), Temporal last (after children) — `list_steps ORDER BY id` shows the parent after its children on Temporal. Readers here key by `step_id` (no impact). | Ledger (cosmetic, UI step list). |
| P3 | amendment re-run of a `for_each` (Temporal + dev) | A re-run with fewer items leaves stale `<id>[k]` child rows from the first run (UPSERT only touches indices that ran). No reader uses child rows by index. | Ledger. |
| P3 | `services/api/_approval_options.py:71-73` | Two `from services.runtime.approval_amendments import …` lines split by a blank line (ruff passes; style). | Fix when next touched. |
| P3 | `docs/guide/digital-worker-team-test-guide.html:228` | Still shows SR-10.1 `1.6.0` and "Mã nhân viên" wording. | T-10 (docs). |
| info | version bumps | `git diff HEAD -- packs/authoring/` (base = fork point `86ca2793`; note `origin/ci` has moved 14 commits ahead): W2/W3/W5/W7 overlays change **only** `"version"` lines; W4 adds `"version": "1.0.1"` to `wf_ams_inc_09_1` (had none in the overlay; + the `}`→`},` it needs) and bumps `wf_ams_inc_18_1` 1.1.0→1.1.1. 42 workflows have a changed finished `definition` (41 W2–W7 from T-1 `handoff_only` + SR-10.1) and **all 42 changed `version`**; 0 bumped without a change. | ✅ |
| info | username label + 6 intent examples | Both are overlay DATA (`inputs.username.label`, `intent.examples`); no per-case code. Old label "Mã nhân viên (tên đăng nhập Jira/Confluence)" survives only in `test_intent_chat_kinds.py:459` as a synthetic definition of its own (does not pin the pack) — green. Playwright `aegis-access-grant.spec.ts` already uses the new label. | ✅ |

## Added by the reviewer (no redeploy needed — test only)

`services/tests/test_pack_workflow_version_bump.py` — ONE generic guard: for every finished pack
(`workforce_seed/packs/*.json` with a `workflows` list), a workflow present at the branch base whose
`definition` differs must carry a different `version`. Base = `git merge-base HEAD origin/ci` read with
`git show` (merge-base, not the `origin/ci` tip: the tip moves — a pack changed on `ci` after the fork
would otherwise fail this branch for someone else's change); skipped when git / `origin/ci` is
unavailable (shallow CI clone, tarball); a pack new on the branch is skipped. Red-when-removed proved:
reverting the first changed W2 workflow's bump (`wf_ams_inc_03_1` back to 1.2.0) ⇒ `assert ['ams-w2-orde…c_03_1@1.2.0'] == []`;
restored ⇒ green.

## T-8 MUST list (stage-2 carry-overs) vs the overlay

| Item | Result |
|---|---|
| per-system guards + `degrade_when_skipped` (cases/unless) on s04a (Jira) / s04c (Confluence) / s05a | ✅ data; `test_sr10_each_system_declares_why_its_part_is_left_out`, guard table test on the shared evaluator |
| approval payload items (requester `${initiator}`, grantee, original link, candidates + source role) in `summary`/`why` text | ✅ `${initiator}` is in run inputs on the chat path (`intent/dispatch.start_run` adds it) and dev; `test_sr10_the_card_names_requester_grantee_request_and_the_suggestions_with_their_role` |
| `editable_inputs` + `x-agentos-options-from` + `suggested` | ✅ (jira_group `jira_list_groups` search `query` = live search; space_key P2 above; group = load + server filter) |
| notify fptchat; kind with no recipient | ⚠️ P1 above (degrades visibly as `skipped` when the channel is off; FAILS the run otherwise) |
| next_steps → plain `/my-connections` (no query) | ✅ `definition.next_steps[0].id == "/my-connections"` |
| OQ-7 business ticket never commented | ✅ deterministic (no derive into `issue_key`; s05a guard needs `issue_key`); P2 for model fill |
| `max_items` 50 | ✅ `s02e_role_groups.for_each.max_items = 50`; `MAX_SUGGESTED = 50` |

## Boundary table (§8.5)

| Boundary | A side | B side | Result |
|---|---|---|---|
| `editable_inputs` overlay ↔ parser | overlay entries: str or `{name, x-agentos-options-from?, suggested?}` | `approval_amendments.editable_entries` (str/object, `name` stripped) → `editable_inputs` ∩ non-`handoff_only` declared inputs | ✅ all 6 names are declared inputs; `username`/`issue_key` not editable (422 test) |
| parser ↔ `_approval_options` | `editable_fields`: `_build_field` + `has_options` + `suggested` (rows blackboard + current) | `approvalAmendments.ts` `ApprovalEditableField{…, has_options?: boolean, suggested?: string[]}`, `isOffSuggested` | ✅ names/types match; `suggested` now non-empty on Temporal (T-18) |
| `x-agentos-derive` overlay ↔ `slot_derive.parse` ↔ seed | 3 declarations (`access_request` hosts `atlassian`, `space_key` hosts `confluence`, `jira_project` hosts `jira`) | `parse` + `pack_checks.check_derive_declarations` in `loader._validate_workflow` (tools declared + no-approval reads) | ✅ W6 seeds; note `access_request` needs `intent.derive_hosts.atlassian` set (both hosts) — admin data, else nothing is derived for it (no error) |
| project_role_groups ↔ T-14 defs | s02d `entry_link_ids` (`exclude` admin roles) → `kept` (table) ; s02e `for_each.over ${s02d_role_ids.kept}` as `project_role`, `role_id ${project_role.id}`, `gather {candidates: actors, groups: actors.*.group}` | `library-table entry_link_ids@1.0.0` (`kept` records `{key,id}`), `mcp_jira_jira_get_project_role_groups@1.0.0` `keep_items {field actors, where type group-actor, drop name ${exclude_groups}, select {group: name, role: /name}}`; `resolve_items` frame-envelope branch; `collect(gather)` | ✅ golden: kept = Developers/Project Developers/Users, groups = the 4 TADS groups, candidates role = "Project Developers", no person in any pre-approval output |
| `for_each` parent row ↔ readers | `record_step_row(run, id, type, status, result \| error)` | `chat_run_followup.blackboard` (by `step_id`, outputs_json), `suggested_values` (`walk_path`) | ✅ Temporal env test |

## Tests (real output, PG `tmp/test-env.sh`, `PYTEST_XDIST_WORKER=rev2`, `-n 0`)

- Main set (25 files: `test_for_each_parent_row_temporal, test_s1c_data_for_each, test_s3_w6_pack,
  test_s3_w6_golden, test_approval_amendments, test_kb_chat_run_followup, test_project_role_groups,
  test_atlassian_aegis_library_defs, test_s1_w6_pack, test_dwf_pack_lint, test_handoff_only_inputs,
  test_s3_w2_pack, test_s1_w3_pack, test_s3_w4_pack, test_s3_w5_pack, test_s1_w7_pack, test_s3_w2_golden,
  test_s3_w4_golden, test_s3_w5_golden, test_s1_w3_golden, test_s1d_finish, test_pack_workflow_version_bump,
  test_mcp_mock_contract, test_intent_slot_derive, test_intent_chat_kinds`): **677 passed, 5 skipped, 0 failed**
  (216 s). The 2 Pass-1 reds in `test_atlassian_aegis_library_defs` are green now. (There is no
  `test_s3_w3_pack.py`; W3/W7 are covered by `test_s1_w3_pack.py` / `test_s1_w7_pack.py`.)
- Replay + contracts (`test_s1c_fix_replay` — recorded pre/post `step-for-each-v1` histories replay on the
  new code — `test_image_ships_tool_contracts, test_mcp_mock_catalog, test_s2b_library_defs,
  test_chat_cards_schema, test_s1e_pack_tables_admin`): **357 passed, 1 skipped**.
- Red-when-removed: `_record_parent_row` neutralised ⇒ 3 fail (`test_a_for_each_step_on_temporal_writes_its_row…`,
  `…maps_a_for_each_error…`, `…records_the_parent_row_with_the_gathered_result`); restored ⇒ green.
  Version guard: one W2 bump reverted ⇒ red; restored ⇒ green.
- `ruff check` on the 12 changed/new .py of the scope: clean. `lint-guardrails.sh --staged` (all files staged,
  then `git reset -q`): **PASSED WITH WARNINGS** (8 pre-existing `except Exception` warnings, 0 BLOCK).
  Sizes: `worker.py` 500/500, `step_for_each.py` 331, `step_row.py` 44, `workflow.py` 2149 ≤ 2218 ceiling.
- `secret-scan.sh` on the reviewer's two files: CLEAN (BLOCK=0 WARN=0).
- Pre-existing reds listed by the orchestrator were not in this set (not re-run).

## Ledger candidates (T-10; not written to TECHDEBT.md)

P2: space_key picker search = exact filter · parent-row payload size (bound/document) · OQ-7 relies on the
note under model fill · (if B accepts owner-only) R-13 recipients approver/grantee not notified.
P3: parent row order on Temporal · stale child rows after an amendment re-run with fewer items ·
`_approval_options` split import · test guide still 1.6.0 · no recorded replay fixture of a history
WITH `for-each-parent-row-v1` (live env test only).
