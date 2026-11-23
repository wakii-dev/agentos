# ams-approval-card-ticket-info — Stage 1 · T-2 done

## Signature (services/runtime/tools/mcp_options.py)

```python
def server_serving_read(conn, *, tenant_id: str, write_server: str, tool: str) -> str
```

- Sync; `conn` = a psycopg connection (`store._conn()`), read-only, parameterized SQL (`_TOOL_SERVER_SQL`, now module-level in mcp_options.py).
- Returns the `server_key` (str) of an enabled server in `write_server`'s connection system (`mcp_person_pat.system_of`) that lists the enabled `effects='read'` tool `tool`; `write_server` itself first, else shortest key.
- Raises `OptionsSourceError` ("không có máy chủ nào có {tool} cho {write_server}.") when none. Exceptions of `system_of`/DB propagate (as before).
- Exported in `__all__`. No import from services/api.

## T-5 call sequence (from services/runtime/approval_ticket.py)

```python
from services.runtime.tools.mcp_options import (
    OptionsSourceError, call_read, owner_usage, server_serving_read)
from services.runtime.tools.mcp_client_hub import McpCallError
from services.runtime.workers.membership import worker_of_run

with store._conn() as conn:
    server = server_serving_read(conn, tenant_id=tenant_id, write_server=write_server, tool=tool)
    usage = owner_usage(conn, tenant_id=tenant_id, workflow_id=workflow_id, run_id=run_id,
                        definition=definition, approval_step=step_id, server=server)  # dict | None
    outcome = await call_read(conn, tenant_id=tenant_id, server=server, tool=tool,
                              arguments={...}, principal_token=token, principal_sub=sub,
                              worker_id=worker_of_run(store, run_id) or None, usage=usage)
output = outcome.output  # Mapping expected; check isinstance
```

Exceptions: `server_serving_read` -> `OptionsSourceError`; `owner_usage` -> `OptionsSourceError` (owner strategy but no gated usage serves the server; returns `None` for non-owner strategy); `call_read` -> `OptionsSourceError` (policy: not a no-approval read / `McpPolicyDenied`) or `McpCallError` (hub refusal). Catch `(OptionsSourceError, McpCallError)` together, as `_read_field` does (log + degrade, never raise to the card).

## Diff summary

- mcp_options.py: + `_TOOL_SERVER_SQL`, + `server_serving_read`, `__all__` entry. 473 -> **499 LOC** (budget 500).
- services/api/_approval_actor_ready.py: removed `_TOOL_SERVER_SQL` and the inline lookup in `_read_field`; now calls `server_serving_read` inside the same `try` (same exception handling, same call order system_of -> lookup -> owner_usage -> call_read). Dropped now-unused imports (`system_of`, `TABLE_*`).
- services/tests/test_mcp_options_read_server.py: NEW, 4 tests, stub connection, no DB.
- test_approval_actor_ready.py untouched.

## Results

- `pytest --noconftest services/tests/test_mcp_options_read_server.py -q`: **4 passed**.
- `test_approval_actor_ready.py`: needs EKS PG (`pg_store`/`pg_conn` fixtures) — **needs EKS PG, not run** (locally it errors under --noconftest). It monkeypatches `mcp_options.call_read` at module level and `_read_field` still imports it at call time, so the patch point is unchanged.
- `ruff check` on the 3 changed files: clean.
