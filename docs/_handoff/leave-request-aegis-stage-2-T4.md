# leave-request-aegis — Stage 2 / T-4 (R-4) — 2026-10-26

Status: **code + tests written; exit gate NOT met on PG** (Docker/kind down, disk 99% full — see "Gate").

## Keyword (final, data)

```json
"x-agentos-options-from": {"server": "<server_key>", "tool": "<read tool>",
  "items": "/<RFC 6901 pointer to array>", "value": "<field sent>", "label": "<field shown>"}
```
On a workflow `definition.inputs` item (`server` required) or a tool `input_schema` property
(`server` optional = the tool's own server, from label `action:mcp:<server>.<tool>`).
Already preserved across refresh by T-3 (`x-agentos-*` prefix).

## Files

| File | Change |
|---|---|
| `tools/mcp_options.py` (new, 156) | `OPTIONS_FROM_KEY`, `MAX_OPTIONS=100`, `OptionsSourceError(ValueError)`, `OptionsSource`, `parse_source(raw, *, default_server)`, `source_tool_problem(effects, level) -> str\|None` (ONE rule: read + `not mcp_policy.requires_approval(level)`), `pick(output, source) -> [(value,label)]` (strict pointer; missing field / non-list / duplicate value or folded label / >MAX / empty ⇒ error), `async load_options(conn, *, tenant_id, source, principal_token, principal_sub=None, resolve=None, call=None)` — `resolve_tool_policy` first (refuse before any call), then `mcp_client_hub.call_tool(arguments={}, compiled_effects="read")` |
| `intent/slots.py` (298) | `SlotSpec.options_from` (compare=False) + `labels`; `with_options(pairs)`, `choice_for(given)` (value as is, or label via `fold`); unloaded source ⇒ `KIND_NONE` (never read from text); enum candidates also match by label |
| `intent/slot_options.py` (new, 159) | `prepare(conn, specs, *, label, tenant_id, given, principal_token, principal_sub)` → `(specs, given, refs)`; one call per source per turn; failure ⇒ caller value dropped + `refs["slot_reasons"][name]` (VN); answer outside list ⇒ dropped + reason; `refs["slot_choices"][name] = [[value,label],…]`. `question(plan)`, `with_choices(definition, plan)`, `shown_params(plan)` |
| `intent/gateway.py` (491) | `gateway_turn(..., principal_token=None)`; S4 calls `slot_options.prepare` before `slots.fill`; refs merged into `plan.context_refs`; missing-params question carries reasons |
| `ai/surface_cowork.py` (464) | `route_turn`/`run_turn` gain `principal_token`; missing-params form uses `with_choices` + `shown_params` |
| `ai/chat_cards.py` (491) | `confirm_from_plan` rows show the label of a loaded code (hash/params keep the code) |
| `api/routes_chat_gateway.py` (400 = budget), `api/_chat_dispatch.py` (378) | bearer threaded: `chip_turn_stream(..., creds)` → `_turn_stream(..., token)` → `run_turn(principal_token=)` |
| `workforce_seed/pack_checks.py` (190), `loader.py` (456) | `check_option_sources(definition, tools)`: source must be declared by the pack, effects read, `derived_level` not approval-level; called in `_validate_workflow` |
| `tests/test_mcp_options.py` (new), `tests/test_intent_slot_options.py` (new) | 34 + 8 cases |

Not wired: Portal `/kb/chat` (`_intent_chat.portal_turn`) — sends missing-input runs to the workflow page; no token passed there, so a source slot is asked (reason shown) not guessed. `/intent/route` same.

## Gate

- `ruff check` on all 12 changed files: **All checks passed**. LOC: all ≤ 500 (route file at exactly 400 budget).
- `pytest test_mcp_options.py test_intent_slot_options.py test_r3_slots.py -n 0 --noconftest`: **69 passed** (pure tests; PG conftest bypassed).
- **PG gate not run**: `127.0.0.1:5433` refused; `docker ps` fails; kind API `127.0.0.1:53681` refused; `/System/Volumes/Data` 99% (2.6 GiB free; an Edit hit ENOSPC once). Neighbour suites under `--noconftest` show only env failures (`pg_conn` fixture / `AGENTOS_DB_URL` missing), not assessable. Rerun when infra is back:
  `AGENTOPS_TEST_PG_URL=… pytest services/tests/test_mcp_options.py services/tests/test_intent_slot_options.py services/tests/test_r3_slots.py services/tests/test_r3_gateway_slots.py services/tests/test_chat_gateway_routes.py services/tests/test_surface_cowork_definition.py services/tests/test_intent_chat_kinds.py services/tests/test_run_terminal_degrade.py services/tests/test_s2c_tenant_scope.py -q -p no:cacheprovider -n 0`

Context7: unverified (no new dependency).

## For stage 3 (pack)
Put the keyword on `wf_leave_request` input `leave_type` (server `lc-inside-service`, tool `getLeaveTypes`, items `/leaves`, value `leaveTypeCode`, label `leaveTypeName`) and/or on `createLeaveRequest.input_schema.properties.leaveTypeCode`; drop the static `values`/`default` there (a static list wins over a loaded one only if `choices` already set — `with_options` replaces it, but keep the data single-sourced).
