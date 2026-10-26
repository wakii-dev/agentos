# cowork-sheet-row-enrich — Stage 1 · F1 done (H9 server + H1 server half)

> Spec `docs/specs/cowork-sheet-row-enrich.html` · orchestrator `docs/_handoff/cowork-sheet-row-enrich.md`.
> 2026-10-25 · branch `feat/datnm11/cowork-social-engagement-automation` · no commit / push / stash.
> Harness components: **Governance** (per-person site consent → signed pack) · **Security** (deny-by-default origin) · **Context** (job origin grounded in the substituted steps).

## 1. Files changed

| File | Change |
|---|---|
| `services/runtime/devices/site_grants.py` | **new** — store for `device_site_grants`: `normalise_origin`, `grant` (idempotent, `created` flag, ON CONFLICT on the partial unique index), `revoke` (soft, `changed` flag, owner-scoped), `list_active`, `read_origins_for`; `SiteGrantError(reason ∈ invalid/not_found/conflict)`; `MAX_ACTIVE_GRANTS = 100`. |
| `services/api/routes_device_site_grants.py` | **new** — `GET/POST /devices/site-grants`, `DELETE /devices/site-grants/{grant_id}` (`devices.link`, own grants only, audit `device.site_grant.granted` / `.revoked`, re-sign after a real change). |
| `services/runtime/devices/enrolment.py` | + `read_grant_origins(store, conn, *, tenant_id, user_sub)` (owner's live grants minus `tenant_origins`) · + `republish_owner_packs(store, conn, *, tenant_id, user_sub) -> {device_id: policy_version}` (same publisher/scope/inputs as the folder-grant route, `grants=None` ⇒ folders carried forward). |
| `services/runtime/devices/replay_payload.py` | + `CAPTURE_PAGE_ACTION`, `ARTIFACT_ACTIONS = {download, capture_page}`, `NAVIGATE_ACTION`; + `job_origin(...)` + `_as_opened(...)`; `replay_web_material` computes `origin` AFTER `apply_binds` + `_substituted` (and `${X}` resolved against `dynamic_params` for the check only); `download_target` now triggers on any `ARTIFACT_ACTIONS` step. Steps / dynamic_params / everything else in the payload unchanged. |
| `services/runtime/devices/step_noise.py` | `after_last_download` + `_STATE_CHANGING` use `replay_payload.ARTIFACT_ACTIONS` (a `capture_page` is terminal like a download; typing → capture → clearing is not noise). |
| **deviation** `services/api/routes_devices.py` (+3 lines) | router mounted here, NOT in `app.py` — see §6. |
| `services/tests/test_device_site_grants.py` | **new** — 31 tests. |
| `services/tests/test_replay_payload_origin.py` | **new** — 14 tests. |

## 2. API contract (new — orchestrator: add to `contracts/openapi/agentos-core.yaml`, tag `devices`; I did not touch contracts)

No `/api` prefix; static path sorted ahead of `/devices/{device_id}` by `sort_routes_static_first`. Errors = the `/devices` `{"detail": "<vi>"}` envelope via `STATUS_BY_REASON`.

```
GET /devices/site-grants                    → 200 {"items": [SiteGrant]}            (live only, oldest first)
POST /devices/site-grants {"origin": str}   → 201 (new) | 200 (already live)       extra fields ⇒ 422
     body: {"grant": SiteGrant, "created": bool, "policy_versions": {device_id: int}, "applies_on_reconnect": true}
     400 bad origin · 409 > MAX_ACTIVE_GRANTS (100) live grants
DELETE /devices/site-grants/{grant_id}      → 200 {"grant": SiteGrant, "changed": bool, "policy_versions": {...}, "applies_on_reconnect": true}
     404 unknown / someone else's / malformed id; revoking twice = 200 changed:false
SiteGrant = {"grant_id": "dsg_<16hex>", "origin": "scheme://host[:port]", "scope": "read",
             "granted_at": ts, "revoked_at": ts|null}
```
- `policy_versions` = every active machine of the caller re-signed (empty when nothing changed: idempotent grant / second revoke ⇒ no re-sign, no audit row).
- Audit payload (ids/origins only): granted `{grant_id, origin, scope, policy_versions}`; revoked `{grant_id, origin, policy_versions}`; actor `user:<username>`.
- Origin normalisation (the ONE spelling in the DB + pack): strip, http/https only, host lower-cased + IDNA (`bücher` → `xn--bcher-kva`), trailing `.` dropped, default port dropped (`:443`/`:80`), IPv6 bracketed; trailing `/` accepted; any path / query / fragment / user-info / whitespace / bad port ⇒ 400. This is the browser origin serialisation — **F2: compare the host-side navigate origin in the same form** (lowercase, default port omitted).

## 3. Policy pack — read origins (NOT DONE: needs files outside my list)

**Finding:** the pack cannot express "read-only origin" today. `PolicyPackAllowlist` is `additionalProperties: false` and the host deserialises the pack into the generated closed type (`policy.rs::verify_pack` → `serde_json::from_value::<PolicyPack>`): an unknown field ⇒ `policy_invalid` ⇒ **every job on that machine denied**. And `allowlist.origins` is honoured for every effect, so merging grants into it would let a write job act on a site the person only agreed to read (test `test_read_grants_never_widen_the_general_allowlist` pins that they are NOT merged). So the server currently re-signs packs on grant/revoke but the grant origins are **not yet in the pack**.

### 3.1 Exact change — orchestrator (schema + regen + `policy_pack.py`), then 2 lines in my `enrolment.py`

1. `contracts/schemas/policy-pack.schema.json` → `$defs.PolicyPackAllowlist.properties`, additive, **not** in `required`:
```json
"read_origins": {
  "type": "array",
  "description": "Exact web origins the machine's owner granted for READ jobs only (device_site_grants, spec cowork-sheet-row-enrich H9). For a job whose web effect is not `read` only `origins` counts. Same form as `origins`; absent means none.",
  "items": { "type": "string", "pattern": "^https?://[^/\\s]+$" }
}
```
   then `make contracts-gen` (Rust `PolicyPackAllowlist` gains the field; F2 must confirm the generated type treats it as optional/default-empty so old packs still parse).
2. `services/runtime/devices/policy_pack.py`:
   - `build_pack(..., read_origins: list[str] | None = None)`; in `allowlist`: `ro = sorted({o for o in (read_origins or []) if isinstance(o, str)} - set(final_origins))`; emit `"read_origins": ro` **only when `may_browse and ro`** (omitted when empty ⇒ packs of people with no grants are byte-identical to today ⇒ an un-upgraded host keeps working for them).
   - `publish(..., read_origins: list[str] | None = None)`: `None` ⇒ **carry forward** `previous["allowlist"]["read_origins"]` from `scope_pack(...)` exactly like `grants` (so `PATCH /devices/{id}` capabilities and `PUT /devices/{id}/grants` — which do not know about site grants — never drop them); `[]` ⇒ clear.
3. Then in `services/runtime/devices/enrolment.py` (mine, 2 call sites): `enrol_with_pairing` → `policy_module.publish(..., read_origins=read_grant_origins(store, connection, tenant_id=tenant_id, user_sub=user_sub))`; `republish_owner_packs` → compute `read = read_grant_origins(...)` once and pass `read_origins=read` (must be an explicit list, never None, so a revoke clears).
4. Test to add then (in `test_device_site_grants.py`): after `POST` the pack has `allowlist.read_origins == [SITE]`, `SITE ∉ allowlist.origins`, `verify_pack` true; after `DELETE`, `read_origins` absent; a `PATCH /devices/{id}` capabilities republish keeps `read_origins`; a catalog origin never appears in `read_origins`.

### 3.2 What the host must enforce (F2)
- **Every** `navigate` URL of a `replay_web` / `replay_test` job, resolved with `dynamic_params` exactly like the extension's `resolveValue` (`${X}`; `{{runtime.X}}` arrive already substituted), must (a) be http(s), (b) have origin == `payload.origin`, (c) be allowed: `origin ∈ allowlist.origins`, or `origin ∈ allowlist.read_origins` **and the job's web effect is read**. Else `allowlist_miss` (or `Decision::Ask` → "Cho phép đọc <origin>?" → `POST /devices/site-grants {origin}` → pack arrives on next `hello`, `applies_on_reconnect`).
- **Pitfall:** `JobRequest::effect()` is `Write` whenever `writes` is non-empty, and `jobs.rs:177` pushes `download_dir` into `writes` — so a `navigate ${url}` + `capture_page` read job is `Write` to the enforcer and `read_origins` would never apply. The read-ness for the allowlist must be the **web** effect of the steps (H2 rule on the steps the host is about to run: no `input|select|click`, no `submits`, every action ∈ {navigate, wait, hover, read_text, download, capture_page}), while the `download_dir` write keeps going through grants + `write_effects`. The server does not send the recording effect in the payload (`edge_dispatch` pops it).

## 4. `replay_payload` origin rules (as implemented)
- origin = `target_url` origin (after `${X}` resolution) if web, else first `navigate` origin, else first step URL origin (unchanged precedence).
- a `navigate` whose resolved URL is non-empty and not http(s) ⇒ `recording_invalid` (new: previously ignored when `target_url` existed).
- any `navigate` on another origin ⇒ `ReplayPayloadError("origin_mismatch", "Bước N của bản ghi … mở trang X — khác trang Y của việc này. …", detail=<stray origin>)`. `edge_dispatch` turns it into the usual non-retryable `EdgeRecordingUnusable` (row error under map `collect`); `replay_test.create` maps a non-`param_*` reason to `recording_invalid` (unchanged mapping — orchestrator may want `origin_mismatch` surfaced as is there; not in my list).
- ~~Behaviour change: multi-origin recordings refused~~ — superseded by §7 (only parametric replayed navigates are checked; taught SSO hops keep working).
- `capture_page` ⇒ `download_target` (`download_dir` + pinned `device_id`, or `download_grant_missing` / `download_write_capability_missing`), same as `download`.

## 5. Exit gate — real output
```
$ source tmp/test-env.sh && .venv/bin/python -m pytest services/tests/<file>.py -q -n 0   (per file; the 5433 port-forward dropped
  several times mid-run → psycopg "Connection refused" in fixture setup/sessionfinish; those files were rerun unchanged)
test_device_site_grants                31 passed
test_replay_payload_origin             14 passed
test_replay_payload_download_dir       17 passed
test_teach_rec_replay                  18 passed
test_edge_dispatch_device_step         11 passed
test_device_write_approvals            37 passed
test_device_write_approvals_classified 17 passed
test_device_action_step                25 passed
test_teach_rec_pb_clock                14 passed
test_teach_rec_pe_review               16 passed
test_de_enrolment                      27 passed
test_de_grants                         26 passed
test_de_devices_api                    25 passed
test_de_gateway_contract               30 passed
test_teach_rec_steplist                17 passed
test_teach_rec_steplist_api            10 passed
test_api_route_prefixes                 2 passed
total 337 passed, 0 failed
```
- Red-when-removed (done): `if stray is not None:` → `if False and …` ⇒ `test_two_navigates_on_different_sites_are_an_origin_mismatch` + `test_a_row_link_on_another_site_than_the_taught_page_is_refused` FAILED (2 failed); restored.
- `ruff check` on all 8 touched files → `All checks passed!` · `scripts/secret-scan.sh <files>` → `BLOCK=0 WARN=0 INFO=0 CLEAN`.
- Sizes: site_grants 209 · replay_payload 490 (≤500) · enrolment 284 · step_noise 124 · routes_device_site_grants 139 · routes_devices 378 (≤400) · tests 259 / 188.

## 6. Deviations
- **Router mounted in `routes_devices.py`, not `app.py`.** `app.py` is exactly 500 LOC (budget 500, not in the size baseline) — any include line BLOCKs the pre-commit size gate. Every `/devices/*` sub-router (grants, recordings, write-confirmations, test-replays, probes) is mounted in `routes_devices.py` so `_app_bootstrap` wires one `/devices` router; mine follows that canonical seam (+1 import, +2 lines). No Stage-1 agent lists `routes_devices.py`. `app.py` untouched.
- Deliverable 3 (pack carries read grants) is **partial by constraint**: grant store, `read_grant_origins`, re-sign on change are done; the pack field needs §3.1 (schema/regen/`policy_pack.py`, outside my list).
- Not done (outside list): OpenAPI entries (§2), `replay_test` reason mapping for `origin_mismatch` (§4).

## 7. Origin rule refinement (coordinator follow-up, 2026-10-25)

Goal: do not regress taught multi-origin / SSO recordings. `replay_payload.job_origin(recorded, final, *, target_url, recording_id, params)` now:
1. considers only **replayed** navigates — the steps after the first `__login_phase_end` (`LOGIN_PHASE_END_ACTION`, same as the extension's `steps.ts::replayStartIndex`; no marker ⇒ all);
2. a replayed navigate whose URL a **parameter** decided (`_parametric`: recorded URL contains `{{runtime.…}}` / `${…}`, or a typed `bind` replaced the field) must, after substitution (`${X}` resolved against `dynamic_params` for the check only), be http(s) (else `recording_invalid`) and have the job origin (else `origin_mismatch`, `detail` = stray origin);
3. a replayed navigate with a **fixed** recorded URL keeps today's behaviour: never refused here (cross-origin SSO hop, even `about:blank`);
4. job origin = `target_url` origin if it is a web URL, else the first replayed navigate's substituted origin, else the first step URL's origin; none ⇒ `recording_invalid` (unchanged).
`replay_web_material` passes the stored steps (`recorded`, before `apply_binds`) and the substituted ones (`final`, index-aligned). `replay_payload.py` = 499 LOC (comments tightened to stay ≤ 500).

**F2 consequence (host):** the host's "check every navigate URL" must still treat fixed cross-origin navigates per the allowlist (`allowlist_miss` if not listed) — the server no longer refuses them; it only guarantees that parameter-driven navigates stay on `payload.origin`.

Tests (`test_replay_payload_origin.py`, now 16): `test_a_fixed_cross_origin_navigate_after_the_marker_is_allowed` (SSO hop + `about:blank` after the marker ⇒ origin = first replayed navigate) · `test_a_parametric_navigate_to_another_host_is_an_origin_mismatch` · `test_navigates_before_the_marker_are_ignored` (a parametric pre-marker navigate neither names nor breaks the origin) · kept `test_a_row_link_on_another_site_than_the_taught_page_is_refused`; removed the old "two fixed navigates on different sites ⇒ mismatch" test (contradicts rule 3).

Red-when-removed (mutations, each restored):
```
mismatch check removed (if False and stray …)     → 2 failed: parametric_navigate_to_another_host, row_link_on_another_site
check widened to fixed URLs (parametric = True)   → 1 failed: fixed_cross_origin_navigate_after_the_marker_is_allowed
marker ignored (start = 0)                        → 2 failed: fixed_cross_origin…, navigates_before_the_marker_are_ignored
```
Exit gate (local PG 127.0.0.1:5435 via `source tmp/test-env.sh`, one run, `-n 0`, same 17 files as §5):
```
$ .venv/bin/python -m pytest services/tests/test_device_site_grants.py services/tests/test_replay_payload_origin.py \
    services/tests/test_replay_payload_download_dir.py services/tests/test_teach_rec_replay.py \
    services/tests/test_edge_dispatch_device_step.py services/tests/test_device_write_approvals.py \
    services/tests/test_device_write_approvals_classified.py services/tests/test_device_action_step.py \
    services/tests/test_teach_rec_pb_clock.py services/tests/test_teach_rec_pe_review.py \
    services/tests/test_de_enrolment.py services/tests/test_de_grants.py services/tests/test_de_devices_api.py \
    services/tests/test_de_gateway_contract.py services/tests/test_teach_rec_steplist.py \
    services/tests/test_teach_rec_steplist_api.py services/tests/test_api_route_prefixes.py -q -n 0
339 passed, 1 warning in 54.98s
$ .venv/bin/ruff check <8 touched files>   → All checks passed!
```
