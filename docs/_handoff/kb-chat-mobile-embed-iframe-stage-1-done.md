
## docs (T-12)

File: `docs/guide/kb-chat-mobile-app-integration.md` (chỉ file này).

- Tiêu đề + mở đầu: phủ cả WebView (mục 1–13) và iframe (mục 14). Link spec sửa từ `.md` cũ sang `docs/specs/kb-chat-mobile-embed.html` (đầu file và mục 13).
- Mục 0: thêm dòng "Nhúng vào web nội bộ bằng iframe — Đang làm, #2849".
- Mục 13: thêm trỏ §3b/§3c, `iframeHost.ts`, mục 14.
- Mục 14 mới: 14.1 khi nào dùng · 14.2 điều kiện (FRT Identity, `AGENTOS_EMBED_SSO_CLIENT_IDS`, `AGENTOS_EMBED_SSO_TENANTS`, https; CI cho mọi https, PROD chờ OQ-9) · 14.3 thẻ iframe (`allow="clipboard-write"`, sandbox nếu đặt thì `allow-scripts allow-same-origin allow-forms`) · 14.4 bảng hợp đồng theo §3b (`channel`, `type`, `token`, `expiresAt`, `locale`, `url`, `path`; `ready` → `"*"`, còn lại chỉ boundOrigin; buộc origin ở `set_token` hợp lệ đầu tiên) · 14.5 mẫu JS thuần · 14.6 bảo mật web host · 14.7 xử lý sự cố.
- Đối chiếu §3b từng trường: khớp. Điểm cần lưu ý đã ghi vào doc: `set_locale` chỉ nhận từ boundOrigin ⇒ web phải gửi `set_token` TRƯỚC `set_locale` (ngược thứ tự WebView ở mục 5). `expiresAt` = giây epoch (giống `expiresAtEpochSec` của `receiveToken`) — T-9 phải giữ đơn vị này.
- Exit gate: đọc lại khớp §3b. Mẫu JS chưa chạy trên web thật (ghi rõ trong doc).

## infra (T-10, T-11)

**Files changed**
- new `infra/docker/embed-csp.sh` — POSIX sh library (no side effect on load): `embed_frame_ancestors <raw>`, `embed_csp_conf <embed_api_base> <frame_ancestors_raw>`.
- `infra/docker/ui-v2.Dockerfile` — `COPY infra/docker/embed-csp.sh /docker-embed-csp.sh` (file added to the list: the entrypoint sources it).
- `infra/docker/ui-entrypoint.sh` — sources `/docker-embed-csp.sh`, writes `/tmp/ui-runtime/embed-csp.conf` via `embed_csp_conf`; hardcoded `frame-ancestors 'none'` removed; start log adds `embedFrameAncestors=…`.
- `infra/docker/ui-v2-nginx.conf` — comment only.
- `infra/helm/agentos-ui-v2/templates/deployment.yaml` — env `AGENTOS_EMBED_FRAME_ANCESTORS` ← `endpoints.embedFrameAncestors | default "'none'"`.
- `infra/helm/agentos-ui-v2/values.yaml` (`embedFrameAncestors: "'none'"`), `values-dev-eks.yaml` (`"https:"`). `values-prod-eks.yaml` unchanged ⇒ prod `'none'` (OQ-9).
- `infra/helm/agentos-public-route/templates/_helpers.tpl` — `agentos-public-route.responseHeaders` also takes `(dict "root" . "omit" (list …))`; plain `.` unchanged.
- `infra/helm/agentos-public-route/templates/virtualservice.yaml` — new route `embed-page`; `values.yaml` — comment only (no per-env values).
- new `services/tests/test_ui_entrypoint_embed_csp.py`; `services/tests/test_public_route_render.py`.

**Env / values contract**: `endpoints.embedFrameAncestors` → `AGENTOS_EMBED_FRAME_ANCESTORS` → CSP `frame-ancestors` of `/embed-kb-chat.html` only. Accepted, exactly: `'none'` | `https:` | one or more `https://[*.]label(.label)*[:port]` separated by ONE space (label `[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?`, port 1–5 digits; ERE `https://(\*\.)?L(\.L)*(:[0-9]{1,5})?`). Empty/anything else (`*`, `'self'`, `http://`, path, `;`, quotes, CR/LF, `'unsafe-inline'`, mixes such as `'none' https:`, extra spaces) ⇒ `'none'` + one stderr line `ui-entrypoint: AGENTOS_EMBED_FRAME_ANCESTORS rejected …` (empty ⇒ `… is empty …`). connect-src logic unchanged (moved into the library).

**Route shape** (`embed-page`, right after `cowork-updates`/`edge-gateway`, right before `ui-v2`; after all deny routes): `match: [{uri: {exact: /embed-kb-chat.html}}]`, no rewrite, destination = the ui-v2 one, `headers.response.set` = `securityHeaders` minus `X-Frame-Options` and `Content-Security-Policy-Report-Only` (keeps X-Content-Type-Options, Referrer-Policy, Permissions-Policy). Exact only, not `/+`: `//embed-kb-chat.html` and look-alikes fall to the catch-all with XFO (fail-closed). Rendered in every env incl. prod; prod still cannot be framed because nginx sends `frame-ancestors 'none'` there. All other routes render byte-identical to HEAD (diffed dev + prod renders).

**Tests**: `test_ui_entrypoint_embed_csp.py` 42 (run under dash `sh` and `busybox sh`, results must match); `test_public_route_render.py` 57 (new: embed-page minus 2 keys in `test_every_route_sets_the_same_security_headers` ×2 envs, `test_embed_page_route_precedes_the_spa_and_hits_the_same_backend` ×2, `test_only_the_exact_embed_path_drops_the_frame_headers` ×7). Red-when-reverted checked: helper called without the omit list ⇒ 2 failures.

**Gate output**
```
$ pytest --noconftest -o addopts='' services/tests/test_ui_entrypoint_embed_csp.py services/tests/test_public_route_render.py
99 passed in 1.65s
$ helm template agentos-ui-v2 infra/helm/agentos-ui-v2 -f infra/helm/agentos-ui-v2/values-dev-eks.yaml | grep -A1 EMBED_FRAME
            - name: AGENTOS_EMBED_FRAME_ANCESTORS
              value: "https:"
(default values.yaml and values-prod-eks.yaml render "'none'")
$ ruff check (2 test files): All checks passed!   $ scripts/secret-scan.sh (new files): CLEAN
$ sh -n / busybox sh -n on both scripts: OK.  shellcheck: not installed.
```
Neighbour chart tests (`test_cowork_updates_chart`, `test_deploy_render_helm`, `test_probes_pdb_render`, `test_deploy_prod_plan`, `test_deploy_prod_scan_gate`): 157 passed, 1 failed `test_deploy_render_helm.py::test_prod_runs_only_the_faq_tier_on_anthropic` — pre-existing, same failure on a clean `git archive HEAD` copy (agentos-api FAQ tier, unrelated).

**Notes for stage 2 / review**: (1) Istio `set` overwrites nginx's `Referrer-Policy: no-referrer` on the embed page with `strict-origin-when-cross-origin` (pre-existing, unchanged by this task). (2) T-13 must apply BOTH charts with `--helm` (ui-v2 env + public-route); CI `deploy-eks` runs no helm. (3) `probes.yaml` (smoke-prod table) not touched — not in the file list.

## fe (T-9)

**Files changed** (only these): new `services/ui-v2/src/embed/iframeHost.ts` (112 LOC), new `services/ui-v2/src/embed/iframeHost.test.ts` (269 LOC, 22 tests); `services/ui-v2/src/embed/hostBridge.ts` (234 → 264); `services/ui-v2/src/embed/main.tsx`. `hostBridge.test.ts` unchanged (existing tests pass as is). `createHostBridge` and `receiveToken` validation untouched; `embedSession.ts` / `authTransport.ts` untouched.

**Exported API — `iframeHost.ts`:**
- `IFRAME_CHANNEL = "kb-chat"`; type `IframeOutMessage = HostMessage & { channel: "kb-chat" }`
- `isFramed(win): boolean` — `win.parent` set and `!== win`
- `acceptableOrigin(origin, isDev): boolean` — `https://<something>`; with `isDev` also `http://localhost[:port]` / `http://127.0.0.1[:port]`
- `createIframeChannel({ win, isDev? }): IframeChannel` with `post(message): boolean`, `attach(bridge, onLocale): () => void` (returns detach), `boundOrigin(): string | null`. `win` is injected (`IframeWindow`: `parent`, `add/removeEventListener`).

**`hostBridge.ts` additions:** `type HostChannelKind = "webview" | "iframe" | "none"`; `selectHostChannel(win)` (KbChatHost / webkit handler ⇒ webview first, R-12; else framed ⇒ iframe; else none); `hasHostChannel(win)` = `selectHostChannel(win) !== "none"`; `installWindowBridge(win = window, kind = selectHostChannel(win))` — iframe kind ⇒ bridge `post` = `iframe.post`, attaches the message listener; `window.__kbChat` still installed; VITE_EMBED_DEV_TOKEN path kept. Locale validation moved into one private `applyHostLocale` used by both `__kbChat.setLocale` and `set_locale` (same `LOCALES` check).

**`main.tsx`:** `const hostChannel = selectHostChannel(); installWindowBridge(window, hostChannel)`; `installExternalOpen` + `installLinkInterceptor` installed when `hostChannel !== "none"` (WebView or iframe), using `bridge.notify` which routes to the chosen channel (R-11).

**Message shapes:**
- page → parent: `{channel:"kb-chat", type:"ready"}` with targetOrigin `"*"` (only one); `token_expired` / `auth_failed` / `close` / `open_url{url}` / `open_portal{path}` with `channel`, targetOrigin = `boundOrigin` only; unbound ⇒ not sent, `post` returns `false`; parent `postMessage` throwing ⇒ `false`.
- parent → page: `{channel:"kb-chat", type:"set_token", token, expiresAt?}`, `{channel:"kb-chat", type:"set_locale", locale}`. Accepted only if `event.source === window.parent`, data is an object with `channel === "kb-chat"`, origin acceptable, and (once bound) origin === boundOrigin. `set_token` binds `boundOrigin = event.origin` only when `bridge.receiveToken` returns `true` and nothing is bound yet. `set_locale` only from boundOrigin. Anything else ignored silently.

**Tests:** before 125 (7 files: `src/embed` + `authTransport.test.ts`) → after 147 (8 files), all pass. Mutation check: each of 13 guard conditions (source, channel, https origin, empty `https://`, isDev gate, second origin, bind-only-on-valid-token, locale needs bound, `"*"` only for ready, unbound ⇒ false, not-framed ⇒ none, webview-before-iframe, strict `type`) removed one at a time ⇒ suite RED each time; files restored (diff clean).

**Exit gate:** `npm run check:fe` exit 0 (eslint --max-warnings=0, tokens, i18n, tsc, tsc e2e); `npx vitest run src/embed src/lib/authTransport.test.ts` ⇒ 8 files, 147 passed. `scripts/secret-scan.sh` on the 4 files ⇒ CLEAN.

**Autonomous decisions:**
- `isFramed` requires `parent` to be non-null/undefined as well as `!== win`, so fake/odd windows without `parent` stay "none" (keeps existing `installWindowBridge({})` tests green and is the safe default).
- `installWindowBridge` takes an optional `kind` so `main.tsx` selects the channel exactly once and reuses it for the link-interceptor decision.
- `acceptableOrigin` rejects a bare `"https://"`; dev regex is anchored (`http://localhost.evil.example` rejected).

## docs (T-12, Keycloak host)

Fixes review finding R2-P1-2 (spec Reviewer Log Pass 2). Only file: `docs/guide/kb-chat-mobile-app-integration.md`.

- Section 14 rewritten for R-13/R-14/§3d: web host logs in with `keycloak-js` (or any OIDC lib) on the AgentOS realm (CI `ain-dev`, PROD `ain-prod`) with its own client; client must be configured by AgentOS via `infra/keycloak/provision-iframe-host-client.py` (audience `agentos-api` + `agentos-bff` human mappers; script only adds mappers, AD-28) — host sends its `client_id` per realm. Page uses the access token as Bearer; no token exchange.
- 14.2 prerequisites table, 14.4 `token_expired`/`auth_failed`/`set_token` rows (access token only, `expiresAt` = `tokenParsed.exp`, never refresh/ID token), 14.5 sample JS (`keycloak.updateToken(30)` then `set_token {token: keycloak.token, expiresAt: keycloak.tokenParsed?.exp}` to `PORTAL_ORIGIN`; failure ⇒ send nothing; `auth_failed` ⇒ `keycloak.login()`), 14.6 security, 14.7 troubleshooting (401 = client not configured / token from another realm; 403 `NO_TENANT` = user lacks tenant group). Removed `client_not_allowed`, `tenant_not_allowed`, `/embed/session` rows.
- Kept as-is: origin + `event.source` checks, `targetOrigin` never `"*"`, `ready` row ("*" only before binding), `open_url`/`open_portal` validation, `close`, iframe tag/sandbox notes.
- §0 row text + §13 spec ref (adds §3d) updated; status stays "Đang làm, #2849". Sample still marked not run against a real web.
- Gate: `sed -n '/^## 14\./,$p' docs/guide/kb-chat-mobile-app-integration.md | grep -nE "SSO|embed/session|AGENTOS_EMBED_SSO|client_not_allowed|getSsoToken"` ⇒ no match (exit 1). Field names match §3b (`channel`, `type`, `token`, `expiresAt`, `locale`, `url`, `path`).
- Note: `provision-iframe-host-client.py` (T-15) does not exist yet; the guide names it as specified in §3d.

## infra (T-15)

- **Files:** new `infra/keycloak/provision-iframe-host-client.py` (200 LOC), new
  `services/tests/test_provision_iframe_host_client.py` (201 LOC, 12 tests),
  `infra/keycloak/README.md` (section after `provision-embed-client.py`).
- **CLI:** `--client <client_id>` (repeatable, required) · `--realm` (default `ain-dev`) /
  `--allow-realm` (same guard as the template) · `--url` / `KC_URL` · `--plan` (alias `--check`,
  `--dry-run`; GET only) | `--apply` · no mode ⇒ offline desired state JSON. Credentials
  `KC_ADMIN_USER`/`KC_ADMIN_PASS` or stdin via `provision_ain_realm.get_token`; same UA as the template.
- **Behaviour:** per client: GET by clientId; missing ⇒ FAIL (never created). Desired mappers =
  `_ain_realm_desired.human_mappers()` (`chain-groups`, `identity-provider`, `agentos-api-audience`,
  `departments` — confirmed in code). Found by name, else (autonomous decision) by the same
  `(protocolMapper, claim/audience)` key as `reconcile_mappers`, so a hand-made equivalent isn't
  doubled. Absent ⇒ `+` / POST; same type + every desired config value ⇒ `=` (extra keys such as
  KC 24's `introspection.token.claim` ignored); different ⇒ FAIL, never PUT. Client settings, roles,
  scopes untouched. `--apply` runs a quiet GET-only pre-pass and refuses with no write on any
  failure, then POSTs, then verifies with a fresh GET-only pass (fail-closed). Exit: failures ⇒ 1
  (plan or apply); pending creates in `--plan` ⇒ 0 (same as template).
- **Tests** (fake Keycloak through `ain._http`, no network): missing client ⇒ FAIL, no write (plan +
  apply); all absent ⇒ plan lists 4, no write; apply POSTs exactly the absent ones + verify OK;
  identical ⇒ no write; equivalent under another name ⇒ ok; conflicting config / type ⇒ FAIL, apply
  refuses with zero writes; realm guard; `--client` required; offline plan; token/password never in
  stdout/stderr.
- **Gate:** `.venv/bin/python -m pytest --noconftest -o addopts='' -q
  services/tests/test_provision_iframe_host_client.py services/tests/test_provision_embed_client.py`
  ⇒ `21 passed`; `ruff check` on both new files ⇒ `All checks passed!`.
- **`--plan` on ain-dev:** NOT run — `KC_URL` / `KC_ADMIN_USER` / `KC_ADMIN_PASS` unset in this
  session, and no web-host client_id yet (OQ-10). `--apply` not run (out of scope for this agent).

## fe (T-9 token, AD-26)

Fixes review finding **R2-P1-1** (R-13, AD-26): in the iframe channel the host token is a Keycloak access token of the AgentOS realm, used directly as Bearer; the iframe channel never calls `/embed/session`.

**Files changed** (only these): new `services/ui-v2/src/embed/embedTransport.ts` (62 LOC), new `services/ui-v2/src/embed/embedTransport.test.ts` (8 tests); `services/ui-v2/src/embed/main.tsx` (now thin: `setupEmbedTransport` + `installTransport`, no direct `createEmbedSession`). `EmbedApp.tsx`, `embedSession.ts`, `hostBridge.ts`, `authTransport.ts` untouched.

**API — `embedTransport.ts`:** `setupEmbedTransport({ channel: HostChannelKind, bridge: Pick<HostBridge,"getToken"|"refreshToken"|"reportAuthFailed">, base: string | null, fetch? }) → { transport: BearerTransport | null, session: EmbedSession | undefined }`.
- `base === null` ⇒ `{ transport: null, session: undefined }` (any channel; page shows the config error, sends nothing).
- `iframe` ⇒ bearer transport `getToken/refreshToken/onAuthFailed` = `bridge.getToken/refreshToken/reportAuthFailed` (wrapped in arrow functions; bridge methods are closures with no `this`, wrapping keeps it independent of that); `session: undefined` ⇒ `EmbedApp` uses its existing no-session branch (waiting → ready / noSession / expired, covered by the existing `EmbedApp.test.tsx` cases).
- `webview` / `none` ⇒ unchanged behaviour: `createEmbedSession({ base, bridge })`, transport uses the session's methods.

**401 path in the iframe channel:** `transportFetch` → 401 → `bridge.refreshToken()` posts `{channel:"kb-chat", type:"token_expired"}` to `boundOrigin` → host `set_token` → retried once with the new token; no new token ⇒ `bridge.reportAuthFailed()` posts `auth_failed` and fires the listener ⇒ `EmbedApp` shows `expired`.

**Tests:** before 147 (8 files) → after 157 (9 files), all pass. Mutation check (each restored, file compared with `cmp`): iframe branch removed ⇒ 3 iframe tests RED (session created, `/embed/session` fetched); `onAuthFailed` no-op ⇒ auth_failed test RED; `refreshToken` → `null` ⇒ 2 RED; webview/none without session ⇒ 2 RED.

**Exit gate:** `npm run check:fe` exit 0; `npx vitest run src/embed src/lib/authTransport.test.ts` ⇒ 9 files, 157 passed. `scripts/secret-scan.sh` on the 3 files ⇒ CLEAN.

## infra (T-16)

Trang cha `http://localhost` trên dev/CI (R-9 lần 3, §3c, §4.1, AD-30). Không commit, không deploy, không gọi cluster.

**Files changed** (only these): `infra/docker/embed-csp.sh`, `infra/docker/ui-entrypoint.sh`, `infra/helm/agentos-ui-v2/values-dev-eks.yaml`, `services/tests/test_ui_entrypoint_embed_csp.py`.

**Validation — `embed_frame_ancestors <raw>`** (embed-csp.sh; this is the one function that returns the validated value): accepts `'none'` alone, or a single-space-separated list whose items are each `https:` | `https://[*.]host[:port]` | `http://localhost[:<1-5 digits>|:*]` | `http://127.0.0.1[:<1-5 digits>|:*]`. Anything else in the list (or empty) ⇒ `'none'` + one stderr line (fail-closed). Change from before: `https:` may now be combined with other items (`https: https://a.example.com` used to be rejected; it is now accepted, as the design lists `https:` as a list item). A valid output is a fixpoint (re-validating gives the same string, no log) — tested.

**Entrypoint:** validates ONCE (`EMBED_FRAME_ANCESTORS=$(_sanitize "$(embed_frame_ancestors "${AGENTOS_EMBED_FRAME_ANCESTORS:-}")")`, stderr now goes to the pod log instead of `/dev/null`), then `embed_csp_conf "$EMBED_API_BASE" "$EMBED_FRAME_ANCESTORS"` (its re-check is a silent no-op) and writes the same value into `/config.js`. The accepted alphabet never contains `"`, `\`, `<`, CR or LF (only `[A-Za-z0-9.:*' -]` and `/` in `://`), so `_sanitize` is a no-op on it; kept as defense in depth.

**Contract with FE — `/config.js`** (new last key; `embedApiBase` line now ends with a comma):
```
window.__APP_CONFIG__ = {
  apiBase: "…",
  wsBase: "…",
  jiraBrowseBase: "…",
  embedApiBase: "…",
  embedFrameAncestors: "https: http://localhost:*"
};
```
Value = exactly the string in the CSP `frame-ancestors`; `'none'` (with the single quotes) when unset/empty/rejected.

**values-dev-eks.yaml:** `endpoints.embedFrameAncestors: "https: http://localhost:*"`; chart default `values.yaml` stays `'none'`.

**Tests:** `services/tests/test_ui_entrypoint_embed_csp.py` 42 → 105 tests (each shell-sourcing test runs under dash + busybox): localhost valid forms (each port style, combined with `https:`/https hosts); rejects `http://localhost.evil.com`, `http://*`, `http://*:*`, `http://10.0.0.1`, `http://127.0.0.2`, `http://localhost/x`, `http://localhost:*x`, `http://localhost:123456`, `https://localhost:*`, `'none' https:`, quotes, `;`, CR/LF, double/leading/trailing spaces, `ws://`; fixpoint test; new end-to-end test runs the REAL `ui-entrypoint.sh` (only 3 asserted literal substitutions: library path, config dir → tmp, `exec nginx` → `exit 0`) and checks the `/config.js` line, the CSP header and the number of log lines. Mutation: item regex widened to `http://[^ ]*` ⇒ 20 RED.

**Exit gate:** `pytest services/tests/test_ui_entrypoint_embed_csp.py services/tests/test_public_route_render.py` ⇒ 162 passed; `sh -n` + `busybox sh -n` on both scripts OK; `helm template … -f values-dev-eks.yaml | grep -A1 EMBED_FRAME` ⇒ `value: "https: http://localhost:*"` (without overlay ⇒ `"'none'"`); ruff clean; `scripts/secret-scan.sh` on the 4 files ⇒ CLEAN.

## fe (T-16)

- Files: `services/ui-v2/src/lib/runtimeConfig.ts` (`AppConfig.embedFrameAncestors`, `getEmbedFrameAncestors()` — runtime only, trống nếu không đặt) · `src/embed/iframeHost.ts` (`parseLocalhostSources`, `OriginPolicy`, `acceptableOrigin(origin, policy)`; option mới `frameAncestors`, parse một lần lúc `createIframeChannel`) · `src/embed/hostBridge.ts` (`installWindowBridge` truyền `frameAncestors: getEmbedFrameAncestors()`) · `src/embed/iframeHost.test.ts` · `docs/guide/kb-chat-mobile-app-integration.md` §14.2 + §14.7.
- Contract: `/config.js` `window.__APP_CONFIG__.embedFrameAncestors` (string, cùng giá trị header CSP; khớp `infra/docker/ui-entrypoint.sh`). Chỉ mục khớp `^http://(localhost|127\.0\.0\.1)(:(\d{1,5}|\*))?$` được giữ; origin localhost nhận khi cùng host và cổng `*` / bằng cổng / cùng không ghi cổng. https không đổi; vite dev (`isDev`) vẫn nhận localhost. Mọi origin http khác không bao giờ nhận.
- Tests: `iframeHost.test.ts` 33 pass (+9 ca AD-30, gồm wiring `installWindowBridge` ← `__APP_CONFIG__` với `vi.stubEnv("DEV", false)`). Mutation: bỏ kiểm danh sách / cổng / host / neo regex mục / neo regex origin / nhánh isDev / wiring channel / wiring hostBridge ⇒ mỗi lần đỏ (8/2/2/1/1/1/5/1 ca).
- Exit gate: `npm run check:fe` exit 0; `npx vitest run src/embed src/lib/authTransport.test.ts src/lib` 1068/1069 pass — 1 đỏ có sẵn, không do nhánh: `src/lib/auditEventCatalog.test.ts` (event BE `object.ref.written` của `services/runtime/operations/write_ref.py`, commit 56a7e5be0, thiếu nhãn FE).
