# leave-request-aegis — Stage 1 done (2026-10-26)

Orchestrator-verified exit gate (`-n 0`, PG harness):
- `test_mcp_arg_format.py` + `test_mcp_chat_tool.py` + hub/aegis suites: **90 passed**; `test_mcp_catalog_sync.py`: **29 passed**. ruff clean.
- LOC: hub 460, mcp_chat_plan 276, mcp_catalog_sync 499 (budget 500 — next change must split), mcp_arg_format 62, mcp_contract_keys 61.

| T | Files | Contract |
|---|---|---|
| T-1 (R-3) | `tools/mcp_arg_format.py` (new), `tools/mcp_client_hub.py` | `render_arguments(arguments, schema) -> dict`; key `x-agentos-date-format`; error → `McpCallError(reason="schema")`, before `_validate` |
| T-2 (R-2) | `ai/mcp_chat_plan.py` (`reply_text(output, *, tool, output_schema=None)`), `tests/test_mcp_chat_tool.py` | `MAX_REPLY_ROWS=10`, `MAX_REPLY_CHARS=4000`; `tool_reply` reads `inputs.output_schema` if carried — **not yet carried in production** (Stage 2/T-5) |
| T-3 (R-5) | `tools/mcp_contract_keys.py` (new), `tools/mcp_catalog_sync.py::_upsert_tool` | `merge_contract_keys(old, new) -> (merged, dropped)`; metric `agentos_mcp_contract_keys_dropped_total{server}` |

Context7: unverified (auth unavailable in sub-sessions); no new dependency.
Out-of-scope drift reverted: `apps/cowork/package-lock.json`.
Details: `leave-request-aegis-stage-1-T{1,2,3}.md`.
