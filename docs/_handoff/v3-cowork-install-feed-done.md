# v3 · RAI Cowork — AGENT `update-feed` (DONE)

> Agent: `update-feed` · Repo `/Users/koi/Documents/workspaces/agentos` (origin verified → `aix-bo/agentos.git`) · HEAD `35e4362`
> 2026-10-17 · Spec `docs/specs/v3-digital-workforce.html` (T-5, T-8) · Brief `docs/_handoff/v3-chang1-wave1-brief.md`
> Rules applied: §0 (harness tier), §4, §5 (PG/MinIO, prod-like, E2E on kind), §6 (code health), §9 (secret scan), §13 (change discipline)
> **NO commit, NO push** — the 3 files below are untracked/new on the working tree.

## STATUS

| Deliverable | State |
|---|---|
| Update feed hosted at `https://agentos.test:8443/cowork/updates/` | ✅ **live and verified through the ingress** |
| Artifact + manifest in MinIO (not local FS), read-only through the edge | ✅ verified (`200` on GET, `403` on PUT/DELETE/POST) |
| `scripts/cowork-release.sh` (bump · build+sign · upload · publish · verify · `--install`) | ✅ written, `bash -n` + `shellcheck` clean, guards + gates exercised |
| A real signed release published end-to-end | ⛔ **blocked** — the app is not update-capable yet (no `plugins.updater`, `bundle.active:false`, no `tauri-plugin-updater`). Those fields live in `apps/cowork/src-tauri/**`, owned by another agent → **IR-1**. The script refuses loudly instead of publishing an unverifiable feed. |

Net: **the infrastructure half of T-5/T-8 is done and provable**; the app-side half needs IR-1 (3 small edits) before the first real `.app.tar.gz` can be published. The feed already serves a sample manifest, so IR-1 can be validated the moment it lands.

---

## FILES CHANGED (exactly these — `git status` shows no other file touched by me)

```
?? infra/k8s/local/cowork-updates.yaml          (new, 309 lines)
?? scripts/cowork-release.sh                    (new, 490 lines — §6.2 budget 500 ✅, executable)
?? docs/_handoff/v3-cowork-install-feed-done.md (this file)
```

`apps/cowork/**`, `contracts/generated/**`, `infra/helm/bootstrap/install-all.sh` also appear modified in `git status` — **those are other agents' concurrent work, not mine.** Proof: `git diff -U0` on the three version-bearing files shows **no `version` line changed** and all three still read `0.1.0`; `install-all.sh` was already ` M` before I looked (the kc-ingress agent added `keycloak-ingress.yaml` at line 199).

---

## Step 0 — guard + recon

```
git -C /Users/koi/Documents/workspaces/agentos remote get-url origin
→ https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos.git   ✅
```

| Fact | Evidence (command) |
|---|---|
| MinIO in `agentos-infra`, svc `minio:9000`, standalone, **console disabled** | `kubectl get svc -n agentos-infra` · `bootstrap/values/minio.values.yaml` (`console.enabled: false`) |
| Only bucket was `agentos-artifacts` | `mc ls` inside the pod |
| `mc` already in the MinIO pod at `/opt/bitnami/minio-client/bin/mc` | `kubectl exec … -- command -v mc` |
| Root creds are mounted as **files** (`MINIO_ROOT_USER_FILE`, `MINIO_ROOT_PASSWORD_FILE` → `/opt/bitnami/minio/secrets/*`), secret keys `root-user`/`root-password` | `kubectl get deploy minio -o jsonpath` (names only; **no value printed anywhere**) |
| Host `agentos.test` ingresses: api, api-metrics-deny, bff, bff-metrics-deny, edge-gateway, ui-v2 (`/` Prefix, no rewrite); `s3.agentos.test` → minio | `kubectl get ingress -A` + `-o json` |
| **nginx snippet annotations disabled cluster-wide** (CVE-2021-25742) | header of `agentos-api/templates/ingress-metrics-deny.yaml` |
| No default-deny NetworkPolicy in ns `agentos`; every workload carries its own | `kubectl get networkpolicy -n agentos -o json` |
| `~/.tauri/` absent ⇒ updater key not generated | `ls -la ~/.tauri/` |

## Step 1 — Context7 (rules §2 / G3, mandatory)

`/websites/tauri_app` → `tauri.app/plugin/updater` + `tauri.app/distribute/sign/macos`:

| Verified | Result |
|---|---|
| Static-JSON required keys | `version`, `platforms.<OS-ARCH>.url`, `platforms.<OS-ARCH>.signature`; `notes`/`pub_date` optional, `pub_date` **RFC 3339** |
| `signature` semantics | **the CONTENT of the `.sig` file — "A path or URL does not work!"** |
| Platform key | `OS` ∈ {linux,darwin,windows} × `ARCH` ∈ {x86_64,aarch64,i686,armv7} ⇒ **`darwin-aarch64`** for this Mac (`uname -m` = arm64) |
| Validation order | *"Tauri validates the whole file before checking the version field"* ⇒ ship only the platform that has an artifact; **no empty stubs** |
| Artifact generation | `bundle.createUpdaterArtifacts: true` (v2) or `"v1Compatible"` |
| macOS outputs | `target/release/bundle/macos/<name>.app`, `<name>.app.tar.gz`, `<name>.app.tar.gz.sig` |
| Signing env | `TAURI_SIGNING_PRIVATE_KEY` accepts **a path or the content**; optional `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`; key made by `tauri signer generate` |
| Ad-hoc code signing | `APPLE_SIGNING_IDENTITY` / `bundle.macOS.signingIdentity` = pseudo-identity **`-`**; docs note this is *"useful on ARM (Apple Silicon) devices, where code-signing is required for all apps from the Internet"* — matches B's "ad-hoc sign chạy trên máy này" |

Versions in play (already pinned by the app): `@tauri-apps/cli` 2.12.3, `@tauri-apps/api` 2.12.4, `tauri` 2.12.4. IR-1 adds `tauri-plugin-updater = "2"` (resolve the exact patch at that time).

## Step 2 — serving tier → see **AD-1**

## Step 3 — manifest applied + verified

```
kubectl --context kind-agentos apply -n agentos -f infra/k8s/local/cowork-updates.yaml
→ configmap/cowork-updates-nginx, deployment/cowork-updates, service/cowork-updates,
  ingress/cowork-updates, networkpolicy/cowork-updates   created
rollout status → deployment "cowork-updates" successfully rolled out
kubectl get pods -n agentos -l app=cowork-updates → 1/1 Running, restarts=0
```

Bucket — every `mc` call ran **inside** the MinIO pod, so root credentials never reached this machine and were never printed:

```
mc mb --ignore-existing loc/cowork-releases          → Bucket created successfully
mc anonymous set download loc/cowork-releases/updates
mc anonymous list loc/cowork-releases                → cowork-releases/updates* => readonly
```

## Step 4 — `scripts/cowork-release.sh`

Flow: `assert_repo` (origin) → `assert_v3_target` (refuses any target containing `agentops`) → `assert_host` (Darwin/arm64 + required tools) → `check_updater_prereqs` → `load_signing_key` → version write → `tauri build` (ad-hoc signed) → `resolve_artifacts` → `ensure_bucket` → **upload artifact → then manifest** → `verify_feed` → optional `--install`.

```
./scripts/cowork-release.sh [--bump patch|minor|major | --version X.Y.Z]
                            [--notes "…"] [--install] [--no-build] [--dry-run]
```

Overridable env: `COWORK_FEED_BASE`, `COWORK_FEED_RESOLVE`, `COWORK_RELEASE_BUCKET`, `KUBE_CONTEXT`, `INFRA_NAMESPACE`, `TAURI_SIGNING_KEY_FILE`, `APPLE_SIGNING_IDENTITY`.

---

## AUTONOMOUS DECISIONS

**AD-1 — a 23 MB nginx proxy, not an ingress rewrite straight to MinIO.**
The exit gate requires PUT/DELETE to be refused. ingress-nginx cannot express "GET yes, PUT no" on one path without snippet annotations, which are **disabled cluster-wide**; the repo's other edge-deny (`denylist-source-range: 0.0.0.0/0`, used for `/api/metrics`) denies by **source**, not method. That left: rely only on the MinIO anonymous policy, or own the method gate in config we control. Chose the latter and kept the policy as an independent second layer:

- layer 1 (`cowork-updates` nginx): `limit_except GET HEAD { deny all; }` → 403 before the object store is touched;
- layer 2 (bucket): anonymous policy grants read on `updates*` **only**.

So a mis-set bucket policy alone cannot make the feed writable, and a bug in the proxy alone cannot either. The bucket + prefix are baked into `proxy_pass`, so no request through this host can address another bucket. `Authorization` is stripped on the way in (a stray credential cannot be replayed to reach a privileged S3 op), and `x-amz-*`/`Server` are hidden on the way out. Cost of the extra layer: one 10m-CPU/16Mi pod using an image already warm in the node.

**AD-2 — bucket lifecycle lives in the script (`ensure_bucket`), not a k8s Job.**
`mc` is already inside the MinIO pod *with the credentials mounted as files*, so `kubectl exec` + `mc` keeps root credentials in the pod. A Job would need the secret projected somewhere new for no gain. `mb --ignore-existing` + `anonymous set download` are idempotent, so it is safe on every release.

**AD-3 — image pinned by digest, not just tag.**
`nginxinc/nginx-unprivileged:1.29-alpine@sha256:0c79d56a…fbe6`. This pod sits on the public edge; a mutable tag is a supply-chain hole (rules §6 "pin/lock versions"). Digest read off the running pod after the first pull. Tradeoff: an offline cluster needs that digest cached — it now is, and the fallback `kind load` is in the manifest header.

**AD-4 — object key is `rai-cowork-<version>-aarch64.app.tar.gz`, not the product name.**
Tauri names the bundle `RAI Cowork.app.tar.gz` (with a space). Rules §13.1 requires object-store keys to be English ASCII lowercase kebab-case, and a space would mean `%20` in the feed URL. The script maps product-name → key at upload.

**AD-5 — artifact uploaded BEFORE the manifest.**
A client polling mid-release must see the old version, never a new version whose bundle 404s. Enforced by ordering in `publish()` and called out in the script header.

**AD-6 — the prereq gate runs before any file mutation.**
Found while exercising the script: with the gate after `write_version`, `--bump patch` on a not-yet-update-capable app would bump three files and *then* fail, leaving the tree carrying a version for a release that was never built. Reordered to fail before side effects.

**AD-7 — feed on the existing host, no new hostname** (B's OQ-2 decision for local, applied to `/cowork/updates`). `/cowork/updates` is a longer prefix than the portal's `/`, and ingress-nginx orders prefix locations by descending length, so it wins **without touching the `agentos-ui-v2` chart**. Verified: portal `/` still 200, `/api/healthz` still 200.

---

## EXIT GATE — evidence

```
=== apply manifest ===
configmap/cowork-updates-nginx created · deployment.apps/cowork-updates created
service/cowork-updates created · ingress.networking.k8s.io/cowork-updates created
networkpolicy.networking.k8s.io/cowork-updates created
deployment "cowork-updates" successfully rolled out        → 1/1 Running, restarts=0

=== sample latest.json + fake artifact uploaded ===
mc ls -r loc/cowork-releases/
  [2026-10-17 00:50:27 UTC]   422B STANDARD updates/latest.json
  [2026-10-17 00:50:27 UTC]   372B STANDARD updates/rai-cowork-0.1.0-aarch64.app.tar.gz

=== GET through the ingress (no /etc/hosts entry, no sudo) ===
curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/cowork/updates/latest.json
  latest.json     http=200 ctype=application/json          ← correct content-type
  artifact        http=200 ctype=application/gzip
  (body is valid Tauri v2 static JSON: version/notes/pub_date/platforms.darwin-aarch64.{signature,url})

=== writes refused through the ingress ===
PUT    → 403        DELETE → 403        POST → 403        PATCH → 403
proxy log: "access forbidden by rule, … request: \"PUT /cowork/updates/latest.json\"" → 403

=== no listing, no prefix escape ===
GET /cowork/updates/?prefix=                     → 404  (no bucket listing)
GET /cowork/updates/../../agentos-artifacts/     → 200 but that is the PORTAL SPA, not MinIO:
    sha256 identical to GET /  (fa5ec3a53d0fd52c), content-type text/html, no x-amz-* headers,
    and NOTHING in the cowork-updates access log — curl normalises `..` client-side so the
    request never reached this path. Same for the %2e%2e%2f form (ingress-nginx normalises
    before routing). ⇒ no cross-bucket read.

=== script gates ===
bash -n scripts/cowork-release.sh                → syntax OK
shellcheck scripts/cowork-release.sh             → CLEAN (rc=0)
wc -l                                            → 490 (§6.2 budget 500 ✅)
./scripts/cowork-release.sh --nope               → ✗ unknown argument
./scripts/cowork-release.sh --version X --bump p  → ✗ use either --version or --bump, not both
./scripts/cowork-release.sh                      → ✓ repo verified → ✗ prereq gate, exit=1,
                                                   nothing built, nothing uploaded, versions still 0.1.0

=== version-rewrite path verified in isolation (unreachable while the gate blocks) ===
ran the embedded rewrite on temp copies, 0.1.0 → 0.2.0:
  package.json      exactly 1 changed line
  tauri.conf.json   exactly 1 changed line
  Cargo.toml        exactly 1 changed line   (dependency versions tauri 2.12.4 / serde 1.0.229 intact)
  non-semver "0.2"  refused

=== security scan (rules §9) ===
bash scripts/secret-scan.sh <my 3 files>         → BLOCK=0 WARN=0 INFO=0 · CLEAN
```

---

## INTEGRATION REQUESTS

**IR-1 — make the app update-capable** (owner: the agent holding `apps/cowork/src-tauri/**`). Until this lands, `cowork-release.sh` refuses by design. `apps/cowork/src-tauri/tauri.conf.json`:

```json
"bundle":  { "active": true, "targets": "all", "createUpdaterArtifacts": true },
"plugins": { "updater": { "pubkey": "<content of ~/.tauri/rai-cowork-updater.key.pub>",
                          "endpoints": ["https://agentos.test:8443/cowork/updates/latest.json"] } }
```

`src-tauri/Cargo.toml`: `tauri-plugin-updater = "2"` · `src-tauri/src/lib.rs`: `.plugin(tauri_plugin_updater::Builder::new().build())` · capability: the updater permissions for the window that triggers the check.

Also needed once, by a human (**never commit the private half**):
```bash
mkdir -p ~/.tauri && cd apps/cowork && npx tauri signer generate -w ~/.tauri/rai-cowork-updater.key
```
⚠ The feed is HTTPS with a **self-signed** cert. Tauri's updater uses the system TLS stack and will reject it unless the cert is trusted in the login keychain, or the endpoint is `http://`, or a dev-only danger flag is set. **Whoever implements IR-1 must decide this explicitly** — it is a security decision, not a detail, and I did not pick it for them. Trusting the local cert in the keychain is the option that keeps TLS verification on.

**IR-2 — one apply line in `infra/helm/bootstrap/install-all.sh`** (owner: the kc-ingress agent, who already has that file modified — I deliberately did not touch it). Add next to the existing local-manifest applies, mirroring their line 199 pattern but in the **app** namespace:

```bash
# Cowork update feed (read-only MinIO front door) — see infra/k8s/local/cowork-updates.yaml
kc apply -n "$APP_NS" -f "$REPO_ROOT/infra/k8s/local/cowork-updates.yaml"
```
Place it after the `agentos-*` helm loop. Without it the feed survives restarts but not a cluster rebuild.

**IR-3 — `infra/k8s/local/README.md`** (not in my file boundary): its header still says these manifests target the **v2** cluster `ho-agentops` / ns `ho-agentops-infra`, which is stale for this tree and actively misleading next to a v3 manifest. Add `cowork-updates.yaml` to the apply order (ns `agentos`, not `agentos-infra`) and correct the cluster names.

---

## BOUNDARY CONTRACTS (read both sides — rules §8.5)

| Contract | Both sides checked | Result |
|---|---|---|
| `latest.json` shape ↔ Tauri updater parser | generator in `build_manifest()` ↔ Context7-verified contract | field-by-field match; `signature` is file **content**; `pub_date` RFC 3339; only `darwin-aarch64` present (whole-file validation) |
| ingress path ↔ nginx `location` | `path: /cowork/updates` Prefix ↔ `location /cowork/updates/` + `= /cowork/updates` 301 | no rewrite annotation, so nginx receives the full path; trailing-slash form handled; **traced one value E2E**: `latest.json` published → fetched 200 `application/json` with matching body |
| nginx `proxy_pass` ↔ MinIO key layout | `…/cowork-releases/updates/` ↔ `mc cp … loc/cowork-releases/updates/<key>` | prefix swap lands on the real key; verified by a successful GET of both objects |
| Content-Type ↔ `mc --attr` | upload sets it ↔ edge returns it | `application/json` / `application/gzip` confirmed at the client |
| Ingress precedence ↔ portal `/` | new Prefix `/cowork/updates` ↔ `agentos-ui-v2` Prefix `/` | longer prefix wins; portal `/` and `/api/healthz` both still 200 |
| NetworkPolicy ↔ actual traffic | policy allows ingress-nginx→8080, egress DNS + minio:9000 ↔ pod serves and reaches MinIO | pod 1/1 Running and serving ⇒ allowlist is sufficient, not over-broad |

## SECURITY REVIEW (§6.5, §8.6 step 5)

Read-only enforced at two independent layers (AD-1) · `Authorization` stripped inbound · bucket+prefix baked into `proxy_pass` (no cross-bucket addressing; `?prefix=` → 404, no listing) · `readOnlyRootFilesystem: true`, `runAsNonRoot: true` (uid 101), `allowPrivilegeEscalation: false`, all capabilities dropped, `seccompProfile: RuntimeDefault`, every writable path an emptyDir under `/tmp` · default-deny NetworkPolicy with a minimal allowlist · image pinned by digest · `client_max_body_size 1k` caps a hostile body at the edge · MinIO console disabled chart-wide and its write API never addressable through this host · **no credential is read, printed, or copied to this machine** — `mc` runs in the pod against mounted credential files, and the signing key is passed to Tauri **by path**, never by value · secret scan CLEAN.

Residual, by design and recorded: the feed is **unauthenticated** (anonymous GET). That is what an update feed is, and it carries only signed release artifacts whose authenticity the client verifies with the minisign public key — the confidentiality of a release binary is not the control here. If B wants the artifact non-public on a shared cluster, that is a separate decision (signed URLs or an authenticated endpoint) and would change the Tauri endpoint config.

## NOTES / DEBT (for the orchestrator's ledger)

1. **P3** — `nginx` resolves the MinIO service name at startup and caches it; if the `minio` Service is ever recreated with a new ClusterIP, `rollout restart deploy/cowork-updates` is needed. Acceptable on a dev cluster, and it fails loud (502) rather than silently serving stale bytes.
2. **P3** — the sample `latest.json` now on the feed carries `"signature": "SAMPLE-NOT-A-REAL-SIGNATURE"` and `version 0.1.0`. It is labelled as a sample in its own `notes`. The first real `cowork-release.sh` run overwrites it. Do not point a real client at the feed before then — it would fail signature verification (correctly).
3. **P2** — no automated test asserts the feed's read-only property on a schedule; today it is asserted by `verify_feed()` on every release and by this handoff's exit gate. A cheap follow-up is to fold those three curls into the golden/E2E lane.
4. Pre-existing reds: none encountered; I ran no backend/FE test suite (nothing I touched is covered by one — the deliverables are a k8s manifest and a shell script, both gated by `kubectl apply`, `bash -n`, `shellcheck`, and live curls).

## HOW TO USE (once IR-1 lands)

```bash
cd /Users/koi/Documents/workspaces/agentos
./scripts/cowork-release.sh --bump patch --notes "thử lại UC nghỉ phép" --install
# → bumps 3 files, builds ad-hoc-signed, uploads artifact then manifest,
#   verifies the feed through the ingress (200 + content-type + version match + PUT→403),
#   installs into /Applications, prints the feed + artifact URLs.
```

Continuous updates afterwards: `./scripts/cowork-release.sh --bump patch` — the running app picks the new version up from the feed on its next check.
