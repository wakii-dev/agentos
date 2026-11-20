# mcp-gateway-netpol — done (issue #2235, TD-2338)

> Spec `docs/specs/mcp-gateway-netpol.html` (§Tasks + §Autonomous Decisions updated) · 2026-11-17 · all changes **uncommitted**.

## Files changed
| File | Change |
|---|---|
| `infra/helm/agentos-mcp-gateway/templates/networkpolicy.yaml` | **new**: default-deny Ingress+Egress, values-gated (`networkPolicy.enabled`) |
| `infra/helm/agentos-mcp-gateway/values.yaml` | `networkPolicy` block: `enabled: true`, `callerPodLabels` [worker, api], `dns`, `infraNamespace`, `extraEgress: []`, `egressCidrs: []` |
| `infra/helm/agentos-mcp-gateway/values-dev-eks.yaml` | `extraEgress`: pods `app: mcp-mock` TCP 8000 + public 443 (0.0.0.0/0 except private/CGNAT, same as BFF dev EKS) |
| `infra/helm/agentos-mcp-gateway/values-prod-eks.yaml` | `networkPolicy.enabled: true`, `extraEgress: []`, header comment |
| `scripts/deploy/lib/helm-args.sh` | mcp-gateway: requires `PROD_EGRESS_OIDC PROD_EGRESS_MCP`; `--set-json networkPolicy.egressCidrs=$(_ha_egress_json PROD_EGRESS_OIDC PROD_EGRESS_MCP)`; env-contract comment |
| `services/tests/test_mcp_gateway_netpol_render.py` | **new**, 10 tests (chart-level, dev + local renders) |
| `services/tests/test_deploy_render_helm.py` | prod gateway CIDRs = OIDC ∪ MCP; new `test_mcp_gateway_policy_matches_its_pods_and_callers` (both sides of the boundary); `PROD_EGRESS_MCP` in the missing-env param list |
| `docs/specs/mcp-gateway-netpol.html` | §Tasks table, §Autonomous Decisions AD-1..AD-7 |

## Rendered policy (what it allows)
- **podSelector** = the subchart's own `agentgateway-standalone.selectorLabels` evaluated on `.Subcharts["agentgateway-standalone"]`:
  `app.kubernetes.io/{name: agentgateway-standalone, instance: agentos-mcp-gateway, component: standalone}`. Identical to `Deployment.spec.selector.matchLabels` (tested).
- **Ingress**: from pods `app: agentos-worker` / `app: agentos-api` (same namespace) → TCP `config.mcp.port` (4000 = Service targetPort).
- **Egress**: kube-dns (`kube-system`, `k8s-app: kube-dns`, 53 UDP/TCP) · OTel → ns `agentos-infra` on the port parsed from `tracing.host` (4317) · `extraEgress` · `egressCidrs` (`/0` ⇒ fail, message "opens egress to everything").
- Prod (fake env of the test): egress ipBlocks = `203.0.113.10/32:443` (OIDC) + `10.20.0.0/16:443` (MCP). Nothing else.

## Decisions (see spec AD-1..AD-7)
- Callers = worker **and** api: `AGENTOS_MCP_GATEWAY_URL` is set in both api and worker overlays; api uses it for `POST /admin/mcp/refresh` (`services/runtime/tools/mcp_catalog_sync.py`), and `agentos-api/templates/networkpolicy.yaml` already has egress to `app.kubernetes.io/instance: agentos-mcp-gateway`:4000.
- Default `enabled: true` in base, same as agentos-api/bff/worker `values.yaml`.
- Prod reuses `PROD_EGRESS_OIDC` + `PROD_EGRESS_MCP`; no new env names.
- `ingressControllerNamespace` not applicable: the gateway has no Ingress and takes no traffic from an ingress controller.
- Fail-loud guards: empty `callerPodLabels`, a tracing host with no `:port`, a `/0` in `egressCidrs` all fail the render.

## Evidence / gate outputs
```
$ helm lint . -f values.yaml -f values-local.yaml -f values-dev-eks.yaml -f <host-values>
1 chart(s) linted, 0 chart(s) failed
$ helm lint . -f values.yaml -f <host-values> -f values-prod-eks.yaml --set-json '...rules=[...]'
1 chart(s) linted, 0 chart(s) failed
$ render-helm.sh (via test _run, fake PROD_ENV) → "G4 render gate PASS"
$ .venv/bin/python -m pytest -q -p no:cacheprovider --noconftest \
    services/tests/test_deploy_render_helm.py services/tests/test_mcp_gateway_netpol_render.py
46 passed in 2.80s
$ bash -n scripts/deploy/lib/helm-args.sh && shellcheck scripts/deploy/lib/helm-args.sh scripts/deploy/render-helm.sh
(clean, rc=0)
$ ruff check <both test files>          → All checks passed!
$ scripts/secret-scan.sh <changed files> → BLOCK=0 WARN=0 INFO=0 CLEAN
```

**Red when reverted** (each revert run, then restored from backup; final run 46 passed):
| Revert | Result |
|---|---|
| R1 delete `templates/networkpolicy.yaml` | 11 failed (all new tests + `test_app_egress_is_an_allow_list` + boundary test) |
| R2 drop `--set-json networkPolicy.egressCidrs` from helm-args | 1 failed: `test_app_egress_is_an_allow_list` |
| R3 selector → `app: {{ .Release.Name }}` (plausible wrong label) | 3 failed: both selector tests + boundary test |
| R4 drop the dev `app: mcp-mock` rule | 1 failed: `test_dev_egress_covers_every_in_cluster_target` |

`test_dev_egress_covers_every_in_cluster_target` derives every target host from the rendered ConfigMap, maps it to its Service in `infra/eks/mcp-mocks.yaml` and asserts an egress rule selects those Service's pods on that port, so adding a target with no matching egress fails the test.

## Pre-existing reds (not caused by this change)
Proven on a clean `git archive HEAD` copy in `/tmp` (no stash/checkout):
- `test_mcp_mock_catalog.py::test_the_internal_gateway_registers_no_external_zone_server` FAILED
- `test_dwf_gate_identity.py::test_gateway_policy_admits_the_service_identity_on_owner_targets_only` FAILED (inside per-tool rule list)
Both are red on HEAD as well; this branch adds no new failure. Other `test_dwf_gate_identity` ERRORs are just `pg_conn` missing under `--noconftest`. → needs a GitLab issue (I did not create one: no forge writes in this run).

## Not done / open questions
1. **Not applied to dev EKS** (HARD LIMITS: no helm upgrade / install-all). The next `install-all.sh` creates the policy. Dev EKS runs with `aws-node --enable-network-policy=false`, so the policy is declared but not enforced there, and dev cannot break from it today.
2. **Kubelet probes (:15021)**: the policy does not list them. Upstream k8s semantics and Calico allow node→local-pod traffic. I did **not check** how the prod CNI (VPC CNI network-policy agent) handles it. If prod enforces and readiness fails, add an ingress rule for the node CIDR. Owner/DevOps to confirm.
3. **Prod OTel location**: the rule assumes the collector is in `agentos-infra` (that matches the fake env and the api/worker policies, which allow the whole namespace). If `PROD_OTEL_ENDPOINT` is off-cluster, it needs a CIDR (e.g. add it to `egressCidrs` through a PROD_EGRESS_* var). Confirm with DevOps.
4. **`PROD_EGRESS_MCP` scope**: it is now shared by worker + gateway. If the prod MCP backends are reached only through the gateway, the worker's copy could be dropped later (out of scope).
5. Prod Keycloak/JWKS assumed off-cluster (`PROD_EGRESS_OIDC`), per the bff/api prod overlays. If prod ever runs Keycloak in-cluster, it needs an `extraEgress` rule.
6. The two pre-existing reds above need a `kind::bug` issue.
