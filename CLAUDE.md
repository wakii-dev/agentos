@.kiro/steering/rules.md

# CLAUDE.md — AgentOS v3 (`frt-public-projects/aix-bo/agentos`)

> **All working rules live in `.kiro/steering/rules.md`** (imported on line 1): **G0–G14** are the
> global baseline, copied verbatim (English; G14 = ROOT) — harness north-star, lifecycle, DAG, freshness, change
> discipline, code health, LLM, eval, review, security, issue tracking, roles, verify-before-claim,
> the one AWS EKS entry point, ROOT. **P1–P9** (Vietnamese) are this repo's own rules: architecture +
> canonical paths, commands, environments, frontend, LLM routing/guard, eval thresholds, security
> identifiers, branch/MR/GitLab tracker/BMAD. This file is **repo map + key commands only** — do not
> duplicate rules here. Keep it current on big moves; trust the code over this list.

⚠️ **AgentOps v2 is a different product and is LIVE on the dev machine** (cluster `ho-agentops`,
host ports 80/443). Never point tests, port-forwards or kubectl/helm writes at anything named
`*agentops*`; always pass an explicit `--context` (rules P3.1).

## Branch & commit (operational)

- **`ci` is the integration branch**; it is what deploys. **Local `ci` is PULL-ONLY** — never
  commit to / push / modify `ci` (or `main`). Branch `feat/<issue>-<slug>` / `fix/<issue>-<slug>`
  off `ci`, open an MR into `ci` with `Closes #<issue>`. `origin` is the only remote. CI is
  **opt-in** (`RUN_CI=true`); a merge request creates **no** pipeline (the MR job `be-tests-mr` of #2671
  was removed, owner 2026-12-08) — except post-merge jobs: a merge into `ci` closes its `Closes #n`
  issues, and the pipeline holds a MANUAL `deploy-eks` job (Play button; only people allowed on the
  protected GitLab environment `dev-eks` can run it; spec `ci-deploy-eks`, #2669). A pipeline schedule on `ci` every 10 min (`AUTO_DEPLOY_EKS=true`)
  deploys HEAD when it is not yet on `dev-eks` (`auto-deploy-plan` → child `auto-deploy-eks`; spec `auto-deploy-eks`, #2679). Work items live in GitLab Issues (rules P8.2).
  The RAI Cowork desktop app is released by the Jenkins job `cowork-release-ci`
  (`infra/jenkins/cowork-release-ci.Jenkinsfile`, rules P8.1): triggered by Build with Parameters like the other jobs (person, OneClick or CI account `rai`), no GitLab webhook, never runs by itself on merge; all stages run on
  `MacStudio-iOS-Agent` (no Linux agent; B 2026-11-20). parameter `COWORK_RELEASE_BRANCH` picks the released branch (default `ci` / `main`, B 2026-12-01); prod has its own job file (`infra/jenkins/cowork-release-prod.Jenkinsfile`: prod S3 feed by default, App Center optional). On the ci job the installer is distributed through App Center (like mRSA) as a `.zip` of the signed `.app`, job parameters (B 2026-11-23); there the S3 feed is an optional target, off by default, and publishes only when a bump MR raised the version. iOS has two jobs, no uat (#2710): `cowork-release-ci-ios` (`vn.frt.raicowork.ci`, branch `ci`) and `cowork-release-prod-ios` (`vn.frt.raicowork`, branch `main`), files `infra/jenkins/cowork-release-{ci,prod}-ios.Jenkinsfile`: Enterprise In-House `.ipa` to App Center only, signed with `fastlane match enterprise --readonly` like the mobile jobs (secrets `MATCH_PASSWORD` + the build keychain password `cowork-build-keychain`, bound only in the build stage; the certificate lives in the unlocked `build.keychain`, never the login keychain, #2745). Android has two jobs (#2748): `cowork-release-{ci,prod}-android` (`vn.frt.raicowork.ci` / `vn.frt.raicowork`, files `infra/jenkins/cowork-release-{ci,prod}-android.Jenkinsfile`, agent `MacStudio-Android-Agent`): universal `.apk` built by `scripts/ci/cowork-android-build.sh`, release-signed with one Cowork keystore (credentials `cowork-android-keystore` + `cowork-android-keystore-password`, build stage only), App Center only.
  Windows has two jobs (#2462 T-9, B 2026-12-07): `Windows-cowork-release-{ci,prod}` (folder `AgentOS`, files
  `infra/jenkins/cowork-release-{ci,prod}-windows.Jenkinsfile`, default branch `ci` / `main`): cross-built on the same Mac
  (cargo-xwin), Authenticode-signed with the SafeNet USB token (one PIN, one credential per channel `cowork-windows-token-pin-{ci,prod}`,
  build stage only), App Center (OsId Windows); the ci job also has the optional `s3-feed` target like macOS ci (updater feed
  `windows-x86_64`); prod is App Center only; only a signed installer is uploaded.
- **Commit ONLY after the user has tested and confirmed success.** One scoped unit per commit;
  conventional-commit message, 3–5 lines. **Author = the developer's own git identity; NEVER add
  `Co-Authored-By` / any AI-attribution line.** Security-scan the diff before every commit/push.
- **Enforced for Claude Code** by `.claude/settings.json` + `.claude/hooks/git-guard.sh` (local,
  gitignored): attribution off; blocks `--no-verify` / `-c core.hooksPath=…`, AI-attribution
  trailers, commits while on `ci`/`main`, pushes to `ci`/`main`; every `git push` asks first.

## What this is

Multi-tenant **digital-workforce platform** (AgentOS v3) for FPT Retail finance/back-office ops
(FPTShop, Long Châu). Users **teach** a process by chat ("Dạy việc"); the platform composes
**digital workers** whose **skills** are instances of platform-defined **skill types**, wires them
into a DAG that runs on **Temporal**, with human approval by assignee, BYOT and steps that run on
the user's own machine (Edge Gateway + Cowork). UI language `vi` (EN overlaid).
Compliance-heavy (CASAN / ISO 42001 / EU AI Act / NIST). Runs side by side with v2 (ADR-0069).

## Architecture (request → execution)

```
Portal (services/ui-v2) ──/bff/*──► BFF (services/bff, Fastify token handler, ADR-0068)
                                       │ /bff/api/* proxy (attaches Bearer)
                                       ▼
                         FastAPI core (services/api) ── Keycloak (OIDC), RBAC, /teach,
                                       │ enqueue          workforce, devices, KB …
                                       ▼
Temporal worker (services/runtime) ── workflow DAG; skill type → activity; ai/ = LLM + guard
   │ placement=device → activities/edge_dispatch.py
   ▼
Edge Gateway (services/edge-gateway, Rust/axum, ADR-0066) ◄─WSS─► Cowork (apps/cowork, Tauri 2)
                                                                 + MV3 extension (apps/cowork-extension)
Postgres (pgvector) · Redis · MinIO · OTel/Prometheus · contracts/ (OpenAPI + JSON Schema → TS/Py/Rust)
LLM: tiers via openai_compat (services/api/config_llm.py). The helm overlay values-local.yaml points
     every tier at the company H100 vLLM (inherited by the EKS overlay); only the FAQ tier is
     Anthropic (ADR-0084). No local ollama.
```

## Repository map (key areas — not exhaustive)

| Path | Purpose |
|------|---------|
| `services/api/` | FastAPI core: `app.py`, auth/RBAC, `routes_*.py` (`routes_teach.py`, `routes_devices.py`, `routes_device_grants.py`, workflows, workforce, KB…), `config*.py` incl. `config_llm.py`. |
| `services/runtime/` | Temporal worker + domain: `worker.py`, `workflow.py`, `dag_scheduler.py`, `migrate.py` + `migrations*/`. Subpkgs: `skill_types/`, `skills/`, `workers/`, `devices/`, `ai/` (`_skill_factory`, `_synth_params`, `chat_worker*`, `eval/`, `guard/`, kb_*), `tools/`, `activities/`, compliance packs. |
| `services/ui-v2/` | **Portal — the only FE tree** (Vite/React/TS, Tailwind v4 `@theme`, react-router, TanStack Query; typed clients `src/lib/*`; Playwright lanes `teach`, `parity`, `kb`). Teach wizard SoT: `src/components/teach/teachReducer.ts`. |
| `services/bff/` | Fastify BFF (token handler / data shaping). |
| `services/edge-gateway/` | Rust/axum device gateway (WSS, Ed25519 challenge, policy pack, revocation). |
| `apps/cowork/` · `apps/cowork-extension/` | Desktop client (Tauri 2) · Chrome MV3 extension. |
| `contracts/` | Contract-first schemas, `generated/` clients, `naming-map.json` (v2→v3 names, ADR-0058/0069). |
| `services/tests/` | pytest (**PG-only harness**). |
| `infra/` | `helm/agentos-*` charts + `bootstrap/` (`install-all.sh`), `eks/`, `keycloak/`, `docker/` (Dockerfiles). `infra/kind/` is gone (GitLab #1588): `mcp-mocks.yaml` + `llm-sim.yaml` live in `eks/`. |
| `scripts/` | `deploy-fast.sh`, `e2e-local.sh`, `lib/`, `secret-scan.sh`, `lint-guardrails.sh`, `install-pre-commit.sh`, `check-status-sync.sh`, `demo/seed_v3_demo.py`. |
| `docs/` | `specs/`, `_handoff/` (stage handoffs), `adr/`, `roadmap/decisions/` (ADRs), `conventions/`, `guide/`, `demo/`, `devops-deployment/`; `project/tracker.md` + `techdebt/TECHDEBT.md` (history once migrated to GitLab Issues). |

## Key commands

The **only** dev/E2E environment is the AWS EKS cluster, context **`eks-agentos-dev`**
(kubeconfig `~/.kube/agentos-eks-dev.yaml`, ns `agentos` / `agentos-infra`, auth = CI realm,
rules G13 + P3.1). Images are built by the **in-cluster BuildKit** (ns `agentos-build`,
`scripts/lib/eks-builder.sh`) and the backend suite runs as a **Job with its own PG** (ns
`agentos-test`) — the Mac needs the docker CLI + buildx plugin as clients only, no daemon.

```bash
# Stack on EKS (idempotent) · redeploy · E2E through the real ingress
bash infra/helm/bootstrap/install-all.sh                         # (= --target eks, the only target)
./scripts/deploy-fast.sh api worker ui-v2 bff                   # --helm when values/templates change
bash scripts/e2e-local.sh --quick                               # --in-cluster to run as a Job
kubectl --context eks-agentos-dev get pods -n agentos

# Backend pytest (PG-only harness) as a Job on EKS: in-cluster image build + ephemeral PG sidecar,
# results in tmp/test-eks/<run>/ (pytest.log, junit.xml); exit = pytest's. Pre-existing reds exist
# on HEAD — compare the failing LIST against a clean baseline, not the count.
DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh                 # pytest services -n 8 -ra
DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests -k kb -n 4
#   (DEV_EKS_TEST_IMAGE_REPO until DevOps creates frt/agentos/agentos-test; also `make test-eks ARGS=…`)

# Static checks / unit tests (no infra)
cd services/ui-v2 && npm run check:fe && npm run test      # lint + tokens + tsc + vitest
cd services/bff && npm run check                           # tsc + eslint + vitest
cd services/edge-gateway && cargo test
make contracts-gen            # regenerate TS/Py/Rust clients;  make contracts-check in pre-commit
python3 .claude/skills/agentos-api/scripts/agentos_api.py --routes   # project skill `agentos-api`: call the existing AgentOS APIs (workflows, pack tables, connections, runs); account in .claude/skills/agentos-api/.env.<profile> (git-ignored; older ~/.config/agentos-api/<profile>.env); spec agentos-api-skill, #3049
.venv/bin/python scripts/wf_readiness.py --workflow <wf_id> [--endpoints tmp/endpoints.json]   # gaps mock → real E2E on CI, by owner (docs/integrations/README.md)
```

**kind / local PG removed (G13 transition ended 2026-10-30, spec `dev-env-eks` T-10, GitLab #1579):**
`install-all.sh`, `deploy-fast.sh`, `e2e-local.sh`, `make e2e-local*` / `test*` / `bootstrap` have
ONE target, dev EKS (`--target eks` is still accepted; `--target kind` is refused). The kind cluster
`agentos` and the `agentos-test-pg` container (:5434) are gone — never create or target them.
The residue went in GitLab #1588: the sandbox allowlist (`scripts/lib/sandbox-targets.sh` ⇄
`infra/keycloak/_sandbox_targets.py`) and the E2E resolvers (`scripts/e2e/e2e_target.py`,
`services/ui-v2/e2e/helpers/target.ts`) accept only `eks-agentos-dev`; lanes `sso` /
`teach_byot` run on the CI realm (company-SSO checks skip with a reason until #1596; teach_byot
O-5 runs on its own mock portal `byot-mock-portal`, applied by `install-all.sh` — #1601; its
`o5g` "continues after login" check depends on #490), `external`
waits for its zone on EKS (#1550); the lane table shows skips (`20/20+1s`).
Demo data: `scripts/demo/seed_v3_demo.py` under the E2E resolver env (usage in its header; users:
`docs/demo/agentos-v3-local-demo.html`).

## Conventions (repo-specific; full rules in rules.md)

- **Lint / gate:** ruff (`py312`, line-length 100). `.githooks/pre-commit` is the single local gate
  (secret/PII scan, eslint + copy-jargon + token ratchet on staged UI, guardrails incl. the **T-20
  legacy-name check**, contracts, status sync) — install once: `bash scripts/install-pre-commit.sh`.
- **Tenancy:** Postgres RLS via `SET LOCAL ROLE` (isolate `SET ROLE` in a SAVEPOINT; `tenant_id`
  fail-closed on the worker path).
- **UI docs:** every `services/ui-v2` screen change updates `docs/guide/user-guide.html` (VN) +
  `docs/guide/agentops-user-guide.html` (EN) in the same change.
- **Where work stands:** GitLab Issues + the spec's §Tasks + latest `docs/_handoff/*-done.md` — then
  verify in code.
