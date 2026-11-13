# v3-sso-login — Stage 1 · Agent A (R-1 / T-1 / TD-0628) — done

> Spec `docs/specs/v3-sso-login.html` R-1 · branch `feat/v3-sso-login` · not committed.

## What changed

| File | Change |
|---|---|
| `services/api/auth_claims.py` | `_derive_chain`: a HUMAN token's tenant comes ONLY from exactly one `/chains/<x>` group. The `chain` claim wins only for a service token (`_principal_kind`: `worker_id` / `azp agentos-runtime*`) or a dev token (`DEV_AUTH` on **and** `iss == "agentos-dev"`). Mirrors v2 `auth.py:317-322` + `_auth_tenant.py:49`. New `_is_dev_token`, `_chain_groups`. |
| `infra/keycloak/_chain_groups.py` (**new**) | The one `CHAIN_GROUPS_MAPPER` definition (oidc-group-membership-mapper, `claim.name=groups`, `full.path=true`), plus `ensure_chain_groups`, `sync_user_chain` (join the `chain`-attribute group, leave every other `/chains/*`), `ensure_groups_mapper`, `chain_of`. |
| `infra/keycloak/agentos-realm.template.json` | `unmanagedAttributePolicy` → `ADMIN_EDIT`; group `chains` with sub-groups `fptshop`, `long_chau`; mapper `chain-groups` on `agentos-web` + `rai-cowork`. |
| `infra/keycloak/realm-export.json` | policy → `ADMIN_EDIT` (seed source only). |
| `infra/keycloak/seed-local-users.py` | `UNMANAGED_POLICY="ADMIN_EDIT"`. Creates the `/chains/*` groups and the mapper, puts each user in exactly one `/chains/<chain>` group, and `verify` checks it. 500 LOC (budget). |
| `infra/keycloak/provision-rai-cowork.py` | adds `CHAIN_GROUPS_MAPPER` to the desired mappers, and `verify` asserts it. 500 LOC. |
| `infra/keycloak/provision-keycloak.sh` | policy `ADMIN_EDIT`. New `upsert_subgroups` (for `/chains/<x>`). New `add_missing_mappers`: an existing client now gets template mappers added after it was created. New `verify_chain_groups`, called from `verify()`. |
| `infra/keycloak/README.md` | gotcha 1 → ADMIN_EDIT + why; new gotcha 3 (tenant = group); the old "chain attribute is the tenant boundary" note is rewritten. |
| `services/tests/test_auth_chain_roles.py` | new TD-0628 tests: human `chain=fptshop` + group `/chains/long_chau` → `long_chau`; human claim without a group → `None` → `tenant_of` 403 `NO_TENANT`; dev-issuer token with `DEV_AUTH` off → claim ignored; service and dev tokens keep the claim. |
| `services/tests/test_ws_auth_client_roles.py` | the fixture now models ain-dev reality: the tenant comes via the group, and the claim disagrees on purpose. This file is outside the listed `test_auth*` set, but it pinned the old (vulnerable) rule. |
| `services/tests/test_provision_keycloak_user_profile.py` | `ENABLED` → `ADMIN_EDIT`, and `ENABLED` is now rejected by verify. New tests: template groups/mapper; `upsert_subgroups`; `add_missing_mappers`; `verify_chain_groups` fail-closed (3 cases); `_chain_groups` `sync_user_chain` / `chain_of`. |

Not changed: `scripts/demo/seed_v3_demo.py`. It only logs in through `/auth/login`, so it needs nothing.

## Tests (`AGENTOPS_TEST_PG_URL=…:5434 … -n 0`)

- `test_auth_chain_roles.py` + `test_ws_auth_client_roles.py` + `test_provision_keycloak_user_profile.py` → **39 passed**.
- Revert check, `_derive_chain` with the claim winning for everyone → 3 FAILED: `test_human_chain_claim_ignored_group_wins`, `test_human_chain_claim_without_group_is_denied`, `test_dev_issuer_claim_not_honoured_when_dev_auth_off`.
- Revert check, policy back to `ENABLED` and the `sync_user_chain` DELETE removed → 5 FAILED.
- Wider run: every test file that sets a `chain` claim, plus `test_auth*`, jwks, admin_users and sessions → 543 + 183 passed. These are red **on HEAD `auth_claims.py` too** (pre-existing, so not caused by this change):
  - `test_diagnosis_goals_api` ×3
  - `test_dataset_store_coverage::test_recording_fetch_receipt…`
  - `test_jwks_cache` ×2 (DNS)

## Keycloak 26 / ADMIN_EDIT (freshness)

Context7 `/keycloak/keycloak` (user-profile.adoc, `UPConfig.java`): `ADMIN_EDIT` = "unmanaged attributes only from the administrative context for reads and writes". The docs recommend it over `ENABLED`. The protocol mapper reads `UserModel` and is not a user-profile context.

**Proven live:** after the switch, the token still carries `chain` (below).

## Applied to LOCAL kind only (`--context kind-agentos`)

Ran `seed-local-users.py --dry-run`, then `--apply`, then `provision-rai-cowork.py --apply`:

- policy `ENABLED` → `ADMIN_EDIT`
- `/chains`, `/chains/fptshop`, `/chains/long_chau` added
- `chain-groups` mapper added on `agentos-web` and `rai-cowork`
- all 7 seed users placed in their `/chains/<chain>` group
- rai-cowork `verify OK`

Token via the ingress (`POST https://agentos.test:8443/api/auth/login`, decoded):

```
finance.lead   azp=agentos-web chain=fptshop   groups=['/finance.operator','/finance.tax_lead','/chains/fptshop']
admin.platform azp=agentos-web chain=long_chau groups=['/chains/long_chau','/platform.admin']
```

(`/auth/me` does not return `tenant_id` yet. That is R-2, agent B.)

## OPEN — blocks "all kind lanes green" (outside A's file ownership)

1. **`services/api/routes_admin_users.py` (create user) sets only the `chain` attribute.** It never joins `/chains/<chain>`, so any user created through `/admin/users` now 403s `NO_TENANT`.
   - The live realm already has 3 such users: `e2e-api-peer`, `e2e-api-approver`, `e2e-api-admin`. Each has `chain=fptshop` and **no chain group**.
   - They are used by `scripts/e2e/teach_byot_e2e.py`, `device_recon_e2e.py` and `intent_chat_e2e.py`, so the teach_byot / device lanes will 403.
   - Generic fix: the admin create (and any chain change) joins exactly one `/chains/<chain>` group, through `services/runtime/keycloak_client`. Then re-create or backfill those 3 users.
   - I did NOT hand-patch the realm.
2. The seeder's `verify` fails with "realm has 10 users, expected exactly 7" because of those 3 users. This was already true before this change. Every per-user check passes.
3. BFF client `agentos-bff` (CI) and IdP-brokered users on `ain-dev` need the same full-path groups mapper and the `tenantid → /chains/*` mapper. Both are covered by R-6.
