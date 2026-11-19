# ams-w1-intake-skills — Stage 2 · agent `w2` (T-2 data, T-4 block, T-6) — done, 3 orchestrator items open

> Spec `docs/specs/ams-w1-intake-skills.html` · branch `feat/2275-ams-w1-intake-skills` · no commit.
> W1 pack not touched (agent `w1` owns it).

## Files

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/authoring/blocks/ams_ticket_intake.json` | **new** — the shared intake block (11 `ib_*` steps, params `use_case` / `workflow_id` (required) / `provided` (object, default `{}`), `requires_inputs` issue_key, project_key, issue_type, monitor; `external_tables` = the 6 W1 tables + `ams_ticket_required_fields`). No use-case code in any step (test pins it). |
| `services/runtime/workforce_seed/packs/authoring/ams-w2-order-payment-investigation.json` | overlay: table `ams_ticket_required_fields` 1.5.0 → **1.6.0**; `wf_ams_inc_15_1` 1.8.1 → **1.9.0** + `include_blocks` + new thin `s00c_requester_info` + `data_classes` + `ticket_content` + one data_purpose sentence; `#2275` line in `_comment` and `pack._comment`. Text-edited, so the hand formatting is kept. |
| `services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json` | finished pack (see "How the finished W2 pack was produced"; it is NOT a fresh finish). |
| `services/tests/test_ams_2275_intake_block.py` | **new**, 20 tests (466 LOC). |
| `services/tests/test_s3_w2_inc151_requester_info.py` | updated (justified below). |
| `services/tests/test_s3_w2_inc151_evidence_images.py` | updated: the golden run binds the W1 tables + the detector double. |
| `services/tests/test_ams_2218_inc151_monitor_chosen.py` | updated: the same in its golden revert test, plus a no-crash assertion. |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_15_1.jsonl` | updated (justified below). |

## Block step list (in the finished 15.1, between `s00b_ticket_facts` and `s00c_requester_info`)

`MANUAL` = `ib_run.rows_derived.0.manual == 1`. `ib_run` derives `run_mode = 'AUTO' if cell_text(${_handoff.parent_run_id?}) else 'MANUAL'`, the same rule as W1-02 `s00_run_inputs`.

| Step | Skill | depends_on | Guard |
|---|---|---|---|
| `ib_run` | column_derive@1.0.1 | — | — (every run) |
| `ib_get_issue` | mcp_jira_jira_get_issue@1.0.3 | — | — (every run) |
| `ib_detect` | ams_use_case_detect@1.0.0 (LLM extract) | ib_run, ib_get_issue | MANUAL |
| `ib_route` | ams_use_case_route@1.0.0 (+ `${table.ams_use_case_keywords}`) | ib_detect | MANUAL |
| `ib_route_lookup` | table_lookup@1.0.0 (`${table.ams_use_case_routes}`) | ib_route | MANUAL |
| `ib_use_case_check` | column_derive@1.0.1 → matched / mismatch / keywords / detected / card_text | ib_route_lookup | MANUAL |
| `ib_use_case_approval` | **approval**, `ams.approver`, payload summary = card_text; no `on_reject_steps` | ib_use_case_check | `ib_use_case_check.rows_derived.0.mismatch == 1` |
| `ib_required` | ams_ticket_required_check@1.0.0 (`${table.ams_ticket_required_fields}`, `provided` = `{{provided}}`) | ib_get_issue | — (every run, AD-4) |
| `ib_fields_plan` | ams_ticket_fields_plan@1.0.0 (use_case/route = params, 4 W1 tables) | ib_run, ib_get_issue | MANUAL |
| `ib_fields_handoff` | workflow_handoff@1.3.0 → wf_ams_w1_02, fields_only, monitor `${monitor}`, item_key `${issue_key}:intake`, item_version `${ib_get_issue.updated?}`, single_card + business_keys | ib_fields_plan, ib_use_case_approval, ib_required | MANUAL `and plan.applies == 1 and plan.status_open and not plan.monitor_in_ams` (R-7, R-9) |
| `ib_gate` (exit) | column_derive@1.0.1: `complete`, `missing_list`, `missing_text`, `missing_sentence`, `run_mode` | ib_required, ib_use_case_approval, ib_fields_handoff | — |

- Hand-off inputs: issue_key, project_key, issue_type, monitor, assignee, pl, epic, fields_only, monitor_only, assignee_from_monitor, ticket_note (= the missing sentence). All of them are declared inputs of W1-02 (tested), so ADR-0093 does not refuse any of them. W1-02's own card is unchanged (OQ-3). For INC-15.1 the `ams_use_case_fields` row is `monitor_only` ⇒ W1-02 writes the Monitor only, with no «1. Confirm» transition. That is the current rule.
- Deviation from the brief: `before` = `s00c_requester_info`, not `s01a`. s00c stays as a thin mapping of `ib_gate`, so it must come after the block in definition order. The fake engine walks the steps in list order. `s01a` still depends on `s00c` only.
- The block reads the ticket itself (`ib_get_issue`), because a block step may only depend on block steps (finisher rule). So 15.1 now makes 2 `jira_get_issue` calls. It also does not read text attachments the way W1-01 `s01c` does: detection uses summary + description, and a mismatch goes to AMS on the card.

## Gate semantics relied on (verified in code)

- **A skipped dependency does not cascade.** A step is ready when all its deps are in `done`, and a guard-skipped step is in `done` (`services/runtime/workflow_frontier.py:114`, skip record `workflow.py:1586`). Every MANUAL-only step therefore carries its own guard. 15.1 already relied on this (s04a after a skipped s03g).
- **A guard over a skipped step's field** resolves to `None` (`specs/guard.py:143` `_lookup` returns None on a missing path) ⇒ `None == 1` is cleanly False, not unevaluable. Strict data-step guards (`eval_guard_strict`) never raise on AUTO runs, and the approval barrier (`barrier_skip`, `specs/guard.py:404-421`) is skipped only when the guard is cleanly False. On AUTO runs `ib_use_case_check` is skipped, so the approval is skipped.
- **Reject = stop cleanly.** An approval without `on_reject_steps` returns `"break"` on reject (`workflow.py:1515`; `reject_steps.py:21`), and the frontier returns (`workflow_frontier.py:261`). Then the terminal status: `terminal_run_status` degrades only declared skips of steps that ran (`specs/run_terminal.py:165-199`), so the run is `succeeded` with outcome `rejected` (`run_outcome`), not `failed`. Every Jira-writing step (W1-02 hand-off, s04e, s04f) is downstream of the approval. Only reads (s00a/s00m/s00b) may run before the card. The fake engine shows the same: case `mismatch_rejected_stops` → run succeeded, outcome rejected, 0 RSA calls, no hand-off.
- (a) AUTO: only ib_run, ib_get_issue, ib_required, ib_gate run. (b) MANUAL + matched: no card. (c) MANUAL + mismatch + reject: the run stops as above. All three are tested with the real evaluators.

## Versions
- `ams_ticket_required_fields` **1.6.0**: + column `source`. Every existing SR-22.x/23.x row gets `"source": "text"`, and their patterns are unchanged. `pack_tables` requires every row to carry every column, so the value cannot be left out. Their consumers (`s00b_ticket_facts` of SR-22.1/22.2/23.1/23.2/23.3) filter by `use_case` and read `field`/`label`/`pattern` only. Their tests stay green.
- New INC-15.1 rows: `order_code` (pattern "" ⇒ only the run input counts), `customer_phone` (the s00c regex), `points` (the s00c regex folded: `điểm→diem`, `cần hoàn→can hoan`, `(?i)` dropped), `image` (`source image_attachment`).
- `wf_ams_inc_15_1` **1.9.0** (was 1.8.1, not 1.8.0).

## How the finished W2 pack was produced (deviation, please read)
- A fresh offline finish of draft + overlay does **not** reproduce the shipped W2 pack, already at HEAD.
- Measured with the `test_s1d_finish` pipeline (finish all 14 overlays, then `derive_dispatch`, `widen_contracts`, `check_markers`, `dump`): **every AMS pack differs** from its shipped file, not only W1.
- For W2, the overlay is behind the shipped 15.1. It lacks the #2213 `requester_ok` guards on s01a…s04c, the #2218 titles and the shipped `_comment` lines. Its handoff-only input order also differs.
- AD-8's "only W1 drifts" is therefore wrong. `test_the_finished_packs_merge_…` and `test_s3_w2_pack::test_the_finished_pack_is_the_draft_plus_the_overlay` are red at HEAD. The first is masked by W1 failing first.
- Writing the in-memory W2 would have reverted #2213, #2218 and #2260. So I applied the overlay delta to the shipped pack instead, with the finisher's own pieces. The script is `<scratchpad>/apply_w2.py`.
  1. It finishes all overlays in memory with the HEAD W2 overlay (D0) and with the new one (D1). It asserts that the change moves only `_comment`, the table `ams_ticket_required_fields` and `wf_ams_inc_15_1`.
  2. It loads the HEAD shipped W2 and replaces the table with D1's. It appends the new `_comment` line and sets version / data_classes / data_purpose from D1. It sets s00c inputs / params / title from D1.
  3. It runs `BLOCKS.insert_blocks`, then `NOTICE.gate_personal_notices`, then `BLOCKS.check_servers`.
  4. It proves the result step by step: the block steps equal D1's, the steps the change does not touch equal the shipped ones, s00c changed exactly like D0→D1, and every other workflow and top-level key is unchanged.
  5. It writes the result with the canonical `dump`.
- `test_inc151_carries_the_block_right_before_s00c` re-proves that the shipped `ib_*` steps are what `insert_blocks` makes of the overlay entry.
- Other packs: the in-memory finish of every other pack is identical, measured by sha256, between the HEAD W2 overlay and the new one, and also identical to a clean HEAD worktree. Only W2 moves.

## Changed existing tests / golden (each justified)
- `wf_ams_inc_15_1.jsonl`: for **all 23 cases**, `calls.jira.jira_get_issue` goes 1 → **2** (the block's own ticket read). Each case also gains `steps.ib_use_case_approval.status: skipped` (every ticket routes to INC-15.1 through `ams_use_case_keywords`, so no mismatch card) and `steps.ib_fields_handoff.status: skipped` (status "Open" is not in `ams_open_statuses`). The config `_comment` gets a #2275 line. **No conclusion, hand-off, missing list or call count of an investigation server changed.** This was measured before the edit: the only failing field in all 23 cases was the jira count.
- `test_s3_w2_inc151_requester_info.py`:
  - `test_the_step_reads_the_ticket_and_feeds_the_decision` now asserts the new wiring: s00c depends on `[s00b, ib_gate]` and maps `ib_gate`, and `ib_required` reads the ticket plus `provided`.
  - `_derive` (used by `test_s00c_flags_one_item_each`) now runs the chain `ib_required` (library skill on the shipped table) → `ib_gate` → s00c. The 4 flags are read back from the missing labels. **All 14 parametrized cases and their expected flags / missing texts are unchanged.**
  - Golden revert tests: they compile with the W1 tables bound by name and the detector double (otherwise every case crashes and the "not red" assertions fail).
  - `_has_points_reverted` used to mutate s00c's regex, which no longer exists. It now mutates the INC-15.1 `points` row. The revert removes the `[ \t*|]*` separator tolerance; it no longer narrows it to `[ \t]*`. The shared normalisation already turns `*` / `|` into spaces, so the pre-#2213 pattern alone would stay green. The #2213 protection now has two layers, and the docstring says so.
- `test_s3_w2_inc151_evidence_images.py` and `test_ams_2218_…::test_the_golden_is_red_when_the_ticket_monitor_signs_again`: same compile change. 2218 also asserts that no case crashed, so the red set is red on the facts and not vacuous.

## Tests (local, `--noconftest -o addopts='' -p no:cacheprovider`)
- New `test_ams_2275_intake_block.py`: **20 passed**. It covers the following:
  - the block is inserted (ids, order, gate edge, equal to `insert_blocks` output);
  - MANUAL / AUTO walks with `eval_guard_strict` + `eval_guard_tristate`;
  - R-9 × 5 through the real `ams_ticket_fields_plan` + W1 tables: new Open ticket → hand-off; outside Monitor → hand-off; AMS Monitor → none; «1. Confirm» → none; AUTO → none;
  - the card text in 4 cases (matched / other use case + keywords / code only / undetected);
  - the hand-off inputs are a subset of W1-02's declared inputs, and `:intake` is distinct from every other item_key;
  - the external tables are W1-only and the table rows are folded;
  - 13 s00c cases: new chain == frozen 1.8.1 s00c;
  - the 15.1 golden passes on the fake engine (W1 tables bound by name + detector double);
  - 3 fake-engine paths: early hand-off on an Open ticket; mismatch → **reject ⇒ succeeded / outcome rejected / 0 RSA calls / no hand-off**; mismatch → approve ⇒ investigation runs;
  - red-on-revert: s00c no longer reading the gate ⇒ the golden goes red.
- `ruff check` on the 4 test files: clean. `pack_lint` on W2 shows **only** the 6 cross-pack `data_flow` findings (item 1). The patch in item 1 clears them.
- **Wide set**: inc151 ×5 files, test_s3_w2_pack, test_s1d_finish, test_s3_w2_golden, test_pack_include_blocks, test_library_ams_intake, test_ams_2239/2085/2121/2126/2132/2090, test_ams_monitor_chosen_w2, test_lc_order_voucher_points_library_defs, plus the new file.
  - **Clean HEAD baseline** (`git worktree` at HEAD, removed after; HEAD has no new files): 8 failed + 2 errors: `test_s1d_finish` ×4, `test_s3_w2_pack::…draft_plus_the_overlay`, `test_ams_2239::…versions…`, `test_ams_2126::test_the_conclusion_row_and_the_pl`, `test_ams_2132::test_a_fragment_carried_verbatim…`; the 2 PG errors. Separately, `test_ams_2065::test_every_aegis_lookup…` is also red on HEAD.
  - **This branch as-is**: those reds, plus:
    - the W1-agent reds (`test_w1_*` in 2126/2132/2218/2065/monitor_chosen_w2);
    - the pins in item 3 (`test_ams_2085` readers, `test_ams_2121` ×2, `test_library_ams_intake` parity, `test_s3_w2_pack` inc15 / only_author / pl);
    - `test_s3_w2_pack::test_the_pack_lints_with_no_finding` (item 1);
    - `test_s3_w2_golden::test_the_golden_passes_every_r8_gate[wf_ams_inc_15_1…]` (item 2);
    - `test_s3_w2_golden::test_not_paid_reaches_khiemht…`: W1 import, W1-agent.
  - **Verify tree** (HEAD + this branch's files except the W1 pack + `proposed/out-of-scope.patch`): **583 passed, 9 failed, 2 errors**. The failures and errors are exactly the HEAD-baseline list plus the HEAD-red `test_ams_2065::test_every_aegis_lookup…`. **No net-new failure.**
- Needs EKS (PG): the 2 `test_s3_w2_pack` install tests. Not run: ECR auth is blocked.

## Orchestrator items (outside my FILES TO WRITE; patch ready, verified)
`<scratchpad>/proposed/out-of-scope.patch`, verified in a scratch worktree (HEAD + this branch's files except the W1 pack + the patch):
1. **Lint gap (AD-2 incomplete, generic):** `pack_lint` `check_data_flow` only knows the pack's own tables. It reports 6 `data_flow` findings ("table 'ams_use_case_keywords' is not in the pack's tables"), so `test_s3_w2_pack::test_the_pack_lints_with_no_finding` is red. Install would bind them by name (`skill_library._bind_step_tables`). Patch: `scripts/_pack_lint_workflow.py::check_data_flow(…, ctx)` also accepts a table that another pack (`ctx.table_owners`) ships into **every** tenant of this pack. `scripts/pack_lint.py:100` passes `ctx`.
2. **Fake engine (golden) gap, generic:** `services/tests/_golden_fake_engine.compile_workflows` binds `${table.X}` from the pack's own tables only. Patch: bind by name from the other packs on disk too, the pack's own winning (install semantics). Also `services/tests/_w2_inc031_doubles.doubles` returns `intake_model` (from `test_ams_2275_intake_block`) for `wf_ams_inc_15_1`, because `ams_use_case_detect` is an `extract` op. Without both, `test_s3_w2_golden::test_the_golden_passes_every_r8_gate[wf_ams_inc_15_1-long_chau]` is red.
3. **Pins that legitimately move:**
   - `test_library_ams_intake::test_inc151_rows_give_the_same_answer_as_s00c` reads s00c from the pack. Now it should use the frozen `S00C_181` from `test_ams_2275`.
   - `test_ams_2085` readers of the table: + `wf_ams_inc_15_1`.
   - `test_ams_2121` (×2): table 1.6.0, + INC-15.1 use case.
   - `test_s3_w2_pack`:
     - version 1.9.0 and the `ib_*` steps in the step list;
     - `only_author_data_differs` drops `ib_*` steps and edges, like notice gates;
     - `pl_is_the_template_s…` must skip the `ib_` hand-off when it picks the W1-02 hand-off.

## Not verified / notes
- **Needs EKS (PG):** `test_s3_w2_pack::test_installs_per_workflow_tenant_and_publishes_only_once_bound`, `::test_w2_w3_w4_install_side_by_side_in_the_same_tenants`. They error without PG on baseline too. That is where the cross-pack `${table.*}` bind at install is really exercised. EKS is blocked on ECR auth.
- Real E2E (KB Chat + manual on CI) is T-8. Not run.
- `ams_use_case_detect` sends summary + description to the LLM. 15.1 already declares personal classes, so `llm_data_class_guard` keeps it on the self-hosted tier. `ticket_content` was added to `data_classes` to declare it.
- Pre-existing red on HEAD in this set: `test_s1d_finish` ×4, `test_s3_w2_pack::test_the_finished_pack_is_the_draft_plus_the_overlay`, `test_ams_2239::test_the_versions_and_the_changelog_follow_the_change` (pins 15.1 1.7.1; HEAD ships 1.8.1), `test_ams_2126::test_the_conclusion_row_and_the_pl`, `test_ams_2132::test_a_fragment_carried_verbatim…`, and `test_ams_2065::test_every_aegis_lookup_runs_as_the_monitor…`.
- W1-only reds on the branch (`test_ams_2126/2132/monitor_chosen_w2` `test_w1_*`, `test_ams_2218` ×7 `test_w1_*`, `test_ams_2065::test_w1_01_…`) come from agent `w1`'s W1 pack edit (`KeyError: 'params'` on `s07d_fields`, see stage-2-w1-done). They pass in the verify tree, where the W1 pack is HEAD.
