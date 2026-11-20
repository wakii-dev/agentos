# e2e-public-dial — done (Kiro, 2026-11-17)

> Spec `docs/specs/e2e-public-dial.html` · TD-2332 · branch `feat/2332-e2e-public-dial` · **nothing committed**.
> Verdict: T-1/T-2/T-3 ✅ · **T-4 ❌**: with the new default `E2E_DIAL=public`, 3 lanes regress
> (device1, device_recon, mcp_onboarding) because `scripts/e2e/device_e2e_lib.py`, which is outside
> FILES, hard-codes `127.0.0.1`. Needs a decision from B (Q-1 below) before merge.

## Files changed (10, all in FILES)
| File | Change |
|---|---|
| `scripts/lib/e2e-target.sh` | `E2E_DIAL=public` (default) / `nginx`, anything else ⇒ die. public: `E2E_CURL_MAP=()`, `E2E_HOST_RESOLVER_RULES=""`, `e2e_pf_start` no-op. nginx: old map + `-k` moved into the map. Header rewritten (R-5: "No public entry point yet" removed) |
| `scripts/e2e/e2e_target.py` | `DIAL_MODE`, `DIAL_HOST`, `dial_port(scheme)`, `dial_tls()` (verify on public, off on nginx); `DIAL` = `ORIGIN` on public; `insecure_tls = dial_tls` alias |
| `services/ui-v2/e2e/helpers/target.ts` | `dialMode()`; `hostResolverArgs()` returns `[]` on public, throws on nginx without rules |
| `services/ui-v2/playwright.config.ts` | comment only |
| `scripts/e2e-local.sh` | header, guarded curl-map expansion, `curl -s` (no `-k`), heal/preflight messages per mode |
| `scripts/golden2-leave.sh` | 4 curls: `-sk` → `-s` + guarded expansion |
| `scripts/lib/e2e-incluster.sh` | Job env `E2E_DIAL=nginx` (R-3) |
| `scripts/e2e/incluster-entrypoint.sh` | refuses `E2E_DIAL` ≠ nginx, exports nginx |
| `scripts/demo/seed_v3_demo.py` | dials `(T.DIAL_HOST, T.dial_port("https"))` with `T.dial_tls()` (not run: it writes) |
| `services/tests/test_e2e_target.py` | +9 tests (Python + shell twin + bash-3.2 expansion contract); 2 updated |
| `docs/specs/e2e-public-dial.html` | §Tasks status + §Autonomous Decisions AD-1…AD-7 |

## Design decisions (detail in spec §Autonomous Decisions)
- AD-1: `-k` lives in `E2E_CURL_MAP` (nginx only), so public curls verify TLS. The array is empty on public, and bash 3.2 with `set -u` aborts on `"${a[@]}"` of an empty array (tried: `a[@]: unbound variable`). Every expansion is therefore `${E2E_CURL_MAP[@]+"${E2E_CURL_MAP[@]}"}`, enforced by a test.
- AD-2: The local dial ports stay exported and stay checked against 80/443/8080/8443 in both modes. A client that still dials `127.0.0.1` gets *connection refused* and never reaches v2 on :443 of this machine.
- AD-3: `insecure_tls` is now an alias of `dial_tls`. Out-of-scope callers (`device_e2e_lib._ssl_context`) verify on public without being edited.
- AD-4: Playwright keeps `ignoreHTTPSErrors: true`, because the browser lanes also open self-signed mock sites (`scripts/e2e/mock_sites/posts.py`).
- AD-6: In-cluster runs always use nginx (see R-3).

## In-cluster egress (R-3) — the one allowed read-only exec
`kubectl --context eks-agentos-dev -n agentos exec deploy/agentos-api -c api -- python -c "<urllib GET>"`:
```
https://ci-agentos.frt.vn/api/healthz ERR URLError <urlopen error [Errno -2] Name or service not known>
https://ci-agentos.frt.vn/bff/healthz ERR URLError <urlopen error [Errno -2] Name or service not known>
```
⇒ pods cannot resolve the public host, so the socat relay stays. Note: the runner image is built by
`deploy-fast.sh e2e` (not run, HARD LIMIT), so the entrypoint change takes effect on the next image build.
The launcher env `E2E_DIAL=nginx` already applies to today's image.

## Gate outputs
1. `bash -n` OK on all 5 shell files. `shellcheck -S warning -x`: e2e-target.sh, e2e-incluster.sh, incluster-entrypoint.sh, e2e-local.sh → rc 0.
   golden2-leave.sh → 27 warnings, **identical to `ci` HEAD** (`git show HEAD:… | shellcheck`: 3×SC2034, 1×SC2155, 1×SC2164, 22×SC2319), none on changed lines 180/193/345/462.
2. `pytest services/tests/test_e2e_target.py -q -p no:cacheprovider --noconftest` → `33 passed in 1.59s`.
   Red-when-reverted: with `ci` versions of e2e-target.sh / e2e_target.py / golden2-leave.sh / e2e-local.sh → `10 failed, 23 passed`.
3. `ruff check scripts/e2e/e2e_target.py scripts/demo/seed_v3_demo.py services/tests/test_e2e_target.py` → `All checks passed!`
4. `npm ci` (409 packages) + `npm run check:fe` → lint, check:tokens OK, check:i18n OK, tsc, tsc e2e: exit 0.
   (eslint config ignores `e2e/helpers/target.ts` + `playwright.config.ts`. tsc e2e covers them.)
   Manual `vite-node` check of target.ts: unset ⇒ `public []`, nginx+rules ⇒ `["--host-resolver-rules=MAP …"]`, nginx w/o rules ⇒ throw, `kind` ⇒ throw.
5. `scripts/secret-scan.sh <changed files>` → `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## E2E (R-4) — `/api/healthz` 200 throughout, no wait needed
Public quick run `20261117-175226-85278` (752 s, preflight: `dial public: https://ci-agentos.frt.vn directly (no port-forward)`, no `ingress-forward.log` in the run dir).
nginx run `20261117-181133-98519` `--only parity` → **PASS 20/20**, rc 0, the port-forward was removed on exit.

| Lane | Baseline 162911-7155 | public 175226-85278 | Same? | Evidence |
|---|---|---|---|---|
| golden2 | FAIL 12/15 | FAIL 12/15 | = | same p1/b2 (password sign-in, needs SSO persona) |
| teach_byot | PASS | PASS 29/29 | = | |
| device1 | FAIL 44/47 | **FAIL 11/20** | ✗ | `ConnectionRefusedError [Errno 61]` on WS connect |
| device2 | FAIL - | FAIL - | = | `Cannot find package 'esbuild'` (apps/cowork-extension deps), same as baseline |
| device_recon | FAIL 24/25 | **FAIL 1/2** | ✗ | `T chạy tới cuối — ConnectionRefusedError` |
| parity | PASS | PASS 20/20 | = | |
| i18n_en | FAIL 8/10 | FAIL 8/10 | = | same 2 `locator.click` timeouts |
| sso | PASS | PASS 7/7+4s | = | |
| mcp_admin | PASS | PASS 6/6 | = | |
| mcp_onboarding | FAIL 22/29 | **FAIL 14/15+134s** | ✗ | `ConnectionRefusedError … device_e2e_lib.py:344 in connect` |
| factory | FAIL 7/9 | FAIL 7/9 | = | same T-1 `runs=[] spawns=0` + A timeout |
| pack_goldens | FAIL - | FAIL - | = | same `no account for 'ams.approver'` |
| mcp_credentials | FAIL 5/6 | FAIL 5/6 | = | same `mcp-credentials.spec.ts:90` timeout |
| capability_review | PASS | PASS 6/6 | = | |
| intent_settings | PASS | PASS 4/4 | = | |

6/15 PASS, the same 6 lanes as baseline. 12 lanes match the baseline. The 3 that changed share one root cause.
`ConnectionRefusedError` matches `INFRA_SIGNATURE`, so each of the 3 was retried once after a "heal" (`heal move (dial public) applied 3 time(s)`). The retries were bounded and failed the same way.

**Root cause (one group, 3 lanes):** `scripts/e2e/device_e2e_lib.py` dials loopback itself and does not take the dial address from the resolver:
- `:344` `_socket.create_connection(("127.0.0.1", INGRESS_PORT))`: the device WebSocket.
- `:466-468` `upload()` rewrites the presigned URL to `127.0.0.1:{T.DIAL_PORT|S3_PORT}`.
- Same pattern in `scripts/e2e/sheet_row_enrich_lib.py:242` (`sheet_row_enrich` lane, full run only, not measured).
Its HTTP calls already work on public because they go through `T.DIAL` (= `ORIGIN`).

## Open questions (for B)
- **Q-1 (blocks merge, R-4):** Can the follow-up edit `device_e2e_lib.py` + `sheet_row_enrich_lib.py` (outside FILES)? Proposed patch (≈6 lines):
  `:344` → `create_connection((T.DIAL_HOST, T.dial_port("https")), …)`. In `upload()`, dial `grant["url"]` unchanged when
  `T.DIAL_MODE == "public"` (the presigned host is `s3.<host>`, not `DIAL_HOST`). Better: add one `T.dial_url(url)` helper
  (identity on public, loopback rewrite on nginx) and call it from both libs. Then rerun `--quick`.
  Alternative if B prefers: keep `public` as the code but make the default `nginx` until Q-1 lands (1-line change in the 3 twins).
- **Q-2:** device1 check "O-6 credential của máy A trên device_id khác ⇒ bị chặn trước upgrade" **PASSED on `ConnectionRefusedError`**. It accepts any connection failure as "blocked", which is a pre-existing false-pass. Open a `kind::tech-debt` issue?
- **Q-3:** `scripts/e2e/workflow_golden_lane.py:36` passes `insecure_tls=True` whenever `TARGET == "eks"` (outside FILES), and `services/ui-v2/e2e/helpers/kbLifecycle.ts:214` sets `ignoreHTTPSErrors`. Switch both to follow `E2E_DIAL`?
- **Q-4:** The runner image needs a rebuild (`deploy-fast.sh e2e`) for the entrypoint guard to ship. Who runs it?

## Round 2 (orchestrator decision on Q-1 + Q-3, 2026-11-17 18:15; Q-2/Q-4 not done here)
**Files added to FILES:** `scripts/e2e/device_e2e_lib.py`, `scripts/e2e/sheet_row_enrich_lib.py`,
`scripts/e2e/workflow_golden_lane.py`, `services/ui-v2/e2e/helpers/kbLifecycle.ts`.

| File | Change |
|---|---|
| `scripts/e2e/e2e_target.py` | new `dial_url(url)`: identity on public; on nginx → `127.0.0.1:dial_port(scheme)` + same path/query, refuses a host other than `HOST`/`s3.HOST` (ValueError) |
| `device_e2e_lib.py` | WS `create_connection((T.DIAL_HOST, T.dial_port("https")))`; `upload()` → `T.dial_url(grant["url"])` (Host = signed netloc kept); dead `S3_PORT` removed |
| `sheet_row_enrich_lib.py` | `download_artifact` → `T.dial_url(url)`. On nginx this is now scheme-aware (before: always the :80 forward, even for https URLs) |
| `workflow_golden_lane.py` | `--insecure-tls` only when `T.DIAL_MODE == "nginx"` (was: whenever `TARGET == "eks"`) |
| `kbLifecycle.ts` | `pageAs` `ignoreHTTPSErrors: dialMode() === "nginx"`. It only opens the Portal, never a self-signed mock site |
| `services/tests/test_e2e_target.py` | +3 tests: `dial_url` identity on public, rewrite + foreign-host refusal on nginx, no hard-coded `127.0.0.1` dial left in the two lane libs |

**Gates (round 2):**
1. `bash -n` OK on all 5 shell files. shellcheck on the 4 non-golden2 files → rc 0. golden2-leave.sh still has 27 warnings, unchanged from `ci`.
2. `pytest test_e2e_target.py` → `36 passed`. Red-when-reverted (`dial_url` removed + `ci` versions of both libs) → `3 failed, 33 passed`.
   The tests that import the edited libs (`test_teach_recorded_v2_lane`, `test_e2e_lib_import_without_accounts`, `test_device_e2e_channel_alive`), run together with the file above → `47 passed`.
3. `ruff check` on the 6 changed .py files → `All checks passed!`
4. `npm ci` + `npm run check:fe` → rc 0 (tokens OK, i18n OK, tsc + tsc e2e).
Secret scan of the changed files: CLEAN.

**E2E `E2E_DIAL=public --quick`, run `20261117-181703-3141`** (1109 s, `/api/healthz` 200 at start; no heal, 0 `Connection refused` in any lane log):

| Lane | Baseline 162911-7155 | Round 2 | Note |
|---|---|---|---|
| golden2 | FAIL 12/15 | FAIL 12/15 | = |
| teach_byot | PASS | PASS 29/29 | = |
| device1 | FAIL 44/47 | **PASS 48/48** | better. Baseline's 3 fails were `ConnectError [Errno 61]` from the port-forward dropping (O-8s, O-1r, teardown). public has no tunnel |
| device2 | FAIL - | FAIL - | = (esbuild missing in apps/cowork-extension) |
| device_recon | FAIL 24/25 | FAIL 24/25 | = same `R run succeeded — status=failed` |
| parity | PASS | PASS 20/20 | = |
| i18n_en | FAIL 8/10 | FAIL 8/10 | = |
| sso | PASS | PASS 7/7+4s | = |
| mcp_admin | PASS | PASS 6/6 | = |
| mcp_onboarding | FAIL 22/29 | FAIL 22/29+1s | = same 7 FAIL lines (R-1, R, X, S, I, V-1, V) |
| factory | FAIL 7/9 | FAIL 7/9 | = |
| pack_goldens | FAIL - | FAIL - | = (`no account for 'ams.approver'`) |
| mcp_credentials | FAIL 5/6 | FAIL 5/6 | = |
| capability_review | PASS | **FAIL 5/6** | flake, see below |
| intent_settings | PASS | PASS 4/4 | = |

**capability_review:** `capability-review.spec.ts:46` ("sửa bản EN … rồi từ chối") failed with `locator.click: Timeout 20000ms` at `:58`, which is the click on "Từ chối thẻ" in the freshly saved draft. Immediate reruns
`--only capability_review`: public run `20261117-183557-16300` → **PASS 6/6**, nginx run `20261117-183621-16606` → **PASS 6/6**.
It passed in the round-1 public run too. The failure does not follow the dial mode, so I count it as a flaky UI test (draft list timing), not a regression. Q-5: should this flake get a `kind::tech-debt` issue?

**R-4 verdict:** 14/15 lanes match the baseline or do better (device1), and the remaining one passes on rerun in both modes. No port-forward is left (`pgrep -fl port-forward` → none).
Remaining before commit: the orchestrator's review, plus Q-2 and Q-4 (orchestrator-owned).
