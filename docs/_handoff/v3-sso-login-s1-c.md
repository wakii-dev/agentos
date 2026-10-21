# v3-sso-login — Stage 1 · Agent C (R-1 follow-up: admin-user tenant group) — done

> Spec `docs/specs/v3-sso-login.html` R-1 · branch `feat/v3-sso-login` · not committed · no stash.
> Closes S1-A OPEN #1 (`/admin/users` create wrote only the `chain` attribute ⇒ 403 `NO_TENANT`).

## What changed

| File | Change |
|---|---|
| `services/api/_admin_users_chain.py` (**new**) | The ONE tenant-group writer. `resolve_chain_group` (GET `/group-by-path/chains/<x>`; missing ⇒ `ChainGroupMissingError`, never auto-created). `sync_chain_group(client, uid, chain)`: joins `/chains/<chain>`, leaves every `/chains/*` group conferring ANOTHER tenant; same-tenant sub-groups and non-chain groups untouched (v2 `_admin_users_groups.plan_memberships` semantics). `tenant_of_path` = same rule as `auth_claims._chain_groups`. `backfill_chain_groups` (idempotent, dry-run by default) uses the same `sync_chain_group`. |
| `services/api/routes_admin_users.py` | `POST /admin/users`: resolves the group **before** creating the user (missing ⇒ 409 `CONFIGURATION_REQUIRED`, nothing created); after create, `sync_chain_group` runs inside the existing post-step (failure ⇒ user rolled back, 503). `chain` attribute still written (compat). 407 LOC (= baseline ceiling). |
| `services/api/_admin_helpers.py` | `keycloak_create_unavailable_problem`, `chain_group_missing_problem` (moved out of the route to hold the size ceiling). |
| `services/runtime/keycloak_client.py` | **Outside the listed ownership but owned by nobody else** — `KeycloakAdminClient` had no group calls. Added `get_group_by_path` (404 ⇒ None), `get_user_groups` (full page ⇒ fail loud), `add_user_to_group`, `remove_user_from_group`; same `_request` retry + metrics path. 436 LOC. |
| `scripts/backfill_chain_groups.py` (**new**) | CLI over `backfill_chain_groups`; settings env only; refuses any realm URL containing `agentops`; exit 1 when a group is missing. |
| `services/tests/test_admin_users.py` | `FakeAdminClient` gains a group catalog + memberships. |
| `services/tests/test_admin_users_chain_groups.py` (**new**) | 8 tests: create ⇒ exactly `/chains/<x>`; missing group ⇒ 409, no user, no group created; join failure ⇒ rollback; change tenant ⇒ old (incl. sub-group) removed, new added, unrelated kept, idempotent; same-tenant sub-group kept; missing group ⇒ raise, no write; backfill dry/apply/idempotent; backfill reports missing group + skips chain-less. |

## Tests (`…@127.0.0.1:5434/agentos`, `-n 0 -p no:randomly`)
- `test_admin_users.py` + `test_admin_users_chain_groups.py` → **27 passed**; `-k "keycloak_client or admin_users or error_contract or canonical"` → 210 passed, 2 skipped.
- Revert checks: no join on create → 2 FAILED; no removal of other tenant → 1 FAILED; missing group silently accepted → 3 FAILED. Restored → 8 passed.

## Applied to LOCAL kind only (`--context kind-agentos`, port-forward `svc/keycloak` 18080)
- dry-run: `fixed=3` (`e2e-api-admin`, `e2e-api-approver`, `e2e-api-peer`: `[] → /chains/fptshop`), `ok=7`.
- `--apply`: fixed=3; rerun: `fixed=0 ok=10` (idempotent). Read-back: all three = `['/chains/fptshop']`.
- Ingress check: `POST /api/auth/login` (e2e-api-peer) → token `groups=['/chains/fptshop']`; `GET /api/auth/me` → **200** (`groups` shown; `tenant_id` field is R-2/agent B). Working-tree `_derive_chain` on the live tokens of all 3 users → `fptshop`.
- ⚠️ The running `agentos-api` pod is the **pre-S1-A image** (no `_is_dev_token` in `/app/services/api/auth_claims.py`), so the 200 alone does not prove group-only tenancy; S3 must `deploy-fast.sh api` then rerun teach_byot / device / intent lanes.

## Open
1. **No "change tenant" endpoint exists in v3** (only create / roles / enabled; none in `agentos-core.yaml`). The change-tenant behaviour lives in `sync_chain_group` (tested, used by backfill). Adding `PUT /admin/users/{id}` (v2 has one) is a contract change → OQ for B / agent B.
2. Seeder `verify` "expected exactly 7 users" still fails because of the 3 e2e users (pre-existing, S1-A #2).
3. `ain-dev` / CI: run the backfill there only under R-6 (not done here).
