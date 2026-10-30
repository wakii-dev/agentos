# kb-learning-loop — stage 3 · scope (R-3 service identity: Keycloak `kb-regression-replay`) done

> Reads `kb-learning-loop-stage-3-replay.md` (follow-up 1 = this). Harness component:
> **Security** (identity) feeding **Validation** (the replay). No commit.

## Files

| File | Change |
|---|---|
| `infra/keycloak/_optional_scope.py` | NEW — the ONE reconcile for an OPTIONAL client scope on every `agentos-runtime-<chain>` client (`OptionalScope` spec: name, mappers, token evidence). Plan/apply/re-plan/verify, DEFAULT ⇒ FAIL (never removes), realm guards, kind port-forward — lifted unchanged from `provision-mcp-external-scope.py` (DRY: 2nd scope). Mappers deep-copied per reconcile. |
| `infra/keycloak/provision-mcp-external-scope.py` | Now a thin declaration (scope + audience mapper + evidence = `aud`) over `_optional_scope`. Public names kept (`SCOPE`, `AUDIENCE`, `MAPPER`, `RUNTIME_CLIENTS`, `desired_scope`, `desired_mapper`, `main`, `ain`); its 7 tests unchanged and green. |
| `infra/keycloak/provision-kb-replay-scope.py` | NEW — scope `kb-regression-replay`, NO mapper, evidence = name in the `scope` claim of Keycloak's example token (with the scope: present; default: absent). |
| `infra/helm/bootstrap/install-all.sh` | NEW step **10g** (after 10f): `provision-kb-replay-scope.py --apply --context kind-agentos --namespace agentos-infra --realm agentos`. Outside my listed files but it IS the kind provisioning pattern of the MCP scope (10f) — 6 lines. |
| `services/tests/test_kb_replay_scope_provision.py` | NEW — 7 tests (name == runtime `REPLAY_SCOPE`, plan read-only, apply → all ok + no mapper + OPTIONAL only, DEFAULT fails loud / never deleted, foreign realm guard, no credential on stdout). |
| `services/tests/test_ext_scope_provision.py` | Fake Admin REST example token now also returns the `scope` claim (names of attached scopes with `include.in.token.scope=true`, like Keycloak) — reused by the new test. |
| `docs/devops-deployment/kb-regression-replay-scope.md` | NEW — CI realm steps (script or Admin Console), env.ci (no new key), verify. |
| `docs/techdebt/TECHDEBT.md` | TD-2294 (replay chat rows retention + dashboard filter, P2), TD-2295 (run-now stuck `queued` for a tenant the daily job does not plan, P2). |

## Boundary (both sides, field by field)

| Claim | Producer (Keycloak) | Consumer (api) |
|---|---|---|
| `scope` ∋ `kb-regression-replay` | new scope, `include.in.token.scope=true`, OPTIONAL, requested by `keycloak_client.get_runtime_keycloak_client(tenant, scope=REPLAY_SCOPE)` (form field `scope`) | `auth.py`: `scopes=tuple(claims["scope"].split())`; `_kb_replay_principal.replay_principal`: `REPLAY_SCOPE in p.scopes` |
| `azp` = `agentos-runtime-<chain>` | existing client | `auth_claims._principal_kind` → `service` |
| `chain` | existing `chain-claim` mapper (`provision_ain_realm.runtime_mappers`) | `_derive_chain` (service: chain claim) → `tenant_id` |
| `aud` ∋ `agentos-api` | existing `agentos-api-audience` mapper | `jwt.decode(audience=KEYCLOAK_AUDIENCE)` |

Secret/URL: worker reads `AGENTOS_KEYCLOAK_CLIENT_SECRET_<CHAIN>` via `config_infra.get_keycloak_client_secret`, `AGENTOS_KEYCLOAK_INTERNAL_URL`, `AGENTOS_API_INTERNAL_URL` — all existing settings + chart keys (`agentos-worker/values.yaml` REPLACE-ME placeholders, ExternalSecret). **No new env, no chart change, no config module change.**

No mismatch found between `kb_regression_replay.py` and `_kb_replay_principal.py`.

## Not done here

- Not run against any cluster (kind 10g or `ain-dev`). Stage-4 E2E: run `provision-kb-replay-scope.py --apply` on kind (or `install-all.sh`), then DevOps/AgentOS on `ain-dev` per the DevOps note.
- Realm template untouched by design: listing `clientScopes` in an import drops Keycloak's built-ins (asserted in the test).
