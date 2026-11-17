# ams-inc-15-1-aegis Draft 5 — Stage 1a done (T-19 / R-24: pack-table choice source on workflow inputs)

Harness component: **Context** (choices grounded in the tenant's pack table) + **Validation**
(chat and hand-off refuse a value outside the table). Generic, no use-case names in production code.

## Files changed
| File | Change |
|---|---|
| `services/runtime/tools/table_options.py` | **NEW** — the ONE table-source module: `TABLE_KEY`, `REASON_SOURCE_INVALID`, `REASON_TABLE_UNAVAILABLE`, `TableSource`, `TableSourceError(OptionsSourceError)`, `is_table_source`, `parse_table_source` (strict), `load_table_choices(conn, raw, *, tenant_id, query="", store=None)` (strict, raises), `table_choices(store, raw, *, tenant_id, query)` (lenient, moved from api — same behaviour/messages). Reads only via `pack_tables.read_table`; a conn-only caller gets a `_fetchall` adapter (same body as `Store._fetchall`), no second SQL. |
| `services/api/_approval_table_options.py` | Thin re-export (`TABLE_KEY`, `is_table_source`, `table_choices`). `_approval_options.py` unchanged. |
| `services/runtime/workforce_seed/pack_checks.py` | `check_option_sources`: table source ⇒ shape check only (`parse_table_source`); the table need not be in the same pack (OQ-8). MCP path unchanged. 498 LOC. |
| `services/api/_run_form_options.py` | Table branch in `input_options` → same `{"choices":[{value,label,hint:null}], "error", "reason"}`; failure ⇒ no choices + `load_failure_reason` sentence + reason code. |
| `services/runtime/intent/slot_options.py` | Table branch in `_load` (cached per `TableSource` per turn); failures are `OptionsSourceError` ⇒ existing refusal/reason path. `slots.py` unchanged. |
| `services/runtime/triggers/targets.py` | `check_declared_inputs(definition, inputs, *, store=None, tenant_id="")` + `_check_table_source` / `_table_values`. |
| `services/runtime/activities/handoff.py` | caller: passes `store=store, tenant_id=target.tenant_id`. |
| `services/runtime/triggers/ticket_poll.py` | caller: passes `store=store, tenant_id=target.tenant_id`. |
| `services/tests/test_input_table_source.py` | **NEW** — 24 tests, pure (stubbed `read_table`, fake store), no PG. |

## Source shape + reason codes
`x-agentos-options-from: {"table": "<name>", "value": "<col>", "label": "<col>"}` — all three non-empty strings.
Rows read for the tenant (run-form/chat: caller's tenant; hand-off/ticket: the TARGET's tenant), newest active version.
- `source_invalid` — malformed declaration (`OptionsSourceError`, reason attr set).
- `table_unavailable` — **new** code: table not installed in that tenant / unreadable (`TableSourceError`). Run form returns it in `reason`; the FE treats any non-null reason as "no choices" (shape unchanged).
- Hand-off: value (or each element of a list) not in the `value` column ⇒ `SpawnRefused(code="HandoffInputInvalid")` "đầu vào 'x' = 'v' không có trong danh sách bảng 'name' của đơn vị". Table unreadable, or no store/tenant passed ⇒ refused (fail-closed). Empty/absent optional value ⇒ not checked.

## Changed signature
`targets.check_declared_inputs(definition, inputs, *, store=None, tenant_id="")` — keyword-only, default keeps all existing callers/tests working; only inputs that declare a table source need the store. Production callers updated: `activities/handoff.py::start_handoff`, `triggers/ticket_poll.py::poll_once`.

## Tests (`--noconftest`, no PG)
- `test_input_table_source.py` 24 passed
- `test_approval_required_visibility.py` 20 passed, 1 skipped · `test_intent_slot_options.py` 17 · `test_handoff_required_nonempty.py` 6 · `test_mcp_soft_read_doors.py` 14 · `test_mcp_bound_readers.py` 12 · `test_ams_w1_monitor_reassign.py` 44 · `test_ams_w1_confirm_gate.py` 22 · `test_sso_relogin_refusal.py` 15 · `test_chat_card_form_hints.py` 5 — all green.
- `test_run_form_options.py` needs PG (TestClient + `pg_store`) — not run here; run on EKS (`scripts/test-eks.sh services/tests/test_run_form_options.py`).
- ruff: all checks passed.

## Pre-existing reds (identical on clean `origin/ci`, worktree `tmp/wt-t19-base`, removed)
- `test_s1d_handoff_contract.py`: `test_every_shipped_hand_off_passes_its_targets_contract[ams-w1-ticket-coordination]`, `test_the_dispatcher_covers_every_targets_required_inputs`, `test_a_missing_required_input_is_a_finding`, `test_a_hand_back_without_the_target_s_pl_is_a_finding`
- `test_handoff_only_inputs.py::test_the_shipped_packs_flag_exactly_the_widened_inputs`
(pack-data assertions; not caused by this stage.)

## Notes
- A DB error (not `PackTableError`) inside `read_table` on the shared run-form/chat conn could abort that transaction for later sources on the same request; same risk class as before, not addressed.
- Tool-property sources (`_option_sources` also yields them) accept a table source too, via the same branches.
