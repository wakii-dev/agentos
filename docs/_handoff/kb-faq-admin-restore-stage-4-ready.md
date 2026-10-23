# kb-faq-admin-restore — Stage 4 · agent `ready` (T-15 script · R-12; R-14 doc fix)

> Spec `docs/specs/kb-faq-admin-restore.html` · branch `fix/v3-kb-faq-admin-restore` · 2026-10-22 · Owner KhoiPD@fpt.com
> Nothing ran against kind, CI or any database. No commit.

## 1. Files

| File | Change |
|---|---|
| `scripts/kb-uat-ready.sh` | **new**, 195 LOC. The UAT readiness gate, `--target kind\|ci --commit SHA`. |
| `services/runtime/ai/eval/kb_uat_ready.py` | **new**, 271 LOC. Pure verdict logic for the script: `images`, `release` and `distribution` sub-commands. |
| `services/tests/test_kb_uat_ready.py` | **new**, 8 tests. |
| `docs/_handoff/kb-v2-v3-diff-data.md` | Line 18: "v3 CI KB is empty" struck through and corrected (R-14). |

## 2. Contract

`bash scripts/kb-uat-ready.sh --target kind|ci --commit SHA [--release-evidence DIR] [--faq-golden-run DIR] [--base-url URL] [--context NAME] [--namespace NS] [--skip-lane]`

The script runs four checks. Each prints PASS, FAIL or NOT_CHECKABLE.

**Exit codes:**
- `0`: all four checks PASS.
- `1`: at least one check FAILED.
- `3`: nothing failed, but at least one check was NOT_CHECKABLE. This is never treated as a pass.
- `2`: bad arguments, a missing `KUBECONFIG` for `--target ci`, an `*agentops*` target, or no python.

| # | Check | How | NOT_CHECKABLE when |
|---|---|---|---|
| 1 | images ⊇ commit | `kubectl get deploy agentos-{api,worker,ui-v2,bff}` reads the image and the rollout counts. The commit comes from hex runs in the image **tag** or from the OCI `org.opencontainers.image.revision` label (kind only, via `docker image inspect`). Then `git merge-base --is-ancestor`. An incomplete rollout is a FAIL. | The tag has no commit (kind `:dev` today, since the Dockerfiles stamp no label), the commit is unknown to local git, or the deployment is missing. |
| 2 | kb_document status distribution = v2 | Reuses `etl_v2.reconcile.status_distribution` on `spec_by_entity("kb_document")`, with both DB sessions `read_only`. DSNs come from the ETL's config home (`AGENTOS_DB_URL`, `AGENTOS_ETL_SOURCE_DB_URL`). **0 migrated rows is a FAIL**, so an empty KB never counts as "equal". | A DSN is unset, a DB is unreachable, or no vocabulary column is registered. |
| 3 | kb_release_check READY incl. faq-golden | Reads `<--release-evidence>/summary.json`. It requires `verdict=READY`, `failed_steps` empty, a `faq-golden` step with status **PASS** (a SKIP counts as FAIL), and `base_url` host equal to the target host. If `--faq-golden-run` is given, the step must have graded that run. | No evidence dir is given, or `summary.json` is unreadable. |
| 4 | read-only kb-admin lane | `playwright test --project=kb-admin --grep "W4-(W1\|W2\|W3\|D1) "` with `PLAYWRIGHT_BASE_URL=<target>`. Those tests are the worklist badges, the quarantine tab, the gate log and the glossary search; none of them creates data. The `kb-auth` setup still runs, because a dependency project is not filtered (checked with `--list`: 3 setups + 4 tests). Any failed or skipped test is a FAIL. | `--skip-lane` is given, or playwright is not installed. |

Default targets:
- kind: context `kind-agentos`, `https://agentos.test:8443`.
- ci: `KUBECONFIG` must be exported (no path is hard-coded), current context, `https://ci-agentos.frt.vn`.

## 3. Exit gate (real output)

- `bash -n scripts/kb-uat-ready.sh` printed SYNTAX_OK.
- `shellcheck scripts/kb-uat-ready.sh` was clean (installed at /opt/homebrew).
- `bash scripts/kb-uat-ready.sh --target kind --help` printed the usage and exited 0.
- `--target ci` without `KUBECONFIG` exited 2.
- `ruff check` on both new .py files: "All checks passed!"
- `AGENTOPS_TEST_PG_URL=…:5434/agentos_test pytest services/tests/test_kb_uat_ready.py -n 0` → **8 passed**. No PG is used; the conftest only needs the variable.
- **Dry run** without touching kind: `PYTHON=<repo venv> bash scripts/kb-uat-ready.sh --target kind --context kind-nonexistent-uat --commit HEAD --skip-lane` with no DSNs set. Every check came back NOT_CHECKABLE: images showed "no deployment/image found" ×4, status-distribution showed "config: AGENTOS_ETL_SOURCE_DB_URL is not set…", release-check showed "no --release-evidence DIR", and the lane showed "--skip-lane given". The result was "NOT READY … never a pass" and **exit 3**.
- Secret scan: see §7.

## 4. Autonomous decisions

- **AD-ready-1. Check 3 reads evidence and never runs `kb_release_check` itself.** Measure mode asks real chat questions (smoke, golden), which writes conversations to the target. The brief requires the script to be read-only toward the target. The operator runs the release check first, and the script grades its `summary.json`. Without evidence, check 3 is NOT_CHECKABLE.
- **AD-ready-2. A SKIPPED `faq-golden` step fails the gate,** even though `kb_release_check` itself treats SKIP as ok (`StepResult.ok`). R-12 says "including the faq-golden step".
- **AD-ready-3. The read-only lane subset is a grep in the script only.** No spec or test file changed, so `--skip-lane` is not the only path.
- **AD-ready-4. Kind cannot prove the image commit today.** `deploy-fast.sh` tags `:dev` and no Dockerfile sets a revision label. So check 1 on kind reports NOT_CHECKABLE instead of trusting build timestamps. See TD proposal 1.
- **AD-ready-5. The CI image tag format is unknown.** No doc in the repo records the Jenkins tag. The script accepts any 7–40 hex run in the tag. If the CI tag is something like `ci-37058` (the build number seen in the RCA), check 1 on CI is NOT_CHECKABLE until DevOps stamps a commit. See TD proposal 2.
- If `.venv` is missing in a worktree, python falls back to `python3`; override it with `PYTHON`.

## 5. R-14: doc fix and sources

`kb-v2-v3-diff-data.md:18` is now struck through and replaced with:
- CI holds 308 / 4,007 / 11 / 3 / 87 (RCA §3.1). Right after the ETL it held 306 / 3,996 (`v3-ci-etl-done.md`).
- **Who:** the v3 ETL session owned by KhoiPD@fpt.com, on B's order, run from the Mac over VPN. Commit `77b5980`, branch `ops/v3-ci-etl`.
- **When:** reports `etl-20261022T080630…` and `…081058…`, 2026-10-22 ~08:06–08:11 UTC.
- **Verified by:** count + checksum CERTIFIABLE, 306/306 objects by SHA-256, idempotent pass 2, `reembed --check` PASS, `verify_kb_migration` 67/69 (the 2 FAILs are identical on v2, TD-1205), smoke 6/6, golden 0.9564.
- **Gap:** the status distribution was not checked, which left the 14 OCR documents stuck. They were repaired 2026-10-22 (`stage-1-done.md` §3).
- **Not found:** any Jenkins/DevOps/`env.ci` record of the run, and who exactly ran `repair_ocr_status --apply` beyond "coordinator".
- **Not done (outside my file list):** the other R-14 bullets, i.e. TECHDEBT entries, the tracker Nhật ký line and the guides. They belong to the orchestrator (T-16).

## 6. Proposed TD entries (orchestrator assigns ids)

1. **P2 · infra/build.** No image is traceable to a commit on kind. `infra/docker/*.Dockerfile` set no `org.opencontainers.image.revision` and `deploy-fast.sh` tags `:dev`. Fix: `--build-arg GIT_SHA=$(git rev-parse HEAD)` plus `LABEL org.opencontainers.image.revision=$GIT_SHA` in the four Dockerfiles. Until then, check 1 of `kb-uat-ready.sh --target kind` is NOT_CHECKABLE.
2. **P1 · devops/CI.** The CI image tag format is undocumented, and it must carry the git commit (tag `<semver>-<sha7>` as in `docs/devops-deployment/image-build-and-promotion.md` §5.2, or the OCI revision label). Otherwise check 1 on CI is NOT_CHECKABLE and HR cannot be handed CI (R-12). Ask DevOps for the Jenkins tag scheme.
3. **P3 · docs.** There is no CI-side record of the 2026-10-22 ETL run (Jenkins/DevOps), and `ci-v3-round-4-after-mr-11-14.md:306` still asks DevOps for an ETL account the run did not use. Update that line.

## 7. Secret scan

`bash scripts/secret-scan.sh scripts/kb-uat-ready.sh services/runtime/ai/eval/kb_uat_ready.py services/tests/test_kb_uat_ready.py docs/_handoff/kb-v2-v3-diff-data.md docs/_handoff/kb-faq-admin-restore-stage-4-ready.md` → **BLOCK=0 WARN=0 INFO=0 CLEAN**.
