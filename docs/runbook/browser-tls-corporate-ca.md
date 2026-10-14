# Runbook — Trust the FPT corporate proxy CA in the browser images

> **Owner:** DevOps + Backend · **Ledger:** TD-0054 (durable) / TD-0055 (bridge) · **Supersedes:** MR !389 (dropped)
>
> **Goal:** make Playwright/Chromium in every AgentOps pod trust the FPT
> TLS-inspecting proxy's internal CA, so recording/replay stop failing
> `ERR_CERT_AUTHORITY_INVALID` **without** globally disabling TLS validation.

---

## 0. Decision (2026-07-24) — Option A: trust the FPT CA in the image

Chosen among the three options from the security review:

- **Option A — Trust the FPT proxy CA in the browser images** → ✅ **CHOSEN** (do §3–4, verify §6).
- **Option B — `ignore_https_errors` flag** → interim **CI-only bridge only** (§5); already
  shipped default-OFF; **remove once A lands** (TD-0055).
- **Option C — Egress bypass** (browser → internet direct, skipping the DLP proxy) → ❌ **REJECTED.**

**Why A over C (security):** this is FPT Retail **finance/tax** (regulated). Corporate egress
**must remain inspected** by the DLP / TLS-inspecting proxy — a browser pod that logs into the
Government tax portal (`hoadondientu.gdt.gov.vn`) and BI/finance portals must **not** bypass DLP.
Option C would remove that pod from egress inspection (a compliance/DLP gap). Option A keeps DLP
**and** full cert validation: only the single FPT CA is added to trust, so MITM detection is
preserved for every other cert. Residual: the proxy sees plaintext — already true by corp policy
for all egress, so A adds no new exposure.

**Why not B as the end state:** `ignore_https_errors` disables ALL cert validation on a path that
carries portal login credentials + session tokens (highest in-transit risk). Acceptable only as a
gated, temporary, CI-only bridge — never the durable posture, never prod.

> **Label note (avoid confusion):** earlier in this runbook the durable CA-trust is called
> "Layer B" and the ignore-flag is "Layer A". The DECISION above uses the **option letters from
> the security review**, where **Option A = trust the CA**. Concretely: **implement the durable
> CA-trust steps (§3, §4, §6).** The §5 "Layer A" ignore-flag is only the interim bridge.

---

## 1. Problem & root cause

The FPT corporate egress proxy performs TLS inspection: it re-signs every HTTPS
response with an **internal CA**. Chromium (bundled by Playwright) does not have
that CA in its trust store, so `page.goto()` fails with
`net::ERR_CERT_AUTHORITY_INVALID` on every portal from the CI pods.

Key facts (verified):
- The failure is in **Chromium's TLS engine** (`page.goto`), not the Node driver.
  `NODE_EXTRA_CA_CERTS` only affects Playwright's Node side (browser *downloads* /
  `APIRequestContext`) — it does **not** fix `page.goto`. (Playwright docs, Context7.)
- Playwright has **no per-context "trust this CA" option**. The only per-context
  lever is `ignore_https_errors` (blunt — disables ALL validation).
- Chromium runs in **three** images (all Debian, `playwright install chromium --with-deps`):
  | Image | Path | Chromium runs when |
  |-------|------|--------------------|
  | browser pool | `infra/browser-worker/Dockerfile` (`playwright run-server`) | pooled `connect()` — **CI default** |
  | worker | `infra/docker/worker.Dockerfile` | in-process replay fallback |
  | api | `infra/docker/api.Dockerfile` | in-process live recording fallback |
- Pooled `connect()` **cannot** pass Chromium launch args → an SPKI-pin launch flag
  is not an option for the pool. The CA must be trusted **inside the image**.

---

## 2. The two layers

| Layer | What | Where | Ledger |
|-------|------|-------|--------|
| **A — Bridge** (already coded) | Gated `ignore_https_errors`, default OFF, ON only on CI | `env.ci` flag `AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS` | TD-0055 |
| **B — Durable** (this runbook) | Trust the FPT CA in the 3 images; keeps MITM detection for non-proxy certs | Dockerfiles | TD-0054 |

Sequence: **A unblocks CI now** → **B is the real fix** → once B verified on CI, **turn A off**.

---

## 3. Prerequisite — obtain the CA certificate (concrete, self-service)

You need the **root CA cert that the FPT egress proxy uses to re-sign HTTPS** — a
*public* certificate (NOT a private key). You do **not** have to wait for a handoff;
DevOps can extract it directly with any ONE of the methods below. Save the result as
`infra/certs/fpt-proxy-ca.crt`.

### Method 1 — extract from the network with `openssl` (fastest)
Run from a machine/pod that reaches the internet **through the FPT proxy** (e.g. a CI pod,
or any laptop on the corp network). Connect to any external HTTPS site and dump the chain;
the **self-signed root at the end of the chain is the proxy CA**:

```bash
# 1. dump the full cert chain the proxy presents for an external site
openssl s_client -showcerts -connect hoadondientu.gdt.gov.vn:443 </dev/null 2>/dev/null > /tmp/chain.pem

# 2. split the chain into individual certs
csplit -z -f /tmp/cert- -b '%02d.pem' /tmp/chain.pem '/-----BEGIN CERTIFICATE-----/' '{*}' >/dev/null

# 3. find the SELF-SIGNED one (issuer == subject) — that is the proxy root CA
for f in /tmp/cert-*.pem; do
  iss=$(openssl x509 -in "$f" -noout -issuer); sub=$(openssl x509 -in "$f" -noout -subject)
  [ "${iss#issuer=}" = "${sub#subject=}" ] && { echo "ROOT CA => $f"; openssl x509 -in "$f" -noout -subject; cp "$f" ./fpt-proxy-ca.crt; }
done
# The Subject should name FPT / the proxy vendor (Zscaler / Palo Alto / Forcepoint / Fortinet…).
```
> If NO cert in the chain is self-signed, the proxy only injects an *intermediate* and the
> real root lives in the corp trust store → use Method 2. Put the **full chain** (root +
> intermediates) into the file if unsure — extra CAs are harmless.

### Method 2 — export from a corp machine's trust store (already installed there)
The proxy CA is normally pushed to every employee machine (that's why corp browsers work).
Export it:
- **macOS:** Keychain Access → *System Roots* / *System* → search "FPT" or the vendor name →
  right-click → Export → `.pem`. CLI: `security find-certificate -a -p /Library/Keychains/System.keychain > /tmp/roots.pem` then pick the FPT one.
- **Windows:** `certmgr.msc` → *Trusted Root Certification Authorities* → find the FPT/proxy CA →
  All Tasks → Export → **Base-64 encoded X.509 (.CER)**.
- **Linux corp box:** it's in `/etc/ssl/certs/` or `/usr/local/share/ca-certificates/` — grab the FPT one.

### Method 3 — ask the network/security team (with the exact words)
If you must request it, ask the team that owns the **egress/DLP proxy** for:
> "The **root CA certificate (public, PEM/.crt)** that the outbound TLS-inspection proxy uses
> to re-sign HTTPS. Not a private key, not a client cert — just the CA we need to add to trust."

### Verify you got the RIGHT thing before committing
```bash
openssl x509 -in fpt-proxy-ca.crt -noout -issuer -subject -dates    # issuer == subject (root); names FPT/vendor; not expired
openssl x509 -in fpt-proxy-ca.crt -noout -text | grep -A1 "Basic Constraints"   # must show CA:TRUE
grep -c "BEGIN CERTIFICATE" fpt-proxy-ca.crt    # >= 1
grep -c "PRIVATE KEY"       fpt-proxy-ca.crt    # MUST be 0  ← never commit a private key
```
- Only `CERTIFICATE` blocks → **safe to commit** to `infra/certs/fpt-proxy-ca.crt` (public cert).
- Prove it's actually the re-signer: `openssl verify -CAfile fpt-proxy-ca.crt /tmp/cert-00.pem` should say `OK`.

---

## 4. Layer B — trust the FPT CA (WITHOUT baking it into the image)

> **Rotation constraint (a Tú, 2026-08-17):** the proxy CA is rotated **~every 6 months**.
> Baking it into the image means an image rebuild on every rotation and a golive outage if a
> rotation is missed. **So the CA must live OUTSIDE the image** — in a ConfigMap (or Vault→ESO),
> mounted at runtime and seeded into trust at container start. Rotation then = update the
> ConfigMap + rolling restart, **no image rebuild, no source change**.

Chromium on Linux trusts CAs from the **NSS database** of the user that launches it
(`$HOME/.pki/nssdb`); tooling/Node also read the system store (`/etc/ssl/certs`). We seed
BOTH from a **mounted file** at startup.

### 4A — Runtime mount + startup seed (RECOMMENDED, rotation-safe)

**One-time, stable image change (NO cert):** ensure the 3 images have the seeding tool +
an entrypoint that seeds trust from a mounted path. Only `libnss3-tools` is added — never a cert.

```dockerfile
# infra/docker/api.Dockerfile, worker.Dockerfile, infra/browser-worker/Dockerfile
USER root
RUN apt-get update && apt-get install -y --no-install-recommends libnss3-tools ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY infra/scripts/seed-proxy-ca.sh /usr/local/bin/seed-proxy-ca.sh
RUN chmod +x /usr/local/bin/seed-proxy-ca.sh
USER <runtime-user>
# wrap the existing entrypoint: seed the CA (if mounted) THEN exec the real command
ENTRYPOINT ["/usr/local/bin/seed-proxy-ca.sh"]
CMD [<existing command>]        # e.g. playwright run-server … / uvicorn … / python -m services.runtime.worker
```

`infra/scripts/seed-proxy-ca.sh` (idempotent, no-op if nothing is mounted → safe on CI/local):
```bash
#!/usr/bin/env sh
set -e
CA="${AGENTOPS_PROXY_CA_PATH:-/etc/agentops/ca/fpt-proxy-ca.crt}"
if [ -s "$CA" ]; then
  # system store (curl / Node / update-ca-certificates)
  cp "$CA" /usr/local/share/ca-certificates/fpt-proxy-ca.crt 2>/dev/null && update-ca-certificates >/dev/null 2>&1 || true
  # Chromium NSS db of THIS (runtime) user — the store page.goto actually reads
  mkdir -p "$HOME/.pki/nssdb"
  certutil -d "sql:$HOME/.pki/nssdb" -A -n "FPT-Proxy-CA" -t "C,," -i "$CA" 2>/dev/null || true
fi
exec "$@"      # hand off to the real CMD
```

**Deliver the cert as a ConfigMap (rotatable, not in git):**
```bash
# DevOps, at deploy + on every rotation — from the extracted cert (runbook §3):
kubectl create configmap agentops-proxy-ca -n ho-agentops \
  --from-file=fpt-proxy-ca.crt=./fpt-proxy-ca.crt --dry-run=client -o yaml | kubectl apply -f -
```
Better: sync it from **Vault via ESO** (same mechanism as the app secrets) so a rotation in Vault
propagates automatically — the cert is public, but Vault gives you one rotation surface + audit.

**Helm — mount the ConfigMap into the 3 deployments** (values already parameterised per env):
```yaml
volumes:
  - name: proxy-ca
    configMap: { name: agentops-proxy-ca, optional: true }   # optional → CI/local without it still boot
containers:
  - volumeMounts:
      - { name: proxy-ca, mountPath: /etc/agentops/ca, readOnly: true }
```

**Rotation (every 6 months) — no rebuild:**
1. DevOps updates the ConfigMap (or rotates in Vault; ESO re-syncs).
2. `kubectl rollout restart deploy/agentops-{api,worker,browser-worker} -n ho-agentops`
   (or install **Stakater Reloader** to auto-restart on ConfigMap change → zero manual step).
3. New pods re-run `seed-proxy-ca.sh` → trust the new cert. Done.

**Miss-protection (REQUIRED, since it rotates):** alert **30 days before expiry**. A tiny probe:
```bash
# CronJob / metric: read the mounted cert's notAfter and alert if < 30d
openssl x509 -in /etc/agentops/ca/fpt-proxy-ca.crt -noout -checkend $((30*86400)) || echo "FPT proxy CA expires <30d — rotate"
```
Wire it into Prometheus/Grafana so a missed rotation pages BEFORE it breaks recording.

### 4B — Bake into the image (simplest, but rebuild on every rotation) — fallback only

Only if you cannot mount a ConfigMap. Same `certutil`/`update-ca-certificates` block, but
`COPY infra/certs/fpt-proxy-ca.crt …` into the image. **Downside a Tú flagged:** every 6-month
rotation needs a rebuild+redeploy of all 3 images, and a missed rotation is a golive outage.
Prefer 4A.

---

## 5. Layer A — the bridge flag (already implemented)

Code (branch `fix/khoipd-browser-tls-gated`): getter
`config_infra.get_browser_ignore_https_errors()` + shared helper
`services/runtime/browser_context_opts.apply_tls_opts()` applied at all 6 context sites.
Default **OFF**. Turn ON **only on CI** by adding to `env.ci` of the browser-running
services — the DevOps GitOps source of truth (**deploy.md §12**, do NOT live-patch):

```
# ci-configuration/bo/ho-agentops-{api,worker,browser-worker}.git : env.ci
AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS=true
```

Commit + redeploy. Verify the pod actually sees it (direct-env override can beat the
ConfigMap — deploy.md §12.1):

```bash
kubectl exec -n ho-agentops deploy/agentops-browser-worker -- \
  sh -c 'echo $AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS'   # -> true (CI only)
```

---

## 6. Verify Layer B on CI (with the bridge OFF)

The CA trust is proven only when recording/replay succeed **with the bridge flag
`false`** (local cannot reproduce — no TLS proxy; deploy.md E2E-on-cluster rule).

```bash
# 1) build + load the new images, deploy to the CI cluster
./scripts/deploy-fast.sh --helm api ui           # or the CI GitOps pipeline

# 2) confirm the CA is in the pool image's nssdb
kubectl exec -n ho-agentops deploy/agentops-browser-worker -- \
  certutil -d "sql:$HOME/.pki/nssdb" -L | grep -i FPT-Proxy-CA

# 3) with AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS=false (or unset), run a real
#    record + replay against a portal behind the proxy (e.g. longchauecom.frt.vn)
#    through the UI/flow, then check logs are clean:
kubectl logs -n ho-agentops deploy/agentops-worker --tail=200 | grep -i ERR_CERT   # must be EMPTY
kubectl logs -n ho-agentops deploy/agentops-browser-worker --tail=200 | grep -i ERR_CERT   # must be EMPTY
```

PASS = record + replay complete and **no** `ERR_CERT_*` with the bridge OFF.

---

## 7. Retire the bridge

Once section 6 passes:
1. Set `AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS=false` (or remove) in all three `env.ci`.
2. Redeploy CI; re-run section 6 to confirm still green (now purely on CA trust).
3. Flip **TD-0055 -> Done** in `docs/techdebt/TECHDEBT.md`; flip **TD-0054 -> Done** with
   the image commit + CI session as evidence.
4. Optional cleanup: keep the `apply_tls_opts` helper (harmless, flag defaults off) or
   remove its wiring in a follow-up — it's a no-op once the flag is gone.

---

## 8. Rollback

- **Image regression:** `kubectl rollout undo deployment/agentops-browser-worker -n ho-agentops`
  (+ `agentops-worker`, `agentops-api`).
- **CA wrong/expired:** revert the Dockerfile block + `infra/certs/fpt-proxy-ca.crt`,
  rebuild; the TD-0055 bridge (flag ON) keeps CI unblocked meanwhile.

---

## 9. Security notes

- Layer B **preserves** MITM detection: only certs chaining to the FPT CA (or genuinely
  valid public certs) are trusted; a rogue cert not signed by either is still rejected.
- Layer A is a **controlled** weakening: CI-only, fail-safe default, ledger-tracked to be
  removed. It must **never** be enabled in prod (governance: L3+ security posture — needs
  human Approver per `bmad.md`).
- Emit `ERR_CERT_*` **fail-loud** in logs/metrics rather than swallowing — pair with the
  `_record_fallback_total` Grafana alert proposed in TD-0051.
