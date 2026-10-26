# digital-worker-factory — Stage 0A slice A-cred (mcp-enabler T-4, T-5, R-12)

> Owner KhoiPD@fpt.com · 2026-10-24 · branch `feat/digital-worker-factory` · not committed (orchestrator commits after gate)

## Harness location
Security (PAT only in vault) + Governance (one binding per skill usage, owner-only bind, fail-closed) + AgentOps (ledger/audit requester + acting_as + credential_id + skill_id, metric by token_strategy). Canonical paths reused: vault `api_credentials.put_api_secret/load_api_secret` (SessionVault), outbound `http_gateway.fetch` (redirect=reject, host pin), IP classification `api_fetch._ip_is_blocked`, MCP-step reading `ai.mcp_step.compile_mcp_steps` + `mcp_gate.MCP_ACTIVITY/MCP_ORIGIN_KEY`, RLS `migrations._tenant_rls`, migration registry `migrations/__init__`.

## Files
New (mine):
- `services/runtime/tools/mcp_credentials_ddl.py` — DDL text (tables, RLS, owner-change trigger, ledger columns, widened `identity_kind`).
- `services/runtime/tools/mcp_credentials.py` — writers: register / get / list / rotate / revoke / bind / bulk bind per server / unbind / expiry job / reminder.
- `services/runtime/tools/mcp_credentials_resolve.py` — ONE readiness rule: `resolve_owner_credential`, `missing_credentials`, `definition_usages`, header allow-list.
- `services/runtime/tools/mcp_credentials_call.py` — hub side: `resolve_owner_identity`, `scrub_secrets`.
- `services/runtime/tools/mcp_credentials_url.py` — R-12 `assert_safe_mcp_base_url`.
- `services/runtime/migrations/mcp_credentials.py` — `apply_postgres`.
- Tests: `services/tests/test_mcp_credentials_store.py`, `test_mcp_credentials_call.py`, `test_mcp_credentials_url.py`, helper `services/tests/_mcp_credentials_support.py`.

Edited (mine): `tools/mcp_schema_ddl.py` (`TOKEN_STRATEGIES += skill_owner_secret`, widen CHECK on existing tables, `mcp_servers.credential_headers JSONB NOT NULL DEFAULT '{}'`), `tools/mcp_client_hub.py` (strategy branch, `extra_headers`, error scrub, metric; 500 LOC = budget).

Minimal edits OUTSIDE my list (please review):
- `tools/mcp_wire.py` — `extra_headers` threaded `call_tool → rpc → build_request` (gateway path must carry the credential header).
- `activities/mcp_call.py` — passes `run_id`, `usage_id=step_id` to the hub; `_finish` writes `credential_id`, `skill_id`; success audit payload adds `requester`, `acting_as`, `credential_id`, `skill_id`, `token_strategy`.
- `tools/mcp_server_admin._check_url` — calls the R-12 guard (route → 422 via existing `CatalogError` mapping).
- `migrations/__init__.py` — registers `mcp_credentials` right after `worker_service_grants`.
- `migrations/_schema_assert.py` — adds the 2 tables to the required set.

## Contracts / shapes
`mcp_credentials`: `id` (`mcpc_<16hex>`), `tenant_id`, `owner_sub` (non-blank), `server_key`, `vault_ref` (= `api_cred:<tenant>:mcp_cred.<id>:token`), `label`, `status` active|expired|revoked, `expires_at` NOT NULL (≤ `MAX_CREDENTIAL_DAYS`=365), `consent_at` NOT NULL, `consent_text_version` non-blank, `rotation_reminded_at`, `created_by`, `created_at`, `updated_at`, `revoked_at`, `revoked_by`; UNIQUE(tenant_id,id); RLS.
`skill_credential_bindings`: PK (`tenant_id`,`workflow_id`,`usage_id`,`server_key`); `credential_id` (FK tenant-composite), `worker_id` (FK workers), `owner_sub` (owner at bind), `skill_id`, `skill_version`, `status` active|revoked, `bound_by`, `bound_at`, `revoked_at`, `revoked_by`, `revoke_reason` (credential_revoked|unbound|owner_changed); RLS. Trigger `trg_workers_owner_change_bindings` revokes a worker's active bindings when `workers.owner_sub` changes.
`tool_invocations`: + `credential_id`, `skill_id`; `identity_kind` ∈ user|service|owner. Requester = `principal_sub`, acting_as = `identity_sub`.
`mcp_servers.credential_headers`: `{"<Header-Name>": "secret"}`; name `^[A-Za-z0-9][A-Za-z0-9-]{0,63}$`, not in `RESERVED_HEADERS` (Authorization, Cookie, Host, Content-*, Accept, Mcp-*, Idempotency-Key…). Empty/invalid ⇒ `McpCallError(reason="policy")`.
Hub: `call_tool(..., run_id=None, usage_id=None, workflow_id=None)`; `CallIdentity` + `credential_id`, `skill_id`, `headers` (repr=False). `skill_owner_secret` ⇒ `kind="owner"`, `sub=owner`, `token` = caller JWT (or "" ⇒ no Authorization on legacy_http). Missing/expired/revoked/owner-changed/other-worker ⇒ `McpCallError(reason="auth")`, message e.g. "Kỹ năng 'tracker-search' của quy trình 'Tra cứu' chưa có kết nối Tracker — chủ sở hữu cần đăng ký." — zero outbound calls.
Metric: `agentos_mcp_calls_total{server,token_strategy,outcome}` (outcome = ok | CALL_REASONS).
**For Stage 0B (B-gate):** `mcp_credentials_resolve.missing_credentials(conn, workflow_version_id=…)` or `(conn, tenant_id=…, workflow_id=…, definition=…)` → `[{usage_id, server_key, skill_id, reason, message}]`; empty ⇒ ready. Only servers with `token_strategy='skill_owner_secret'` are checked.
**For Stage 0C (routes/Portal):** writers in `mcp_credentials` take `(conn, vault, …, actor, is_admin)` and raise `CredentialRefused(code)`; no function returns the value or `vault_ref`. `routes_mcp_servers.py` `Literal["user","client_credentials"]` must add `skill_owner_secret` (not touched here — routes are 0C).

## Tests (real output)
`pytest test_mcp_credentials_store.py test_mcp_credentials_call.py test_mcp_credentials_url.py` → 63 new tests; combined final run with existing hub/wire/activity/grants/routes/transport/migration suites: `193 passed, 1 warning in 28.95s`. Existing MCP suites (15 files): `235 passed`. Migration suites (6 files): `48 passed`. ruff: All checks passed. secret-scan on new files: CLEAN.
Exit-gate coverage: credential resolved per skill usage (`test_owner_credential_is_sent_in_the_declared_header`, `test_usage_b_never_borrows_usage_a_binding`, `test_binding_is_per_usage_not_per_skill`); missing ⇒ fail closed with message (`test_missing_binding_fails_closed_before_the_network`, `test_missing_message_names_skill_and_system`); PAT not in logs/exception/ledger/audit/activity output (`test_echoed_secret_is_masked_in_the_error` caplog, `test_activity_audits_requester_and_acting_as` caplog + result + rows); SSRF (`test_guard_refuses` ×12, `test_admin_door_refuses_dangerous_urls` ×6, `test_owner_secret_dial_refuses_redirects`); migration twice (`test_migration_applies_twice`); gateway path header (`test_gateway_path_carries_the_credential_header`).

## Red-on-revert (each run, then restored; cmp verified)
- hub branch `if False` + admin guard removed + scrub disabled → `18 failed, 19 passed` (all owner-secret call tests + 6 admin-door tests + redirect test).
- scrub only / trigger body `IF FALSE` / per-usage lookup `OR TRUE` → `4 failed, 37 passed`: `test_echoed_secret_is_masked_in_the_error`, `test_owner_change_revokes_bindings`, `test_usage_b_never_borrows_usage_a_binding`, `test_binding_is_per_usage_not_per_skill`.
- Found during the run: module-level `from ..migrations._tenant_rls` in the DDL module cycled through `migrations/__init__` (ImportError on cold import of `test_mcp_credentials_call`). Fixed with a lazy import; pinned by `test_module_imports_cold_without_a_cycle` (×3).
No pre-existing reds observed in the suites run.

## Versions
No new dependency. In venv: psycopg 3.3.6, jsonschema 4.26.0, prometheus_client 0.26.0 (Context7 not used — no new library API; `unverified` against latest).

## Autonomous decisions
- Binding key follows the spec (`workflow_id` + `usage_id` = step id, stable across versions), not workflow_version. The hub derives `workflow_id` from `runs` by `run_id`.
- Owner = `workers.owner_sub` of the workflow's worker, fallback `workflows.owner_sub`; the resolver re-checks owner at run time even if the trigger is bypassed.
- Header value template supports only `"secret"` (raw value).
- R-12 URL guard is static (no DNS at admin time); `*.svc.cluster.local` may use http; dial-time pinning stays in `http_gateway`.
- `expires_at` mandatory, ceiling 365 days (OQ-9 open).

## Open questions
- OQ-A: gateway transport needs a caller JWT (`jwtAuth: strict`); a scheduled/ticket run with no person has none ⇒ fails `auth` on the gateway path (works on `legacy_http`). Needs a worker service JWT or gateway policy for unattended runs.
- OQ-9 (spec): max PAT life + reminder cadence.

## New debt (for orchestrator to ledger)
- P2: expiry job + 7-day reminder functions exist (`mark_expired_credentials`, `credentials_due_for_reminder`) but are not scheduled or wired to `notify_send` yet.
- P2: `workforce_seed/loader._seed_servers` (A-lib) does not run `assert_safe_mcp_base_url` and does not seed `credential_headers`; pack v2 should declare only `server_key` (R-12).
- P3: `routes_mcp_servers.py` token_strategy Literal lacks `skill_owner_secret` (0C).
- P3: `mcp_call` failure audit payload has no `requester`/`acting_as` (no identity resolved on refusals).
