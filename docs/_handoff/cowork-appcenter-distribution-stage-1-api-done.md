# cowork-appcenter-distribution — Stage 1 (api, T-1) done

> Spec `docs/specs/cowork-appcenter-distribution.html` R-4, R-5 · Issue #2747 · not committed.
> Status: **code + tests written, EKS pytest NOT run** (ECR access denied, see "Unverified").

## Files changed

| File | Change |
|---|---|
| `services/api/_cowork_appcenter.py` (new, 390 LOC) | App Center client: config resolution, GET via `http_gateway.fetch`, retry + jitter, shape check, 60 s cache, semver/code compare, popup rule, link allowlist, metrics |
| `services/api/routes_cowork_releases.py` (new, 88 LOC) | the two routes, `devices.link`, error envelope |
| `services/api/cowork_appcenter_config.py` (+41, now 437) | 4 env accessors (see Config) |
| `services/api/_app_bootstrap.py` (+3) | `include_router(routes_cowork_releases.router)` next to `routes_devices` |
| `services/tests/test_cowork_releases.py` (new, 482 LOC) | 33 test functions = 79 cases |
| `docs/specs/cowork-appcenter-distribution.html` | §Tasks T-1 status cell only |

**Deviation from the allowed file list (size budgets, G5):** `services/api/app.py` is at 500 LOC
and `services/api/config_integrations.py` at 499, so one more line breaks the 500 gate (and
`test_config_owner_split_4p` pins both at 500). The router is mounted in `_app_bootstrap.include_v3_routers`,
where `routes_devices` is already mounted. The config lives in `cowork_appcenter_config.py`, which is on the
env allowlist. The orchestrator should record this in §Design.

## Contract (as built)

```
GET /cowork/releases/latest?platform=macos|windows|ios|android[&current_version=X.Y.Z][&current_code=N]
  auth: require_permission("devices.link")   (no token 401 · denied 403 PERMISSION_DENIED problem)
  200 {"platform":"macos","version_id":"3a25aaaa-bbbb-cccc-dddd-eeeeeeeeeeee","version":"1.0.3",
       "version_code":9,"release_notes":"Sửa lỗi","is_force":false,"show_popup":true,
       "update_available":true}
  200 {"platform":"windows","version_id":null,"version":null,"version_code":null,
       "release_notes":null,"is_force":false,"show_popup":false,"update_available":false}
  Cache-Control: private, max-age=0
GET /cowork/releases/{version_id}/download-link?platform=…
  200 {"url":"https://<allowlisted host>/…"}   iOS: "itms-services://?action=download-manifest&url=https://<allowlisted host>/…"
  Cache-Control: no-store  (also on every error of both routes)
Errors: {"detail":{"code":"<code>","message":"<vi text>"}}
  400 cowork_release_bad_platform · 400 cowork_release_bad_version_id (NEW, version_id not a UUID; checked before any call-out)
  503 cowork_release_not_configured (URL/APP_ID/OsId of the platform missing, OS_IDS JSON malformed, or DOWNLOAD_HOSTS empty for the link)
  502 cowork_release_source_failed (unreachable, 4xx/5xx, non-JSON, wrong shape, non-semver versionName when a semver compare is needed)
  502 cowork_release_link_rejected
  422 (FastAPI) current_version not MAJOR.MINOR.PATCH, current_code not an int in [0, 2^31-1]
```

- `update_available`: `current_code` given ⇒ `version_code > current_code`; else `current_version` ⇒
  numeric semver compare; neither, or no version published ⇒ `false`.
- `show_popup = !isLatest && isShowPopup`; `is_force = isForce`.
- App Center call: `GET {URL}/api/v1/version/latest?VersionName=<current_version|0.0.0>&VersionCode=<current_code|0>&AppId&OsId`,
  then `GET {URL}/api/v1/link/dowload/{id}` reading `url`. No auth header. Policy `redirect="reject"`,
  `allowed_hosts = trusted_hosts = {App Center host}`, timeout 5 s, 3 attempts (transport faults + 5xx only),
  backoff `jittered_delay` (0.3 s, ×2), body cap 256 KiB.
- "No version yet" = 200 with empty body / `null` / `id` null or empty. A 404 is a 502, so a wrong base path does not pass for "no version".
- Link allowlist: `https`, host in the list, no userinfo, port 443 or none. iOS only: `itms-services` with `action=download-manifest` and exactly one `url=` that passes the https check.

**AD (cache key):** the cache is keyed by `(AppId, OsId, VersionName sent, VersionCode sent)`, not
only `(AppId, OsId)`. App Center computes `isLatest` from the values sent, so a cache per
`(AppId, OsId)` would give client B the `show_popup` computed for client A, which is silently wrong.
Clients on the same build still share one entry. TTL 60 s, at most 256 entries, failures not cached,
links never cached. Test: `test_cache_does_not_serve_one_clients_is_latest_to_another`.

## Config (env, no defaults)

`AGENTOS_COWORK_APPCENTER_URL` · `AGENTOS_COWORK_APPCENTER_APP_ID` ·
`AGENTOS_COWORK_APPCENTER_OS_IDS` (JSON `{"macos","windows","ios","android"}`; malformed ⇒
`get_cowork_appcenter_os_ids()` raises `ValueError`, endpoint 503 + error log) ·
`AGENTOS_COWORK_DOWNLOAD_HOSTS` (comma list, lowercased). Accessors are in `services/api/cowork_appcenter_config.py`:
`get_cowork_appcenter_url`, `get_cowork_appcenter_app_id`, `get_cowork_appcenter_os_ids`, `get_cowork_download_hosts`.
T-5 must set them in the helm overlays and add egress (not done here).

## Metrics

- `agentos_cowork_appcenter_requests_total{endpoint="latest|link", outcome="ok|http_error|unreachable|bad_shape|rejected"}`: exactly one outcome per call.
- `agentos_cowork_appcenter_request_seconds{endpoint}` histogram, covering all attempts.
- The link is never a label and never logged. A rejection logs only the platform and version_id.

## Verification

| Check | Result |
|---|---|
| `ruff check` on the 5 py files | All checks passed |
| `bash scripts/lint-guardrails.sh --staged` | PASSED WITH WARNINGS. All 5 warnings are older `except Exception` lines in `_app_bootstrap.py` (65/81/90/108/158). None are in the new code. |
| `scripts/secret-scan.sh --staged` | CLEAN (BLOCK=0 WARN=0) |
| `error_contract_inventory.py --check-baseline` | passed |
| Import `routes_cowork_releases` | 2 GET routes, no `/api` prefix |
| Plain-Python smoke script with stubbed `http_gateway.fetch` (no pytest, no infra) | 503→200 retry, cache hit, update_available and popup, 502 after 3 attempts, link rejected (metric +1), iOS manifest accepted |
| **EKS pytest** `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests -k cowork_releases -n 2` | **NOT RUN.** It stopped before the build at `ECR get-authorization-token failed (profile agentos-dev)`: the AWS user of this machine's profile has no `ecr:GetAuthorizationToken`. |

## Unverified / open

1. **EKS pytest not run (exit gate open).** It needs an AWS profile with ECR access, or the MR pipeline (`be-tests-mr`) after a push. Then rerun the command above and expect 79 passed.
2. The real App Center answer for "no version published yet" (empty body, `null`, a 404, or another form) is not checked. The code treats empty/`null`/id-null as "no version" and 404 as 502. Check this when the network is up (OQ-1, T-9).
3. Whether App Center sends `versionCode` as a number or a string is not checked. Both are accepted.
4. The meaning of `isLatest` relative to the VersionName/VersionCode sent is assumed from the mobile `app_service` rule.
