# digital-worker-factory — Stage 0C slice C-portal (mcp-enabler T-7, R-6/R-7/R-11)

> Owner KhoiPD@fpt.com · 2026-10-24 · branch `feat/digital-worker-factory` · not committed (orchestrator commits after the gate)

## Harness location (§13.1)
Security (the PAT goes in once through the A-cred writers → `api_credentials.put_api_secret`; no response/log/audit carries it or its vault ref) + Governance (deny-by-default permissions; owner-only bind; one binding row per usage; admin revoke with reason) + Observability (writer audit rows + `admin.mcp.credential_revoke`; expiry job counts send outcomes). Readiness is NOT recomputed here: per-usage status = `mcp_credentials_resolve.missing_credentials` (the one rule shared with the hub and the publish gate).
Templates used: `routes_mcp_servers.py` (admin, cross-tenant `tenant_id`), `routes_notify_recipients.py` (per-workflow owner surface, 404 for foreign), `lib/mcpAdminApi.ts` + `McpServersPanel` (FE client/panel), `WorkflowNotifyRecipientsEditor` (per-workflow card), `e2e/mcp-admin.spec.ts` (lane).

## Files
New:
- `services/api/routes_mcp_credentials.py` (361 LOC, fills the pre-registered stub)
- `services/api/_mcp_credentials_view.py` (200) — read models, consent constant, problem mapping (split for the 400-LOC route budget)
- `services/runtime/tools/mcp_credentials_jobs.py` (95) — `run_credential_expiry_job(conn, *, send=None, email_of=None)`
- `services/tests/test_routes_mcp_credentials.py`, `services/tests/test_routes_mcp_credentials_jobs.py`
- `services/ui-v2/src/lib/mcpCredentialsApi.ts`, `src/pages/MyConnections.tsx`, `src/components/connections/{CredentialRegisterForm,CredentialList,WorkflowConnectionsPanel,ConnectionReadiness}.tsx` + `connections.test.tsx`, `src/pages/admin/mcp/McpCredentialsAdminPanel.tsx`
- `services/ui-v2/e2e/mcp-credentials.spec.ts`

Edited (mine): `services/api/permissions.py` (+2 entries), `routes_mcp_servers.py` (Literal ×2), `ui-v2 src/lib/nav.ts`, `src/App.tsx`, `src/lib/nav.test.ts`, `docs/guide/user-guide.html` (§`my-connections` + nav table + TOC + admin subsection), `docs/guide/agentops-user-guide.html` (§`s6b-connections` + TOC).
Minimal edits outside the list (please review): `services/tests/test_rbac_matrix.py` + `test_rbac_open_to_all.py` (pinned permission sets — required by the new registry entries); `ui-v2 src/lib/mcpAdminApi.ts` (`McpTokenStrategy` + label for `skill_owner_secret`, boundary match with the widened Literal); `src/pages/{ActivatedWorkflowDetail,WorkflowDetail,WorkforceWorker}.tsx` + `admin/AdminMcpServers.tsx` (one import + one element each to mount the panels).

## IA placement (rules §13.1 FE)
| Surface | Where | Who sees it | Comes from |
|---|---|---|---|
| **Kết nối của tôi** `/my-connections` | `NAV_ITEMS`, right after **Phiên đăng nhập** (same kind: the person's own credentials for target systems) | `capability: "mcp.credential.manage"` (open-to-all) | sidebar; links from the workflow/worker panels; FPT Chat reminder link |
| Tab **Kết nối** per skill usage | card "Kết nối hệ thống của từng bước" on `/workflows/:id/detail` (owner settings page, beside schedule/notify editors) | workflow owner / admin (API 404 ⇒ hidden) | Dạy việc list → workflow |
| Readiness line | `/workflows/:id` (run page), above the schedule summary; link "Gắn kết nối" → detail | owner / admin | Chạy quy trình |
| Worker panel + "Gắn cho mọi bước" | `/workforce/:workerId`, after Người được giao | worker owner / admin | Nhân viên số |
| Admin metadata + revoke | below the servers panel on `/admin/mcp-servers` (no new nav item) | `mcp.credential.admin` | Quản trị hệ thống → Kết nối hệ thống |
IA SoT `docs/specs/portal_v2/portal-v2-ui-app.html` has no nav-group table for v3 items; placement follows `nav.ts` (the code SoT) — OQ-C1 below.

## Contracts (field-by-field; no `/api` prefix; raw-object envelope per api-contract §2)
Credential (every response): `id, tenant_id, owner_sub, server_key, label, status (active|expired|revoked — expired also when past expires_at), expires_at, consent_at, consent_text_version, rotation_reminded_at, created_by, created_at, updated_at, revoked_at, revoked_by` (ISO). Never `secret`/`vault_ref`.
| Route | Perm | Body → Response |
|---|---|---|
| `GET /mcp/credentials` | manage | → `{items: Credential[], servers: [{server_key, display_name, enabled}], max_days: 365, consent: {version: "mcp-owner-consent-v1", text}}` (own rows; servers = tenant `skill_owner_secret`) |
| `POST /mcp/credentials` 201 | manage | `{server_key, secret, label?, expires_at (ISO+tz), consent_text_version}` → Credential. Body validated in-route (FastAPI 422 would echo the PAT as `input`); stale/absent consent version ⇒ 422 `consent_required` |
| `PUT /mcp/credentials/{id}` | manage | `{secret, expires_at}` → Credential (same id) |
| `DELETE /mcp/credentials/{id}` | manage | → `{status:"revoked", credential_id, bindings_revoked}` |
| `GET /mcp/credentials/workflows/{wf}` | manage | → `{workflow_id, workflow_name, worker_id, owner_sub, ready, usages: [{usage_id, server_key, server_name, skill_id, status: "ready"|USAGE_REASONS, message, credential_id, bound_at}], candidates: Credential[]}` |
| `PUT /mcp/credentials/workflows/{wf}/usages/{usage}` | manage | `{server_key, credential_id}` → readiness (no candidates) |
| `DELETE …/usages/{usage}?server_key=` | manage | → readiness |
| `GET /mcp/credentials/workers/{wk}` | manage | → `{worker_id, worker_name, ready, workflows: readiness[] (only those with usages), servers: [...]}` |
| `PUT /mcp/credentials/workers/{wk}/servers/{server}` | manage | `{credential_id}` → worker readiness + `bound: n` (one row per usage; 0 usages ⇒ 422) |
| `GET /admin/mcp/credentials?tenant_id=` | admin | → `{tenant_id, items: Credential[]}` |
| `POST /admin/mcp/credentials/{id}/revoke` | admin | `{tenant_id, reason ≥5}` → revoke result; audit `admin.mcp.credential_revoke` |
Errors: foreign/other-owner credential, workflow or worker ⇒ **404** (never confirms existence); `CredentialRefused` → `forbidden|not_owner_credential` 403 PERMISSION_DENIED, `credential_revoked|credential_not_active` 409 RESOURCE_CONFLICT, `unknown_workflow` 404, others 422 VALIDATION_ERROR (`field` = code); no credential header on the server ⇒ 409 CONFIGURATION_REQUIRED.
Permissions: `mcp.credential.manage` (`_ALL_ROLES`, open_to_all), `mcp.credential.admin` (`_ADMIN_ONLY`, admin_floor).
`routes_mcp_servers` `token_strategy`: `Literal["user","client_credentials","skill_owner_secret"]` (create + update). FE `McpTokenStrategy` matches.
Job: `run_credential_expiry_job(conn, *, send=services.notifications.service.send_text, email_of=notify_send._keycloak_email)` → `{expired, reminded, outcomes: {outcome: n}}`; text = label + server + date + `<integration.portal_url>/my-connections`, never the value; owner without address counted `no_address`.

## Tests (real output)
- Backend (PG :5434, mutex): `test_routes_mcp_credentials.py` + `_jobs.py` → `32 passed, 1 warning in 7.63s`. Regression (rbac matrix/open-to-all, routes_mcp_servers, mcp_credentials_store/call, mine) → `147 passed, 1 warning in 28.72s`; other permission-enumerating suites (tenant_member_converge, kb_faq_approval, skills_routes) → `91 passed`. ruff: All checks passed.
  Coverage: anonymous 401 on all 11 routes; admin routes 403 for non-admin; PAT absent from every response, the 422 bodies (6 refusal cases), audit rows, caplog; vault holds the value; other owner + other tenant ⇒ 404 on list/rotate/revoke/readiness/bulk; per-usage bind → bulk bind (2 rows) → unbind (`binding_revoked`) → revoke (`credential_revoked`, rebind 409); admin list/revoke + audit; `skill_owner_secret` accepted by the server door; job expires/reminds once, no PAT in messages, `no_address` counted.
- FE: `npm run check:fe` exit 0 (eslint, tokens `violations=0`, tsc, tsc e2e); `npm run test` → `Test Files 157 passed (157) · Tests 1389 passed (1389)` (new `connections.test.tsx` 7, nav 1).
- Playwright `e2e/mcp-credentials.spec.ts` written (register → missing ⇒ publish refused with the skill sentence → bind each usage → publish 200; cleanup deprecate + revoke). NOT run (no kind in this stage).

## Red-on-revert (each reverted, run, restored; `cmp` verified)
- Backend: consent-version check `if False` + owner 404 check removed + workflow owner check removed + Literal reverted → `5 failed, 25 passed` (`test_refused_register_never_echoes_the_pat[override0/1]`, `test_another_person_cannot_see_rotate_or_revoke_my_credential`, `test_readiness_of_someone_elses_workflow_or_worker_is_404`, `test_admin_server_door_accepts_the_owner_secret_strategy`).
- FE: consent gate on the save button + secret clear removed → `1 failed, 6 passed`.

## Versions
No new dependency. psycopg 3.3.6, FastAPI/pydantic as in venv; lucide `Link2` icon confirmed in installed `lucide-react` d.ts. Context7 not used (no new library API) — `unverified` against latest.

## Autonomous decisions
- Readiness/bind views are owner/admin only (others 404); the run page note simply hides for non-owners.
- Register = POST (spec text says "PUT/DELETE + GET"; the point — no read-back of the value — holds). Rotate = PUT on the id.
- Consent text + version `mcp-owner-consent-v1` live in `_mcp_credentials_view.py` (spec: final text approved by B in pilot).
- Expiry job delivery is at-most-once (writer stamps before send).
- Admin is cross-tenant with `tenant_id` from the request (same as `routes_mcp_servers`); admin revoke goes through the same writer with `is_admin=True`.

## Integration requests (owner applies)
1. `services/ui-v2/playwright.config.ts` (projects): `{ name: "mcp-credentials", testMatch: /mcp-credentials\.spec\.ts/, dependencies: ["kb-auth"], use: { ...devices["Desktop Chrome"] } },`
2. `services/runtime/worker.py` (C-run): register a daily activity that opens a store connection and calls `services.runtime.tools.mcp_credentials_jobs.run_credential_expiry_job(conn)` (no args; defaults are the canonical sender + Keycloak lookup), plus its Temporal schedule.
3. `scripts/e2e-local.sh`: lane `mcp_credentials` — seed an UNPUBLISHED workflow owned by `finance.lead` with ≥1 `jira-confluence` usage (`skill_owner_secret`, mock server, `credential_headers` set), export `E2E_MC_WORKFLOW_ID`, run `--project=mcp-credentials`. The "publish refused" step relies on B-gate's `mcp_credential` pre-publish hook returning the readiness sentence in the 409 body.

## Open questions
- OQ-C1: IA SoT doc has no v3 nav table — confirm "Kết nối của tôi" next to "Phiên đăng nhập".
- OQ-9 (spec, open): max PAT life (365) + reminder cadence (7 days).

## Wave-2 follow-up (orchestrator request: close two debts) — 2026-10-24
**1. `credential_headers` on the admin server door (API + form).**
- ONE rule: extracted `mcp_credentials_resolve.check_credential_headers(spec, *, server_key)` (pure; the run-time `credential_headers()` now calls it) + `MAX_CREDENTIAL_HEADERS = 4` + `credential_header_rules()` → `{pattern, reserved, max}`.
- `mcp_server_admin`: `credential_headers` ∈ `EDITABLE`; input = header NAMES → stored `{name: "secret"}` via the same check (`CatalogError` `invalid_credential_headers` → 422); `skill_owner_secret` with no header ⇒ 422 `credential_headers_required` on create, on update (clearing headers or switching a headerless server). Stored with `psycopg Jsonb`.
- `mcp_catalog_sync.list_servers` view + `McpServer.credential_headers: string[]` (sorted names); `GET /admin/mcp/servers` adds `credential_header_rules`.
- `routes_mcp_servers`: `credential_headers: list[str]` on create (default `[]`) and update (`null` = unchanged), max 8 items; audit payload carries the names.
- FE: `McpServerForm` shows **Header nhận mã truy cập** only for `skill_owner_secret`, validated live by `credentialHeaders.ts` against the rules the SERVER publishes (no copied list); submit disabled until valid; types in `mcpAdminApi.ts`.
- **Deviation, flagged:** A-cred enforces a pattern + reserved-name DENY list, not an allow-list of names — the real header name is defined by each server port's `catalog.json`. So the field is a name input checked by that published rule, not a picker. If B wants a fixed allow-list, it needs a data source (OQ-C2).
- Tests: `services/tests/test_routes_mcp_credentials_headers.py` (11: 7 refusal cases incl. `Authorization`, `cookie`, `X-AgentOS-Acting-As`, bad names, >4; UI-created server stores `{X-Jira-Token: secret}` AND then takes a PAT end to end; update cannot strip headers; headerless→owner-secret refused; listing publishes the same rule). FE: `credentialHeaders.test.ts` (2) + panel test (1).
- Red-on-revert: door validation → `return spec` + pair check `if False` ⇒ `9 failed, 2 passed`; FE `headerNamesProblem` → `return null` ⇒ `2 failed, 9 passed`. Restored (`cmp`).

**2. OpenAPI.** `contracts/openapi/agentos-core.yaml`: tag `mcp-credentials`, the 11 paths (operationIds `list_my_mcp_credentials`, `register_my_mcp_credential`, `rotate_my_mcp_credential`, `revoke_my_mcp_credential`, `get_workflow_mcp_credential_readiness`, `bind_mcp_credential_to_usage`, `unbind_mcp_credential_from_usage`, `get_worker_mcp_credential_readiness`, `bind_mcp_credential_for_worker_server`, `admin_list_mcp_credentials`, `admin_revoke_mcp_credential`), 15 schemas (`McpCredential*`, `McpUsageStatus`, `McpSkillUsage`, `McpWorkflowReadiness`, `McpWorkerReadiness`, `McpMyCredentials`, …; `secret` is `writeOnly`), and `McpServer`/`Create`/`Update`/`List` updated (`skill_owner_secret`, `credential_headers`, `credential_header_rules`). `make contracts-gen` ok (TS tsc, Python import, Rust rustfmt); regenerated `contracts/generated/{ts/openapi.ts,python/openapi_models.py}`; a second `gen.sh` produced byte-identical output. `make contracts-check` reports drift only because `contracts/generated/` is uncommitted — it diffs against git, so it passes once the orchestrator commits the contract and generated files together.

**Reruns:** backend `185 passed` (credentials ×3 files, servers, A-cred store/call/url, rbac ×2, kb openapi coverage) + `58 passed, 8 skipped` (other suites that touch the changed functions); ruff clean; `npm run check:fe` exit 0; `npm run test` → `158 files / 1392 tests passed`; `services/bff npm run check` exit 0. Guides VN/EN updated for the header field.
Extra files touched in this follow-up: `tools/mcp_credentials_resolve.py`, `tools/mcp_server_admin.py`, `tools/mcp_catalog_sync.py` (+1 line, 497 LOC), `contracts/**`, `ui-v2 src/pages/admin/mcp/{McpServerForm.tsx,McpServersPanel.test.tsx,credentialHeaders.ts,credentialHeaders.test.ts}`.

## New debt (for the orchestrator to ledger)
- OQ-C2: fixed allow-list of header names (needs a data source per server port) — see the deviation above.
- P3: legacy `HTTPException(404)` bodies (`{"detail": "credential not found"}`) on foreign rows — no canonical `*_NOT_FOUND` code for credentials in `error_registry`.
- P3: reminder send failure is not retried (at-most-once stamp in the writer).

## Wave-2 follow-up 2 (C-wire request: re-arm triggers on bind) — 2026-10-24
- `_mcp_credentials_view.resync_after_binding(store, workflow_ids)` → `triggers.arming.resync_triggers(store, ids)`, called AFTER the writer's commit by the single bind, bulk bind (workflow ids from the bound rows) and unbind routes. Never raises (arming degrades to the boot reconcile). Route 370 LOC.
- Test `services/tests/test_routes_mcp_credentials_triggers.py` (2, wire-suite Temporal double): binding `trigger:ticket0` on a published workflow arms `tpoll:fptshop:wf_dwf_wire#ticket0`; unbind deletes it; bulk bind arms it. Red-on-revert (helper no-op) ⇒ `2 failed`; restored (`cmp`).
- Rerun: `175 passed` (credentials ×4 files, servers, A-cred store/call, wire trigger/creds, rbac ×2).
- Follow-up 3: owner `DELETE /mcp/credentials/{id}` and admin `POST /admin/mcp/credentials/{id}/revoke` read `view.credential_workflows` (active bindings of the credential) BEFORE the revoke, then `resync_after_binding` after the commit. Test `test_revoking_the_credential_disarms_the_trigger[owner|admin]` (trigger test file now owns the wire worker as `finance.lead`); red-on-revert ⇒ `2 failed, 2 passed`; restored. Rerun `93 passed`. Route 375 LOC.
