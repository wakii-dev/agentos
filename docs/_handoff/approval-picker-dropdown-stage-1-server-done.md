# approval-picker-dropdown — Stage 1 (server, T-1) done

## Files
- NEW `services/api/_approval_labels.py` — `attach_labels(store, rows, *, token, sub)`.
- EDIT `services/api/routes_approvals.py` (384 → 392 LOC): `list_approvals` gains `creds` (bearer); after `with_editable_inputs`, if `authorize(p, "approvals.decide", _telemetry=False).allow` then `attach_labels`; then `with_actor_readiness`. Return shape unchanged.
- NEW `services/tests/test_approval_labels.py` — 16 tests.
- `_approval_options.py` NOT touched.

## `labels` contract
On an element of a pending row's `editable_inputs[]` with `has_options: true`: `labels: {"<value>": "<name>"}`.
- Keys: the input's `value` (for `multiple`, one per line via `multi_items`) and `suggested[]`.
- A key is present only if the source (`_approval_options.choices`) returned an item with `value == key` exactly and `label` non-empty and `!= key`. For the suggested read (`query=""`) only items with `suggested: true` count.
- No verified name ⇒ key absent; no keys ⇒ `labels` absent. Failures never change the status of GET /approvals (200).
- Caller without `approvals.decide` ⇒ no lookup, no `labels`.

## Reads
Per input: one `choices(query="")` if it has suggested values, plus one `choices(query=<value>)` per prefilled value; `limit=MAX_OPTIONS`.

## Constants (`_approval_labels.py`)
`MAX_LOOKUPS=50` (plan truncated, extras skipped), `LOOKUP_TIMEOUT_S=3.0` (`asyncio.wait_for`), `CONCURRENCY=5` (semaphore + `gather`), `CACHE_TTL_S=300.0`, `CACHE_MAX_ENTRIES=5000`. Clock injectable: module var `_clock` (default `time.monotonic`). Cache key `(tenant_id, run_id, input name, value)`; stores the name or `None` (looked up, no name). Errors/timeouts are not cached. Caught: HTTPException, McpCallError, OptionsSourceError, asyncio.TimeoutError, OSError. Nothing logged but the exception class.

## Metrics
`agentos_approval_label_lookup_seconds` (histogram), `agentos_approval_label_lookup_total{outcome=hit|miss|cache|timeout|error}`. One count per lookup (a read that covers several keys counts once).

## Assumptions
- "distinct lookup" = (approval row, input, query); cap applies to the planned list in row order.
- A source that answers with no items and a `reason` counts as `error`, is not cached.
- Cache is not keyed by the card's unsaved edits (the list read carries none).

## Verified
- `ast.parse` of the 3 files OK.
- `python -m pytest services/tests/test_approval_labels.py --noconftest -o addopts=''` (local Python, after `pip install simpleeval`): **16 passed**. Tests patch `_approval_options.choices`, so no PG is needed.
- Route tests call `routes_approvals.list_approvals` directly with patched store/authz.

## NOT verified
- `bash scripts/test-eks.sh …`: failed, kube context `eks-agentos-dev` not found on this machine. Normal harness run (conftest, xdist) therefore not done.
- Existing `test_approval_preview_files.py` (calls `list_approvals(None, admin)`) not re-run (needs the conftest/PG harness). Its call stays valid: `creds` has a default.
- ruff is not installed locally; lint not run. Lines were written to ≤100 cols by hand.
- No real MCP source / E2E; red-when-reverted not executed, only designed (assertions check `labels` presence).
