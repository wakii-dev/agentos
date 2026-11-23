# ams-approval-card-ticket-info — Stage 1 · T-1 done (#2310)

## Audit of T-1 (after completing the cancelled agent's work)
| Item | Status |
|---|---|
| `ISSUE_KEY_RE` = `[A-Za-z][A-Za-z0-9_]*-[0-9]+`, same as `_approval_filters._ISSUE_KEY` (T-6 swaps the import) | ✅ |
| `TICKET_KEY_INPUTS = ("issue_key","ticket_key","ticket.key")`, `ticket_key_of` (flat, literal dotted key, nested; trims; validates) | ✅ |
| `DESCRIPTION_MAX = 2000`; `clip_description` = AD-13 (CRLF→LF, strip, ≤2000 as-is, else 1999 chars, cut at last `\n` if at index ≥1000, rstrip, `…`; non-str/blank → None) | ✅ |
| `default_title` (strip "Lấy duyệt:", collapse whitespace, ≤120, `${` → None, non-str → None) | ✅ |
| `view_from_issue`: flat first, `fields.description` for description only (strings only); title clip 200, others 100; reporter = `reporter_name` if the key is present (even `""`), else `reporter`; `monitor` from `monitor_name` only when non-empty; no comments/attachments/links | ✅ |
| Source 1 declared (content rule D-5.1, author `captured_at` dropped, description + short fields clipped) | ✅ |
| Source 2 `run_steps` outputs of a succeeded `jira_get_issue` step with matching key (compiled `activity=="mcp_call"`+`inputs.tool`, or pack `skill_ref.skill_id` ending `jira_get_issue`; key check via output `key`/`issue_key`, else the step argument) | ✅ shapes confirmed: `store.list_steps` rows have `step_id`, `status` ("succeeded"), `outputs` (parsed from `outputs_json`); `egress_candidates` uses `step["id"]`, `step["activity"]=="mcp_call"`, `inputs.tool/arguments` |
| Source 3 other approval, same run, same key (`store.list_approvals(run_id=)`, row key `payload`) | ✅ |
| Source 4 injected reader, `None` ⇒ skipped; kill-switch honoured | ✅ |
| Source 5 `{issue_key}` + `captured_at`, never blocks | ✅ |
| `captured_at` on every branch (UTC ISO seconds, `+00:00`), author value overwritten | ✅ |
| Set declared (`issue_keys`) in a run with NO ticket-key input (W1-03) got no `captured_at` (returned untouched) | ❌ → fixed: after the domain gate, a declared block with content is stamped even when `key is None`; no key and nothing declared stays untouched (D-3 b) |
| Read-failed reason `"empty"` (empty reader answer) was outside the closed list `no_server｜not_owner_server｜no_usage｜auth｜timeout｜error` | ❌ → fixed: counted as `error`; metric help text updated |
| Domain gate via `config_integrations` getters (`get_approval_ticket_domains`, `get_approval_ticket_read_enabled`) | ✅ |
| Metrics: labels `source`/`reason` + `workflow` (`run["workflow_id"]`, `"unknown"` fallback); fail-soft `except Exception` → `reason="error"`; logs hold run/step/reason only | ✅ |
| No `os.environ` in approval_ticket.py; ≤500 LOC | ✅ (327) |

## Files
- `services/runtime/approval_ticket.py` — 327 LOC (new)
- `services/runtime/metrics/ops_metrics.py` — +15 (2 Counters)
- `services/api/config_integrations.py` — +16 (2 getters; env `AGENTOS_APPROVAL_TICKET_DOMAINS` default `ams`, `AGENTOS_APPROVAL_TICKET_READ` default on)
- `services/tests/test_approval_ticket.py` — 33 tests; `services/tests/test_approval_ticket_description.py` — 18 tests (no `services.api.app` import)

## Public signatures
```python
async def enrich_card(store, run_id: str, payload: Mapping | None, *, step: Mapping | None = None,
                      step_id: str | None = None, reader: Reader | None = None,
                      definition: Mapping | None = None) -> dict   # never raises
def default_title(step: Mapping | None) -> str | None
def view_from_issue(issue: Any, key: str) -> dict          # no captured_at
def ticket_key_of(inputs: Mapping | None) -> str | None
def clip_description(value: Any) -> str | None
ISSUE_KEY_RE, TICKET_KEY_INPUTS, DESCRIPTION_MAX, Reader, TicketReadFailed  # in __all__
```
## Reader-injection contract (T-5)
- `Reader = Callable[[str], Awaitable[Mapping | None]]`: `await reader(ticket_key)` returns the RAW `jira_get_issue` output (T-5's reader does the `isinstance(output, Mapping)` check); `view_from_issue` shapes/clips it.
- Failures: raise `TicketReadFailed(reason)` with reason ∈ `no_server | not_owner_server | no_usage | auth | timeout | error` (map `OptionsSourceError`/`McpCallError` to these inside the reader). Any other exception ⇒ `error`; falsy/non-Mapping answer ⇒ `error`; `asyncio.TimeoutError` from the 8 s `wait_for` (`READ_TIMEOUT_S`) ⇒ `timeout`. Each failure: `read_failed_total{reason,workflow}` +1, one WARNING (run, step, reason), card falls to key_only.
- T-5 replaces the body of `_reader_for(store, run, run_id, step_id, definition) -> Reader | None` (returns `None` today); it gets the run row (`run["tenant_id"]`, `run["workflow_id"]`), `definition` and `step_id` to build the closure over `server_serving_read` / `owner_usage` / `call_read` (see T-2 handoff). Called only when sources 1-3 gave nothing, key is valid and the kill-switch is on; `enrich_card(reader=...)` overrides it (tests).
## Metrics
- `agentos_approval_ticket_view_total{source,workflow}`: source ∈ `declared | step_output | run_card | jira_read | key_only`; once per enriched card.
- `agentos_approval_ticket_read_failed_total{reason,workflow}`: reason ∈ `no_server | not_owner_server | no_usage | auth | timeout | error`.
- workflow = `store.get_run(run_id)["workflow_id"]` (missing ⇒ `unknown`). Inputs: `run["inputs"]` (parsed `inputs_json`). Domain: `definition["domain"]`, definition from `definition_for_activity(store, workflow_id, run_id=run_id)` (lazy import, `(definition, source)`), or the `definition=` argument.
## Verification
`d:\Work\agentos\.venv\Scripts\python.exe -m pytest --noconftest -p no:cacheprovider -o addopts="" services/tests/test_approval_ticket.py services/tests/test_approval_ticket_description.py -q --timeout 60` → `51 passed in 2.01s`. `ruff check` on the 5 changed Python files → All checks passed. Not committed.
