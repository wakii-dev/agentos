# leave-request-aegis — Stage 1 / T-3 (R-5)

## Pre-implementation design
- Harness components: Tool (canonical catalog contract), Context (schema grounding), AgentOps (observable dropped keys).
- Files owned: `services/runtime/tools/mcp_catalog_sync.py`, new `services/runtime/tools/mcp_contract_keys.py`, `services/tests/test_mcp_catalog_sync.py`, this handoff. No other files will be edited.
- Canonical path: `apply_refresh` → `_upsert_tool`, shared by gateway and aegis. Read prior `input_schema` alongside the existing label-preservation query; merge before serialization/upsert. No second refresh path.
- Pattern: existing `_upsert_tool` prior-row read and seeded-label/output preservation; Prometheus `Counter` pattern in `mcp_wire.py`. Catalog has no existing dedicated metrics module; the new contract helper owns its catalog counter rather than editing unrelated MCP transport files.
- Boundary: persisted JSONB input_schema → merge → JSONB input_schema and schema_hash → registry descriptor consumers (unchanged contract). Only `x-agentos-*` and companion property `format` survive; upstream owns all other fields, removed properties stay removed.
- Conflict policy: AgentOS-declared vendor keys win; upstream `format` wins when present. Old `format` survives only on a property with vendor keys. Top-level vendor keys survive too. Inputs remain unchanged.
- Context7: unavailable (server requires interactive authorization); existing Python stdlib / installed prometheus_client patterns reused, no dependencies added; freshness **unverified**.

## Implementation
- `mcp_contract_keys.py`: pure `merge_contract_keys(old_schema, new_schema) -> (merged, dropped)`; `refreshed_contract_schema` adds warning + `CONTRACT_KEYS_DROPPED` / `agentos_mcp_contract_keys_dropped_total{server}` (counts lost vendor keys, not tools). Values are never logged.
- `_upsert_tool` in `mcp_catalog_sync.py`: prior-row read includes `input_schema`; shared gateway/aegis path merges before upsert and recomputes `schema_hash` using the merged input.
- `test_mcp_catalog_sync.py`: 9 new cases (6 source/transport preservation combinations, 2 removal cases, 1 pure-helper precedence/copying case). Existing tests unchanged.

## Verification
PG suites (single worker, actual PostgreSQL):
```text
AGENTOPS_TEST_PG_URL=<provided local DSN> .venv/bin/python -m pytest services/tests/test_mcp_catalog_sync.py services/tests/test_mcp_catalog_aegis.py -q -p no:cacheprovider -n 0
....................................................                     [100%]
52 passed in 24.91s
PYTEST_EXIT=0
```
Harness teardown also prints existing `[TD-0511]` warning: 8 throwaway databases could not be dropped (`InsufficientPrivilege: must be owner of database`). No application test failure in this run.

RED-when-removed proof: process-local replacement of `sync.refreshed_contract_schema` with `lambda old, row: row['input_schema']` (no file changes), same PG test harness with `-n 0 -k 'preserves_agentos_contract_keys or removed_property'`:
```text
8 failed, 21 deselected in 9.04s
```
All six preservation cases fail on lost keys; both removal cases fail on missing counter increments.

Final touched-file rerun with `-n 0`: **29 passed in 18.24s**, exit 0. `git diff --check` passed for touched tracked files.

Ruff:
```text
.venv/bin/ruff check services/runtime/tools/mcp_catalog_sync.py services/runtime/tools/mcp_contract_keys.py services/tests/test_mcp_catalog_sync.py
All checks passed!
```
LOC: `mcp_catalog_sync.py` **499**, `mcp_contract_keys.py` **61**, `test_mcp_catalog_sync.py` **333** (all ≤500).

Default parallel pytest command was also attempted twice; infrastructure closed PG connections mid-run (first combined suites: 35 passed / 1 failed / 16 setup errors; touched-file retry: 8 passed / 21 setup errors). Representative error: `psycopg.OperationalError: consuming input failed: server closed the connection unexpectedly`; port-forward also reported connection refusal during first interruption. Therefore green evidence uses `-n 0`; default parallel exit gate is not green. PostgreSQL pod was Running and port-forward listening when checked after the interruption. No infra config changed.

No commit, branch switch, deploy, or edits outside the four owned files. Full feature E2E/review/docs remain orchestrator-owned stages. Read-only senior review pending.
 Seed labels, `source`, output schema preservation, gate policy, catalog descriptors and public APIs unchanged.

### Failure analysis
- Initial new fixture used invalid `label_source='gateway'`: PG constraint rejected 2 parameter cases. Corrected fixture to existing valid `default`; no production change for this error.
- Root cause of R-5: prior schema wasn't read; upsert always serialized upstream schema. Shared merge now preserves locally owned contract fields for every refresh, while removal is explicit and metered.
- Installed dependency verified via `importlib.metadata.version`: `prometheus-client=0.26.0`. Context7 freshness remains **unverified** (requires authorization in an interactive `claude mcp` / `/mcp` session).
