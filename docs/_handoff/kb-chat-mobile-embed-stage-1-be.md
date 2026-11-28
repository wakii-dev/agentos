# kb-chat-mobile-embed — Stage 1 BE (T-2, T-3, T-3a, T-4) done

> Spec: `docs/specs/kb-chat-mobile-embed.md` §4.2, §5.1–§5.4, §7, §8 · branch `feat/2544-kb-chat-mobile-embed` · not committed

## Files changed

| File | Change |
|---|---|
| `services/api/config_integrations.py` | new `get_embed_sso_env()` — raw `AGENTOS_EMBED_*` (6 vars), blank when unset. File now 499/500 LOC. |
| `services/api/config_infra.py` | +1 re-export line (`get_embed_sso_env`) — required by `test_config_owner_split_4p::test_every_carved_name_is_re_exported_by_the_owner`. |
| `services/api/embed_sso.py` (new) | config parse/validate (`load_embed_config`), metered cached JWKS client, `verify_sso_token` (§5.2 steps 1–6), `EmbedSessionError`. |
| `services/api/embed_sso_link.py` (new) | `auto_link(sso)` — §5.3a. |
| `services/api/auth_keycloak.py` | shared transport `_post_token(form, operation)` (+ `agentos_external_*{service="keycloak"}` metrics for ROPC/refresh too), `_unverified_claims`, `_raise_if_server_side`; new `keycloak_token_exchange`, `KeycloakSubjectRejected`, `EMBED_MISCONFIGURED_DETAIL`. `keycloak_grant` behaviour unchanged. |
| `services/api/routes_embed_session.py` (new) | `POST /embed/session`, throttle, audit, metrics, boot-time config validation. |
| `services/api/_v2_bootstrap.py` | router registration (see deviations). |
| `services/runtime/keycloak_admin_idp.py` (new) | mixin `KeycloakAdminIdpLinks`: `find_users_by_username` (exact), `get_federated_identities`, `link_federated_identity` (409 ⇒ `KeycloakConflictError`). |
| `services/runtime/keycloak_client.py` | `KeycloakAdminClient(KeycloakAdminIdpLinks)` + import (500/500 LOC). |
| `services/tests/_embed_sso_keys.py` (new) | RSA key, fake JWKS via `PyJWKClient.fetch_data`, token minter, env setter. |
| `services/tests/test_embed_sso.py` · `test_embed_session_exchange.py` · `test_embed_session_route.py` (new) | 47 + 42 + 17 tests. |

## Endpoint contract (exact shapes)

`POST /embed/session` (FE: `/api/embed/session`), PUBLIC (`openapi_extra=PUBLIC_ROUTE` ⇒ `security: []`), sync handler (threadpool).

- Request: JSON `{"subject_token": "<JWT>"}` — `extra="forbid"`; form/query/missing ⇒ **422** (FastAPI default `{"detail":[…]}`).
- **200** `{"access_token": "<Keycloak JWT>", "token_type": "Bearer", "expires_in": <int>}` (`expires_in` only if Keycloak returned an int; refresh token always dropped).
- Errors — **envelope = repo convention** (`HTTPException` ⇒ `{"detail": …}`, same as `/auth/login` `login_misconfigured`):

| Status | Body |
|---|---|
| 401 | `{"detail": {"error": "invalid_sso_token"}}` |
| 403 | `{"detail": {"error": "client_not_allowed"}}` · `tenant_not_allowed` · `account_conflict` |
| 429 | `{"detail": {"error": "RATE_LIMITED", "scope": "user"\|"tenant", "retry_after": n}}` + header `Retry-After` |
| 503 | `{"detail": {"error": "embed_misconfigured"}}` · `{"detail": {"error": "sso_unreachable"}}` (JWKS down — **new code**, see deviations) |
| 503 | `{"detail": "keycloak unreachable"}` (`KEYCLOAK_UNREACHABLE_DETAIL`) |

**FE (T-5) must read `body.detail.error`, not `body.error`.**

## Decisions (autonomous)

1. **Error envelope**: `docs/conventions/api-contract.md` §4 — BE errors are `{"detail": …}`; the spec's bare `{"error": …}` would be a second shape. Followed the convention; codes are exactly the spec's.
2. **Exchange error mapping** (`keycloak_token_exchange`): transport error / any 5xx / `server_error` / `temporarily_unavailable` ⇒ 503 unreachable; `invalid_client`/`unauthorized_client`/`unsupported_grant_type` ⇒ 503 `embed_misconfigured` (logged ERROR with client id + code); **every other 4xx** (`invalid_grant`, `invalid_token`, `access_denied`, `invalid_request`, no code) ⇒ `KeycloakSubjectRejected` ⇒ auto-link (spec §5.3: design must not depend on Keycloak's message; real code to be recorded by T-1). `error_description` is logged server-side only (capped 200 chars). 200 without `access_token` ⇒ 503 `embed_misconfigured`.
3. **Auto-link order**: all reads + checks first (exact username → enabled → no link to this alias → email match, case-insensitive, user without email ⇒ conflict → tenant group exists) — any conflict ⇒ 403 with **no write**; then **group membership before link** (spec lists link then group; reversed so a failed link leaves nothing a retry trips over, and a link never exists without the tenant group). Link 409 (concurrent request) ⇒ re-read links: same `sub` ⇒ proceed, else 403. No user ⇒ 503 `embed_misconfigured`. Any admin-API error / admin client not configured ⇒ 503 `embed_misconfigured` (via `directory_errors`). Exactly one retry of the exchange; still refused ⇒ 503.
4. **Audit**: `record_login` does not fit (fixed event types `login`/`login_failed`, no source/client field, and `routes_auth.py` is outside this stage's files). Rows written through the same store method (`store.audit`) — event types `embed_session` (success, actor = Keycloak `preferred_username`), `embed_session_failed` (after the SSO token was verified; actor = `account_name` lowercased), `embed_sso_autolink` (actor = linked username); payload `{client_id, tenantid, idp_alias, client_ip, outcome}`. Non-fatal like `/auth/login` (logged with `logger.exception`). Unverified tokens get **no row** (no actor; metric + log only — keeps garbage traffic out of `audit_events`). IP via `client_ip_from_forwarded` + `get_trust_proxy_hops()`.
5. **Throttle** (own `_throttle` on `rate_limit_redis.limiter()`; NOT `routes_auth._throttle` because that one is skipped under `DEV_AUTH`): (a) route-wide ceiling **before** parsing the token — bucket `__embed_session__`, 600/min (bounds JWKS + Keycloak load from garbage tokens); (b) after verification, per `sha256(sub)[:16]` — bucket `__embed_session_sub__`, 20/min, route ceiling 600. **No per-IP bucket**: mobile carrier CGNAT puts many employees behind one IP, and login does not throttle per IP either. Raw token / raw sub never become a key (tested).
6. **Config**: blank in any of the 6 vars ⇒ feature off ⇒ 503 `embed_misconfigured` (API boots). Present-but-malformed (bad JSON, non-list, tenant entry not exactly `{tenantid, idp_alias, group}`, alias outside `IDP_ALIAS_PATTERN`, group not `/chains/<x>`, duplicate tenantid, issuer/JWKS not `https://`) ⇒ `ValueError` at import of `routes_embed_session` (same fail-loud-at-boot contract as `validate_auth_config`). Secret has `repr=False`.
7. **JWT check**: `get_unverified_header` ⇒ `alg == "RS256"` + non-empty `kid` (so `none`/`HS*` never reach a key); `PyJWKClient.get_signing_key(kid)` (cached JWK set 5 min, library kid-miss refresh with its cooldown); `jwt.decode(algorithms=["RS256"], issuer=<cfg>, leeway=30, require=[exp, iss, sub], verify_aud=False)` (OQ-4: no AgentOS audience — `client_id` allowlist is the boundary). JWKS timeout 5 s.
8. **Logs**: only `client_id`, `tenantid`, `sha256(sub)[:16]`, OAuth error code/description, never token/email/account_name (tested).

## Metrics

- `agentos_embed_session_total{outcome}` — `ok | ok_autolinked | invalid_sso_token | client_not_allowed | tenant_not_allowed | account_conflict | embed_misconfigured | sso_unreachable | RATE_LIMITED | keycloak_unreachable`.
- `agentos_embed_session_seconds` (histogram).
- `agentos_external_calls_total` / `agentos_external_latency_seconds` — `{service="keycloak", operation="token_exchange"|"token_grant"}` (shared transport, so ROPC/refresh are now metered too), `{service="frt_identity", operation="jwks"}`, admin ops `admin_find_user_exact`, `admin_get_federated_identities`, `admin_link_federated_identity` (+ existing `admin_get_group_by_path`, `admin_get_user_groups`, `admin_add_user_group`).

## Tests

- Local (no infra, `--noconftest -o addopts=''` — these tests need no PG): `pytest services/tests/test_embed_sso.py services/tests/test_embed_session_exchange.py services/tests/test_embed_session_route.py services/tests/test_auth_keycloak_errors.py services/tests/test_auth_login_throttle.py services/tests/test_auth_bff_login_guard.py services/tests/test_config_owner_split_4p.py` ⇒ **311 passed** (new: 106).
- **EKS Job NOT run**: `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests -k "embed or auth_keycloak or routes_auth or login …" -n 4` stopped before the build: `ECR get-authorization-token failed (profile agentos-dev) — needs ecr:GetAuthorizationToken` (IAM AccessDenied on the configured AWS profile). Rerun once ECR access is restored; PG-backed suites (`test_admin_users*`, `test_sso_*`) were therefore not run.
- `ruff check` on all changed/new .py: clean. `scripts/lint-guardrails.sh --staged` (temp index, nothing staged in the real index): ALL CLEAN. `scripts/secret-scan.sh --staged`: CLEAN (1 INFO: HS256 fixture string in a test).

## Versions (G3)

- PyJWT: requirement `pyjwt[crypto]>=2.8` (`services/requirements.txt`); latest resolvable **2.15.1** (`pip index versions pyjwt`, 2026-11-28), installed locally 2.15.1, cryptography 50.0.2. APIs used: `PyJWKClient(uri, cache_jwk_set, lifespan, timeout)`, `get_signing_key(kid)`, `fetch_data` (overridden for metrics), `get_unverified_header`, `decode(..., leeway=, options={"require": …})`, `PyJWKClientConnectionError`, `PyJWKSetError` — all current, non-deprecated in 2.15.
- Keycloak 24.0.5 token-exchange V1 form per spec §5.3 (not verifiable here — T-1).

## Deviations from spec / brief (for the orchestrator)

1. **Router registered in `services/api/_v2_bootstrap.py`, not `app.py`**: `app.py` is at exactly 500/500 LOC; `_v2_bootstrap.include_tail_routers` is the established home for that reason (same comment on `routes_guard`, `routes_kb_conflict_reconcile`, `routes_feedback`).
2. **New file `services/runtime/keycloak_admin_idp.py`** (mixin): `keycloak_client.py` was 499/500 LOC; the three admin methods live in a mixin that `KeycloakAdminClient` inherits (same `_request` transport) — callers still use `client.get_federated_identities(...)` / `client.link_federated_identity(...)` as the spec names. Added exact-username lookup `find_users_by_username` (`?username=&exact=true`) because `find_enabled_user` filters disabled users (spec needs "disabled ⇒ 403") and its substring `search` can miss the exact user past `max=200`.
3. **`config_integrations.py` holds one raw getter** (`get_embed_sso_env`); parsing/validation lives in `embed_sso.load_embed_config` (the file had 9 lines left). `config_infra.py` got the mandatory 1-line re-export.
4. **`services/tests/_embed_sso_keys.py`**: shared test helper (pattern `_isolated_app.py`).
5. **New 503 code `sso_unreachable`** when the FRT Identity JWKS endpoint cannot be fetched — not in the spec's list; mapping it to `invalid_sso_token` would tell the app the user's token is bad (it would ask for a new one and loop), and `embed_misconfigured` / `keycloak unreachable` name the wrong cause. FE can treat it like any 503.
6. **Error envelope** `{"detail": {"error": …}}` instead of the spec's bare `{"error": …}` (decision 1).
7. **Spec §8 "đối chiếu `infra/keycloak/idp-prod/*.idp.json`"**: those files do not exist in the repo (checked `find infra -name '*.idp.json'` ⇒ none). Test pins the `/chains/<tenant>` shape + the alias→group pairs of the CI values instead (`test_tenant_groups_match_the_platform_chain_groups`). Real mapper cross-check belongs to T-1/T-6.
8. `keycloak_token_exchange(subject_token, idp_alias, *, client_id, client_secret)` — client credentials passed in (keeps `auth_keycloak` free of the embed config import), spec named only 2 args.
9. `contracts/openapi/agentos-core.yaml` not updated — `make contracts-check` regenerates from it and does not compare against app routes; `scripts/error_contract_inventory.py --check-baseline` only guards UI risks. No gate requires it.

## Open for Stage 2

- Rerun the EKS pytest Job when ECR auth works; compare red list vs clean `ci` baseline.
- Deploy api; `curl` via ingress CI with a garbage token ⇒ 401 `{"detail":{"error":"invalid_sso_token"}}` (T-4 gate) — with config blank expect 503 `embed_misconfigured` until T-6 sets the env.
- T-1: record Keycloak's real error for "existing unlinked user" in the spec.
