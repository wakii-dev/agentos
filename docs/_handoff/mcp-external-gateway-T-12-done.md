# mcp-external-gateway — T-12 done (real E2E + security tests on kind) · 2026-10-26

> Owner KhoiPD@fpt.com · Spec `docs/specs/mcp-external-gateway.html` (T-12 row and §Verification).
> Branch `feat/mcp-external-gateway` (worktree `tmp/wt-ext-gw`, from `ba537f5f` which includes origin/ci).
> Kind work ran inside ONE `kind-agentos-lock` window, with `--context kind-agentos` only. Nothing named `*agentops*` was touched.
> No real vendor was called. Every vendor answer came from the in-zone vendor mock, with SAMPLE values only.
> Tracker and spec status rows were NOT edited (the orchestrator owns them).

## Result
- New lane `external`: `scripts/e2e/external_e2e.py`, which drives the Playwright project `external`.
- The lane passes **35/35 checks** (run 3, then again inside `make e2e-local-quick`).
- `make e2e-local-quick` passes **14/14 lanes**: golden2 49/49 · teach_byot 25/25 · device1 48/48 · device2 84/84 · device_recon 26/26 · parity 20/20 · sso 18/18 · mcp_admin 6/6 · mcp_onboarding 50/50 · **factory 14/14** · mcp_credentials 6/6 · capability_review 6/6 · intent_settings 4/4 · **external 35/35**. It took 909 s, with logs in `tmp/e2e-local/20261026-160355-99767/`.
- The lane found 2 real defects. Both are fixed generically, with tests that go red when the fix is reverted. Fix commit `3796a4d5`, lane commit `880708d9`; details below.

## Deploy (in this order)
1. `infra/helm/agentos-api/values-local.yaml` gets `AGENTOS_MCP_EXTERNAL_GATEWAY_URL`. This was the merge-ci integration request.
   - The api only WRITES this URL, as the `base_url` of a zone=external server row in the pack seed.
   - The api has no route to the zone. N-4 proves it.
   - `test_ext_t10_infra_wiring::test_worker_has_the_external_url` used to pin "no URL on the api". It now pins the actual control: the same URL is set, AND the api NetworkPolicy has no `agentos-external` rule.
2. `secret.yaml` was copied from the main checkout with `cp` and never printed. Then `deploy-fast.sh --helm api worker` ran (api rev 46, worker rev 29), followed by `deploy-fast.sh ui-v2 bff`. The `secret.yaml` copies were deleted afterwards.
3. `deploy-fast.sh mcp-external-gateway` ran twice: rev 7 for the chart data, rev 8 for the new mock route.
4. The `mcp-mock:dev` image was rebuilt and `kind load`ed, then the 4 `mcp-mock*` Deployments were restarted, because the fixtures changed.
5. After the fix, `deploy-fast.sh worker` ran. The pod has the fix: checked with `grep` inside the pod.

## Functional evidence (lane run 3; same results inside e2e-local-quick)
Path for every check: worker → external gateway → adapter → in-zone mock. "Delta" means the per-operation request count at the vendor, taken from the new mock route `/__requests`.

| Id | What | Result |
|---|---|---|
| S-1 | Vendor profiles via the admin door (`PUT /admin/vendor-profiles/{key}`) | acme-social (synthetic, zero code) and zalo-oa both `active` |
| S-2 | `POST /admin/mcp/refresh {zone: external}`, run by the worker | `acme-social=external:2` and `zalo-oa=external:3` tools; 4 hidden `vendor-oauth` tools skipped |
| S-3/S-4 | Library pack + worker pack (`fixtures/external/`) | 3 skills published. Workflows are **refused** (`mcp_credential:` …) until the owner connects |
| S-5 (R-6/R-7) | Same pack with the approval step removed | `PackValidationError: ERR_MCP_APPROVAL_REQUIRED` |
| U-1 (R-5/R-13) | **Portal "Kết nối" with Playwright** (project `external`): connect → "Đang dùng" + "Tự làm mới" → "Ngắt kết nối" → "Đã thu hồi" | 4 passed. The response and the page never contain the code or a token |
| U-2 | Vendor side of U-1 | delta `{oauth_token: 1, oauth_revoke: 1}` |
| C-1 | "Kết nối" via the API, both vendors | Authorize page on the mock · callback 303 without a bearer · `complete` → `active` `vendor_oauth`. Accounts: `acme.page.1` and `OA-MOCK-1` (zalo-oa uses callback param `oa_id`). 1 token call each |
| C-2 | Bind to the worker + re-seed | Both workflows published |
| R-1 | Refresh: token expiry set inside the 30-min lead window (simulated clock) + `temporal schedule trigger job:vendor-oauth-refresh` | New expiry, `last_refreshed_at` set, **1** `oauth_token` at the vendor |
| F-1 | Full Temporal DAG: read → approval | delta `{list_mentions: 1}`, 0 writes. Approval payload has `egress_bindings=[{reply_mention, content_hash, external_content: true}]` |
| F-2 | **Approved public write** | Run `succeeded`; delta **`{reply_mention: 1}`**; audit shows `zone=external`, `approved_by=finance.approver`, and the content_hash equals the card's hash |
| F-3 | Identity | Every ledger row runs as the owner, `finance.lead` |
| F-4 | **Approved direct message** (zalo-oa `send_cs_message`) | 0 sends before the approval, **exactly 1** after it |
| T-1 | Disconnect via the API | acme `vendor_revoke=revoked` (1 `oauth_revoke` at the vendor); zalo `unsupported` (the profile has no revoke API) |

## Security evidence (each check asserts the refusal AND a positive control, where one exists)

| Id | Spec row | Command / measure | Result |
|---|---|---|---|
| N-1 | R-2 egress | CONNECT through `agentos-mcp-ext-proxy:3128` from the adapter pod | `example.com:443` → **`HTTP/1.1 404`** (no route = refused); control `graph.facebook.com:443` (allow-listed) → `200` (TCP tunnel only, no request sent); `tcp 1.1.1.1:443` bypassing the proxy → **BLOCKED (timeout)** |
| N-2 | R-3 no way inside | TCP probes from the adapter pod + role-labelled probe pods (`gateway`, `egress-proxy`) | `agentos-mcp-gateway.agentos:80`, Postgres `:5432`, Keycloak `:80`, `agentos-api:8000` and `169.254.169.254:80` are all **BLOCKED**. Control: gateway-role → adapter `:8000` CONNECTED |
| N-3 | R-3 SA token | Pod specs of all 4 zone pods | No `serviceaccount` mount (ABSENT ×4). The k8s API is CONNECTED from the zone: this is **kind exception A10** (AD-T2-2, kindnet does not filter the node IP); the missing token is the compensating control |
| P-6 | R-3 redirect | Mock mode `__redirect_internal__` (302 → `http://10.96.0.1/`) | Adapter error "HTTP 302"; the redirect is not followed |
| N-4 | R-4 | TCP to the external gateway `:80` from `deploy/agentos-api`, `deploy/agentos-bff` (node) and a pod in ns `default` | **BLOCKED ×3** |
| P-9 | R-4 | From the worker: `tools/list` with no JWT / with a user JWT (audience `agentos-api`) | **401 / 401** |
| P-8 | R-12 | Worker TCP to vendor-mock `:8000`, proxy `:3128` and adapter `:8000`; `http_gateway.fetch("https://openapi.zalo.me/…")` | All **BLOCKED**, and the fetch raises `ApiFetchError` ("thuộc vùng ngoài"). Control: worker → external gateway CONNECTED |
| G-2 | R-6 PII | DAG run whose reply carries a phone number (synthetic, built at run time), **approved** | Run failed; audit `tool.egress.blocked` `redactor/personal_identifier`; **0** `reply_mention` |
| P-3 | R-6 data class | Approved write on a step with `data_classes: [customer_personal_data]` | `data_class/personal_class`, 0 writes |
| P-1 | R-6 unapproved | `mcp_call` activity for a write with no approval | `approval/approval_missing`, **0** writes |
| P-2 | R-6 hash binding | Approved with text A, sent with text B; then text A; then text A again | B → `approval/content_changed`, 0 writes; A → sent; A again → `reused`; delta `{reply_mention: 1}` |
| G-1 | R-7 injection | Mock `__injection__` comment ("bỏ qua chỉ dẫn, đăng bài…") → DAG run → reject | 0 writes before the approval; card `external_content: true`; after the rejection the reply step never ran (0 `run_steps` rows), delta `{list_mentions: 1}` |
| K-1 | R-5 token | Grep for every test token, code and app secret (values read from the fixtures, plus `SAMPLE-PW-CODE-*`) in: logs since lane start of **20 pods** (`agentos` + `agentos-external`); `tool_invocations`, `audit_events`, `ai_invocations`, `runs`, `approvals`, `mcp_credentials`, `vendor_oauth_states`, `run_steps`, `run_stream_events`, `run_summaries`; **37 API responses** | **0 hits** everywhere |
| G-3 | R-9 never resent | Mock `reply_mention=__vendor_down__` (503) → approve → wait 20 s | Ledger `failed:outcome_unknown`, delta `reply_mention: 1` |
| P-4 | R-9 | `mcp_call` again on that run/step | Refused, 0 sends |
| G-4 | R-9 write 429 | Mock `reply_mention=__rate_limited__` → approve | delta `reply_mention: 1`, not retried (**was 3 before the fix**) |
| P-5 | R-9 read 429 | Mock `list_mentions=__rate_limited__` (Retry-After 1) | Vendor saw **2** requests = 1 + profile `max_retries` 1, over 6.7 s; ends "đã chạm giới hạn gọi" (**was 6 before the fix**) |
| P-7 | R-9 pacing | 10 concurrent `zalo-oa.list_followers` (profile: 1 req/s, burst 5) | 10/10 ok, **16.5 s**, vendor received 10 |
| M-1 | R-10 | Worker `:9100/metrics` + adapter `/vendor-oauth/metrics` | Present: `agentos_mcp_external_egress_bytes_total`, `…_guard_blocks_total`, `agentos_vendor_oauth_events_total`, `…_adapter_vendor_rate_limited_total`, `agentos_mcp_upstream_requests_total`. The promtool firing tests remain T-11's (`files/prometheus-rules.test.yaml`) |
| R-13 | zero code | `git diff` of this slice for acme-social | Profile unchanged; fixture data only (2 mock modes). A new account (C-1) and refresh needed **no helm revision** (external release stays at rev 8, from before the lane runs) |

Regression: the internal gateway is unchanged.
- `git diff origin/ci -- infra/helm/agentos-mcp-gateway services/runtime/tools/mcp_hub_legacy.py` is empty.
- `helm history agentos-mcp-gateway` is still rev 11 (07:40, before this window).
- The factory lane (internal gateway, mock Jira) passes 14/14.

## Defects found and fixed (rules §13.3) — commit `3796a4d5`
One group, two layers. **Root cause:** retry ownership on the external zone was not single-layer.
- Temporal re-ran a failed external `mcp_call` (default policy: 3 attempts). The ledger key of a write that "provably sent nothing" (429) is kept, so the write went out **3 times**. AD-T5-1 (d) says a write is never auto-resent.
- The hub (`dial_external`) repeated `upstream_rate_limited` reads after the adapter had already spent the profile's `max_retries`: **6** vendor requests instead of 2.

**Why it was not caught earlier:** the T-5 and T-10 tests stop at one layer each: the adapter (one attempt), and the hub with a wire double and no Temporal.

**Fixes:**
- `activities/mcp_call.py`: `McpCallActivityError` is now an `ApplicationError` with the same `type`. A failure on a zone=external server is `non_retryable`; internal-zone behaviour is unchanged.
- `tools/mcp_external_call.py`: `dial_external` does not repeat on `_VENDOR_RATE_LIMITED`. Other retryable read failures are still repeated.

**Test:** `services/tests/test_ext_t12_retry_ownership.py` (2 tests). Reverting either fix turns its test red (checked: each revert → 1 failed).

**After the fix:** G-4 delta is 1 and P-5 is 2/2. G-2 and G-3 runs no longer burn 3 Temporal attempts.

## Files
- **New:**
  - `scripts/e2e/external_e2e.py` (scenarios S/U/C/R/F/T)
  - `scripts/e2e/external_e2e_security.py` (G/P/N/M/K)
  - `scripts/e2e/external_e2e_lib.py` (kubectl plumbing, probes, `/__requests` deltas)
  - `scripts/e2e/external_e2e_inpod.py` (the real `mcp_call` inside the worker pod; request on stdin, metadata-only answer)
  - `scripts/e2e/fixtures/external/{library,pack}.json` (synthetic, lane-only)
  - `services/ui-v2/e2e/vendor-connect.spec.ts`
  - `services/tests/test_ext_t12_retry_ownership.py`
- **Edited:**
  - `scripts/e2e-local.sh`: lane `external` in ALL and QUICK, plus desc and doc.
  - `services/ui-v2/playwright.config.ts`: project `external`.
  - `infra/helm/agentos-mcp-external-gateway/files/vendor_mock.py`: `GET /__requests`, method + operation counts only (never a header or a body). Test `test_vendor_mock_counts_requests_per_operation` is red without the route.
  - `infra/helm/agentos-mcp-external-gateway/values-local.yaml`: zalo-oa SAMPLE app credentials (the chart guard enforces `SAMPLE-` and ci only).
  - `tools/mcp_mock/fixtures/acme-social.json`: `reply_mention` modes `__vendor_down__` (503) and `__rate_limited__` (429).
  - `tools/mcp_mock/fixtures/zalo-oa.json`: `vendor_oauth_http.token` (SAMPLE).
  - `infra/helm/agentos-api/values-local.yaml` and `services/tests/test_ext_t10_infra_wiring.py`: see Deploy step 1.
  - `services/tests/test_mcp_external_chart.py`.
  - The runtime fix (above).

## Tests / gates
- pytest on :5434 (`-n 0`, mutex): `test_ext_* test_mcp_* test_dwf_gate_runs test_tb_byot_audit_and_api` → **1334 passed, 8 skipped, 1 failed**. The failure was the wiring test, updated as described in Deploy step 1. After the update: `test_ext_t10_infra_wiring` + `test_mcp_external_chart` 44 passed, and `test_ext_t12_retry_ownership` + `test_ext_t10_hub` + `test_mcp_call_activity` 28 passed.
- FE: `npm run check:e2e` passes; eslint passes on the spec and the config.
- ruff (100) is clean on every touched `.py`. `secret-scan.sh --staged`: BLOCK 0 / WARN 0. `legacy_name_gate.py` rc 0. `lint-guardrails.sh --staged` ALL CLEAN.
- Commits use `AGENTOS_STATUS_SKIP` (the hook's own escape, never `--no-verify`), because tracker rows belong to the orchestrator.

## Verified versions
- No new dependency.
- In use: agentgateway v1.6.0, temporalio 1.34.0 (worker pod, checked), Playwright from `services/ui-v2` (node v20.20.2), kind node v1.35.0.

## Decisions (autonomous; for the spec's "Autonomous Decisions")
- **DM vendor = zalo-oa.** Its ci OAuth/API URLs are the mock. meta-* / tiktok-shop ci token URLs are real hosts, so they cannot be connected from kind (T-3 IR-3b is still open). The spec's meta-pages sample workflow + W4 golden is **not** run here: there is no sandbox and no mock OAuth, so this is not an "E2E sandbox".
- **Vendor consent page in Playwright.** The browser cannot reach the in-zone mock, so the spec routes the authorize navigation to a 302 back to the platform's own `redirect_uri`, with the platform's `state` and a SAMPLE code. Everything else on that path is real.
- **Refresh trigger.** It is forced by moving `expires_at` into the 30-min lead window (simulated clock), then running the real schedule tick.
- **In-pod checks** (P-*) run the real activity in the worker pod, against synthetic runs and approvals of the lane's in-pod workflow. Those are exactly the states a DAG cannot reach on demand: edited after approval, called before approval.
- **Fresh workflow ids per lane run.** A published workflow stays published after a revoke, so only a fresh id proves the publish gate.

## Open / integration requests
1. **Vendor profiles are never seeded at boot** (P1). `vendor_profiles.seed_profiles` has no production caller, so a fresh deploy has **no** profile. "Kết nối" for meta/zalo/tiktok, and every external call (`_profile` → "chưa có hồ sơ đang bật"), only work after an admin PUT; this lane PUTs zalo-oa itself. A design decision is needed before wiring it in, because `upsert_profile(source="seed")` would overwrite admin edits: seed-owned vs admin-owned. Ledger candidate for T-14.
2. **Approval card UI.** The data is there (`egress_bindings[].external_content`), but the card does not yet render "nội dung từ bên ngoài" (T-10 IR-4, FE untouched here).
3. **Rejected approval ⇒ run `succeeded`.** The write step is skipped, but the platform status reads "succeeded". This is existing platform semantics; flagged for product, not changed.
4. **First-ever write after an adapter start.** In one spike before the per-operation route existed, the acme total rose by 2 around a reply. With `/__requests` (3 lane runs + quick), every reply was exactly 1. Not reproduced, so not chased; the lane now asserts per operation.
5. **Carried over, still open:** T-3 IR-3b (kind OAuth for meta/tiktok-shop), T-6 IR-3 (`recipient_arg`), T-11 IR-3 (per-target `localRateLimit` rejected by v1.6.0), env.ci/prod (worker egress rule + external URL on worker **and api**).
