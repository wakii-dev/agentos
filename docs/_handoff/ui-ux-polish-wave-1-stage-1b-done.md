# ui-ux-polish-wave-1 — Stage 1 (agent B, server-side Part B) done

Deliverables: R-B1, R-B2, R-B3, R-B7. No commit, no push, no FE file touched.

## Files changed

| File | Change |
|---|---|
| `services/runtime/_runs_list_filter.py` (new, 56 LOC) | `owner_clause(username)`: the ONE owner SQL fragment (moved verbatim from `list_runs`' `initiator` branch); `escape_like(text)`; `filter_clauses(since, statuses, workflow_id, q, mine_username)` builds the parameterized `?` predicates. |
| `services/runtime/store.py` | `list_runs` gains keyword-only filters. The `initiator` scope now calls `owner_clause` (same SQL, same params). 956 → 955 LOC, within the ratchet ceiling of 956. |
| `services/api/_runs_list_query.py` (new, 47 LOC) | `Annotated` Query aliases (`SinceQ`, `StatusQ`, `WorkflowIdQ`, `TextQ`) and `run_filter_kwargs(...)`: the boundary validation, shared by both routes. |
| `services/api/routes_runs.py` | `list_runs` gets the new params and passes them to the store through `run_filter_kwargs`. The tenant/initiator scope is unchanged. 399 LOC (budget 400). |
| `services/api/routes_v2_runs.py` | `v2_list_runs` gets the same params and forwards each one explicitly to `routes_runs.list_runs`. |
| `services/tests/test_store.py` | 5 new store tests next to the pagination tests. |
| `services/tests/test_runs_list_filters.py` (new) | HTTP tests: `TestClient` against the real app and a real cloned PG, dev-auth seed users. Same pattern as `test_tb_perm_runs_door.py`. |

## API signature

`GET /runs` and `GET /v2/runs` (same params, envelope unchanged: `{items, page, page_size, total}`):

| Param | Type | Rule |
|---|---|---|
| `page` | int ≥1 | unchanged |
| `page_size` | int 1..200 | unchanged |
| `since` | `datetime \| None` (ISO-8601) | must carry a timezone. SQL: `r.started_at >= since` |
| `status` | `list[str] \| None`, repeatable (`?status=failed&status=succeeded`) | each value must be in the valid set below. SQL: `r.status = ANY(?)` |
| `workflow_id` | `str \| None`, max_length 200 | exact match `r.workflow_id = ?` |
| `q` | `str \| None`, max_length 200 | trimmed; empty means no filter. ILIKE `%q%` on `r.run_id`, `r.workflow_id`, `w.name`, `r.initiator`. `\`, `%`, `_` are escaped with `ESCAPE '\'`, so they match literally |
| `mine` | bool, default false | `true` sets `mine_username = p.username` and applies the owner rule (also for admins) |

Filters are ANDed onto the existing scope and never widen it. For a non-admin the scope is still `tenant_id=tenant_of(p)` and `initiator=p.username`. An admin has no scope.

Store method: `Store.list_runs(page=1, page_size=20, tenant_id=None, initiator=None, *, since: datetime|None=None, statuses: Sequence[str]|None=None, workflow_id: str|None=None, q: str|None=None, mine_username: str|None=None) -> (items, total)`. When no new kwarg is passed, the SQL is byte-identical to before.

Owner rule (the same fragment for `initiator` and `mine_username`): `r.initiator = u`, OR (`TRIM(r.initiator)` is in `NON_PERSON_INITIATORS` `{"", scheduler, system, trial, ticket_poll, handoff}` AND `COALESCE(NULLIF(w.owner_sub,''), w.created_by) = u`).

## Valid status set

Source: `services.runtime.migrations._status_vocab.values("runs","status")`, the same set as the DB CHECK constraint:
`pending, running, awaiting_approval, awaiting_login, degraded, succeeded, partially_failed, failed, cancelled`.

## 422 shapes (both use the repo's legacy handlers in `error_handlers.py`)

- Our check (naive `since`, unknown `status`; also too-long `q`/`workflow_id` for in-process callers) raises `HTTPException(422, ...)`. Body:
  `{"detail": {"error": "INVALID_RUN_FILTER", "field": "since"|"status"|"q"|"workflow_id", "message": "..."}}`
- FastAPI validation (unparseable `since` such as `not-a-date`; `q` or `workflow_id` longer than 200 over HTTP) returns `{"detail": [<pydantic error>...]}`. This is the standard `REQUEST_VALIDATION_ERROR` body.

## Tests: green run

Command (Git Bash wrapper `d:\Work\agentos\tmp\_run_eks.sh`, which sets PATH/DOCKER_CLI_PLUGIN_DIR and then runs):
`bash scripts/test-eks.sh services/tests/test_store.py services/tests/test_runs_list_filters.py -n 2 -o addopts=''`
Result: **32 passed / 32**, 2 warnings, pytest exit 0 (run `tmp/test-eks/` after 12:40, log `d:\Work\agentos\tmp\_eks_run4.log`).
The HTTP tests cover (1) 25 runs with 1 inside 7 days gives total==1 and 1 item, on both `/runs` and `/v2/runs`; (2) no filter gives total 25 and 20 items as before; (3) status, single and repeated; (4) workflow_id; (5) `q="50%"` does not match "500", and `a_b` does not match `axb` (store test); (6) isolation: A with `q=B`/`mine=false`/`workflow_id` never sees B's run; admin `mine=false` sees all; admin `mine=true` sees only admin's run; (7) `mine=true` includes the `scheduler` run of a workflow A owns (`owner_sub`) and excludes one owned by B; (8) 422 for naive `since`, `not-a-date`, `status=bogus`, `[failed,bogus]`, q of 201 chars, workflow_id of 201 chars, on both routes. q of exactly 200 chars returns 200.

## Red when the fix is removed

I temporarily disabled the `since` clause in `_runs_list_filter.filter_clauses` (`if since is not None and False`) and ran
`bash scripts/test-eks.sh services/tests/test_store.py services/tests/test_runs_list_filters.py -n 2 -k since -o addopts=''`.
Result: **3 failed** (`test_list_runs_since_filters_total_and_page`, `test_since_filters_total_and_items_before_paging[/runs]`, `[/v2/runs]`), each with `assert (25 == 1)`. Log: `d:\Work\agentos\tmp\_eks_run5_red.log`. The change is reverted (grep `TEMP` = 0), and the green run above came from the final code.

## Lint

- ruff (`d:\Work\agentos\.venv\Scripts\ruff.exe check` on all 7 files): All checks passed.
- `scripts/lint-guardrails.sh --staged` (I staged my 7 files only for this check, then unstaged them; the index is now empty): PASS. File size, config, CORS, SQLite, path traversal, D-1/D-2, db_pool and T-20 all pass. It printed 3 `bare except` warnings, all on pre-existing lines I did not touch (`routes_runs.py:230`, `store.py:254`, `store.py:852`).

## Windows blockers in `test-eks.sh` (worked around outside the repo, not fixed; should become an issue, `kind::bug area::tooling`)

1. `aws` in Git Bash: `<user-home>/tools/awscli/Scripts/aws: line 14: import: command not found` and then `✗ ECR get-authorization-token failed (profile agentos-dev)`. The `aws` script's shebang points to a Windows python.exe, which bash cannot exec. Shim: `d:\Work\agentos\tmp\_shim\aws` runs `python.exe aws "$@"`.
2. `✗ docker-buildx plugin not found (set DOCKER_CLI_PLUGIN_DIR)`. Fix: `DOCKER_CLI_PLUGIN_DIR="/c/Program Files/Docker/cli-plugins"`.
3. **Bug in `scripts/lib/test-eks.sh::test_eks_sync_context`**: on Windows, `os.path.relpath` returns `\`, so `rel not in want` is true for every file in a subdirectory and the sync DELETES them. Build error: `ERROR: failed to build: resolve : GetFileAttributesEx ...\tmp\test-eks\context\infra: The system cannot find the file specified.`
4. With a CRLF checkout, the `*.sh` files copied into the Linux image break: `incluster-entrypoint.sh: line 17: $'\r': command not found`.
   For 3 and 4, the shim `d:\Work\agentos\tmp\_shim\python3` substitutes into the inline code: `.replace(os.sep, "/")`, and copies `*.sh` with LF. No repo file was edited. Note: the buildx builder is reported as "stale — recreating" on every run (the kubeconfig path is written differently from Windows), which adds about 2 minutes per run.

## Decisions I made

- Helpers live in two small modules next to their callers (`runtime/_runs_list_filter.py`, `api/_runs_list_query.py`). Putting them inline would push `store.py` past the 956 ceiling and `routes_runs.py` past 400.
- The Query params use `Annotated[..., Query()] = None` (plain default). The reason: `routes_v2_runs` and `routes_v2_workflows` call `routes_runs.list_runs` in-process, and a `Query(...)` default would be passed as an object. `run_filter_kwargs` re-checks the lengths for that path too.
- The 422 for our own checks uses `HTTPException` with a dict detail, `error="INVALID_RUN_FILTER"`. This follows the nearby routes (`routes_runs_reconciliation`, `routes_runs_questions`). `workflow_problem` was not used because the error registry has no code for it, and adding a code is out of scope.
- `q` is trimmed. An empty `q`, `workflow_id` or `status` list means "no filter".
- `workflow_id` is an exact match, not ILIKE, because the FE dropdown sends a real id.
- An admin with `mine=false` keeps the full view. `mine=true` applies the same owner rule as the non-admin scope.
