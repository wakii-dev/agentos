# teach-compose-v2 — Stage 2 · T-8 (agent t8) — v2 orchestration · dry run · pending gate

> Spec R-5, R-6 · D-6, D-7, D-9, D-20 · 2026-10-23 · worktree `tmp/wt-golden` (branch `feat/v3-teach-compose-golden`) · nothing committed.

## Location (§13.1)
Harness: **Orchestration** (wire T-4 → T-5 → T-6 → dry run → ONE draft writer) + **Validation** (dry run on sample rows through the real executors) + **Governance** (pending nodes hold activation; trial skips them by name).
Templates followed: `routes_teams_propose.propose` v1 tail (cards, display names, `bind_recordings_into_proposal`, `mutate_draft` + `draft_updated` SSE), `team_compose.compose_team_from_analysis` (runnability gate, card order), `teach_rule_check` (effect test), `trial_runner._execute_skill` (interpreter path).
Canonical paths reused: `extract_process_ir`, `prepare_ir`, `business_issues`/`attach_questions`, `compile_ir`, `card_from_spec`, `assign_team_display_names`/`apply_names_to_nodes`, `build_workflow_definition`, `trial_runner._run_contract_trial` (→ `specs.trial.contract_trial_runner` → interpreter), `teach_rule_check._affected` + `RULE_KINDS`, `run_param_check.param_clock`, `teams_draft_mutations.mutate_draft`/`assert_membership_coherent`, `notify_recipient_policy.for_tenant_or_closed`, `sample_source_binding.read_uploaded_samples`.

## Files
| File | LOC | Change |
|---|---|---|
| `services/runtime/ai/process_ir/compose.py` | 376 | **new** — `propose_v2` (D-20), `compose_from_ir`, `persist`, `session_samples`, `input_hash` |
| `services/runtime/ai/process_ir/dryrun.py` | 227 | **new** — `dry_run(dag, ir, samples, *, run_clock) -> DryRun`, `NodeCheck.node_fields()` |
| `services/runtime/ai/trial_graph.py` | 141 | **new (split of trial_runner, brief: "split if needed")** — `_topological_order` (moved), `is_pending_node`, `pending_nodes`, `single_upstream_frame`, `server_subgraph`, `PendingWalk` |
| `services/runtime/ai/trial_runner.py` | 500→491 | `trial_clock()`; `_run_contract_trial(run_clock=)` → `extra.run_inputs._param_clock`; `run_real_trial` skips pending (D-6) + flags `upstream_pending`; `_topological_order` re-exported |
| `services/api/_teams_contract.py` | 431→445 | definition built on `server_subgraph(current_graph)`; `open_rule_questions(team_proposal, graph=None)` — pending card always open, pending node without card counted |
| `services/notifications/channels.py` | 22 | **new** — `CHANNEL_PHRASES = {"fptchat": ("FPT Chat", "FPTChat")}` (read-only data, wired as `channels=`) |
| `services/tests/test_process_ir_compose.py` | 392 | **new** — 12 tests |

## Contracts / shapes
- **`propose_v2(session, *, tenant_id, locale) -> dict`** = `{skills, new_types_needed, orchestration{edges,parallel_groups}, fold_proposals, rule_questions}` (route wraps `{"ok": true, "data": …}`). Persists via `mutate_draft(action="propose_team", expect_version=session.draft_version)`: `team_proposal` (+`source:"process_ir"`), `skill_specs`, `current_graph`, `process_ir`.
- **`team_sessions.data.process_ir`** = `{ir, patches: [], input_hash, turns (redacted, as the model saw), dry_run_clock {at,tz}, derived_questions, issues [IrIssue.as_dict], split, security_events}`. T-9 keeps/extends it (`patches`, `source_turns`, gaps).
- **Request text** = `typed_description` (turn 0; both creation doors set it). Missing ⇒ 422 `WORKFLOW_CONTRACT_INVALID` + issue `COMPOSE_V2_REQUEST_MISSING`, no model call.
- **Samples** = `[{file, columns, rows}]` from `intake_spec.sample_columns` (fallback `sample_columns`) slot `files[].row_sample` in header order; `file` = filename else slot id. Bound to sources by `Source.sample_file`.
- **Graph node (server step) dry-run fields**: top-level `rows_before`, `rows_after` (only when both known), `dry_run_status ∈ pass|fail|unverified_no_rows|skipped_upstream_pending`, `upstream_pending: true` (when fed by a pending node), and `dry_run: {result: pass|fail|no_rows|skipped, rows_before, rows_after, affected[≤3], reason?, detail?}` (T-7 scorer key). Sources/reports/governance carry no dry run.
- **Pending nodes**: T-6 D-6 shape, id = IR element id, in `current_graph.nodes`, no card in `team_proposal.skills`, a `rule_questions` card `{kind:"pending", element_id, reason, question}`.
- **Trial** (`run_real_trial`): pending row `{skill_id, skill_name, status:"skipped", mode:"skipped", pending:true, reason}`; downstream rows `upstream_pending:true`; single upstream frame passed through as `<pending>_out`, otherwise blocked (R-4 skipped). Every trial now stamps `_param_clock` = now in `Asia/Ho_Chi_Minh` (`trial_clock`).
- **For T-9**: `compose_from_ir(ir, *, turns, samples, run_clock, name)` + `persist(session, composed, state, *, tenant_id, action)` — already used by `clarify.recompose`; T-9 also calls `compose._response/_turns/_now` (private names — keep or promote; do not rename without T-9).

## Dry run (D-7) — rules implemented
Topological walk; source outputs = sample frame (none ⇒ `no_rows` downstream); step = real interpreter on its input frames under the clock; executor error ⇒ `fail` + `column_missing` (error names available columns) else `rule_not_expressible`; single-input rule-kind step: empty result ⇒ `rule_needs_values`, nothing changed ⇒ `rule_no_effect` (same `_affected` test as `check_rule`); acceptance fail ⇒ `business_check_failed`. Own failures + D-8 business checks re-run on dry-run frames ⇒ questions on the element ⇒ recompile (that element pending in place); loop bounded (#elements+1, non-convergence raises). Derived questions are recomputed every compose, stored in `process_ir.derived_questions`, never in `process_ir.ir`. Runnability gate: `build_workflow_definition(server_subgraph(graph))` ⇒ refusal `COMPOSE_V2_NOT_RUNNABLE` (fail loud).

## Tests (real numbers; PG 5434, private template `agentos_v2_t8_tmpl`, `-n 0`)
- `test_process_ir_compose.py`: **12 passed** — tc10 / tc13 (×2 rule variants) / tc19 end to end through `POST /teach/{id}/propose` with an LLM double at `invoke_openai_compat` (real gateway; 15 calls = 15 `ai_invocations` rows): structure, row counts (tc10 7→5, tc13 7→6), pending in place with edges, `rule_no_effect` pending, `column_missing` reconcile pending, `unverified_no_rows`, idempotent re-propose (no model call, `draft_version` stays 1), `/validate` clean on a pending draft, activation 422 `OPEN_RULE_QUESTION`, trial skip + `upstream_pending`, `run_date` on two frozen clocks (2 / 1 rows, byte-equal re-run), refusal without request text.
- Red-when-reverted (scratchpad `t8mut/mut.py`, files restored): trial pending skip → 1 red · `open_rule_questions` graph → 1 · contract `server_subgraph` → 1 · dry-run no-effect → 1 · dry-run clock → 2 · idempotent cache → 1 · first-question-per-element → 2 · dry-run failure→pending → 1.
- Regression set (51 files: all trial/contract/activate/teach/process_ir/guard suites): **945 passed, 8 failed, 5 skipped**. 7 failures pre-existing — reproduced identically on a clean HEAD worktree (`fb7ec88`): `test_intake_fetch_columns.py` ×6 (fake `contract_validate` lacks `source_columns` kwarg) + `test_rc6_recording_bind_trial.py::test_mode_b_trial_replays_taught_recording`. 1 caused by T-9's parallel change, not T-8: `test_teach_compose_version.py::test_chat_build_team_door_never_composes_a_v2_session[v2]` (T-9 routed chat `build_team` on v2 to `chat_worker_v2.exec_build_team_v2`, which now composes ⇒ `LLM_UNAVAILABLE` instead of the T-10 test's `COMPOSE_VERSION_UNSUPPORTED`).
- Exit-gate files: `test_teach_rec_fin_question_gate.py` 4/4, `test_teach_compose_version.py` 31/32 (above), trial suites green. `ruff` clean (7 files). `secret-scan.sh` 7 files CLEAN. Budgets: all ≤ 500 (test 392 ≤ 800). No env reads. Private DBs dropped (`agentos_v2_t8_tmpl`, `agentos_flip_v2_t8`, `agentos_v2_t8b_tmpl`, `agentos_flip_v2_t8b`).
- Context7: no new library; pandas/stdlib already used by the executors — n/a (`unverified`).

## Decisions (AD-*)
- **AD-T8-1** Dry run reuses the trial's interpreter path (`_run_contract_trial`), not `check_rule`: `check_rule` runs one op without a run clock (a `run_date` rule cannot run there) and cannot chain ops/steps; its effect test (`_affected`) and `RULE_KINDS` are reused so "no effect" means the same thing in both.
- **AD-T8-2** Dry-run failures and frame-based business findings are *derived* questions, recomputed per compose and kept out of the stored IR (an IR patch is never answered by a stale verdict); persisted separately for audit.
- **AD-T8-3** `server_subgraph` (pending removed, upstream bridged to downstream) is the ONE definition for the readiness checklist, the real-trial gate, activation's contract gate and the composer's runnability gate; pending is held only by `open_rule_questions` (spec R-5: 422 `OPEN_RULE_QUESTION`). `assert_membership_coherent` runs on the same subgraph (pending has no spec/card by design).
- **AD-T8-4** Compose passes the compiler ONE question per element (the first in IR order = the T-5 contract); T-6 currently keeps the LAST (`self.asked` dict) — see REQ-2. Extraction's `rule_needs_values` would otherwise be masked by T-5's generic `spec_missing`.
- **AD-T8-5** Idempotency key = sha256(request text + samples). Same key + stored IR ⇒ stored proposal, no model call (keeps T-9's patches). A changed request/sample re-extracts a fresh IR (`patches: []`).
- **AD-T8-6** Persist with `expect_version` (model ran outside the lock) ⇒ `DRAFT_VERSION_STALE` refusal on a concurrent edit; errors raised as canonical problems (`WORKFLOW_CONTRACT_INVALID` + issue code; `LLM_UNAVAILABLE` 503) via lazy API import (precedent `version.stamp_new_session`).
- **AD-T8-7** Trial stamps a default clock (now, default schedule zone) so a `run_date` rule is testable before activation (t2 R-a / t6 R-2); rules without `run_date` are unaffected (binding is lazy).
- **AD-T8-8** Channel registry = one row `fptchat` (the only channel the notify step sends through, `notifications/service.py`).

## Debt (orchestrator → ledger)
- P2 · `compile_dag._Compiler._pending` calls `record_pending` per compile ⇒ `agentos_teach_ir_pending_total` counts a pending twice when compose recompiles (only when the dry run adds a question). Move the count to the final compile/caller.
- P3 · `dryrun.py` imports private `teach_rule_check._affected` and `trial_runner._run_contract_trial`; promote to public names.
- P3 · A file-only teach request (no `typed_description`; parsed file text is not persisted) is refused by v2 (`COMPOSE_V2_REQUEST_MISSING`) — v1 parity gap.
- P3 · `dry_run_status = skipped_upstream_pending` has no Portal copy (renders "Chưa đọc được kết quả…").

## Requests (outside my files)
1. **routes_teams_activate.py:243** — call `open_rule_questions(sess.get("team_proposal"), sess.get("current_graph"))` so the server gate counts a pending node even without a card (Portal parity, t11 request). Today the compiler's pending card already holds activation (tested).
2. **T-6 / compile_dag.py** — `self.asked = {eid: q …}` keeps the LAST question; make it first-wins (`setdefault`) per the T-5 contract. Compose's normalisation then becomes a no-op.
3. **T-5 / assemble.attach_questions** — drops T-4's kind-level questions (`element_id` = element kind, AD-T4-7) because no element has that id ⇒ a whole failed kind (e.g. outputs) vanishes silently.
4. **T-4** — inject `CHANNEL_PHRASES` keys as the `Notification.channel` enum (now a free string; a model writing "FPT Chat" is dropped as `channel_unknown` and only rescued by governance F).
5. **T-9 / T-10 owners** — reconcile `test_chat_build_team_door_never_composes_a_v2_session[v2]` with `chat_worker_v2` (expected error code for chat build on v2).
6. **T-11 (optional)** — copy for `dry_run_status = skipped_upstream_pending`.
