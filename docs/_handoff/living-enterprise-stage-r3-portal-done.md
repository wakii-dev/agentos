# living-enterprise — Stage R3 "portal" done (T-20 / R-33: ship the app inside the AgentOS portal)

> Spec: docs/specs/living-enterprise.html (Round-3 addendum R-33, §Design "cửa vào từ portal", §Tasks T-20, §Verification) · Owner request 2026-11-08: "cần push lên branch và merge vào ci; trên màn hình chính của agentos là 1 menu, ai login được là vào xem được."
> Date: 2026-11-08 · Machine: Windows, Node 24.14.1 · Branch `feat/living-enterprise` · No commit, no push, no kubectl/helm, no docker, no image build.

Harness component (G0): Security (auth default-deny on a new surface: the app renders only on proof of a portal session, fails closed otherwise, no open redirect on the way back). The app stays an isolated visualization layer: own tree, own bundle, writes nothing to the platform.

## Gates

| Where | Command | Result |
|---|---|---|
| `apps/living-enterprise` | `npx tsc --noEmit` | 0 errors |
| | `npx eslint src --max-warnings=0` | 0 |
| | `npx vitest run` | **123 files / 1948 tests passed** (new `src/adapters/session.test.ts`: 21). A first full run had 3 red in `src/ui/shell/missionStatus.test.tsx` while another worker was editing that file and `MissionBeat.tsx` (10:25–10:33); that file alone 26/26, full rerun green. None of my files is involved |
| | `npm run build -- --mode portal --outDir ../../tmp/r33-image/html/living-enterprise --emptyOutDir` (the Dockerfile's command, outDir only so `dist/` of other workers is untouched) | green; `index.html` references `/living-enterprise/assets/*`; bundle has `/bff/auth/session` and **no `dev_bypass`** (dead branch removed) |
| | `npx playwright test e2e/smoke.spec.ts --workers=1` (dev server at `/`) | **13/13** (a first run had 3 page-load timeouts in `enter()` under load from parallel workers; rerun 13/13) |
| | `npm ci --dry-run` on a copy of package.json + lock | in sync (the Dockerfile uses `npm ci`) |
| `services/ui-v2` | `npm run check:fe` | green: eslint, tokens 0, i18n 6234 ids en = vi, tsc, tsc e2e |
| | `npm run test` | 2593 / 2596; **3 tests + 1 suite red, all pre-existing**: same list on a clean `git worktree` at HEAD `88d97617` (removed after): `lib/auditEventCatalog.test.ts` (4 BE event types without labels), `pages/Approvals.test.tsx` R-13 summary title, `test/checkFeScripts.test.ts` formatjs CLI (`spawnSync` of `node_modules/.bin/formatjs` without a shell on Windows ⇒ status null), `styles.contrast.test.ts` ("không tìm thấy khối dark :root") |
| | `node scripts/lint-copy-jargon.mjs` | 0 |
| | my tests alone (`nav`, `AppShell.nav`, `Login`, `i18n`, `Devices`, `AppShell.logout`, `App.notfound`) | 99/99 |
| image recipe (no docker) | both `dist`s laid out as in the image + **real nginx 1.28.0** (nginx.org Windows zip) running `infra/docker/ui-v2-nginx.conf` wrapped like the official image (`include mime.types; default_type application/octet-stream;`), `tmp/r33-nginx/gen.ps1` | `nginx -t` ok; curl + Chromium **8/8** (below) |

### Static image check (tmp/r33-nginx/gen.ps1 + browser-check.mjs; :18080 no BFF, :18081 a stub answering `/bff/auth/session` `{"authenticated":true}`)

| Request / scenario | Result |
|---|---|
| `GET /living-enterprise` | 301 `Location: /living-enterprise/` (relative, `absolute_redirect off`) |
| `/living-enterprise/`, `/living-enterprise/office`, `/living-enterprise/economy?x=1` | 200 app `index.html`, `no-cache, no-store` (same headers as the portal's `/`) |
| `/living-enterprise/assets/index-*.js` | 200 `application/javascript`, **one** `Cache-Control: public, max-age=31536000, immutable` |
| `/living-enterprise/models/worker.glb` | 200 **`model/gltf-binary`**, 1 628 824 B, `no-cache` |
| `/living-enterprise/brand/*.png` | 200 `image/png`, `no-cache` |
| portal `/`, `/workflows`, `/assets/`, `/config.js` | unchanged (portal index, immutable assets, no-store config.js) |
| browser, no session | lands on `/login?next=%2Fliving-enterprise%2Foffice%3Fa%3D1`; no canvas mounted |
| browser, session | app renders at `/living-enterprise/office`; no 4xx/5xx under `/living-enterprise/`; GLB 200 `model/gltf-binary`; reload of the deep link stays |
| portal sidebar | `nav a[href="/living-enterprise/"]` present; click ⇒ full-page load of the 3D app |

Found and fixed on the way: nested locations inherited `expires 0` from `/living-enterprise/` and sent a second `Cache-Control: max-age=0` next to `immutable` → `expires off` in each nested block.

## Files

| File | Change |
|---|---|
| `infra/docker/ui-v2.Dockerfile` | new stage `build-living-enterprise` (`node:24-alpine`, `npm ci`, `npm run build -- --mode portal`); final stage copies its `dist` to `/usr/share/nginx/html/living-enterprise` |
| `infra/docker/ui-v2-nginx.conf` | `location = /living-enterprise` (301) + `location /living-enterprise/` (SPA fallback to `/living-enterprise/index.html`, nested `assets/` immutable, `brand/` and `\.glb$` no-cache, `.glb` ⇒ `model/gltf-binary`). Existing locations untouched |
| `.dockerignore` | `apps/living-enterprise/{dist,dist-demo,tmp,test-results,playwright-report,.vite}` (`**/node_modules` already there); `src/`, `public/models/worker.glb`, `public/brand/**` stay in the context (~4.5 MB) |
| `apps/living-enterprise/vite.config.ts` | `base: mode === "portal" ? "/living-enterprise/" : "/"` |
| `apps/living-enterprise/src/adapters/session.ts` (new) + `session.test.ts` (new, 21) | `SESSION_URL`, `LOGIN_PATH`, `SESSION_TIMEOUT_MS` 10 s, `loginUrl`, `returnPath`, `hasPortalSession`, `decideGate`, `requirePortalSession` |
| `apps/living-enterprise/src/main.tsx` | renders only after `requirePortalSession(import.meta.env.DEV)` resolves true; `BrowserRouter basename` from `BASE_URL` |
| `services/ui-v2/src/lib/nav.ts` + `nav.test.ts` | `LIVING_ENTERPRISE_PATH`, `NavItem.fullPage`, item "Văn phòng số" after `/insights` (no capability, icon `Building2`), `safeInternalPath`, `fullPageTarget`, `isFullPagePath`; tests: order, item shape, 12 rejects |
| `services/ui-v2/src/components/AppShell.tsx` + `AppShell.nav.test.tsx` | `fullPage` items render a plain `<a href>` (P4 comment); test: href, no `aria-current`, click does not change the router route — *coordinator approved* |
| `services/ui-v2/src/pages/Login.tsx` + `Login.test.tsx` | password login: `fullPageTarget(next)` ⇒ `window.location.assign` (P4 comment); else router as before, invalid `next` ⇒ `/`; tests for `/living-enterprise/office?a=1` and the five rejects the coordinator listed — *coordinator approved with the no-open-redirect condition* |
| `services/ui-v2/src/i18n/en/shell.json`, `src/i18n/vi.json` (generated) | `nav.living-enterprise`: "Digital office" / "Văn phòng số" |
| `docs/specs/living-enterprise.html` | Round-3 addendum only: Changelog line, R-33, §Design (inline SVG sequence, IA, deploy path, G3, autonomous decisions), §Tasks T-20 with evidence, §Verification |
| `docs/guide/user-guide.html` (vi) | screen map 19 → 20 rows, sidebar table row, new `#digital-office` subsection |
| `docs/guide/agentops-user-guide.html` (en) | TOC entry + new `#s2-digital-office` subsection |

## Auth flow (sequence)

1. A user clicks **Văn phòng số** in the portal sidebar: a plain `<a href="/living-enterprise/">`, so the browser does a full-page GET. The same applies to a shared deep link such as `/living-enterprise/office`.
2. Ingress `/` → ui-v2 nginx → `location /living-enterprise/` → the app's `index.html` + hashed assets.
3. `main.tsx` calls `requirePortalSession(import.meta.env.DEV)` → `GET /bff/auth/session` (same origin, `credentials: include`, `cache: no-store`, 10 s timeout). The BFF route answers 200 `{authenticated:false}` without a session, 200 `{authenticated:true,user}` with one, 5xx on its own store failure (`services/bff/src/authRoutes.ts`).
4. Only `200` + `authenticated === true` ⇒ the React tree mounts (router `basename=/living-enterprise`). Live Mode then reads `/bff/api/*` with the same cookie (`liveAdapter.ts`, unchanged).
5. Anything else (false, 4xx, 5xx, network, timeout, non-JSON) ⇒ `location.replace("/login?next=<pathname+search+hash>")`; nothing renders.
6. Portal login: password ⇒ `fullPageTarget(next)` accepts only a safe internal path under a `fullPage` nav entry ⇒ `location.assign(next)`; SSO ⇒ `/bff/auth/oidc/start?next=` ⇒ BFF `safeNextPath` ⇒ 302 back. Either way the browser is back at step 2, now with a session.
7. Dev: `npm run dev` has no BFF; the gate passes when `dev && import.meta.env.DEV`. Vite makes `import.meta.env.DEV` the literal `false` in every build, so the branch is removed from the image (verified: no `dev_bypass` in the bundle).

## How it deploys on merge

No script change. Merge into `ci` ⇒ GitLab job `deploy-eks` (`.gitlab-ci.yml`) ⇒ `scripts/ci/deploy-eks.sh` ⇒ `scripts/deploy-fast.sh --target eks all` (default targets include `ui-v2`) ⇒ in-cluster BuildKit builds `infra/docker/ui-v2.Dockerfile` with the repo root as context (`BASE_REGISTRY=docker.io/library` in the cluster) ⇒ push `frt/agentos/agentos-ui-v2:dev-<sha12>` ⇒ `kubectl set image deployment/agentos-ui-v2`. The ui-v2 Ingress already owns `/` on the portal host, so `/living-enterprise/` reaches the same nginx pod; `/bff` keeps its own Ingress. Build time grows by one parallel stage (app `npm ci` ≈ 430 MB node_modules, `vite build` ≈ 1 s locally).

## What the owner must check after deploy (through the real Ingress, G1.7)

1. Signed in to the portal CI: the sidebar shows **Văn phòng số** right after "Giá trị & điểm nghẽn" (after "Mẫu quy trình" for an account without `metrics.read`); click ⇒ the 3D office opens at `/living-enterprise/office` with the worker models (DevTools Network: `worker.glb` 200 `model/gltf-binary`).
2. In a private window, open `https://<portal host>/living-enterprise/office` ⇒ portal **Đăng nhập** page; sign in with password ⇒ back on the office. Repeat with the company SSO button.
3. In the office: Cài đặt ⇒ Live ⇒ figures load from `/bff/api/*` (no `unauthorized` banner).
4. Reload `/living-enterprise/economy` ⇒ still the app (not the portal "Không tìm thấy").
5. Sign out of the portal, then reload the office ⇒ back to Đăng nhập.
6. Pod log of `agentos-ui-v2`: no nginx error on start (`kubectl --context eks-agentos-dev logs -n agentos deploy/agentos-ui-v2`).

## Autonomous decisions / notes for the orchestrator

- `node:24-alpine` for the new stage, not the portal's `node:20-alpine`: lockfile engines need Node ≥ 22 (`camera-controls`, `vitest`). Node 24 is what every local gate ran on; Node 26 became Active LTS on 2026-10-28 and Node 24 is Maintenance LTS (patched to 2028). Moving to 26 is a later, separate change. If the harbor mirror lacks `node:24-alpine`, only an out-of-cluster build would notice (the cluster builder uses docker.io).
- Base path by `--mode portal` (no new env var, G5). Dockerfile uses `npm ci` (lockfile verified in sync) rather than the portal stage's `npm install`.
- Placement after `/insights` keeps the R-10 positional test of `nav.test.ts` intact; the full-order assertion was updated with the new entry.
- **Windows-only pre-existing defect, not fixed (out of scope, worth an issue):** `scripts/build-fe-i18n.mjs` `load()` compares `resolve()` (backslashes) with Vite's forward-slash module id, so on Windows the catalogs are not swapped: `npm run build` in `services/ui-v2` fails at `check:bundle-i18n` and the built portal shows build ids instead of labels. The Linux image is unaffected. The vite build itself completed, which is what the static check used (sidebar link located by `href`).
- Temporary files: `tmp/r33-image/` (both dists), `tmp/r33-nginx/` (nginx 1.28.0 + `gen.ps1` + `browser-check.mjs`) are kept under the git-ignored `tmp/` so the check can be rerun: `powershell -File tmp/r33-nginx/gen.ps1`, start `tmp/r33-nginx/nginx-1.28.0/nginx.exe`, then from `apps/living-enterprise` copy and run `browser-check.mjs`; stop with `nginx.exe -s quit`. nginx is stopped now. `services/ui-v2/node_modules` was installed with `npm ci` (it was missing).
- G9: my diff has no secret, token or PII (the only cookie value is `local-check` in a tmp script). The orchestrator still scans the staged diff before commit.
