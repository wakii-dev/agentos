# e2e-public-dial — Execution Prompt (for kiro-cli, model claude-opus-5.5)

> Spec: `docs/specs/e2e-public-dial.html` (read it FIRST, fully). Issue: TD-2332.

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos-wt-e2e-public` — git worktree on branch `feat/2332-e2e-public-dial`.
Never touch `/Users/koi/Documents/workspaces/agentos` (the main checkout) except: run its
`.venv/bin/python` and `.venv/bin/ruff`, and read the two E2E credential files by PATH ONLY
through the env vars below (never open/print them).

## TASK
Implement T-1..T-4 of the spec: E2E harness dials the public host directly (`E2E_DIAL=public`,
new default); `E2E_DIAL=nginx` keeps today's port-forward behaviour unchanged.

## READ BEFORE WRITING (rules §13.1)
- `scripts/lib/e2e-target.sh`, `scripts/e2e/e2e_target.py`, `services/ui-v2/e2e/helpers/target.ts`,
  `scripts/lib/e2e-incluster.sh`, `scripts/e2e-local.sh`.
- Every consumer: `grep -rln 'E2E_CURL_MAP\|E2E_HOST_RESOLVER_RULES\|e2e_pf_start\|E2E_DIAL_PORT' scripts services/ui-v2/e2e services/ui-v2/playwright.config.ts`
- Existing tests for these files (grep `services/tests` and `services/ui-v2` for e2e_target / target.ts).

## HARD LIMITS (violating any = stop and report)
- NO `git commit`, `git push`, `git reset`, `git checkout`, `git stash`, branch changes. Leave all changes uncommitted.
- NO writes to any cluster: no `kubectl apply/patch/delete/scale/set/rollout/exec` except the ONE read-only egress probe
  in T-2 (`kubectl --context eks-agentos-dev -n agentos exec deploy/agentos-api -c api -- python -c "<urllib GET https://ci-agentos.frt.vn/api/healthz, print status only>"`).
- NO `helm`, `aws`, `docker`, `deploy-fast.sh`, `install-all.sh`.
- Never read or print secret files: `.env.ci/**`, `tmp/dev-eks/secrets/**`, `~/.aws`, `~/.kube`, `~/.ssh`, `~/.jump`, any `*.secret.yaml`.
  Never print tokens/passwords/cookies; redact `eyJ…`/Bearer in any pasted output.
- Only edit files listed under FILES; anything else needed → write it in the handoff as a question.
- Follow `CLAUDE.md` + `.kiro/steering/rules.md` (no per-case `if`, no swallowed errors, no skipped tests, tests red when the fix is reverted).

## FILES (allowed to write)
`scripts/lib/e2e-target.sh`, `scripts/e2e/e2e_target.py`, `services/ui-v2/e2e/helpers/target.ts`,
`scripts/lib/e2e-incluster.sh`, `scripts/e2e-local.sh`, the ≤9 consumer files from the grep above,
new/updated unit tests next to existing ones, `docs/specs/e2e-public-dial.html` (§Tasks status +
§Autonomous Decisions only), `docs/_handoff/e2e-public-dial-done.md` (new).

## EXIT GATE (run all, paste real output into the handoff)
1. `bash -n` + `shellcheck -S warning -x` on changed shell files.
2. `/Users/koi/Documents/workspaces/agentos/.venv/bin/python -m pytest <new/updated tests> -q -p no:cacheprovider --noconftest`
3. `/Users/koi/Documents/workspaces/agentos/.venv/bin/ruff check <changed .py>`
4. `cd services/ui-v2 && npm ci --prefer-offline --no-audit --no-fund && npm run check:fe` (lint + tsc + e2e typecheck).
5. E2E (R-4), from the worktree root:
   `E2E_PASSWORD_FILE=/Users/koi/Documents/workspaces/agentos/tmp/dev-eks/secrets/e2e-users.json DEV_EKS_OIDC_CLIENT_FILE=/Users/koi/Documents/workspaces/agentos/tmp/dev-eks/secrets/oidc-bff-client.json bash scripts/e2e-local.sh --quick`
   then the same with `E2E_DIAL=nginx` and `--only parity`. Compare the summary table with run
   `20261117-162911-7155` (6/15 PASS: teach_byot, parity, sso, mcp_admin, capability_review,
   intent_settings; FAIL with same check counts: golden2 12/15, device1 44/47, device2 -,
   device_recon 24/25, i18n_en 8/10, mcp_onboarding 22/29, factory 7/9, pack_goldens -, mcp_credentials 5/6).
   Any lane that changes → explain with log evidence.

## HANDOFF (write `docs/_handoff/e2e-public-dial-done.md`)
Files changed · design decisions · in-cluster egress result (R-3) · gate outputs (pasted) ·
E2E comparison table · open questions. Keep under 150 lines.
