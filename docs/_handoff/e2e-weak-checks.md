# e2e-weak-checks — Execution Prompt (kiro-cli, claude-opus-5.5)
> Spec `docs/specs/e2e-weak-checks.html` · Issue #2232 · worktree `/Users/koi/Documents/workspaces/agentos-wt-2232` (branch agentos-wt-2232) — read the spec first.

## TASK
Issue #2232. (1) Lane device1 check "O-6 credential của máy A trên device_id khác ⇒ bị chặn trước upgrade" (scripts/e2e/device_e2e.py / device_e2e_lib.py — grep "O-6") accepts ANY connection failure as "blocked", so it passed on ConnectionRefusedError. Make it assert the edge-gateway's actual refusal (read services/edge-gateway/src/app.rs edge_connect + auth to learn the exact HTTP status / close behaviour for a credential bound to another device_id) and FAIL on transport errors. (2) Playwright services/ui-v2/e2e/capability-review.spec.ts:46/:58 "Từ chối thẻ" click timed out once (run 20261117-181703-3141), passes on rerun: find the race (draft list refresh after save) and wait on the right condition (response/locator state), no blind timeouts, no retries added.
Verify: run `E2E_PASSWORD_FILE=/Users/koi/Documents/workspaces/agentos/tmp/dev-eks/secrets/e2e-users.json DEV_EKS_OIDC_CLIENT_FILE=/Users/koi/Documents/workspaces/agentos/tmp/dev-eks/secrets/oidc-bff-client.json bash scripts/e2e-local.sh --only device1` and `--only capability_review` (3 runs each for the flake) from the worktree root (needs `cd services/ui-v2 && npm ci --prefer-offline --no-audit --no-fund` first). Do not open those two files; only pass their paths via env.
## FILES
scripts/e2e/device_e2e.py, scripts/e2e/device_e2e_lib.py, services/ui-v2/e2e/capability-review.spec.ts, tests next to existing ones, docs/specs/e2e-weak-checks.html (§Tasks/§Autonomous Decisions), docs/_handoff/e2e-weak-checks-done.md.
## EXIT GATE
pytest touched tests; ruff; `cd services/ui-v2 && npm run check:fe`; the two lanes green (device1 3×? no — 1×; capability_review 3×); show that the O-6 check now FAILS when the gateway is unreachable (unit test with a fake connection error).

## HARD LIMITS (violating any = stop and report)
- NO git commit/push/reset/checkout/stash/branch changes. Leave changes uncommitted.
- NO cluster writes: no kubectl apply/patch/delete/scale/set/rollout/exec-that-writes; NO helm install/upgrade, aws, docker, deploy-fast.sh, install-all.sh. Read-only kubectl (get/logs/describe/top, `exec … python -c` that only READS) on context `eks-agentos-dev` with KUBECONFIG=~/.kube/agentos-eks-dev.yaml is allowed when the task says so.
- Never read or print secret files or values: .env.ci/**, tmp/dev-eks/secrets/**, ~/.aws, ~/.kube contents, ~/.ssh, ~/.jump, *.secret.yaml, Kubernetes Secret data, DB passwords.
- Only edit files listed under FILES; anything else → question in the handoff.
- Follow CLAUDE.md + .kiro/steering/rules.md: no per-case if, no swallowed errors, no skipped/loosened tests; every fix has a test that goes red when the fix is reverted (prove it).
- Python: /Users/koi/Documents/workspaces/agentos/.venv/bin/python (pytest with `-q -p no:cacheprovider --noconftest` for pure tests); ruff: /Users/koi/Documents/workspaces/agentos/.venv/bin/ruff.

## HANDOFF
Write `docs/_handoff/e2e-weak-checks-done.md` (≤120 lines): files changed · decisions · evidence · gate outputs pasted · open questions. Then stop.
