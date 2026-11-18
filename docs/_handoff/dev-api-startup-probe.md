# dev-api-startup-probe — Execution Prompt (kiro-cli, claude-opus-5.5)
> Spec `docs/specs/dev-api-startup-probe.html` · Issue #2230 · worktree `/Users/koi/Documents/workspaces/agentos-wt-2230` (branch agentos-wt-2230) — read the spec first.

## TASK
Issue #2230. On 2026-11-17 10:32–10:44 UTC two deploys failed (`[api] rollout timed out after 300s`): the api pod logged up to `DB connection pool ready` then stayed silent ~100 s (CPU ~1m, i.e. WAITING) until liveness (initialDelay 15 s, period 10 s, failureThreshold 6 ≈ 75 s) killed it. DB had no blocked sessions; Temporal/Redis/MinIO/Keycloak reachable; deploys are serialized. The next deploy with the same app code came up fine.
Do:
1. Find what the api does at startup after the DB pool is ready (read services/api/app.py lifespan/startup, services/runtime/store_boot.py, seeding/bootstrap called at boot — grep for startup hooks, `lifespan`, `on_event`, workforce_seed, pack_sync, bootstrap_finance). Identify every step that can block on network/DB/locks (advisory locks, migrations, seed, pack sync, Temporal client connect, Keycloak/JWKS fetch, LLM calls) and its timeout.
2. Add ONE structured timing log line per boot step (start/end + duration, same logger style as existing boot logs) so the next stall names its step. No new logging framework.
3. Add a `startupProbe` to the api and worker Deployments (values-driven, default enabled, e.g. httpGet /health, periodSeconds 5, failureThreshold sized for a slow boot ≈ 5 min) so liveness only starts after the app is up; keep liveness/readiness unchanged. Check the worker's health endpoint the same way (read its chart).
4. If step 1 finds a concrete unbounded wait (no timeout), bound it with a timeout + fail-loud log — only if clearly the cause class; otherwise list candidates in the handoff.
Read-only cluster access allowed for evidence: `kubectl … logs` of agentos-api pods (current/previous), `get events`, and read-only `exec deploy/agentos-api -c api -- python -c` that only reads (no DB writes).
## FILES
services/api/app.py (or the module owning startup), services/runtime/store_boot.py, the boot-step modules you instrument (list them), infra/helm/agentos-api/templates/deployment.yaml, infra/helm/agentos-api/values.yaml, infra/helm/agentos-worker/templates/deployment.yaml, infra/helm/agentos-worker/values.yaml, tests under services/tests, docs/specs/dev-api-startup-probe.html (§Tasks/§Autonomous Decisions), docs/_handoff/dev-api-startup-probe-done.md.
## EXIT GATE
helm lint + helm template api/worker (api needs --set-string secrets.AGENTOS_DB_URL=postgresql://placeholder) showing startupProbe; default render diff vs HEAD = only startupProbe; pytest on touched/new tests; ruff; file sizes within rules §6.2.

## HARD LIMITS (violating any = stop and report)
- NO git commit/push/reset/checkout/stash/branch changes. Leave changes uncommitted.
- NO cluster writes: no kubectl apply/patch/delete/scale/set/rollout/exec-that-writes; NO helm install/upgrade, aws, docker, deploy-fast.sh, install-all.sh. Read-only kubectl (get/logs/describe/top, `exec … python -c` that only READS) on context `eks-agentos-dev` with KUBECONFIG=~/.kube/agentos-eks-dev.yaml is allowed when the task says so.
- Never read or print secret files or values: .env.ci/**, tmp/dev-eks/secrets/**, ~/.aws, ~/.kube contents, ~/.ssh, ~/.jump, *.secret.yaml, Kubernetes Secret data, DB passwords.
- Only edit files listed under FILES; anything else → question in the handoff.
- Follow CLAUDE.md + .kiro/steering/rules.md: no per-case if, no swallowed errors, no skipped/loosened tests; every fix has a test that goes red when the fix is reverted (prove it).
- Python: /Users/koi/Documents/workspaces/agentos/.venv/bin/python (pytest with `-q -p no:cacheprovider --noconftest` for pure tests); ruff: /Users/koi/Documents/workspaces/agentos/.venv/bin/ruff.

## HANDOFF
Write `docs/_handoff/dev-api-startup-probe-done.md` (≤120 lines): files changed · decisions · evidence · gate outputs pasted · open questions. Then stop.
