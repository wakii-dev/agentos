# mcp-external-gateway — T-10 done (EC-hub, Stage C) · 2026-10-25

> Owner KhoiPD@fpt.com · Spec `docs/specs/mcp-external-gateway.html` (T-10 row ✅, §Design **AD-ORCH-1**, **AD-T10-1**)
> · **Not committed.** Kind work ran inside ONE `kind-agentos-lock` window with `--context kind-agentos` only; the evidence below was captured before the lock was released. After this window kind runs the factory images (orchestrator) — the external release stays installed.
> Two sub-slices ran as forks of this agent (no shared files): T10-INFRA (realm scope, worker/api values, chart target + scrape, acme-social on the mock) and T10-OAUTH (worker-side OAuth + external catalog refresh).

## Harness location (§13.1)
- **Tool**: the hub picks the gateway from `mcp_servers.zone` (`McpToolPolicy.zone`); external path in `tools/mcp_external_call.py`.
- **Security**: vendor identity from vault scope `mcp-ext` only (bound owner `vendor_oauth` credential); external-audience runtime JWT; vault gate `session_vault.vendor_token_caller`.
- **Governance**: `enforce_egress` before every external write; approvals carry `egress_bindings` (hash + `external_content`); seed refuses untrusted writes without a person.
- **Observability**: `agentos_mcp_external_egress_bytes_total{vendor,tool,tenant}`; audit `tool.call.succeeded` carries `content_hash/approval_id/approved_by/data_classes/audience/external_content/zone`; adapter scrape path.
- **Orchestration**: AD-ORCH-1 (OAuth + external refresh as worker activities); a write sent at most once (`outcome_unknown` burns the ledger key).
- Templates: `mcp_gateway_identity`/`mcp_credentials_call` (owner identity), `kb_sync_workflow` (sandbox-pure workflow), `daily_jobs` (schedule), `_mcp_credentials_support` (tests).

## Files
New:
- `services/runtime/tools/mcp_external_call.py` (265) — `vendor_identity`, `guard_write`, `dial_external`, `egress_context_for`, `run_definition`, `zone_lookup`, `EGRESS_BYTES`, `OUTCOME_UNKNOWN`.
- `services/runtime/tools/mcp_external_identity.py` — `EXTERNAL_AUDIENCE`/`EXTERNAL_SCOPE`, `external_endpoint()`, `external_bearer(tenant)`.
- `services/runtime/tools/mcp_egress_bindings.py` — pure `egress_candidates` (workflow body) + `bindings_for` (activity).
- `services/runtime/vendor_oauth_workflow.py`, `services/runtime/tools/vendor_oauth_worker.py`, `services/api/_vendor_oauth_dispatch.py` (T10-OAUTH).
- `infra/keycloak/provision-mcp-external-scope.py`, `infra/helm/agentos-mcp-external-gateway/templates/monitoring.yaml` (T10-INFRA).
- Tests: `services/tests/_ext_t10_support.py`, `test_ext_t10_hub.py`, `test_ext_t10_vault_scope.py`, `test_ext_t10_bindings_and_seed.py`, `test_ext_t10_oauth_worker.py`, `test_ext_t10_infra_wiring.py`.

Edited:
- runtime: `tools/mcp_client_hub.py` (499 LOC: zone switch in `_resolve_token`/`_dial`, guard before dial, provenance after; `McpCallError.code`; `McpCallOutcome.egress`), `tools/mcp_policy.py` (`zone`), `tools/mcp_wire.py` (contract code on errors), `activities/mcp_call.py` (egress ctx, `outcome_unknown` ledger, provenance flatten, audit fields), `session_vault.py` (+ `tests/_session_vault_double.py`), `keycloak_client.py` (optional `scope`), `workflow.py` (2085/2218 ceiling: candidates under `workflow.patched("external-egress-bindings-v1")`, bindings in `record_governed_approval_step`), `workforce_seed/{loader,writers,pack_tools}.py`, `worker.py` (498), `triggers/daily_jobs.py`, `tools/mcp_catalog_{sync,zone}.py`.
- api: `config_integrations.py` (`get_mcp_external_gateway_url`), `routes_vendor_oauth.py`, `routes_mcp_servers.py` (`zone`), `routes_vendor_profiles.py` + `routes_mcp_endpoints.py` (`external_zone_hosts.reset_cache()`).
- infra: `agentos-worker/values-local.yaml` (egress → gateway :4000, `AGENTOS_MCP_EXTERNAL_GATEWAY_URL`, portal URL), `agentos-api/values-local.yaml` (`AGENTOS_PORTAL_PUBLIC_URL`), `bootstrap/install-all.sh` (step 10f), external chart `values{,-local}.yaml`, `templates/guard.yaml`, `registry-local.json`, `scripts/render_external_gateway_values.py` (target `vendor-oauth` + its RBAC rule).
- data/adapter: `synthetic/acme-social.json` + its fixture (`vendor_oauth_http`), `vendor-rest/tests/fake_vendor.py` (OAuth answers from data), **`vendor-rest/Dockerfile` (bug fix: `vr_limits.py` from T-11 was not copied ⇒ image import gate failed — found at deploy).**
- tests touched: `test_mcp_external_chart.py`, `test_ext_t8_{oauth_adapter,routes}.py`, `test_ext_t5_adapter_engine.py`, `test_dwf_trigger_daily_jobs.py`, `test_ext_t11_alert_rules.py` (`PENDING_PRODUCERS` emptied — producer landed).
- docs: spec T-10 row + AD-ORCH-1 + AD-T10-1; `docs/techdebt/TECHDEBT.md` TD-2064.

## Contracts / shapes
- **Hub → external gateway** (`tools/call` `<server>_<tool>`): bearer = `agentos-runtime-<tenant>` token with scope `agentos-mcp-external-gateway`; headers `X-Vendor-Token` (profile `auth.token_header`, from `mcp_servers.credential_headers`), `X-Vendor-Account` = `mcp_credentials.account_ref` (when the profile has `auth.account_header`), `X-AgentOS-Tenant`, `X-AgentOS-Acting-As`; writes: `params._meta["io.agentos/idempotency-key"] = sha256(run, step)`, `repeatable=false`.
- **Refusals** (`McpCallError.reason/code`): non-vendor credential bound ⇒ `auth`; no external URL ⇒ `policy`; write without key ⇒ `policy`; egress block ⇒ `not_permitted`/`egress_blocked` (message `stage/reason`); vendor `conflict` on a write ⇒ `http`/`outcome_unknown` (ledger `error_reason='outcome_unknown'`, any retry refused with 0 sends).
- **Output** of an external tool: `{"provenance":"external_untrusted","vendor":k,"data":{…}}`; activity result flattens `data` keys + `provenance` + `vendor`.
- **Vault**: `…:vendor_access` ← caller_kind `mcp_external` (bound worker) or service `system-vendor-oauth`; `…:vendor_refresh` ← `system-vendor-oauth` only; humans/admins never.
- **Approval payload**: body sends `_egress_candidates:[{step_id,server,tool,arguments}]`; activity stores `egress_bindings:[{step_id,server,tool,content_hash,external_content}]` (candidates stripped).
- **Worker op** (`VendorOAuthOpWorkflow`, 1 attempt, 45 s; api waits ≤60 s): `start|complete|disconnect|catalog_refresh` → metadata only; refusal = `ApplicationError` type `VendorOAuthRefused`/`McpCallError`, details `[code,message]`. Refresh schedule `job:vendor-oauth-refresh` every 10 min.
- **Refresh**: `POST /admin/mcp/refresh {tenant_id, zone:"external"}`; rows created `zone=external`, `skill_owner_secret`, `credential_headers={token_header:"secret"}`; `vendor-oauth` target skipped (`hidden_target`).

## Tests (run for real, PG :5434, `-n 0`, under the mutex)
- `test_ext_t10_hub` 9 + `vault_scope` 7 + `bindings_and_seed` 7 = **23 passed**; forks: `test_ext_t10_oauth_worker` + affected **22 passed**, `test_ext_t10_infra_*` + chart + t11 **76 passed**.
- **Red on revert: 14/14** for my slice (hub dial/identity/provenance/guard switches, account header, conflict→unknown, ledger burn, egress bytes, vault gate, vendor-kind check, bindings zone filter, record bindings, loader untrusted, writers zone) — script `scratchpad/t10_mutate.py`; forks 7/7 + 7/7 (+2 scrape).
- **Full regression** `test_ext_* test_mcp_* test_dwf_* test_x1_* test_guard_surfaces`: **1731 passed, 8 skipped, 1 failed** — the one red is `test_guard_surfaces::test_input_only_surfaces_make_no_model_call[intent]`, **proved red on a clean worktree at 66fd8b11** (`tmp/wt-t10-baseline`, same assertion: `intent.slot_model` calls `LLMService`) ⇒ pre-existing, not EB-guard's `external_publish`; ledgered **TD-2064**.
- Gates: ruff (100) clean; `secret-scan.sh` CLEAN (BLOCK 0 / WARN 0); `legacy_name_gate.py` rc 0; hub 499/500, worker.py 498/500, workflow.py within ceiling.

## Kind evidence (one lock window, `--context kind-agentos`)
Deploy: `provision-mcp-external-scope.py --apply` (scope created; runtime-fptshop/long_chau token aud with scope = `[account, agentos-api, agentos-mcp-external-gateway]`, default = `[account, agentos-api]`) · `deploy-fast.sh mcp-external-gateway` (4 pods Ready) · `deploy-fast.sh api worker ui-v2` · `helm upgrade agentos-{worker,api} --reuse-values -f values-local.yaml` (worktree has no `secret.yaml`; reuse keeps the live Secret; worker rev 27, api rev 43). Worker env `AGENTOS_MCP_EXTERNAL_GATEWAY_URL` set, worker NetworkPolicy has the :4000 egress rule.

1. **"Kết nối" OAuth through the real ingress (`https://agentos.test:8443/api`, user `admin.platform`, tenant `long_chau`)** — PUT `/admin/vendor-profiles/acme-social` 200 (active v1, R-13 Portal door) → `POST /admin/mcp/refresh {zone:external}` 200 via the worker (seen 26, upserted 22, `vendor-oauth` ×4 skipped) → GET vendors `['acme-social']` → start 200 (authorize URL on the in-zone mock with `client_id, code_challenge, code_challenge_method, redirect_uri, response_type, scope, state`) → vendor redirect `GET …/callback?state&code` 303 `/my-connections?…outcome=pending` → complete 200 `[('acme-social','acme.page.1','active','vendor_oauth')]`. Vault holds 1 encrypted `vendor_access` row. The exchange ran worker → external gateway → adapter `/vendor-oauth/mcp` → mock token endpoint (the api has no route there, R-4).
2. **Read** (real `mcp_call` activity in the worker pod, run `run_t10_e2e_2`): `acme-social.list_mentions` ok, `provenance=external_untrusted`, ledger `owner/admin.platform`, audit `zone=external`; mock `/__stats` 2 → 3.
3. **Unapproved write refused**: `reply_mention` ⇒ `not_permitted` "Chặn gửi ra ngoài (approval/approval_missing)", audit `tool.egress.blocked{approval,approval_missing}`; mock stays **3** (0 bytes reached the vendor).
4. **Approved write**: approval with the hash binding (decided by a person) ⇒ `reply_id` returned, audit carries `approval_id=ap-run_t10_e2e_2`, `zone=external`; mock 3 → **4** (exactly one send).
5. **Isolation side-check**: the worker pod cannot open the mock directly (`vendor-mock…:8000` timed out) — only the adapter can; stats were read from the adapter pod.
6. **R-5 token scan** (last 30 min): every Running pod in `agentos` + `agentos-external` ⇒ 0 hits for the test access/refresh tokens and the test code; `tool_invocations`, `audit_events`, `mcp_credentials`, `vendor_oauth_states` ⇒ 0 hits.
Observed: the external refresh round trip took ~1.5 min on kind (worker reported unrelated Temporal deadlock warnings on `TicketPollWorkflow`/`IntentCoverageWorkflow` and a pre-existing `ZoneInfo` sandbox error in `CredentialExpiryWorkflow` — not this slice); the api's 60 s bound held because the workflow itself completed in < 1 s once picked up.

## Verified versions
No new dependency. temporalio 1.30.0 installed (1.34.0 latest — not upgraded, ledger candidate); agentgateway v1.6.0 (`--validate-only` rejects per-target `localRateLimit`); prometheus-operator PodMonitor `monitoring.coreos.com/v1`; mcp 2.3.0 / httpx2 2.16.0 in the adapter (unchanged).

## Integration requests closed
T-3 IR-1 (worker egress + URL + headers) · IR-2 (audience) · IR-3a/c (acme-social OAuth on the mock) · T-5 IR-6 · T-6/7 IR-1 (approval bindings) · IR-2 (untrusted lint at seed/lint) · T-8 IR-1 (caller in the worker, vault gate) · IR-2 (AD-ORCH-1) · IR-3 (vendor-oauth target, portal URL) · IR-4 (refresh schedule) · IR-5 (external row defaults, skip hidden target) · T-9 IR-1 (external refresh, reset_cache) · IR-2 (`writers.py`) · T-11 IR-1 (egress bytes, tenant header) · IR-2 (scrape) · T-11 chart guard red (`server_without_target`: caused by our render change, fixed).

## Open / integration requests
1. **T-11 IR-3 not doable**: per-target `localRateLimit` is rejected by agentgateway v1.6.0; adapter limits stand (AD-T10-1 g).
2. **T-6 IR-3 (schema owner)**: per-tool `recipient_arg` still missing ⇒ direct messages whose recipient is a phone number are blocked `foreign_identifier` (fail-closed).
3. **Prod/CI DevOps**: the client scope is created by Admin REST (`provision-mcp-external-scope.py`), not by the realm template (a `clientScopes` list in an import replaces the built-ins); `env.ci`/prod need the worker egress rule + `AGENTOS_MCP_EXTERNAL_GATEWAY_URL` + `AGENTOS_PORTAL_PUBLIC_URL`.
4. **T-12**: approval card should render `egress_bindings[].external_content` as "nội dung từ bên ngoài" (data is there; FE not touched); full DAG run through Temporal + Playwright lane; `make e2e-local-quick`.
5. **Ledger candidates (T-14)**: TD-2064 written (ID may collide with the factory branch on merge — renumber then); temporalio 1.30→1.34; the 1.5 min worker pickup latency on kind; adapter SDK accepts any bearer (from T-3).
