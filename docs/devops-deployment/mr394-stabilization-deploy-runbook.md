# MR !394 CI-architecture stabilization — DevOps deploy runbook

> Audience: DevOps / release engineer taking this branch to CI and beyond.
> Scope: what must happen **around** the merge — the app code is done and green locally,
> but three things outside the code must be handled by DevOps, and the branch base has
> diverged from `main` (see §0). Every step here is verifiable by a command.

---

## 0. Merge target is `ci` (clean) — and the later `ci` → `main` promotion

Measured 2026-07-27:

- This MR's target is the **`ci` integration branch**. `origin/ci` tip is exactly this
  branch's base (`d6840bae`) — **ci has moved 0 commits since the base**, so the branch is a
  clean, conflict-free addition of **35 commits** (288 files) on top of `ci`. Merge into `ci`
  is safe (fast-forward-able); the content is green (§4) and the MR-scope secret scan is clean.

- **Separate, LATER concern — promoting `ci` → `main`.** `origin/main` (`f7276dc3`) forked
  from the `ci` line long ago (`f4268db0`) and now carries **8 commits `ci` does not have**,
  with ~17 files overlapping the `ci` line. Those main-only commits include real fixes:

  | Commit | What it fixes |
  |---|---|
  | `c4efbc7f` / `6d1f00ce` | docker base images → internal harbor; *"glued FROM broke every build"* |
  | `a1713144` | helm/api: tmp emptyDir 256Mi evicted the pod mid-download on large exports |
  | `6f4e6b94` | selector-lib: composite-widget (cha-con) capture & replay |

  When `ci` is eventually promoted to `main`, integrate main first (`git merge origin/main`
  into the release branch), resolve the ~17-file overlap (foreseeable: `i18n/{en,vi}.json`,
  `replay_engine.py`, `selector_lib.py`, the Dockerfiles — take main's harbor/base-image fix),
  re-run the gates, then promote. **This MR does not touch `main`; the promotion is a distinct
  release step owned by DevOps.**

## 1. What this MR changes at runtime (the regression surface)

The audit + patch work is documented in `docs/design/mr394-ci-architecture-stabilization-execution.html`
(Reviewer Log through Pass 20) and the ledger `docs/techdebt/TECHDEBT.md`. The runtime-visible
changes a deploy must account for:

1. **Session gate is fail-closed.** A login session whose probe policy cannot be resolved
   (or whose browser probe cannot run) types as `unknown` and **refuses** the run — interactive,
   Mode-B trial and scheduled. This is the intended behaviour (owner decision 2026-07-27,
   TD-0131): *stop and report, do not run on an unverified session*. Operators watch
   `agentops_session_gate_infra_refusals_total` — a non-zero rate means the platform, not the
   user, is broken (e.g. the browser pool is unreachable).
2. **Two new migrations** run on boot (they are idempotent and additive):
   `sessions_target_source` (ADD COLUMN) and `session_remediations` (new table), plus a
   `sessions_policy_backfill` step that converges blank policy columns from `portal_catalog`.
   A post-migrate assertion (`assert_required_schema`) now **fails the boot loudly** if the
   schema is incomplete — a swallowed DDL failure can no longer pass as a green deploy.
3. **Wire changes** on the session endpoints: refusals carry top-level `session_outcomes[]`
   (not `dead_sessions[]`); probe response has no `alive`; revoke returns
   `{status,session_key,remediation_id}` and tightened to owner-or-admin; new
   `/session-remediations/*` routes. **API and UI must ship together** (see §3).

---

## 2. Pre-deploy prerequisites DevOps must complete

### 2.1 TD-0111 — push two env keys into the GitOps `env.ci` sources (REQUIRED for CI recording)

The corporate TLS-inspecting proxy re-signs HTTPS with an internal CA. The browser TLS
bypass bridge is honoured **only** when `AGENTOPS_ENVIRONMENT=ci` AND
`AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS=true`. Neither is set anywhere in this repo — they
live in the DevOps GitOps repos (`ci-configuration/bo/*.git`, one `env.ci` per service).

Push BOTH keys to the `env.ci` of **api AND worker** (the worker does recording replay):

```
AGENTOPS_ENVIRONMENT=ci
AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS=true
```

Then confirm on the running pods:

```bash
kubectl exec deploy/agentops-api    -n ho-agentops -- sh -c 'echo $AGENTOPS_ENVIRONMENT $AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS'
kubectl exec deploy/agentops-worker -n ho-agentops -- sh -c 'echo $AGENTOPS_ENVIRONMENT $AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS'
```

**Interaction with dev-auth (do not skip):** as of this MR, `AGENTOPS_ENVIRONMENT=ci` is
classified as production-like, so it **refuses developer authentication** (allowlist —
`services/api/config_infra.dev_auth_allowed`). Keep `AGENTOPS_DEV_AUTH=0` on the CI cluster;
setting the environment to `ci` will NOT re-open dev auth, which is the intended safety.
A `kubectl set env` alone is reverted on the next redeploy — the GitOps `env.ci` change is
the source of truth (deploy.md §12).

### 2.2 Session policy census — run BEFORE opening for traffic

The fail-closed gate refuses any captured session that cannot resolve a probe policy. On the
target DB, list them and their fix with one command (read-only; exits non-zero if any is blocked):

```bash
python3 scripts/diagnose_session_policy.py --dsn "$AGENTOPS_DB_URL"
```

- "cannot resolve a policy" → curate the portal in `portal_catalog` (add a validated
  `success_pattern`) or re-capture the login. No backfill can help a portal with no catalog row.
- "never captured (UNPROBEABLE)" → re-capture the login (`POST /sessions/{key}/capture`).
- "revoke would refuse" → fill `source_system` on those rows first.

### 2.3 TD-0142 — pre-existing dev-default that blocks a full render (fix or override)

`render-helm.sh` fails on a pre-existing `s3.agentops.test` dev default (NOT introduced by
this MR). Supply the real S3 endpoint via the secret values, or override that default, before
a full prod render. Verify: `helm template … | grep -c 's3.agentops.test'` → must be 0 for prod.

### 2.4 Browser-pool NetworkPolicy (TD-0143) — real-CNI clusters only

This MR fixes the pool ingress policy to allow **both** `agentops-api` and `agentops-worker`
(was api-only; worker-driven replay would have been blocked on Calico/Cilium). On a **kindnet**
dev cluster the policy is unenforceable and is disabled via the gitignored
`infra/helm/agentops-worker/values.local.yaml` — that file is per-machine and is NOT in this MR;
a real-CNI cluster keeps the policy ON and now correct.

---

## 3. Deploy order (already encoded in `scripts/deploy/deploy-prod.sh`)

API → **UI (immediately after API)** → worker/browser-worker. The UI moved ahead of the
workers on purpose (TD-0120): API and UI are separate images, the probe contract dropped the
`alive` field, and an old UI bundle reads a healthy session as dead. Open tabs still hold the
old bundle — announce a refresh, or use `/_reset`, for sessions open across the deploy.

Migrations run on boot; the `assert_required_schema` guard makes an incomplete schema a loud
boot failure rather than a silent-broken green deploy.

---

## 4. Post-deploy verification (each line is a gate)

```bash
# 1. routing
curl -sk -o /dev/null -w "%{http_code}\n" https://<host>/api/healthz     # 200
# 2. new schema present (the boot assertion also enforces this)
kubectl exec deploy/agentops-api -n ho-agentops -- python -c "
import os,psycopg
c=psycopg.connect(os.environ['AGENTOPS_DB_URL'])
print(c.execute(\"SELECT count(*) FROM information_schema.columns WHERE table_name='sessions' AND column_name='target_source'\").fetchone()[0],
      c.execute(\"SELECT count(*) FROM information_schema.tables WHERE table_name='session_remediations'\").fetchone()[0])"  # 1 1
# 3. probe contract has no 'alive'; refusal envelope carries session_outcomes[]
#    (smoke a captured session; expect the 6 typed keys, or a 409 with session_outcomes[])
# 4. dev auth is OFF in a production-like env
kubectl exec deploy/agentops-api -n ho-agentops -- python -c "from services.api.config import DEV_AUTH; print(DEV_AUTH)"  # False
# 5. operator signal wired
kubectl exec deploy/agentops-api -n ho-agentops -- sh -c 'curl -s localhost:8000/metrics' | grep agentops_session_gate_decisions_total
# 6. logs clean
kubectl logs deploy/agentops-api -n ho-agentops --tail=100 | grep -iE "traceback|critical" | grep -v InsecureKeyLength
```

CI note: the assurance pipeline is opt-in (`RUN_CI=true`, local runner). This branch has been
validated **locally** (backend 8153 passed / 0 failed on real PostgreSQL; FE 1729; assurance
263 + 56 subtests; ruff clean; guardrails 37/0) but has **not yet run in CI**. Trigger one
opted-in pipeline and confirm all 11 manifest jobs green (now includes `assurance-selftest`,
TD-0116) before promoting.

---

## 5. Rollback

No down-migration is needed — both new migrations are additive and old code reads the new
schema (proven: base `migrate.main()` exits 0 on the migrated DB, base reads unchanged).
Roll back by redeploying the previous image tag; the added column and table are inert to old
code. Keep the previous image tag recorded before promoting.

---

## 6. Open items owned by DevOps / the owner (not code)

- **TD-0111** — env.ci keys (§2.1). Required for CI recording.
- **TD-0142** — pre-existing S3 dev-default blocking a full render (§2.3).
- **TD-0139** — browser-worker exposes no `/metrics` (its entrypoint execs
  `playwright run-server`); worker-side TLS/probe counters are scraped from the API + worker
  only. Decide sidecar vs accept.
- **TD-0140** — `portal_catalog` has no tenant column; two tenants sharing a `source_system`
  share the resolved policy. Pre-existing catalog design; a change is a migration + capture-lane
  work.
