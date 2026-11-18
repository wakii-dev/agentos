# prod-devops-alignment — T-4 done (R-6: build agentos-mcp-vendor-rest in-cluster)

## Build path found (read before editing)

`.gitlab-ci.yml` job `deploy-eks` → `scripts/ci/deploy-eks.sh` → `scripts/deploy-fast.sh --target eks ${EKS_DEPLOY_TARGETS:-all}`
→ `build_push_eks` → `scripts/lib/eks-builder.sh::eks_build_push` (the one in-cluster BuildKit build + push).
Tag = `scripts/lib/dev-eks.sh::ecr_git_tag` (`dev-<sha12>`), repo = `ecr_repo` → `<registry>/frt/agentos/agentos-<svc>`.
`install-all.sh` has its own bootstrap build loop (`APP_SERVICES`); it is not the post-merge path and was not touched.

Dev chart check: no dev chart deploys vendor-rest. `agentos-mcp-external-gateway` is not installed on EKS
(`install-all.sh` line ~521: "external MCP zone … not wired for EKS yet", TD-2310). So vendor-rest is build + push only.

## Files changed (this lane only)

| File | Change |
|---|---|
| `scripts/deploy-fast.sh` | `ALL_TARGETS` += `mcp-vendor-rest`; new `BUILD_ONLY_TARGETS=(mcp-vendor-rest)` + `is_build_only`; new `build_source <svc>` → Dockerfile + context (vendor-rest: `connectors/agentos-mcps-template/servers/vendor-rest/Dockerfile`, context `connectors/agentos-mcps-template`; every other svc unchanged: `infra/docker/<svc>.Dockerfile`, repo root); `deploy_one` builds a build-only target and never rolls it (with `--no-build` it is skipped with a note). Arg parser accepts `mcp-vendor-rest`. Usage header line added. |
| `scripts/ci/deploy-eks.sh` | Comment only: default `all` now lists the 5 rolled apps + `mcp-vendor-rest` build-only. No logic change (it already passes `all`). |
| `connectors/agentos-mcps-template/servers/vendor-rest/Dockerfile` | `FROM harbor.frt.vn/frt/python:3.12-slim` → `ARG BASE_REGISTRY=harbor.frt.vn/frt` + `FROM ${BASE_REGISTRY}/python:3.12-slim` (same pattern as `infra/docker/api.Dockerfile`). Needed because the in-cluster builder cannot reach harbor and passes `BASE_REGISTRY=docker.io/library`; default keeps the template's standalone `docker build` unchanged. COPY paths unchanged: the build path passes the template dir as context instead of rewriting the Dockerfile. |
| `scripts/ci/tests/test_deploy_fast_helm_rolls.py` | Fixture now creates the build Dockerfiles; `_run(extra_env=…)`; 4 new tests (below). |

## Contract / shape

- `deploy-fast.sh all` (what CI runs) ⇒ six `docker buildx build --push` calls, one tag:
  `<registry>/frt/agentos/agentos-{api,ui-v2,worker,bff,edge-gateway,mcp-vendor-rest}:dev-<sha12>`.
  Matches what prod pulls: `scripts/deploy/lib/helm-args.sh` → `$PROD_ECR_PREFIX/agentos-mcp-vendor-rest` with `IMAGE_TAG`.
- vendor-rest: no `kubectl set image`, no rollout, no helm call.
- Other images: same Dockerfile and same context (repo root) as before (asserted).
- A failed vendor-rest push fails the `deploy-fast` run (exit 1, the same as any other image). The other services still roll out, because they run in parallel.

## Tests (real counts)

- `../agentos/.venv/bin/python -m pytest scripts/ci/tests/test_deploy_fast_helm_rolls.py -q` → **14 passed** (10 before + 4 new).
  The worktree has no `.venv`, so I used the main checkout's venv.
  - `test_all_builds_vendor_rest_with_the_apps_tag_and_never_rolls_it`: `--target eks all` builds exactly the 6 repos with one tag; vendor-rest uses its Dockerfile, the template context and `BASE_REGISTRY=docker.io/library`; no non-build call names vendor-rest.
  - `test_app_builds_keep_the_repo_root_context`
  - `test_no_build_all_skips_the_build_only_image`
  - `test_vendor_rest_dockerfile_takes_the_builders_base_registry`
- EKS Job: `scripts/test-eks.sh services/tests/test_deploy_fast_err_trap.py test_e2e_incluster.py test_sandbox_targets.py test_ci_deploy_eks_err_trap.py -n 2` → **25 passed, 2 failed**. The 2 failures are in `test_deploy_fast_err_trap.py` and existed before this change: they fail the same way with HEAD's `deploy-fast.sh` swapped in (run `tmp/test-eks/20261118-151131-49676`, 2 failed). The cause is `docker-buildx plugin not found` inside the test image, in `eks_docker_config`, which runs before any target logic.
- `bash -n` is clean on both scripts. `shellcheck -x` reports only the existing SC1091 info lines.

## Red when reverted (proved once, then restored)

- Swapping in HEAD's `scripts/deploy-fast.sh` gave 2 failed / 12 passed: `test_all_builds_vendor_rest…` and `test_no_build_all_skips…` failed.
- Swapping in HEAD's Dockerfile gave 1 failed / 13 passed: `test_vendor_rest_dockerfile_takes_the_builders_base_registry` failed.
- After restoring both files: 14 passed. The swaps used file copies only, no git writes.

## Not verified

- I did not run a real in-cluster build of vendor-rest. The lane rules forbid kubectl/cluster calls outside `test-eks.sh`. The first post-merge `deploy-eks` run is the first real build.

## OPEN

1. **ECR repository `frt/agentos/agentos-mcp-vendor-rest` on dev may not exist.** I did not check it and did not create it. Until DevOps creates it, the vendor-rest push gets "name unknown / repository does not exist", and `deploy-eks` goes red after the 5 app rollouts. DevOps needs to create it (same settings as `frt/agentos/agentos-api`), with `ecr:PutImage` for the CI push credential (Secret `agentos-build/ecr-push`) and the dev role, **before this MR merges**. The prod mirror repo under `PROD_ECR_PREFIX` is part of T-7.
2. Developers who run `deploy-fast.sh` with no args (`all`) now also build vendor-rest. It is a small python image built in parallel with the others. Use explicit targets to skip it.
3. `install-all.sh` (`APP_SERVICES`, bootstrap build) does not build vendor-rest. This is not needed for R-6. If someone wants the bootstrap to build it too, that belongs to the owner of that file.
4. The `test_deploy_fast_err_trap.py` red is pre-existing (buildx plugin missing in the test image). It should get its own issue. I did not fix it because it is out of scope.
5. Spec §Tasks T-4 status and §Design "Autonomous Decisions" are not updated here because the spec is not in this lane's files. Suggested Autonomous Decisions entry: "vendor-rest builds from the template dir as context; the Dockerfile gets an `ARG BASE_REGISTRY`; it is in `all` as build-only."
