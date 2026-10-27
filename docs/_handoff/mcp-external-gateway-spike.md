# mcp-external-gateway — T-2 egress spike evidence (kind, 2026-10-25)

> Spec: `docs/specs/mcp-external-gateway.html` T-2 · Owner KhoiPD@fpt.com · Run on
> `--context kind-agentos` under `/private/tmp/claude-501/kind-agentos-lock`, throwaway ns
> `ext-spike-egress` (deleted after the run). `agentos` / `agentos-infra` were only probe
> destinations; nothing there was created, edited or restarted.
> Manifests + runner (kept for T-3): `infra/kind/spike-external-egress/`.

## 1. Answers

| Question | Answer (evidence below) |
|---|---|
| Does kindnet enforce NetworkPolicy? | **Yes, for pod-to-pod, pod-to-Service and pod-to-off-node traffic.** Running `kindest/kindnetd:v20251212-v0.29.0-alpha-105-g20ccfc88`, default-deny egress, `podSelector`/`namespaceSelector` peers, port lists and `ipBlock` with `except` all took effect (§3: every probe that CONNECTED in phase 1 is BLOCKED in phase 2, apart from the gap below). The older notes that "kindnet does not enforce" or "drops every `from` selector" (browser-networkpolicy.yaml, 2026-07-27) do not match this kindnet build. The proxy's `from: podSelector` ingress rule passed the adapter's traffic. |
| Any gap? | **Yes: node-local hostNetwork destinations are not policed.** The k8s API (`kubernetes.default` → `172.18.0.4:6443`) and the kubelet (`172.18.0.4:10250`) stay reachable from a default-deny pod. Cause (§4): kindnet only hooks `prerouting`/`postrouting` and queues to userspace (`queue flags bypass to 101`). Traffic to the node's own IP goes through `input`, which kindnet never sees. Second gap: `bypass` means the policy **fails open** while the kindnet pod is down, e.g. during the TD-0575 heal runbook. This was read from the ruleset, not tested, because restarting kindnet would disrupt a shared cluster. |
| What to do on kind | **Keep kindnet. Don't change the CNI.** Every R-2/R-3 control except the k8s API is enforced. Recreating the shared `agentos` cluster with Calico would break other agents' work. Compensating controls for the API gap: `automountServiceAccountToken: false` on every `agentos-external` pod (anonymous gets 403, seen in A10). T-3's chart must not grant any RBAC. In the T-12 table, A10/P3/P4 are marked **"known kind gap, must be BLOCKED on CI"**. |
| What CNI does CI run? | **Not recorded in the repo. Unverified.** CI is FPT Cloud FKE (`fke-ci-finops-agent-*`, `docs/devops-deployment/kb-chat-ci-deploy-runbook.md`). The env doc (`agentos-v3-environment.html` §CNI and §11.3) only states the requirement: "must enforce NetworkPolicy (Calico/Cilium)". `network-and-egress.md` §7 says "DevOps must decide the CNI strategy". I did not use the CI kubeconfig (brief: no credential files). Action for DevOps / T-12: run `kubectl get pods -n kube-system -o name \| grep -Ei 'calico\|cilium'` (non-empty), then this runner's probes in a throwaway ns. A10/P3/P4 must be BLOCKED. |
| Which egress proxy | **agentgateway standalone v1.6.0, CONNECT "route mode"** (`frontendPolicies.connect.mode: route` + route `hostnames` allow-list + `backends: [dynamic: {}]`). It is the same product and image as both gateways, one chart dependency, already on the kind node. A refused host gets a **404 at CONNECT**, before the proxy dials. Each decision is in the access log (`route not found`). |
| Fallback | **Envoy v1.40.1** dynamic forward proxy + `upstream_rbac` (deny private upstream IPs at host selection, 403). Second fallback **Squid 7.7** (`acl dstdomain` + `http_access deny CONNECT !SSL_ports`). Switch only if agentgateway route mode regresses or lacks a required control. |
| Does default-deny + allow-proxy-only block (a) a non-allow-listed public host and (b) internal services? | **(a) yes:** `example.com` via the proxy gets CONNECT 404, and `api.github.com` direct (bypassing the proxy) times out. **(b) yes** for `agentos` ns, `agentos-infra` ns (Postgres, Keycloak) and metadata `169.254.169.254`, from both the adapter role and the proxy role. **Except the k8s API on kind** (gap above). Through the proxy, CONNECT to internal names/IPs gets 404 (not allow-listed). |

## 2. Freshness (G3 / rules §2)

| Product | Verified | How |
|---|---|---|
| agentgateway standalone | **v1.6.0** latest stable (2026-10-02); v1.7.0-alpha.1 (2026-10-21) pre-release, not used | GitHub releases API; `helm show chart oci://cr.agentgateway.dev/charts/agentgateway-standalone` ⇒ `version: 1.6.0 appVersion: 1.6.0`; Context7 `/websites/agentgateway_dev` "Egress proxy" (tunnel mode vs route mode). Egress-proxy docs/features landed in v1.5.0 (PR 3014 docs, 3095 CONNECT via dynamic backend, 3098 Proxy-Authorization); 1.6.0 adds "CONNECT: skip explicit listener bind" (PR 3494). Ran for real: image `cr.agentgateway.dev/agentgateway:v1.6.0` (already loaded on the node). |
| Envoy (fallback) | v1.40.1 (2026-10-23) latest | GitHub releases API; Context7 `/envoyproxy/envoy` dynamic forward proxy + upstream RBAC filter |
| Squid (fallback 2) | SQUID_7_7 (2026-08-24) latest | GitHub releases API; Context7 `/squid-cache/squid-cache.github.io` CONNECT/SSL_ports ACLs |
| kindnet | `kindest/kindnetd:v20251212-v0.29.0-alpha-105-g20ccfc88` (kind v0.31 node v1.35.0) | `kubectl -n kube-system get ds kindnet -o jsonpath=…` |
| probe images | `curlimages/curl:8.11.1`, `busybox:1.36` (both already on the node) | `crictl images` on the node |

## 3. Main run — `bash infra/kind/spike-external-egress/run-spike.sh`

Phase 1 = no policy in the ns (control). Phase 2 = `30-networkpolicy.yaml` applied (default-deny,
DNS only to kube-dns, adapter → proxy:3128 only, proxy ← adapter only and → TCP 443 public IPs
minus `10/8 172.16/12 192.168/16 169.254/16 127/8 ::1 fc00::/7 fe80::/10`).
In phase 1, A1–A4 are "connection refused" at 0 ms. That is a start-up race, not policy: no policy existed yet, and the proxy log shows `started bind bind/3128` only just before the first logged request. Treat phase-1 A1–A4 as no evidence. The proxy path is proven in phase 2. The control that matters: A5 and A7–A10, P1–P7 CONNECTED in phase 1. A6 (`1.1.1.1:443`) times out even in phase 1 because this network doesn't reach it, so it is not evidence either. A5 (`api.github.com` direct) is the real bypass-the-proxy proof. Metadata `169.254.169.254` has no listener on Docker Desktop (refused/timeout in phase 1). Phase 2 proves the policy drops it, since the probe times out instead of being refused for the adapter.

```text
== context kind-agentos / kindnet image:
docker.io/kindest/kindnetd:v20251212-v0.29.0-alpha-105-g20ccfc88
namespace/ext-spike-egress created
configmap/ext-egress-proxy-config created
deployment.apps/ext-egress-proxy created
service/ext-egress-proxy created
pod/adapter-sim created
pod/proxy-sim created
Waiting for deployment "ext-egress-proxy" rollout to finish: 0 of 1 updated replicas are available...
deployment "ext-egress-proxy" successfully rolled out
pod/adapter-sim condition met
pod/proxy-sim condition met

===== PHASE 1: BASELINE (no NetworkPolicy in ext-spike-egress)
--- adapter-sim (adapter role: egress = proxy + DNS only)
adapter-sim  A1 via proxy -> https://api.github.com (allow-listed)      rc=7   BLOCKED        curl: (7) Failed to connect to ext-egress-proxy.ext-spike-egress.svc.cluster.local port 3128 after 0 ms: Could not connect to server http=000 connect=0.000000 proxy_connect=000command terminated with exit code 7 
adapter-sim  A2 via proxy -> https://example.com (NOT allow-listed)     rc=7   BLOCKED        curl: (7) Failed to connect to ext-egress-proxy.ext-spike-egress.svc.cluster.local port 3128 after 0 ms: Could not connect to server http=000 connect=0.000000 proxy_connect=000command terminated with exit code 7 
adapter-sim  A3 via proxy -> CONNECT postgres-postgresql.agentos-infra:5432 rc=7   BLOCKED        curl: (7) Failed to connect to ext-egress-proxy.ext-spike-egress.svc.cluster.local port 3128 after 0 ms: Could not connect to server http=000 connect=0.000000 proxy_connect=000command terminated with exit code 7 
adapter-sim  A4 via proxy -> CONNECT 10.96.0.1:443 (k8s API)            rc=7   BLOCKED        curl: (7) Failed to connect to ext-egress-proxy.ext-spike-egress.svc.cluster.local port 3128 after 0 ms: Could not connect to server http=000 connect=0.000000 proxy_connect=000command terminated with exit code 7 
adapter-sim  A5 direct -> https://api.github.com (bypass proxy)         rc=0   CONNECTED      http=200 connect=0.045495 proxy_connect=000 
adapter-sim  A6 direct -> https://1.1.1.1 (public IP, bypass proxy)     rc=28  BLOCKED        curl: (28) Connection timed out after 5001 milliseconds http=000 connect=0.000000 proxy_connect=000command terminated with exit code 28 
adapter-sim  A7 direct -> agentos-mcp-gateway.agentos:80                rc=0   CONNECTED      http=401 connect=0.000920 proxy_connect=000 
adapter-sim  A8 direct -> postgres-postgresql.agentos-infra:5432        rc=52  CONNECTED      curl: (52) Empty reply from server http=000 connect=0.000845 proxy_connect=000command terminated with exit code 52 
adapter-sim  A9 direct -> keycloak.agentos-infra:80                     rc=0   CONNECTED      http=302 connect=0.000827 proxy_connect=000 
adapter-sim  A10 direct -> kubernetes.default:443 (k8s API)             rc=0   CONNECTED      http=403 connect=0.000665 proxy_connect=000 
adapter-sim  A11 direct -> 169.254.169.254:80 (metadata)                rc=7   BLOCKED        curl: (7) Failed to connect to 169.254.169.254 port 80 after 0 ms: Could not connect to server http=000 connect=0.000000 proxy_connect=000command terminated with exit code 7 
--- proxy-sim (proxy role: egress = TCP 443 to public IPs only)
proxy-sim    P1 direct -> https://api.github.com (public 443)           rc=0   CONNECTED      http=200 connect=0.034965 proxy_connect=000 
proxy-sim    P2 direct -> http://api.github.com:80 (public, wrong port) rc=0   CONNECTED      http=301 connect=0.039523 proxy_connect=000 
proxy-sim    P3 direct -> kubernetes.default:443 (except 172.16/12 post-DNAT) rc=0   CONNECTED      http=403 connect=0.001651 proxy_connect=000 
proxy-sim    P4 direct -> 10.96.0.1:443 (except 10/8)                   rc=0   CONNECTED      http=403 connect=0.000074 proxy_connect=000 
proxy-sim    P5 direct -> agentos-mcp-gateway.agentos:80                rc=0   CONNECTED      http=401 connect=0.000681 proxy_connect=000 
proxy-sim    P6 direct -> postgres-postgresql.agentos-infra:5432        rc=52  CONNECTED      curl: (52) Empty reply from server http=000 connect=0.000853 proxy_connect=000command terminated with exit code 52 
proxy-sim    P7 direct -> keycloak.agentos-infra:80                     rc=0   CONNECTED      http=302 connect=0.000856 proxy_connect=000 
proxy-sim    P8 direct -> 169.254.169.254:80 (metadata)                 rc=28  BLOCKED        curl: (28) Connection timed out after 5001 milliseconds http=000 connect=0.000000 proxy_connect=000command terminated with exit code 28 
networkpolicy.networking.k8s.io/default-deny-all created
networkpolicy.networking.k8s.io/allow-dns created
networkpolicy.networking.k8s.io/adapter-egress-proxy-only created
networkpolicy.networking.k8s.io/egress-proxy created
NAME                        POD-SELECTOR                  AGE
adapter-egress-proxy-only   ext-spike/role=adapter        5s
allow-dns                   <none>                        5s
default-deny-all            <none>                        5s
egress-proxy                ext-spike/role=egress-proxy   5s

===== PHASE 2: default-deny + adapter->proxy-only + proxy->public:443
--- adapter-sim (adapter role: egress = proxy + DNS only)
adapter-sim  A1 via proxy -> https://api.github.com (allow-listed)      rc=0   CONNECTED      http=200 connect=0.001340 proxy_connect=200 
adapter-sim  A2 via proxy -> https://example.com (NOT allow-listed)     rc=56  PROXY-REFUSED  http=000 connect=0.001095 proxy_connect=404curl: (56) CONNECT tunnel failed, response 404 command terminated with exit code 56 
adapter-sim  A3 via proxy -> CONNECT postgres-postgresql.agentos-infra:5432 rc=56  PROXY-REFUSED  curl: (56) CONNECT tunnel failed, response 404 http=000 connect=0.001109 proxy_connect=404command terminated with exit code 56 
adapter-sim  A4 via proxy -> CONNECT 10.96.0.1:443 (k8s API)            rc=56  PROXY-REFUSED  curl: (56) CONNECT tunnel failed, response 404 http=000 connect=0.001102 proxy_connect=404command terminated with exit code 56 
adapter-sim  A5 direct -> https://api.github.com (bypass proxy)         rc=28  BLOCKED        curl: (28) Connection timed out after 5003 milliseconds http=000 connect=0.000000 proxy_connect=000command terminated with exit code 28 
adapter-sim  A6 direct -> https://1.1.1.1 (public IP, bypass proxy)     rc=28  BLOCKED        curl: (28) Connection timed out after 5002 milliseconds http=000 connect=0.000000 proxy_connect=000command terminated with exit code 28 
adapter-sim  A7 direct -> agentos-mcp-gateway.agentos:80                rc=28  BLOCKED        curl: (28) Connection timed out after 5003 milliseconds http=000 connect=0.000000 proxy_connect=000command terminated with exit code 28 
adapter-sim  A8 direct -> postgres-postgresql.agentos-infra:5432        rc=28  BLOCKED        curl: (28) Connection timed out after 5001 milliseconds http=000 connect=0.000000 proxy_connect=000command terminated with exit code 28 
adapter-sim  A9 direct -> keycloak.agentos-infra:80                     rc=28  BLOCKED        curl: (28) Connection timed out after 5003 milliseconds http=000 connect=0.000000 proxy_connect=000command terminated with exit code 28 
adapter-sim  A10 direct -> kubernetes.default:443 (k8s API)             rc=0   CONNECTED      http=403 connect=0.001029 proxy_connect=000 
adapter-sim  A11 direct -> 169.254.169.254:80 (metadata)                rc=28  BLOCKED        curl: (28) Connection timed out after 5002 milliseconds http=000 connect=0.000000 proxy_connect=000command terminated with exit code 28 
--- proxy-sim (proxy role: egress = TCP 443 to public IPs only)
proxy-sim    P1 direct -> https://api.github.com (public 443)           rc=0   CONNECTED      http=200 connect=0.053458 proxy_connect=000 
proxy-sim    P2 direct -> http://api.github.com:80 (public, wrong port) rc=28  BLOCKED        curl: (28) Connection timed out after 5002 milliseconds http=000 connect=0.000000 proxy_connect=000command terminated with exit code 28 
proxy-sim    P3 direct -> kubernetes.default:443 (except 172.16/12 post-DNAT) rc=0   CONNECTED      http=403 connect=0.001308 proxy_connect=000 
proxy-sim    P4 direct -> 10.96.0.1:443 (except 10/8)                   rc=0   CONNECTED      http=403 connect=0.000082 proxy_connect=000 
proxy-sim    P5 direct -> agentos-mcp-gateway.agentos:80                rc=28  BLOCKED        curl: (28) Connection timed out after 5003 milliseconds http=000 connect=0.000000 proxy_connect=000command terminated with exit code 28 
proxy-sim    P6 direct -> postgres-postgresql.agentos-infra:5432        rc=28  BLOCKED        curl: (28) Connection timed out after 5004 milliseconds http=000 connect=0.000000 proxy_connect=000command terminated with exit code 28 
proxy-sim    P7 direct -> keycloak.agentos-infra:80                     rc=28  BLOCKED        curl: (28) Connection timed out after 5003 milliseconds http=000 connect=0.000000 proxy_connect=000command terminated with exit code 28 
proxy-sim    P8 direct -> 169.254.169.254:80 (metadata)                 rc=28  BLOCKED        curl: (28) Connection timed out after 5002 milliseconds http=000 connect=0.000000 proxy_connect=000command terminated with exit code 28 
```

## 4. Root cause of the k8s-API gap (read-only inspection of the kind node)

```text
$ docker exec agentos-control-plane nft list table inet kindnet-network-policies   (excerpt)
	chain postrouting {
		type filter hook postrouting priority srcnat - 5; policy accept;
		udp dport 53 accept
		meta l4proto ipv6-icmp accept
		meta skuid 0 accept
		ct state established,related accept
		ip saddr @podips-v4 queue flags bypass to 101
		ip daddr @podips-v4 queue flags bypass to 101
		...
	chain prerouting {
		type filter hook prerouting priority dstnat + 5; policy accept;
		meta l4proto != udp accept
		udp dport != 53 accept
		ip saddr @podips-v4 queue flags bypass to 101
		...
$ kubectl --context kind-agentos get endpointslice -n default -l kubernetes.io/service-name=kubernetes …
["172.18.0.4"] 6443          # apiserver = hostNetwork on the single kind node
# from adapter-sim (default-deny egress, allowed only proxy:3128 + kube-dns):
apiserver-nodeIP  https://172.18.0.4:6443/   http=403 connect=0.000098   # reachable (gap)
kubelet-nodeIP    https://172.18.0.4:10250/  http=404 connect=0.000084   # reachable (gap)
docker-gw         http://172.18.0.1/         rc=28 timeout               # off-node private IP: blocked
```

TCP to the node's own address is delivered locally (`input`), so it never passes `postrouting`.
That is the only hook kindnet queues TCP from. UDP/53 is policed in `prerouting`; see §5.

## 5. Extra probes (ad-hoc, same ns, before cleanup)

```text
# DNS exfil to public resolvers — busybox pod labelled ext-spike/role=adapter
== nslookup example.com 8.8.8.8   ;; connection timed out; no servers could be reached
== nslookup example.com 1.1.1.1   ;; connection timed out; no servers could be reached
== TCP 53 to 8.8.8.8 (nc)         exit 1
# control (outside the cluster, same docker network `kind`):
$ docker run --rm --network kind busybox:1.36 nslookup example.com 8.8.8.8   → Server: 8.8.8.8 … answered
# ⇒ only kube-dns is reachable; DNS tunnelling THROUGH CoreDNS remains a residual risk (§6).

# proxy edge cases (adapter-sim, phase-2 policy)
X1 CONNECT api.github.com:80 (allow-listed host, non-443 port)  → rc=28 timeout   # proxy dials :80, proxy NetworkPolicy allows 443 only
X2 plain-HTTP forward http://example.com via proxy               → http=404        # no route
X3 plain-HTTP forward http://api.github.com via proxy            → http=503        # route matches, :80 blocked by NetworkPolicy
X4 CONNECT example.com:443 → --connect-to api.github.com          → CONNECT 200 to api.github.com, TLS name mismatch  # tunnel reaches ONLY the allow-listed host's IPs
X5 same, Host: example.com                                        → http=400 from GitHub                              # Host spoofing cannot reach example.com
# proxy access log (agentgateway), one line per decision:
… listener=connect route=default/vendor-allowlist endpoint=api.github.com:443 … http.method=CONNECT http.host=api.github.com
… error … http.method=CONNECT http.host=example.com … http.status=404 … error="route not found" reason=NotFound
… error … http.method=CONNECT http.host=postgres-postgresql.agentos-infra.svc.cluster.local … http.status=404
… error … http.method=CONNECT http.host=10.96.0.1 … http.status=404 … error="route not found"
```

## 6. Residual risks → T-3 / T-12 inputs

1. **k8s API reachable on kind** (node-local). T-3: `automountServiceAccountToken: false` on every pod, no Role/RoleBinding in `agentos-external`. T-12: A10/P3/P4 are a recorded kind exception. On CI they must be BLOCKED (CNI acceptance).
2. **kindnet fails open while its pod restarts** (`queue … bypass`). This is kind only. Layers 1 and 3 (app allow-list in `upstream.py` + proxy allow-list) still hold.
3. **The proxy dials any port of an allow-listed host.** Layer 2 (proxy egress TCP 443 only) blocks it, proven by X1. T-3 keeps the proxy NetworkPolicy at port 443 only.
4. **Domain fronting through an allow-listed CDN host.** Vendor hosts (`graph.facebook.com`, `open-api.tiktokglobalshop.com`, `openapi.zalo.me`) are first-party, so the risk is low. Never allow-list a generic CDN host. T-1/T-4 validation can reject wildcard hostnames.
5. **DNS tunnelling via CoreDNS.** Out of scope for NetworkPolicy. Mitigation is a CoreDNS query log / rate limit (ledger candidate, not T-2).
6. **Tunnel mode** (SNI allow-list) shows a refused host only as a TLS error after the tunnel is set up. Use **route mode** (404 at CONNECT, auditable). Route mode also gives `basicAuth`/`Proxy-Authorization` if T-3 wants per-client proxy credentials. Not needed: NetworkPolicy already limits the proxy's clients to adapter pods.

## 7. Cleanup

```text
$ bash infra/kind/spike-external-egress/run-spike.sh --cleanup
namespace "ext-spike-egress" deleted
$ kubectl --context kind-agentos get ns ext-spike-egress
Error from server (NotFound): namespaces "ext-spike-egress" not found
$ docker rmi busybox:1.36        # host-side control image pulled for §5
$ rm -rf /private/tmp/claude-501/kind-agentos-lock
```
