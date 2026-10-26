# digital-worker-factory — Stage 0B slice B-lib2 (OQ-1b persona per tenant · loader R-12 · v2 tool contract)

> Owner KhoiPD@fpt.com · 2026-10-24 · branch `feat/digital-worker-factory` · not committed

## Harness location
Governance/Context (persona identity per tenant roster) · Security (R-12: no pack-supplied URL, SSRF guard on the seed door, credential header allow-list) · Tool (one registry: tool schemas from the platform catalog/contract, never the pack). Canonical paths reused: `tools/mcp_credentials_url.assert_safe_mcp_base_url`, `tools/mcp_credentials_resolve.credential_headers` (the ONE header rule), `config_integrations.get_mcp_gateway_url` (as `mcp_catalog_sync._ensure_server`), migration registry slot (pre-registered).

## Files
Mine:
- `services/runtime/migrations/worker_persona_per_tenant.py` — filled stub: `CREATE UNIQUE INDEX IF NOT EXISTS uq_workers_tenant_display_name_ci ON workers (tenant_id, LOWER(display_name)) WHERE display_name != ''` then `DROP INDEX IF EXISTS uq_workers_display_name_ci`. Single owner of the DDL text (`CREATE_PER_TENANT_INDEX`).
- `services/runtime/workforce_seed/pack_tools.py` — NEW: tool declarations from catalog → contract.
- `services/runtime/workforce_seed/writers.py` — `_server_base_url`, `_check_credential_headers`, `_seed_servers(…, tools)`.
- `services/runtime/workforce_seed/loader.py` — `_tool_index` → `pack_tools`; `_validate_workflow(…, tools=None)`; `_seed_workflow(…, tools)`; `_seed_instance` resolves tools once before any write. In-place edits only; **B-defs' owner_sub/maintainer changes verified present on disk and kept** (I never wrote `skill_library.py`; no `library_key` string was in loader/skill_library at my last check). 499 LOC (budget 500).
- `services/runtime/workforce_seed/pack_v2.py` — `instance_view` no longer suffixes the persona name.
- `services/runtime/workers/roster_store.py` — create/patch duplicate checks scoped to the worker's tenant.
- Tests: `services/tests/test_dwf_lib2_persona.py` (9), `services/tests/test_dwf_lib2_loader_servers.py` (22).

Minimal edits outside my list (please review):
- `migrations/_core_ddl_workforce.py` — core DDL creates the per-tenant index instead of the global one (imports `CREATE_PER_TENANT_INDEX`). Required: otherwise every migrate pass re-creates the global index, which FAILS once two tenants share a name.
- `migrations/worker_persona_name_repair.py` — `_TAKEN` scoped to the worker's tenant (same scope as the index).
- Comment-only: `migrations/workflow_owner_backfill.py`, `migrations/unattributed_worker.py`, `etl_v2/unique_guard.py` (index name in docs).
- Adjusted tests: `_dwf_lib_support.py` (v2 helper drops `base_url` + inline `tools`; `store` fixture sets `AGENTOS_MCP_GATEWAY_URL`), `test_workforce_seed_pack.py` (same env), `test_etl_v2_unique_guard.py` (new index name, 2 keys; the colliding v3 row sits in the HO tenant where the ETL homes an unused v2 agent — the guard still catches a same-tenant clash).

## Contracts / shapes
- **Index**: `uq_workers_tenant_display_name_ci (tenant_id, lower(display_name)) WHERE display_name <> ''`. Sentinels (`__governance__`, `__unattributed__`) keep `''` ⇒ exempt, as before. Global `uq_workers_display_name_ci` gone.
- **Roster**: `RosterConflictError` only when the SAME tenant has the name (case-insensitive). In-memory `WorkerRegistry.register` still checks globally — it only registers the HO hardcoded roster; `load_from_db` does no name check (verified), so cross-tenant names load.
- **Shared instances**: `workers.display_name` = canonical pack name in every tenant; a re-seed restores "An Phép" over a previously suffixed name (`ON CONFLICT … display_name = EXCLUDED`).
- **Pack server entry**: v1 (no `schema: 2`): `base_url` required, must pass `assert_safe_mcp_base_url`, inline `tools` kept. v2: `base_url` ⇒ refused; inline `tools` ⇒ refused; `server_key` + `allow_tools` (+ display_name/token_strategy/delegation_level/timeout_s/credential_headers). `base_url` for v2: existing `mcp_servers(tenant, key)` row kept untouched; new row = `AGENTOS_MCP_GATEWAY_URL` (guarded); neither ⇒ `PackValidationError` "not registered … register the server first".
- **`credential_headers`** (pack, optional): `{"<Header-Name>": "secret"}` — names only. Declared ⇒ written + validated by `mcp_credentials_resolve.credential_headers` inside the pack transaction (reserved/invalid name, non-`secret` value, non-object ⇒ refused, rollback). Undeclared ⇒ row value kept.
- **Tool schemas (B-gen IR)** — authority:
  - **Runtime authority = the tenant's `mcp_server_tools` rows** (written by the gateway refresh `mcp_catalog_sync.refresh_catalog` from the live server's `tools/list`, or an earlier seed). A row that exists — even disabled — is used as is and never overwritten (re-seeding would re-enable an admin-disabled tool).
  - **Contract source = `tools/mcp_mock/fixtures/<server_key>.json`** (the mcp-enabler contract fixture; a real type-2 server copies it as `catalog.json`). Used offline (pack load, `pack_lint.py`) and in dev/test / first install when the tenant has no row; the loader then seeds the row from it (contract `idempotency: key` → `none` for reads, `run_step` for writes, as the refresh does; level = contract's, gate still floors writes at L3).
  - `allow_tools` absent ⇒ every contract tool. Allowed tool in neither source ⇒ `PackValidationError` "server 'X' tool 'Y' is unknown to the platform contract".
  - Summary `mcp_server_tools` = number of the server's resolved tools (stable on rerun).
  - `docs/specs/_tools/dwf_catalog.py` is a spec generator (system map + bindings), not a runtime source — not used.

## Tests (real output, PG :5434)
- New: `test_dwf_lib2_persona.py` + `test_dwf_lib2_loader_servers.py` → included in the run below.
- Loader/A-lib/seed/etc. (19 files incl. both new): `367 passed in 45.63s`.
- Persona/roster/registry/recording/ETL/migration callers (28 files, before the tool-contract step): `320 passed`, 4 failed → 3 were `test_etl_v2_unique_guard` (pinned old name; fixed, `3 passed`), 1 = `test_mcp_credentials_call.py::test_gateway_path_carries_the_credential_header`: passes on clean HEAD `dc533e04` (detached worktree, removed); fails here on "no secret for runtime client agentos-runtime-fptshop" raised by the untracked `tools/mcp_gateway_identity.py` + modified `mcp_client_hub.py` of another in-flight slice (service identity, OQ-A) — not my files.
- Final focused run after all edits: `200 passed` (persona/shared/seed/ETL/roster/url/migration-registry).
- Exit gate: two tenants share "An Phép" (`test_two_tenants_share_a_name_the_same_tenant_does_not`, `test_roster_create_allows_…`, `test_shared_instances_keep_the_same_persona_name`); same-tenant duplicate refused (DB + roster create/patch); migration twice (`test_migration_applies_twice`) and on a DB with the old index (`test_migration_converts_a_database_with_the_old_global_index`); SSRF ×7 forms + credential_headers ×4 invalid; unknown allowed tool fails loud (`test_v2_allowed_tool_unknown_to_the_contract_fails_loud`).
- ruff: All checks passed. secret-scan on new files: CLEAN.
- `pack_lint.py services/runtime/workforce_seed/packs/drafts/*.json --json`: **loader check 12 findings left** (was 35), all `ERR_MCP_APPROVAL_REQUIRED` (write steps with no / guardless approval ancestor: 8× `jira_add_comment` s01/s02, 2× guardless s04/s05 `jira_add_comment`, 2× `send_mail`) — real governance findings for the pack authors, none about tool resolution. Other checks: todo 407, skill_ref 207, intent 136, golden 68, mcp_tools 19, rai 8.

## Red-on-revert (each reverted, run, restored; `cmp` verified)
- suffix back in `instance_view` + roster check global + URL guard/header check disabled + migration DROP removed → `13 failed, 12 passed` (old-index conversion, roster cross-tenant, shared name, 7 SSRF, 3 headers).
- `pack_tools` v2 branch disabled → `10 failed, 12 passed` (base_url refusal, gateway URL, operator URL kept, unregistered, headers, contract schemas, unknown tool, no contract, inline refused, catalog row kept).

## Versions
No new dependency. psycopg 3.3.6 (venv). Context7 not used (no new library API) — `unverified` vs latest.

## Autonomous decisions
- New index name (not reusing the old) so a converted and a fresh DB are identical and the swap is greppable.
- `credential_headers` come from the pack (names only, never a value) — the contract fixture describes the headers only in prose (`_comment_auth`); validated by the hub's rule.
- v2 inline `tools` refused outright (R-4 "schema from the contract"), superseding A-lib OQ-4.
- `workflow_owner_backfill.unassigned_worker_name` keeps its tenant suffix (renaming existing placeholder rows is out of scope).

## Integration requests
- **IR (A-schema / contracts)**: `contracts/schemas/worker-pack.schema.json` `WorkerPackMcpServer` is closed and lacks `credential_headers` (`{"type":"object","additionalProperties":{"const":"secret"}}`); and for v2 it should forbid `base_url` and `tools`. Then `make contracts-gen`.
- **IR (B-lint)**: `_pack_lint_workflow.check_tools` reads `server["tools"]`; for v2 it should call `workforce_seed.pack_tools.tool_index(pack)` so lint and loader share one resolution.
- **IR (deploy)**: worker/api images do not COPY `tools/` — in-cluster a v2 install with no catalog row fails loud ("unknown to the platform contract"). Either run the gateway refresh before seeding (intended prod order) or COPY `tools/mcp_mock/fixtures` into the image.

## Open questions / new debt
- OQ: may a v2 pack still overwrite an operator row's `display_name` / `token_strategy` / `delegation_level` / `timeout_s` on conflict? Today it does (unchanged behaviour); only `base_url` and `credential_headers` are protected. A pack flipping `token_strategy` on an operator server is a governance question for B.
- P3: `etl_v2/plan_workforce.py` and `api/_provisional_recording_binding.py` comments still cite `uq_workers_display_name_ci` as incident history.
- P3: `persona_name.disambiguate_persona_name` is now used only by the repair migration.
