# ams-w2-handoff-item-version — Stage 1 (agent B, runtime) done

> Spec `docs/specs/ams-w2-handoff-item-version.html` · T-2 / R-2 · Issue #2239 · not committed

## Files changed

| File | Change |
|---|---|
| `services/runtime/activities/handoff.py` | `start_handoff`: reuse branch returns `reused: True`, `reuse_reason`, `child_status`; mint branch returns `reused: False` (also on the idempotent same-spawn-key replay — that run is this step's own hand, commented) |
| `services/runtime/triggers/workflows.py` | new `handoff_step_result(spawned)` — the ONE step-result builder; `run_handoff_step` returns it; added to `__all__` |
| `services/runtime/executor_handoff.py` | in-process `run_handoff_step` returns `handoff_step_result(spawned)` (same shape as Temporal); module doc updated |
| `services/tests/test_handoff_reused_result.py` | new, offline (fakes/monkeypatch, no PG): 6 tests |
| `services/tests/test_dwf_handoff.py` | exact-shape assert gets `reused: False`; `test_the_same_item_is_not_handed_twice_from_another_parent_run` asserts `reused` False/True, `reuse_reason == "no_version"`, `child_status == "running"` (PG) |
| `services/tests/test_dwf_debt_handoff_executor.py` | exact-shape assert gets `reused: False` (PG) |

## Result shape

`start_handoff` (activity result):
- reuse: `{spawn_key, run_id, workflow_id, inputs, dispatched, [input_derive_reasons], reused: true, reuse_reason: str|None, child_status: str}`
- mint / replay: `{spawn_key, run_id, workflow_id, inputs, dispatched, [input_derive_reasons], reused: false}`

Step result (both engines, `handoff_step_result`):
- reused: `{run_id, target_workflow, handoff: true, reused: true, reuse_reason, child_status}`
- minted: `{run_id, target_workflow, handoff: true, reused: false}`

`reuse_reason` values come from `live_handoff` / `handoff_version`: `no_version`, `same_version`,
`version_unparsed`, `live`, `no_end_time`, `not_newer`, `rejected_same_inputs`.

## Replay safety

The Temporal workflow body only reads the recorded activity result with `.get`; no new
commands, no `workflow.patched`. A history written before #2239 lacks the keys ⇒ step result
`reused: false`, no `reuse_reason` / `child_status` (pinned by
`test_a_result_recorded_before_2239_replays_as_not_reused`).

## Callers of the step result (unchanged behaviour)

All read `value.get("handoff") is True and value.get("run_id")` and ignore other keys:
`ai/chat_run_chain.py::handoff_refs`, `ai/eval/workflow_golden_files.py::_children_of`,
`ai/eval/workflow_golden_data.py` (step status synthesis). `${<step>.run_id}` binding unchanged.

## Tests

- `pytest --noconftest … services/tests/test_handoff_reused_result.py` → 6 passed; with the 3
  source files reverted → 6 failed (red on revert).
- Offline subset (`test_chat_run_chain.py`, non-PG tests of `test_dwf_handoff.py` /
  `test_dwf_trigger_ticket_poll.py`) → 78 passed; 17 errors = `fixture 'pg_store' not found` (PG
  tests, not runnable offline). PG edits in `test_dwf_handoff.py` / `test_dwf_debt_handoff_executor.py`
  NOT run here (EKS pytest blocked) — run on EKS before merge.
- `ruff check` on all changed files: clean. Sizes: handoff.py 339, workflows.py 183,
  executor_handoff.py 69, new test 132, test_dwf_handoff.py 575 (all within budget).
- No new dependency.
