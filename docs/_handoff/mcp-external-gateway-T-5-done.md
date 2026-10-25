# mcp-external-gateway — T-5 done (EA-adapter, Stage A)

> Owner KhoiPD@fpt.com · 2026-10-25 · branch `feat/mcp-external-gateway` · **not committed** · no kind used.
> Reconciled with T-4 (`vendor-profile.schema.json` + `vendor_profiles.validate_profile`) and T-1 (`docs/integrations/external-vendors/*.md`) after both landed.

## Harness location (§13.1)
- Components:
  - **Tool**: one generic adapter; a vendor is data (a profile and a catalog).
  - **Security**: host allow-list, egress proxy, token per call, token never logged.
  - **Orchestration**: rate limit, retry for reads only, idempotency.
  - **Validation**: profile ⇄ catalog checks at start-up; SDK schema validation.
- Template: `servers/jira-confluence` (layout, `egress.py` rules, `credentials.py` header pattern, Dockerfile, `tests/conftest.py`) and `tools/mcp_mock --server all` (`/<key>/mcp` routing).
- Canonical paths reused:
  - `agentos_mcp_sdk.server.build_app` (MCP, bearer, validation, error shape, metrics);
  - `agentos_mcp_sdk.upstream.Upstream`: the one HTTP door. It existed, but had **no host allow-list**, so the allow-list was added as its `transport`; I did not write a second client;
  - `contract.ERROR_CODES`;
  - `mcp_wire.IDEMPOTENCY_META_KEY`.

## Files (all new)
- `connectors/agentos-mcps-template/servers/vendor-rest/`:
  - modules: `server.py`, `vr_profile.py`, `vr_mapping.py`, `vr_auth.py`, `vr_egress.py`, `vr_engine.py` (395 LOC), `vr_registry.py`, `vr_asgi.py`, `vr_relay.py`;
  - build: `Dockerfile`, `requirements.txt`, `requirements-dev.txt`;
  - tests: `tests/{conftest.py, fake_vendor.py, test_server_live.py}`.
- `services/runtime/workforce_seed/vendor_profiles/{meta-pages, meta-instagram, meta-whatsapp, tiktok-shop, tiktok-ads, zalo-oa}.json`, plus `synthetic/acme-social.json`.
- `tools/mcp_mock/fixtures/{meta-pages, meta-instagram, meta-whatsapp, tiktok-shop, tiktok-ads, zalo-oa, acme-social}.json`.
- `services/tests/test_ext_t5_{vendor_data, adapter_engine, token_never_logged, write_never_retried}.py`.
- Spec: T-5 row set to ✅, plus Autonomous Decision **AD-T5-1**.
- T-5 lists no `infra/docker` entry. The image follows the jira-confluence pattern: a Dockerfile in the server dir, built from the agentos-mcps root. `docker build` passes, including its import gate.

## Contracts / shapes
- **Adapter CLI:**
  - required: `--profiles-dir` (the ACTIVE profiles, rendered), `--catalog-dir` (`<key>.json` = the fixture shape), `--environment ci|uat|prod`, `--allowed-hosts`;
  - optional: `--egress-proxy` (required as soon as one base URL is outside the cluster), `--app-credentials-dir <key>/{app_key,app_secret}` (Secret, signing only), `--base-url key=url`, `--server`.
  - It never reads env.
- **Routes:** `/<server_key>/mcp`, `/healthz`, plus the per-server SDK `/healthz` and `/metrics` under `/<key>/`.
- **Headers the hub must send** (per call):
  - `Authorization: Bearer <gateway→adapter token>` (SDK requires a bearer);
  - `X-Vendor-Token` (`auth.token_header`), `X-Vendor-Account` (`auth.account_header`, when the profile has one), `X-AgentOS-Tenant`;
  - for writes, the platform key in `params._meta["io.agentos/idempotency-key"]`. `vr_asgi` copies it into `x-agentos-idempotency-key` and drops any client copy.
- **Profile fields the adapter reads:**
  - `kind`, `base_url_by_env` | `mcp_url_by_env`, `vars`;
  - `auth.{scheme, token_header, account_header, header_name, token_placement, signing}`;
  - `rate_limit.{requests_per_s, burst, retry_after_header, max_retries, max_wait_s, quota_error_codes}`;
  - `errors.{code_path, success_codes, map→SDK codes}`, `timeout_s`;
  - `tools.<name>.{method, path, query, body, returns, audience, egress_classes, idempotency, idempotency_header, untrusted_content, requires_consent}`.
- **Mapping language** (closed): `"$.a.b[0]"`, `{"$const"}`, `{"$json"}`, `{"$each","map"}`; `$.account_ref` = the account header.
- **Fixture extension:** a per-tool `vendor_http: {mode: {status, headers, json}}` holds canned VENDOR answers. The platform mock ignores it (`validate_fixture` stays green); `fake_vendor.py` serves it. Each fixture also carries `"zone": "external"` and `credential_headers: ["X-Vendor-Token"]`.
- **Errors:** SDK codes only. A write with an unknown outcome returns `conflict` (non-retryable). The vendor body never appears in a message.
- **New metrics:**
  - `agentos_mcp_external_adapter_{egress_refused, retries, idempotent_replays, vendor_errors, write_outcome_unknown}_total`;
  - plus the SDK's `agentos_mcp_upstream_*` / `agentos_mcp_tool_*`.

## Tests (run for real)
- `services/tests/test_ext_t5_*.py` on PG :5434 with `-n 0`: **139 passed**. They cover:
  - profile ⇄ catalog;
  - **mock ≡ adapter** for every tool and mode;
  - no vendor name in the code;
  - `acme-social` running with zero lines of code;
  - all 7 profiles passing `validate_profile` and loading through `seed_profiles`;
  - token placement for 5 styles;
  - HMAC verified on the bytes the vendor received;
  - egress refusals: allow-list, private/metadata/IPv4-mapped addresses, credentials in URL, proxy required, per-request recheck;
  - 302 to `10.96.0.1` not followed;
  - 429 with Retry-After, quota codes, cap;
  - expired-token mapping;
  - idempotency, including 5 concurrent calls (1 send);
  - meta → header;
  - `vendor_mcp` relay;
  - token absent from logs, errors, outputs and `/metrics`;
  - writes never retried.
- `servers/vendor-rest/tests` in a connector venv (mcp 2.3.0): **11 passed**. **`mcp_conformance --strict --probe-writes` is clean for all 7 servers** (spec exit gate). The suite also checks the idempotency key from `_meta` end to end, 401 without a gateway bearer, and no vendor call without the token.
- Red on revert: 8 of 8 mutations went red:
  - httpx2 logger level;
  - write retry on 429;
  - key burn;
  - unknown-outcome check;
  - meta→header;
  - transport allow-list;
  - `token_placement` read;
  - idempotency replay.
- Regression: `test_mcp_mock_contract`, `test_mcp_conformance_checker`, `test_mcp_mock_credentials`, `test_mcp_mock_records` and `test_ext_t4_vendor_profiles` are green. **2 reds caused by the 7 new fixtures**, in a file outside my list; see integration request 1.
- Gates on my files: ruff clean; `secret-scan.sh` CLEAN; `legacy_name_gate.py` 0. `grep -Ei "facebook|tiktok|zalo|instagram|whatsapp|acme" servers/vendor-rest/*.py` = 0 lines.

## Versions verified (2026-10-25)
| Package | Version | Checked with |
|---|---|---|
| mcp | 2.3.0 | `pip index versions`, latest; Context7 `/modelcontextprotocol/python-sdk/v2.3.0` (multi-server mount needs host lifespans → `vr_asgi.run_lifespans`) |
| httpx2 | 2.16.0 | latest; pinned. The services venv has 2.13.1; both encode JSON identically (checked) |
| jsonschema | 4.26.0 | `pip index versions` |
| uvicorn | 0.54.0 | `pip index versions` |
| prometheus-client | 0.26.0 | `pip index versions` |
| pytest | 9.1.1 | — |

## Decisions
See AD-T5-1 in the spec. Key points:
- tool contract = fixture, calling = profile;
- `token_placement` is data;
- a **write is never auto-retried**, and an unknown outcome burns the key;
- reads retry on 429 only, within the cap;
- `acme-social` lives under `synthetic/`;
- tool names follow T-1 (`list_orders`, `send_cs_message`, `list_templates`, `send_text`, `send_template`, `get_follower`, `get_report`, IG `list_comments`).
- ci points at the in-zone mock for `zalo-oa` and `tiktok-ads` (T-1 AD): `http://vendor-mock.agentos-external.svc.cluster.local:8000/<key>`.

## Integration requests
1. **Orchestrator / T-9 — two reds in `services/tests/test_mcp_mock_catalog.py`.** `test_every_fixture_tool_is_in_the_catalog` and `test_the_gateway_registers_every_mock_server` iterate over every fixture. External vendors belong neither in the factory catalog nor on the internal gateway. Proposed fix: filter `zone == "external"`. A patched copy ran green.
   ```diff
   +def _internal_keys() -> tuple[str, ...]:
   +    return tuple(k for k in mcp_mock.server_keys()
   +                 if mcp_mock.load_fixture(k).get("zone", "internal") == "internal")
   -    served = {(k, n) for k in mcp_mock.server_keys() for n in _served(k)}
   +    served = {(k, n) for k in _internal_keys() for n in _served(k)}
   -    assert {s[0] for s in CATALOG.SERVERS} == set(mcp_mock.server_keys())
   +    assert {s[0] for s in CATALOG.SERVERS} == set(_internal_keys())
   -    for key in mcp_mock.server_keys():          # test_the_gateway_registers_every_mock_server
   +    for key in _internal_keys():
   ```
2. **T-4 — schema:** add `auth.token_placement` = `{"in": enum[header, query], "name": ^[A-Za-z0-9_-]{1,64}$, "prefix": string ≤32}`, `additionalProperties: false`. Until then:
   - profiles keep the field;
   - the tests validate and seed the documents with that field stripped (`PENDING_SCHEMA_FIELDS`). The strip is lossless: a test proves the derived placement equals the declared one;
   - a canary test goes red when the schema gains the field, which is the signal to delete the shim. **The real seed (`seed_profiles` on the dir) refuses the files until then.**
   Also: the schema has no per-tool governance for `vendor_mcp`. The adapter is fail-closed (every write = public); a `tools`-governance-only shape is needed before a vendor MCP is plugged in.
3. **T-3 (chart):**
   - **adapter `args`:**
     - the ConfigMap holds the profiles (active rows, `vendor_profiles.active_profiles`) and the catalogs (the fixture files);
     - `--allowed-hosts` = `render_gateway_values()["egress_allow_list"]` + in-zone mock hosts;
     - `--egress-proxy` = the T-2 proxy;
     - the Secret `<key>/app_key|app_secret` (tiktok-shop) is mounted at `--app-credentials-dir`;
   - **gateway → adapter:** the gateway must send a bearer (static `backendAuth.key`), because the SDK returns 401 without one. It must also forward `X-Vendor-Token`, `X-Vendor-Account` and `X-AgentOS-Tenant`.
   - **image:** `docker build -f servers/vendor-rest/Dockerfile .` from the agentos-mcps root.
4. **T-12 / T-3 — in-zone vendor mock:** serve `fake_vendor.FakeVendor` data (profile + `vendor_http`) over HTTP at `vendor-mock.agentos-external.svc.cluster.local:8000/<key>`, for the ci base URLs of zalo-oa and tiktok-ads and for acme-social's OAuth host.
5. **T-8:**
   - The hidden tools `oauth_exchange_code` / `oauth_refresh` / `oauth_revoke` (§Design adapter contract) are **not** in T-5. They belong in this adapter, so assign an owner. Per-vendor token endpoints are listed in the T-1 handoff.
   - TikTok Shop `shop_cipher` (from `GET /authorization/202309/shops`) must be stored as `mcp_credentials.account_ref` at connect time; the adapter reads it from `X-Vendor-Account`.
6. **T-10 (hub):**
   - `mcp_servers.credential_headers` for zone-external servers = `{"X-Vendor-Token": …}` (+ account header);
   - always send the idempotency key on writes;
   - SDK error-code mapping: a write `conflict` means "outcome unknown". Do not retry it; show the message.
7. **T-11:**
   - The adapter already has a per-profile token bucket, 429/Retry-After for reads, and idempotency.
   - Not done:
     - a per-tool-class bucket (TikTok Shop write 1/3 vs read 5);
     - WhatsApp per-recipient pacing (6 s);
     - Meta `X-Business-Use-Case-Usage` retry hint.
   - Each is recorded in the profile's `_unverified`.
8. **SDK (agentos-mcps owner):**
   - lift the host allow-list (`vr_egress` / `jira-confluence/egress.py`, same rules duplicated) into `agentos_mcp_sdk`;
   - expose `params._meta` to handlers (this removes the `vr_asgi` body peek);
   - `build_app` does not publish `_meta` delegation levels.
9. **Out of phase 1 (T-1 tools not built):**
   - IG `publish_media` (2 calls → needs `steps[]`);
   - `hide_comment` (param unverified);
   - Messenger / IG `send_message`;
   - WhatsApp `mark_read`;
   - Shop `get_product`, `update_inventory`, `list_conversations`;
   - Ads `list_advertisers`, `update_campaign_budget`;
   - Zalo ZNS template / quota / recent chats.
   Each is one profile entry plus one fixture tool, with no code.
