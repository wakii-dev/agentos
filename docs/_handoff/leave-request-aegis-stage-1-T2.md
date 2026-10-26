# leave-request-aegis — Stage 1 / T-2 (R-2)

## Scope and pre-code grounding
- Harness component: **Context / Validation** — deterministic rendering of the system's tool result, not model-generated prose. Generic for every tool; output guard remains the final boundary.
- Files owned: `services/runtime/ai/mcp_chat_plan.py` (`reply_text`, `tool_reply`, adjacent private helpers/constants only); `services/tests/test_mcp_chat_tool.py`; this handoff. No branch changes or commits.
- Read before editing: spec R-2/G-4, execution handoff, formatter and callers, existing reply tests, `activities/mcp_call.py::_result`, `ai/mcp_step.py::compile_mcp_step`. Existing `reply_text` / `tool_reply` is the canonical path and test style.
- Boundaries: activity result `output` → `tool_output` → deterministic reply → unchanged `guard(text)`; step `inputs` / JSON-encoded `inputs_json` → optional schema labels.
- Context7: **unverified** (server requires authentication and is unavailable in this non-interactive session). No dependency added or external-library API changed; Python built-in list/mapping/string formatting only.

## Implementation contract
- New signature: `reply_text(output, *, tool, output_schema=None)`; existing callers remain compatible.
- New constants beside the reply helpers: `MAX_REPLY_ROWS = 10`, `MAX_REPLY_CHARS = 4000`. Existing `MAX_REPLY_FIELDS = 8` and `MAX_VALUE_CHARS = 200` retained.
- Object lists: header followed by up to 10 indented rows of scalar, non-null `label: value` fields joined with ` · `; nested objects/arrays skipped. Overflow: `… và K mục nữa`.
- Empty lists: `(không có)`. Scalar lists: comma-joined non-null scalars, capped at 200 characters. False and zero retained. Top-level nulls skipped.
- Titles: top-level `properties.<key>.title`, item `items.properties.<key>.title`; missing/empty/non-string title falls back to key.
- Reply capped at 4000 characters, including tool name/schema labels/empty-output message, with final `…` on truncation.
- `tool_reply` forwards a mapping-valued `inputs.output_schema` (also works through `inputs_json`), otherwise `None`; no new DB queries. Guard call and refusal override unchanged.

## Schema plumbing for stage 3
- Production schema is **not yet carried end-to-end**: the current tool graph does not supply `output_schema`; `compile_mcp_step` can preserve already-carried step inputs but does not load a schema; `mcp_call._result` emits output + activity metadata, not schema. Thus ordinary current rows still use raw keys.
- Optional input-schema forwarding is implemented and tested without querying catalog/DB. Stage 3 can carry trusted catalog `output_schema` into step inputs if Vietnamese labels are required end-to-end. Do not infer schema from vendor payload.

## Reproduction / root cause
- Before fix: the original formatter serializes every non-scalar with `json.dumps` and truncates it at 200 characters. No list-aware rendering or schema-title boundary existed.
- New regression cases before implementation: **10 failed, 11 passed in 37.16s** (whole `test_mcp_chat_tool.py`, PG harness). These are RED with the original formatter; existing assertions were not loosened.
- Regression coverage: 0/3/15 object rows × titles/no titles; skipped null/nested fields; scalar lists and false/zero; total cap including huge labels/tool names; schema forwarding for dict/JSON inputs and guard/refusal behavior.

## Exit gate
- Independent review and PG pytest/ruff/LOC verification: running; final results will be recorded here before completion.
- `git diff --check` on the owned files: clean.
- Explicit-file security scan (`bash scripts/secret-scan.sh` on formatter, tests, handoff): **CLEAN — BLOCK=0 WARN=0 INFO=0**.
- Kind E2E / deployment belongs to later stages, not claimed for this T-2 slice.
