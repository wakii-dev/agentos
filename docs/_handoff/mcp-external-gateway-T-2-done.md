# mcp-external-gateway — T-2 done (EA-spike, Stage A) · 2026-10-25

> Owner KhoiPD@fpt.com · Spec `docs/specs/mcp-external-gateway.html` (T-2 row ✅, §Design
> Autonomous Decisions AD-T2-1..3) · Evidence: `docs/_handoff/mcp-external-gateway-spike.md`.
> No commit (stage rule). The kind lock was held for the run and has been released. The throwaway ns has been deleted.

## Files changed
| File | Kind |
|---|---|
| `infra/kind/spike-external-egress/00-namespace.yaml` | new — ns `ext-spike-egress` |
| `infra/kind/spike-external-egress/10-egress-proxy.yaml` | new — agentgateway v1.6.0 CONNECT route-mode proxy (ConfigMap + Deployment + Service :3128) |
| `infra/kind/spike-external-egress/20-probe-pods.yaml` | new — curl probe pods `adapter-sim` (role adapter), `proxy-sim` (role egress-proxy) |
| `infra/kind/spike-external-egress/30-networkpolicy.yaml` | new — default-deny + DNS→kube-dns + adapter→proxy:3128 + proxy→public TCP 443 (worker except-set) |
| `infra/kind/spike-external-egress/run-spike.sh` | new — apply · baseline probes · apply policy · probes · `--cleanup` |
| `docs/_handoff/mcp-external-gateway-spike.md` | new — commands + full output |
| `docs/specs/mcp-external-gateway.html` | T-2 row status + AD-T2-1/2/3 only |

## Decisions
- **Proxy: agentgateway standalone `v1.6.0`, CONNECT route mode.** Allow-list = route `hostnames`. A host off the list gets **404 at CONNECT**, before the proxy dials. One access-log line per decision. **Fallback:** Envoy `v1.40.1` (dynamic forward proxy + `upstream_rbac`). Second fallback: Squid `7.7`.
- **NetworkPolicy:** plain `networking.k8s.io/v1`, the same manifests on kind, CI and prod. kindnet **does** enforce default-deny, selectors, ports and `ipBlock`+`except` (measured). **Kind-only gap:** the node-local k8s API/kubelet are unpoliced, and kindnet fails open while its pod restarts. Decision: keep kindnet (no CNI change). Compensate with `automountServiceAccountToken: false` and no RBAC.
- **CI CNI: unverified.** The repo doesn't record it. FKE, and the requirement is Calico/Cilium. Acceptance on CI: probes A10/P3/P4 must be BLOCKED.

## Contracts / shapes for T-3 (reuse)
- Proxy config shape (agentgateway): `frontendPolicies.connect.mode: route`, `binds[].port: 3128`, `listeners[].protocol: HTTP`, `routes[].hostnames: <allow-list>`, `backends: [{dynamic: {}}]`. Pods use `HTTPS_PROXY=http://<proxy-svc>:3128`.
- Labels the policies key on: `ext-spike/role: adapter|egress-proxy` → T-3 renames to chart labels; the Service selects a **separate** `app:` label so test pods carrying the role label never become proxy endpoints.
- Allow-list source in T-3: `mcp_endpoints.allowed_hosts` (zone external) rendered into `routes[].hostnames`. Never wildcards: domain fronting via a CDN host is a residual risk (spike §6.4).

## Tests / measurements
- Phase 2 probes: 19 run (11 adapter + 8 proxy-role). **15 matched the expectation. The other 3 (A10/P3/P4, k8s API) are the documented kind gap.** A6 is not evidence: it is unreachable even in the baseline. 5 extra probes (X1–X5) + 3 DNS probes + node-local probes are in spike §4–§5.
- No pytest/ruff in scope: no Python was changed. `secret-scan.sh` + legacy-name results are below.

## Verified versions
agentgateway v1.6.0 (latest stable; 1.7.0-alpha.1 rejected) · Envoy v1.40.1 · Squid 7.7 · kindnetd v20251212-v0.29.0-alpha-105-g20ccfc88 · kind node v1.35.0 · curlimages/curl 8.11.1 · busybox 1.36. Context7: `/websites/agentgateway_dev`, `/envoyproxy/envoy`, `/squid-cache/squid-cache.github.io`.

## Integration requests
1. **T-3 owner / orchestrator:** update the §Design technology table rows "Egress proxy (FQDN)" and "CNI enforce NetworkPolicy trên kind". They still say `unverified`. I did not edit them because they are outside my T-2 row. Point them to AD-T2-1/2/3.
2. **T-3:** every pod in `agentos-external` uses `automountServiceAccountToken: false`, there is no Role/RoleBinding, the proxy egress allows TCP 443 only, and DNS goes only to kube-dns.
3. **T-12:** add A10/P3/P4 to the security table as a "kind exception / CI must block" row. Run `run-spike.sh` (or the chart equivalent) on CI once DevOps confirms the CNI.
4. **DevOps (checklist "Mọi hãng"):** confirm the FKE CNI (`kubectl get pods -n kube-system -o name | grep -Ei 'calico|cilium'`).
5. **Spec T-2 row** named `tmp/spike-egress/ (không commit)`. The files live in `infra/kind/spike-external-egress/` per the orchestrator brief (recorded in AD-T2-3).
6. **Ledger candidates** (not filed; the orchestrator files them in T-14 if wanted): (a) DNS tunnelling through CoreDNS is not covered by NetworkPolicy; (b) kindnet fails open on restart; (c) the repo comments that say "kindnet does not enforce" (`browser-networkpolicy.yaml`, `agentos-worker/values.yaml`, `codegen-sandbox`) are stale for the current kindnet build. The selector behaviour has not been re-tested for those charts.
