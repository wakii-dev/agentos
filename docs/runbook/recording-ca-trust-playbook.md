# Playbook — Enable browser recording on UAT → PROD via corporate CA trust

> **Ledger:** TD-0054 · **Technical detail:** `docs/runbook/browser-tls-corporate-ca.md`
> **This doc = the orchestration:** WHO does WHAT, in what order. Do it on **UAT first** so PROD is not a surprise.
>
> **Goal:** browser recording/replay works on UAT (then PROD) **with TLS validation ON** — no cert bypass — by trusting the FPT egress-proxy CA inside the 3 browser images.

---

## 0. Do we need to CODE? — barely, and the CA is NOT in the image

> **Rotation constraint (a Tú):** the proxy CA rotates ~every 6 months → **do not bake it into
> the image/source** (rebuild-on-rotation + golive-miss risk). The CA is delivered as a
> **ConfigMap (or Vault→ESO), mounted at runtime**; rotation = update ConfigMap + rolling restart.

| Layer | Change? | Who | Note |
|-------|---------|-----|------|
| **App logic (Python/TS)** | ❌ **NO** | — | Plumbing already exists; with the CA trusted, `page.goto` validates. |
| **Cert in source/image** | ❌ **NO** (a Tú's point) | — | Cert lives in a **ConfigMap/Vault**, rotatable independently of the image. |
| **Infra (one-time, stable, no cert)** | ✅ small | Backend | A `seed-proxy-ca.sh` (no-op if nothing mounted) + entrypoint wrap + `libnss3-tools` in 3 images + a Helm ConfigMap mount (`optional: true`). Safe to land now — no-op until a cert ConfigMap exists. |
| **Contingency app code** | ⚠️ maybe | Backend | `--use-system-ca` launch arg, ONLY if verify still fails. |

Detail: technical runbook **§4A** (mount + startup-seed, rotation-safe). §4B (bake) is a fallback only.

---

## 1. Roles (RACI)

| Role | Person | Owns |
|------|--------|------|
| **D — DevOps** | (ops) | Obtain the CA cert; set `env.ci`/UAT env; build+deploy images; run cluster verify. |
| **M — Backend (Maker)** | Kiro/dev | The Dockerfile block + cert commit; the contingency launch-arg if needed. |
| **A — Approver** | KhoiPD | Review the security posture (bmad L3+ for PROD); sign off UAT then PROD. |
| **QA** | (tester) | Drive a real record+replay through the UAT UI; confirm no `ERR_CERT_*`. |

---

## 2. UAT — step by step (do this first)

| # | Owner | Action | Done when |
|---|-------|--------|-----------|
| 1 | **D** | **Obtain the proxy CA** — `openssl s_client -showcerts -connect hoadondientu.gdt.gov.vn:443` from a box behind the proxy; take the self-signed root (recipe + 2 other methods: runbook **§3**). Then **deliver it as a ConfigMap** (NOT committed to git): `kubectl create configmap agentops-proxy-ca -n ho-agentops --from-file=fpt-proxy-ca.crt=./ca.crt …` (or Vault→ESO). | ConfigMap `agentops-proxy-ca` exists on UAT; `openssl x509` shows issuer==subject + CA:TRUE + no PRIVATE KEY. |
| 2 | **M** | **Add the trust wiring (one-time, no cert in source)** — `infra/scripts/seed-proxy-ca.sh` + entrypoint wrap + `libnss3-tools` in the 3 images + a Helm ConfigMap mount (`optional: true`). Detail: runbook **§4A**. Safe to land now — no-op until the ConfigMap exists. | 3 Dockerfiles + Helm updated, MR opened; CI/local still boot (mount optional). |
| 3 | **D** | **Build + push the 3 images**, deploy to the **UAT** cluster. | 3 pods Running on UAT with the new image tags. |
| 4 | **D** | **Set UAT env** on api+worker: `AGENTOPS_ENVIRONMENT=uat` and **`AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS=false`** (or unset — we want to prove the CA, not the bypass). | `kubectl exec … -- printenv` shows the two values. |
| 5 | **QA** | **Verify** — record a portal login through the UAT UI, then replay. Check logs: `kubectl logs deploy/agentops-worker \| grep ERR_CERT` must be **empty**; also `agentops-browser-worker`. | Record + replay succeed, **zero `ERR_CERT_*`** with the bypass OFF. |
| 5b | **M** | **Only if step 5 shows `ERR_CERT_*`:** add `chromium.launch(args=["--use-system-ca"])` to the in-process launch sites (api/worker); for the pool path, confirm the nssdb seed (technical runbook §4 caveat). Redeploy → re-verify. | Step 5 passes. |
| 6 | **A** | **Sign off UAT.** | TD-0054 note updated: "verified on UAT with bypass OFF". |

**Result:** UAT records with full cert validation, no bypass. You now have the exact recipe proven end-to-end.

---

## 3. PROD — same steps, de-risked (now that UAT proved it)

Repeat §2 with PROD values, plus the governance gate:

| # | Owner | Action |
|---|-------|--------|
| 1 | **D** | Same cert (same corp proxy) — reuse `infra/certs/fpt-proxy-ca.crt`. If PROD egress uses a *different* proxy/CA, extract that one too and add both. |
| 2 | **A** | **bmad L3+ approval** — PROD security posture change needs the Approver + Responsible-AI checklist (`bmad.md`). |
| 3 | **D** | Deploy the (already-built, UAT-proven) images to PROD; `AGENTOPS_ENVIRONMENT=production`, bypass flag **OFF/unset** (prod refuses the bypass by design — nothing to disable). |
| 4 | **QA** | Same verify as UAT step 5, on PROD. |
| 5 | **A** | Sign off; flip **TD-0054 → Done**. |

Because the image + recipe are identical to UAT, PROD is a deploy + verify, not a discovery — that's the whole point of doing UAT first.

---

## 4. After it works — retire the bypass everywhere

Once UAT (and PROD) pass with the bypass OFF:
1. Remove `AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS` from **all** env (ci/uat/prod) — the CA trust replaces it.
2. Flip **TD-0055 → Done** and **TD-0054 → Done** in `docs/techdebt/TECHDEBT.md` (evidence: image commit + UAT/PROD verify session).
3. The `apply_tls_opts` helper stays (harmless no-op when the flag is unset) — or remove its wiring in a cleanup MR.

---

## 5. Quick reference — the one-liners

```bash
# D — extract the CA (from behind the proxy)
openssl s_client -showcerts -connect hoadondientu.gdt.gov.vn:443 </dev/null 2>/dev/null > chain.pem
#   → find the cert whose issuer == subject (self-signed root) = the proxy CA. (runbook §3 auto-splits it.)

# M — verify before commit (public cert only)
openssl x509 -in infra/certs/fpt-proxy-ca.crt -noout -issuer -subject   # issuer==subject
grep -c "PRIVATE KEY" infra/certs/fpt-proxy-ca.crt                        # MUST be 0

# QA — verify on the cluster (bypass OFF)
kubectl exec -n ho-agentops deploy/agentops-browser-worker -- certutil -d "sql:$HOME/.pki/nssdb" -L | grep -i FPT   # CA present
kubectl logs -n ho-agentops deploy/agentops-worker --tail=200 | grep -i ERR_CERT                                   # must be empty
```

---

## 6. TL;DR for the team

- **UAT ≈ non-prod, so you have 2 paths:** the quick bypass (treat UAT like CI) OR this CA-trust. This playbook does the **CA-trust on UAT now** so PROD (which *must* use CA-trust, can't bypass) is a copy-paste, not a scramble.
- **CA is NOT baked into the image (a Tú's constraint):** it lives in a **ConfigMap/Vault**, mounted at runtime. **Rotation (~6 months) = update the ConfigMap + rolling restart — no image rebuild.** Add a 30-day expiry alert so a rotation is never missed.
- **Code?** No app logic; no cert in source. A stable one-time infra bit — `seed-proxy-ca.sh` + entrypoint + `libnss3-tools` in 3 images + a Helm ConfigMap mount (all no-op until the ConfigMap exists, so safe to land now).
- **The hard part is step 1** (extracting the cert) — runbook §3 has 3 concrete methods.
- **Order:** D extracts cert → makes ConfigMap → M lands the trust wiring (no cert) → D deploys UAT → QA verifies (bypass OFF) → A signs off → repeat PROD with L3+ approval.
