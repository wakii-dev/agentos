# mcp-gateway-netpol — Execution Prompt (kiro-cli, claude-opus-5.5)
> Spec `docs/specs/mcp-gateway-netpol.html` · Issue #2235 · worktree `/Users/koi/Documents/workspaces/agentos-wt-2235` (branch agentos-wt-2235) — read the spec first.

## TASK
Issue #2235 (TD-2338). Chart infra/helm/agentos-mcp-gateway (umbrella over agentgateway-standalone v1.6.0 subchart) renders no NetworkPolicy, so the gateway pods have unrestricted egress. Add a values-gated NetworkPolicy (default ENABLED only where other agentos charts default it — read agentos-api/bff/worker networkpolicy + values to copy the exact convention, incl. `networkPolicy.egressCidrs` hook that refuses /0 and `ingressControllerNamespace` style) that: allows ingress only from agentos-worker pods (and api if api calls the gateway — grep services for the gateway URL) on the gateway port; egress to kube-dns, to Keycloak/JWKS and MCP targets via `networkPolicy.egressCidrs` list (CIDR:port) plus in-cluster MCP mock services on dev (read values-dev-eks.yaml/values-local.yaml targets to derive selectors). Pod selector must match the subchart's pod labels exactly (render and check). Dev EKS must keep working: values-dev-eks.yaml supplies whatever allowlist dev needs (in-cluster mcp-mock pods in ns agentos). Prod overlay infra/helm/agentos-mcp-gateway/values-prod-eks.yaml: enable it; CIDRs come from helm-args env (scripts/deploy/lib/helm-args.sh already passes PROD_EGRESS_MCP / OIDC for other charts — reuse, do not invent new env names unless needed; if needed add to helm-args.sh and its test).
## FILES
infra/helm/agentos-mcp-gateway/** (templates/networkpolicy.yaml new, values.yaml, values-dev-eks.yaml, values-prod-eks.yaml), scripts/deploy/lib/helm-args.sh (only if needed), services/tests/test_deploy_render_helm.py and/or a new services/tests/test_mcp_gateway_netpol_render.py, docs/specs/mcp-gateway-netpol.html (§Tasks/§Autonomous Decisions), docs/_handoff/mcp-gateway-netpol-done.md.
## EXIT GATE
helm lint + helm template with dev and prod-like values (see services/tests/test_deploy_render_helm.py for the fake prod env); test asserts selector matches subchart pod labels, /0 refused, default-deny present; pytest test_deploy_render_helm.py + new test --noconftest; bash -n/shellcheck if helm-args.sh touched.

## HARD LIMITS (violating any = stop and report)
- NO git commit/push/reset/checkout/stash/branch changes. Leave changes uncommitted.
- NO cluster writes: no kubectl apply/patch/delete/scale/set/rollout/exec-that-writes; NO helm install/upgrade, aws, docker, deploy-fast.sh, install-all.sh. Read-only kubectl (get/logs/describe/top, `exec … python -c` that only READS) on context `eks-agentos-dev` with KUBECONFIG=~/.kube/agentos-eks-dev.yaml is allowed when the task says so.
- Never read or print secret files or values: .env.ci/**, tmp/dev-eks/secrets/**, ~/.aws, ~/.kube contents, ~/.ssh, ~/.jump, *.secret.yaml, Kubernetes Secret data, DB passwords.
- Only edit files listed under FILES; anything else → question in the handoff.
- Follow CLAUDE.md + .kiro/steering/rules.md: no per-case if, no swallowed errors, no skipped/loosened tests; every fix has a test that goes red when the fix is reverted (prove it).
- Python: /Users/koi/Documents/workspaces/agentos/.venv/bin/python (pytest with `-q -p no:cacheprovider --noconftest` for pure tests); ruff: /Users/koi/Documents/workspaces/agentos/.venv/bin/ruff.

## HANDOFF
Write `docs/_handoff/mcp-gateway-netpol-done.md` (≤120 lines): files changed · decisions · evidence · gate outputs pasted · open questions. Then stop.
