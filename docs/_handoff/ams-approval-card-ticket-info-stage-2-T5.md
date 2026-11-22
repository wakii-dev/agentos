# ams-approval-card-ticket-info — Stage 2 · T-5 done (#2310)

Source 4: one fresh `jira_get_issue` read with the workflow owner's credential. Not committed.

## Files
| File | LOC |
|---|---|
| `services/runtime/approval_ticket_read.py` (NEW: `build_reader`, `_gated_servers`) | 109 |
| `services/runtime/approval_ticket.py` (`_reader_for` body only; was 327) | 330 |
| `services/tests/test_approval_ticket_read.py` (NEW) | 241 |

## Behaviour
- `_reader_for` returns `None` when the run has no `tenant_id`, else `build_reader(store, run, run_id, step_id, definition)`. `build_reader` takes optional `call` / `resolve` seams, passed to `call_read` (tests inject fakes; production passes none).
- `TicketReadFailed` stays defined in `approval_ticket.py`. `approval_ticket_read` imports it, and `approval_ticket` imports the reader lazily, so there is no cycle.
- Server choice: servers of the MCP usages that the approval step gates (`definition_usages` + `mcp_gate._gating_approvals`, same reading as `owner_usage`), in definition order. For each one: `server_serving_read(write_server=…)`, then `owner_usage`.
  - `owner_usage` returns `None` (not `skill_owner_secret`): skip and never call, reason `not_owner_server`.
  - `owner_usage` raises `OptionsSourceError`: `no_usage`.
  - `server_serving_read` raises: `no_server`.
  - No gated usage at all: `no_usage`.
  - The first owner server found is read once (`arguments={"issue_key": key}`, `principal_token=None`, `principal_sub=None`, `usage=` the owner usage). The remaining candidates are not read.
  - When no candidate qualifies, the reported reason is `no_usage` if any candidate gave it, else `not_owner_server` if any did, else `no_server`.
- Error mapping: `McpCallError.reason` in {`auth`, `sso_required`} → `auth`; `timeout` → `timeout`; anything else, and `OptionsSourceError` from `call_read` (policy), → `error`. An empty or non-Mapping output → `error`. The 8 s `wait_for` stays in `_read_fresh`, which counts the metric and writes the WARNING (run, step, reason only).
- Kill-switch: `_enrich` already checks `get_approval_ticket_read_enabled()` before the reader is built, so there is no DB access and no metric when it is off. Tested.
- Description comes from the raw output through `view_from_issue` (flat, then `fields.description`) and is clipped to 2000. Tested with 5000 chars.
- Logs: this module logs nothing. Existing WARNINGs hold ids and reason only. Tested with caplog (DEBUG) over success + failure whose exception text contains the sample summary and description.
- At most 1 read per (run, key): the card's `ticket_view` (including key-only) is a source-3 hit for the next card of the run, because `_has_content` counts a non-blank `issue_key`. Tested for success and failure: 2 cards ⇒ 1 hub call, the second counted `run_card`. This holds only once card 1 is stored (`list_approvals`). Two cards created concurrently before either is stored could both read. That is not guarded; Temporal creates the cards in sequence.

## How conn / tenant / vault / worker are obtained (grep-confirmed, mirrors `_approval_actor_ready._read_field`)
- `conn`: `with store._conn() as conn:` (runtime store boundary), held across the awaited `call_read` like `_read_field`.
- `tenant_id`: `run["tenant_id"]` from `store.get_run(run_id)` (which `_enrich` already loads).
- `vault`: not passed. `call_read` falls back to `session_vault.runtime_vault()` when `vault is None`.
- `worker_id`: `workers.membership.worker_of_run(store, run_id) or None`.
- No import from `services/api` in the new module. `approval_ticket.py` still lazily imports `config_integrations` (T-1).

## Tests
`test_approval_ticket_read.py`: 18 cases (success + argument and identity assertions, 2000 clip, McpCallError auth / sso_required / timeout / http, policy refusal, 8 s cap (patched to 0.05), no_server, non-owner not called, no_usage x2, a later owner server after a non-owner one, kill-switch off, `_reader_for` without tenant, 2 cards same run (success and failure), caplog). It uses the real `call_read` with fake `call`/`resolve`, and stubs `server_serving_read`, `owner_usage`, `worker_of_run`, `runtime_vault` (they need PG). It does not import `services.api.app`.

Exit gate: `pytest --noconftest … test_approval_ticket.py test_approval_ticket_description.py test_approval_ticket_read.py` → `69 passed`; `ruff check` on the 3 files → clean.

## Not verifiable without EKS / PG
- The real `server_serving_read` SQL, `owner_usage` strategy lookup and `_gating_approvals` on a real pack definition (tests stub the first two; `_gated_servers` is covered only with a synthetic `depends_on` definition).
- Whether the owner credential is bound and the hub's owner door returns `jira_get_issue` (the output shape on the real `jira` server, D-12).
- The real latency against the 8 s cap.
