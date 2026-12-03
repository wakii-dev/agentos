# CI/CD Pipeline — HO AgentOps Multi-Agent Platform

| Field | Value |
|-------|-------|
| **Owner** | DevOps Lead, Release Manager |
| **Version** | 1.1 |
| **Last reviewed** | 2026-07-25 |
| **Next review** | 2026-10-23 |
| **Companion docs** | [image-build-and-promotion.md](./image-build-and-promotion.md), [release-and-versioning.md](./release-and-versioning.md), [gitlab-runner-and-pages-setup.md](./gitlab-runner-and-pages-setup.md), [production-deployment-runbook.md](./production-deployment-runbook.md) |

---

## 1. Mục đích

Tài liệu này mô tả toàn bộ CI/CD pipeline của HO AgentOps platform:

- Kiến trúc 2 pipeline song song (GitLab CI + GitHub Actions).
- Stages, jobs, gates cho mỗi pipeline.
- Branch policy, tag policy, merge gates.
- Image scan policy, SBOM, signing.
- Doc lint automation để đảm bảo documentation luôn đồng bộ với code.
- Failure recovery procedures.

**Scope**: Pipeline configuration, policy, và governance. KHÔNG bao gồm chi tiết image build (xem `image-build-and-promotion.md`) hay release versioning (xem `release-and-versioning.md`).

### 1.1 Trạng thái hiện hành có thẩm quyền — `RUN_CI=true`

> **Supersession notice (2026-07-25):** Mục này mô tả pipeline đang được cấu hình trong `.gitlab-ci.yml` và **thay thế mọi mô tả mâu thuẫn ở các mục sau**. Các sơ đồ, branch matrix, Pages automation và stage build/scan/sign/push/promote/deploy bên dưới là target state hoặc lịch sử trừ khi chúng lặp lại chính xác contract `RUN_CI=true`; chúng không phải bằng chứng rằng job/pipeline tự động hiện tồn tại.

- Bộ pipeline assurance đầy đủ chỉ được tạo khi operator đặt chính xác `RUN_CI=true` và local project runner đang chạy. Không đặt biến này chỉ vì có MR/push; việc thiếu pipeline không được ghi nhận như một lần chạy xanh. Hai ngoại lệ (#2671 R-3, rules P8.1): một MR vào `ci` (`merge_request_event`, target `ci`; MR vào `main`, kể cả MR release `ci → main`, không tạo pipeline) tự tạo pipeline chỉ gồm job `be-tests-mr` (test của chính MR trên Postgres; chặn khi có test đỏ MỚI so với merge-base; artifact `be-tests-mr-selection.json`), và push vào `ci` tạo pipeline hậu-merge (`close-merged-issues`, `deploy-eks` thủ công). Push vào nhánh đã có MR mở không tạo pipeline nhánh (pipeline MR thay thế). `be-tests-mr` không thay `RUN_CI=true`: các job assurance vẫn chỉ có khi opt-in.
- `assurance-bootstrap` là stage đầu tiên. Job dùng `GIT_DEPTH=0`, không dump environment, không fetch/push, và nhận range theo nguồn:
  - MR: base = `CI_MERGE_REQUEST_DIFF_BASE_SHA`, head = `CI_COMMIT_SHA`.
  - Push: base = `CI_COMMIT_BEFORE_SHA`, head = `CI_COMMIT_SHA`.
  - Web/API/trigger/schedule/pipeline: operator phải truyền full immutable `ASSURANCE_BASE_SHA`; head = `CI_COMMIT_SHA`.
- Base/head thiếu, all-zero, abbreviated, không đúng SHA-1/SHA-256 object format, không tồn tại, bằng nhau, không có quan hệ ancestor, hoặc head khác checkout đều fail closed. Diff rỗng cũng fail. Shallow clone thiếu base không được tự fetch; nó fail để operator sửa checkout. Diff dùng NUL framing, `--no-renames`, `--no-ext-diff` và `--no-textconv`, nên rename được kiểm tra như delete + add; deleted path vẫn được phân loại. Tên file có Unicode control/format byte, non-UTF-8, backslash hoặc path không canonical bị từ chối an toàn.
- `scripts/ci/assurance-manifest.json` là **nguồn duy nhất** của path class và additive required-job union. Unknown path làm bootstrap đỏ trước các job assurance. Không sao chép matcher sang YAML.
- Mọi job được manifest tham chiếu kế thừa `.assurance-required` và cả 10 job chạy như một assurance superset khi `RUN_CI=true`. Manifest chọn tập tối thiểu phải thấy trong evidence; pipeline xanh vẫn yêu cầu toàn bộ superset xanh. Job thiếu script, `allow_failure`, local/inherited `rules`, duplicate policy key, `needs` không phụ thuộc thật vào bootstrap, bypass bootstrap stage, YAML include chưa được resolver hỗ trợ, hoặc thiếu shared parent làm structural validation fail.
- Artifact `ci-bootstrap-evidence.json` chứa command/version/exit metadata, immutable base/head, changed paths, selection, CI realization và đúng 10 ordered input identities (SHA-256, full Git blob OID, regular Git mode). Python validator và Draft 2020-12 schema khóa cùng fields/enums/state correlations; verifier recompute tại đúng head. Runtime output chỉ là artifact/out-of-band, không được ghi đè immutable input/schema/template, không được đi qua symlink, và repository chỉ giữ schema/template tại `docs/evidence/ci-bootstrap/2026-07-25/`.
- `selection.required_evidence` là non-job evidence. Bootstrap chọn nhưng không giả mạo kết quả GitLab CI lint; reviewer đính kèm read-only lint của đúng YAML/head riêng theo checklist.
- **Job nào thực sự tồn tại trong một pipeline đã opt-in:** `assurance-bootstrap` + 10 job manifest kế thừa `.assurance-required` nên được tạo trong MỌI pipeline `RUN_CI=true`; `error-contract-check` cũng có rule opt-in để gate bắt buộc này không im lặng biến mất trên nhánh không phải default. Các job còn lại (`pages`, `e2e-smoke`, `e2e-visual-regression`, `e2e-full`, `perf-gate`, `chaos-weekly`, `redteam-24x7`, `keycloak-provision`) chỉ tồn tại khi source/ref/tag của chính pipeline đã opt-in cũng khớp rule riêng của chúng — pipeline `web`/manual trên feature branch không tạo job nào trong nhóm này. Job không được tạo **không phải** job pass.
- **Merge gate hiện hành:** GitLab của dự án KHÔNG bật `only_allow_merge_if_pipeline_succeeds`; vì vậy không job nào trong file này tự chặn merge. Các mô tả "block merge" / "required-to-merge" ở §5 và §8 là **target state**, không phải trạng thái đang cấu hình.

**Local/read-only preflight (không tạo pipeline):**

```bash
BASE_SHA=<full-ancestor-sha>
HEAD_SHA=$(git rev-parse HEAD)
python3 -S scripts/ci/assurance_ci.py
python3 -S scripts/ci/assurance_bootstrap.py run \
  --pipeline-source web --manual-base "$BASE_SHA" --head "$HEAD_SHA" \
  --output ci-bootstrap-evidence.json
python3 -S scripts/ci/assurance_bootstrap.py verify \
  --evidence ci-bootstrap-evidence.json
glab ci lint .gitlab-ci.yml --include-jobs   # read-only, when glab auth exists
rm -f ci-bootstrap-evidence.json             # runtime output is never committed
```

Trước merge, copy `required_jobs` từ artifact vào MR checklist, xác nhận từng job hiện diện/non-skipped/non-empty và CI-lint hợp lệ tại đúng head. Không trigger pipeline từ runbook này; operator quyết định riêng khi runner sẵn sàng.

---

## 2. Pipeline Architecture Overview

> **TARGET STATE (§1.1 supersedes).** Cột `Trigger` và sơ đồ dưới đây mô tả kiến trúc
> mong muốn. Hiện hành: GitLab CI **không** tự tạo bộ pipeline đầy đủ cho MR hay push (MR vào `ci` chỉ tự có job
> `be-tests-mr`, MR vào `main` không có pipeline, push vào `ci` chỉ có job hậu-merge); bộ đầy đủ chỉ tồn tại khi operator đặt
> chính xác `RUN_CI=true` với local runner đang chạy.
> Vai trò `doc lint` của GitHub Actions cũng chưa tồn tại — `.github/workflows/` hiện chỉ
> có `ci.yml` + `nightly-portal.yml`; `doc-lint.yml` ở §4.3 là workflow **đề xuất**.

### 2.1 Dual-pipeline strategy

| Pipeline | Platform | Vai trò | Trigger (target state) |
|----------|----------|---------|---------|
| **Primary** | GitLab CI | Build, scan, sign, push, promote, deploy prod | Push to `main`, MR, manual |
| **Secondary** | GitHub Actions | PR validation, nightly portal test, doc lint | PR, push, schedule |

**Lý do dual-pipeline**: GitLab CI chạy trên self-hosted runner (truy cập internal registry + Vault), GitHub Actions dùng cho open-source validation và nightly integration tests với external portal.

### 2.2 Source-to-prod flow

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        SOURCE-TO-PROD FLOW                              │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  Developer ──push──► feature branch                                     │
│       │                    │                                            │
│       │              GitHub Actions: lint + test + build verify          │
│       │                    │                                            │
│       ▼                    ▼                                            │
│  Merge Request ──────► GitLab CI (MR pipeline)                          │
│       │                    │                                            │
│       │              lint → test → build → scan → sbom                  │
│       │                    │                                            │
│       ▼                    ▼                                            │
│  Merge to main ─────► GitLab CI (main pipeline)                         │
│                            │                                            │
│                      lint → test → build → scan → sbom → sign → push    │
│                            │                                            │
│                            ▼                                            │
│                      Registry (sandbox tag)                              │
│                            │                                            │
│                      [manual] promote → staging                          │
│                            │                                            │
│                      [manual] promote → prod                             │
│                            │                                            │
│                      [manual] deploy → K8s cluster                       │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

### 2.3 Nightly (GitHub Actions)

```
Schedule (05:00 ICT) ──► nightly-portal.yml ──► Playwright real portal test
                                                      │
                                                 PASS/FAIL alert
```

---

## 3. GitLab CI Pipeline (Primary)

### 3.1 Stages overview

```
stages:
  - lint
  - test
  - build
  - scan
  - sbom
  - sign
  - push
  - promote
  - deploy
  - pages
```

### 3.2 Stage: lint

| Job | Tool | Target | Fail condition |
|-----|------|--------|----------------|
| `lint:python` | ruff | `services/`, `scripts/` | Any error |
| `lint:ui` | eslint | `services/ui/` | Any error |
| `lint:dockerfile` | hadolint | `infra/docker/*.Dockerfile` | Any warning ≥ DL3000 |
| `lint:shell` | shellcheck | `scripts/*.sh` | Any error |
| `lint:helm` | `helm lint` | `charts/agentops/` | Any error |
| `lint:kube` | kube-linter | Rendered manifests (`helm template`) | Any error |
| `lint:iac` | checkov | Helm output YAML | HIGH/CRITICAL finding |

### 3.3 Stage: test

| Job | Tool | Target | Notes |
|-----|------|--------|-------|
| `test:phase4-postgres-contract` | pytest + Postgres 16 service | `services/tests/contract/` | **Existing** — ACR1–ACR8 |
| `test:unit-api` | pytest | `services/tests/` (excl. contract/) | Unit + integration |
| `test:ui` | Vitest | `services/ui/` | `npm run test:fe` |

### 3.4 Stage: build

Build 4 images multi-stage:

| Image | Dockerfile | Context |
|-------|-----------|---------|
| `agentops-api` | `infra/docker/api.Dockerfile` | `.` |
| `agentops-worker` | `infra/docker/worker.Dockerfile` | `.` |
| `agentops-browser-worker` | `infra/browser-worker/Dockerfile` | `.` |
| `agentops-ui` | `infra/docker/ui.Dockerfile` | `.` |

**Tag format**: `<semver>-<git-sha-short>` (ví dụ: `1.2.3-a1b2c3d`).

### 3.5 Stage: scan

- **Trivy image scan**: quét từng image vừa build.
- **Trivy filesystem scan**: quét source code cho secrets/misconfig.
- **Gate**: fail pipeline nếu có HIGH hoặc CRITICAL CVE (xem §8 cho allow-list).

### 3.6 Stage: sbom

- **Tool**: syft
- **Output**: SPDX + CycloneDX format.
- **Attach**: upload SBOM làm release artifact trên GitLab.

### 3.7 Stage: sign

- **Tool**: cosign
- **Key**: Vault transit key (xem `docs/security/secrets-architecture.md`).
- **Action**: sign image digest, attach signature to registry.

### 3.8 Stage: push

- Push signed images to registry (placeholder — xem D8 registry decision).
- Tag bằng digest để đảm bảo immutability.
- Retag với semver + `latest` cho sandbox namespace.

### 3.9 Stage: promote (manual)

Promotion path: `sandbox` → `staging` → `prod`.

- Manual trigger bởi Release Manager.
- Copy image (by digest) sang registry path tương ứng.
- Không rebuild — chỉ retag/copy.

### 3.10 Stage: deploy (manual)

- Trigger `scripts/render-helm.sh` + `scripts/deploy-prod.sh`.
- Requires approval từ DevOps Lead.
- Xem chi tiết tại `production-deployment-runbook.md`.

### 3.11 Stage: pages (existing)

- Chạy `scripts/build_pages.py` → publish `public/` lên GitLab Pages.
- Trigger khi thay đổi docs hoặc manual.

### 3.12 Skeleton `.gitlab-ci.yml`

> **Lưu ý**: Đây là target state. Hiện tại `.gitlab-ci.yml` chỉ có `test` + `deploy` stages.

```yaml
# ─── TARGET STATE — GitLab CI Pipeline ───────────────────────────────────
stages:
  - lint
  - test
  - build
  - scan
  - sbom
  - sign
  - push
  - promote
  - deploy
  - pages

variables:
  REGISTRY: "${CI_REGISTRY}"  # placeholder — update khi D8 finalized
  IMAGE_TAG: "${CI_COMMIT_TAG:-${CI_COMMIT_SHORT_SHA}}"
  TRIVY_SEVERITY: "HIGH,CRITICAL"

# ─── LINT ────────────────────────────────────────────────────────────────
lint:python:
  stage: lint
  image: python:3.12-slim
  script:
    - pip install ruff
    - ruff check services/ scripts/

lint:ui:
  stage: lint
  image: node:20
  script:
    - cd services/ui && npm ci && npx eslint .

lint:dockerfile:
  stage: lint
  image: hadolint/hadolint:latest-alpine
  script:
    - find infra/docker -name '*.Dockerfile' -exec hadolint {} +

lint:shell:
  stage: lint
  image: koalaman/shellcheck-alpine:stable
  script:
    - find scripts/ -name '*.sh' -exec shellcheck {} +

lint:helm:
  stage: lint
  image: alpine/helm:3.15
  script:
    - helm lint charts/agentops/

lint:kube:
  stage: lint
  image: stackrox/kube-linter:latest
  script:
    - helm template agentops charts/agentops/ -f charts/agentops/values.yaml > /tmp/rendered.yaml
    - kube-linter lint /tmp/rendered.yaml

lint:iac:
  stage: lint
  image: bridgecrew/checkov:latest
  script:
    - helm template agentops charts/agentops/ -f charts/agentops/values.yaml > /tmp/rendered.yaml
    - checkov -f /tmp/rendered.yaml --framework kubernetes --hard-fail-on HIGH,CRITICAL

# ─── TEST ────────────────────────────────────────────────────────────────
phase4-postgres-contract:
  stage: test
  image: python:3.12-slim
  services:
    - name: postgres:16
      alias: postgres
  variables:
    POSTGRES_USER: agentops
    POSTGRES_PASSWORD: agentops
    POSTGRES_DB: agentops_test
    AGENTOPS_TEST_DB_URL: "postgresql://agentops:agentops@postgres:5432/agentops_test"
  before_script:
    - pip install --no-cache-dir psycopg[binary]>=3.2 pytest pytest-rerunfailures pydantic pydantic-settings
    - pip install --no-cache-dir -r services/requirements.txt 2>/dev/null || true
  script:
    - pytest services/tests/contract/test_phase4_postgres.py -q

test:unit-api:
  stage: test
  image: python:3.12-slim
  script:
    - pip install -r services/requirements.txt
    - pip install pytest pytest-asyncio
    - pytest services/tests -q --ignore=services/tests/contract

test:ui:
  stage: test
  image: node:20
  script:
    - cd services/ui && npm ci && npm run test:fe

# ─── BUILD ───────────────────────────────────────────────────────────────
.build-image:
  stage: build
  image: docker:24
  services:
    - docker:24-dind
  variables:
    DOCKER_TLS_CERTDIR: "/certs"
  script:
    - docker build -t ${REGISTRY}/${IMAGE_NAME}:${IMAGE_TAG} -f ${DOCKERFILE} .
    - docker save ${REGISTRY}/${IMAGE_NAME}:${IMAGE_TAG} > /tmp/${IMAGE_NAME}.tar
  artifacts:
    paths:
      - /tmp/${IMAGE_NAME}.tar
    expire_in: 2 hours

build:api:
  extends: .build-image
  variables:
    IMAGE_NAME: agentops-api
    DOCKERFILE: infra/docker/api.Dockerfile

build:worker:
  extends: .build-image
  variables:
    IMAGE_NAME: agentops-worker
    DOCKERFILE: infra/docker/worker.Dockerfile

build:browser-worker:
  extends: .build-image
  variables:
    IMAGE_NAME: agentops-browser-worker
    DOCKERFILE: infra/browser-worker/Dockerfile

build:ui:
  extends: .build-image
  variables:
    IMAGE_NAME: agentops-ui
    DOCKERFILE: infra/docker/ui.Dockerfile

# ─── SCAN ────────────────────────────────────────────────────────────────
.scan-image:
  stage: scan
  image: aquasec/trivy:latest
  script:
    - trivy image --input /tmp/${IMAGE_NAME}.tar --severity ${TRIVY_SEVERITY} --exit-code 1 --ignorefile .trivyignore

scan:api:
  extends: .scan-image
  variables:
    IMAGE_NAME: agentops-api
  dependencies: [build:api]

scan:worker:
  extends: .scan-image
  variables:
    IMAGE_NAME: agentops-worker
  dependencies: [build:worker]

scan:browser-worker:
  extends: .scan-image
  variables:
    IMAGE_NAME: agentops-browser-worker
  dependencies: [build:browser-worker]

scan:ui:
  extends: .scan-image
  variables:
    IMAGE_NAME: agentops-ui
  dependencies: [build:ui]

scan:filesystem:
  stage: scan
  image: aquasec/trivy:latest
  script:
    - trivy fs --severity ${TRIVY_SEVERITY} --exit-code 1 .

# ─── SBOM ────────────────────────────────────────────────────────────────
.sbom-generate:
  stage: sbom
  image: anchore/syft:latest
  script:
    - syft /tmp/${IMAGE_NAME}.tar -o spdx-json > sbom-${IMAGE_NAME}-spdx.json
    - syft /tmp/${IMAGE_NAME}.tar -o cyclonedx-json > sbom-${IMAGE_NAME}-cdx.json
  artifacts:
    paths:
      - sbom-*.json
    expire_in: 90 days

sbom:api:
  extends: .sbom-generate
  variables:
    IMAGE_NAME: agentops-api
  dependencies: [build:api]

sbom:worker:
  extends: .sbom-generate
  variables:
    IMAGE_NAME: agentops-worker
  dependencies: [build:worker]

# ─── SIGN ────────────────────────────────────────────────────────────────
.sign-image:
  stage: sign
  image: bitnami/cosign:latest
  variables:
    COSIGN_KEY: "hashivault://transit/agentops-image-sign"
  script:
    - cosign sign --key ${COSIGN_KEY} ${REGISTRY}/${IMAGE_NAME}@${IMAGE_DIGEST}

# ─── PUSH ────────────────────────────────────────────────────────────────
.push-image:
  stage: push
  image: docker:24
  services:
    - docker:24-dind
  script:
    - docker load < /tmp/${IMAGE_NAME}.tar
    - docker push ${REGISTRY}/${IMAGE_NAME}:${IMAGE_TAG}
  rules:
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH

# ─── PROMOTE (manual) ────────────────────────────────────────────────────
promote:sandbox-to-staging:
  stage: promote
  image: gcr.io/go-containerregistry/crane:latest
  script:
    - crane copy ${REGISTRY}/sandbox/${IMAGE_NAME}:${IMAGE_TAG} ${REGISTRY}/staging/${IMAGE_NAME}:${IMAGE_TAG}
  when: manual
  rules:
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH

promote:staging-to-prod:
  stage: promote
  image: gcr.io/go-containerregistry/crane:latest
  script:
    - crane copy ${REGISTRY}/staging/${IMAGE_NAME}:${IMAGE_TAG} ${REGISTRY}/prod/${IMAGE_NAME}:${IMAGE_TAG}
  when: manual
  rules:
    - if: $CI_COMMIT_TAG =~ /^v\d+\.\d+\.\d+$/

# ─── DEPLOY (manual) ─────────────────────────────────────────────────────
deploy:prod:
  stage: deploy
  image: alpine/helm:3.15
  script:
    - ./scripts/render-helm.sh prod
    - ./scripts/deploy-prod.sh
  when: manual
  rules:
    - if: $CI_COMMIT_TAG =~ /^v\d+\.\d+\.\d+$/
  environment:
    name: production

# ─── PAGES (existing) ────────────────────────────────────────────────────
pages:
  stage: pages
  image: python:3.12-alpine
  script:
    - python3 scripts/build_pages.py
  artifacts:
    paths:
      - public
    expire_in: 30 days
  rules:
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH
      changes:
        - docs/**/*
        - scripts/build_pages.py
```


---

## 4. GitHub Actions Pipeline (Secondary)

### 4.1 ci.yml (existing + extend)

**Hiện tại** (đã có):
- Lint Python (ruff).
- Python tests (pytest).
- UI install + build.
- Docker build verify (api, worker, browser-worker) — KHÔNG push.

**Mở rộng planned**:
- Thêm eslint step cho UI.
- Thêm hadolint cho Dockerfiles.
- Thêm UI test (Vitest).

### 4.2 nightly-portal.yml (existing)

- **Schedule**: 05:00 ICT daily (`cron: '0 22 * * *'` UTC).
- **Action**: Playwright chạy real portal integration test.
- **Secrets**: `FRTAI_PORTAL_USER`, `FRTAI_PORTAL_PASS`.
- **Alert**: `::error` output khi fail.

### 4.3 doc-lint.yml (NEW)

Workflow mới để đóng gap G2 (doc drift) và G16 (stale docs):

```yaml
# .github/workflows/doc-lint.yml
name: Documentation Lint

on:
  pull_request:
    paths:
      - 'docs/**'
      - 'services/api/config.py'
      - 'charts/agentops/values.yaml'
  push:
    branches: [main]
    paths:
      - 'docs/**'

jobs:
  doc-lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Markdown lint
        uses: DavidAnson/markdownlint-cli2-action@v19
        with:
          globs: 'docs/**/*.md'
          config: '.markdownlint.yaml'

      - name: Link check
        uses: gaurav-nelson/github-action-markdown-link-check@v1
        with:
          folder-path: 'docs/'
          config-file: '.markdown-link-check.json'
          use-quiet-mode: 'yes'

      - name: Required header check
        run: bash scripts/check-doc-headers.sh

      - name: Env-secrets drift check
        run: bash scripts/check-env-drift.sh

      - name: Stale doc check
        run: bash scripts/check-doc-freshness.sh
```


---

## 5. Required-to-merge Gates

> **TARGET STATE (§1.1 supersedes).** Ma trận branch policy và project settings dưới đây
> chưa được cấu hình như vậy. Thực tế đọc read-only: `Pipelines must succeed`
> (`only_allow_merge_if_pipeline_succeeds`) **OFF**, và các job `lint` / `build` / `scan`
> / `doc-lint` trong ma trận **không tồn tại** trong `.gitlab-ci.yml` hiện hành. Job thật
> đang cấu hình là 10 job manifest + `assurance-bootstrap` + `error-contract-check` (opt-in
> `RUN_CI=true`), cộng các job source/ref-scoped liệt kê ở §1.1.

### 5.1 Branch policy matrix (target state)

| Branch pattern | lint | test | build | scan | doc-lint | phase4-contract | Approval |
|---------------|:----:|:----:|:-----:|:----:|:--------:|:---------------:|:--------:|
| `main` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 1 reviewer |
| `feature/*` | ✅ | ✅ | ✅ | — | — | — | 1 reviewer |
| `phase4b/*` | ✅ | ✅ | — | — | — | ✅ **REQUIRED** | 1 reviewer |
| `release/*` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | 2 reviewers |

### 5.2 GitLab project settings

```
Settings → Merge Requests:
  ☑ Pipelines must succeed
  ☑ All discussions must be resolved
  ☑ Require approval from Code Owners

Settings → Repository → Protected Branches:
  main:
    Allowed to merge: Maintainers
    Allowed to push: No one
    Required approvals: 1
  release/*:
    Allowed to merge: Maintainers
    Allowed to push: No one
    Required approvals: 2
```

### 5.3 CODEOWNERS

```
# .gitlab/CODEOWNERS
docs/devops/          @devops-lead
docs/deployment/      @devops-lead @release-manager
docs/security/        @security-lead
charts/               @devops-lead
infra/docker/         @devops-lead
services/api/         @backend-lead
services/ui/          @frontend-lead
.gitlab-ci.yml        @devops-lead
.github/workflows/    @devops-lead
```

---

## 6. Branch Policy + Tag Policy

### 6.1 Branching model

**Trunk-based development** với short-lived feature branches:

```
feature/ABC-123 ──(MR)──► main ──(tag)──► v1.2.3
     │                       │
     │ (< 3 days)           │
     └───────────────────────┘
```

- Feature branches: tối đa 3 ngày, rebase trước merge.
- Không dùng long-lived develop branch.
- Release branch (`release/v1.x`) chỉ tạo khi cần hotfix cho version cũ.

### 6.2 Tag format

```
vMAJOR.MINOR.PATCH
```

- Tuân theo Semantic Versioning 2.0.
- Tag tạo từ `main` branch sau khi tất cả gates pass.
- Chi tiết versioning: xem `release-and-versioning.md`.

### 6.3 Protected branches

| Branch | Push | Merge | Force push | Delete |
|--------|------|-------|:----------:|:------:|
| `main` | No one | Maintainers | ❌ | ❌ |
| `release/*` | No one | Maintainers | ❌ | ❌ |
| `feature/*` | Developers | Developers | ❌ | ✅ (after merge) |


---

## 7. Doc Lint Job (đóng G2/G16)

### 7.1 Mục tiêu

- **G2**: Phát hiện doc drift — env vars trong code nhưng thiếu trong matrix doc.
- **G16**: Phát hiện stale docs — tài liệu quá 90 ngày chưa review.

### 7.2 Checks

| Check | Tool | Fail condition |
|-------|------|----------------|
| Markdown syntax | markdownlint-cli2 | Any rule violation |
| Relative links | markdown-link-check | Broken internal link |
| Required header | Custom script | Missing Owner/Version/Last reviewed |
| Env drift | Custom script | Key in code but missing in matrix |
| Freshness | Custom script | Last reviewed > 90 days (warn) |

### 7.3 Script: `scripts/check-doc-headers.sh`

```bash
#!/usr/bin/env bash
# Check that all docs in docs/devops + docs/deployment have required headers.
set -euo pipefail

REQUIRED_FIELDS=("Owner" "Version" "Last reviewed")
EXIT_CODE=0

for dir in docs/devops docs/deployment; do
  [ -d "$dir" ] || continue
  for file in "$dir"/*.md; do
    [ -f "$file" ] || continue
    for field in "${REQUIRED_FIELDS[@]}"; do
      if ! grep -q "^\| \*\*${field}\*\*" "$file" 2>/dev/null; then
        echo "ERROR: $file missing required field: $field"
        EXIT_CODE=1
      fi
    done
  done
done

if [ $EXIT_CODE -eq 0 ]; then
  echo "✅ All docs have required headers."
fi
exit $EXIT_CODE
```

### 7.4 Script: `scripts/check-env-drift.sh`

```bash
#!/usr/bin/env bash
# Verify env-and-secrets-matrix.md lists all AGENTOPS_* env vars from source.
set -euo pipefail

MATRIX="docs/devops/env-and-secrets-matrix.md"
EXIT_CODE=0

# Extract AGENTOPS_* vars from Python config
CONFIG_VARS=$(grep -ohE 'AGENTOPS_[A-Z_]+' services/api/config.py 2>/dev/null | sort -u)

# Extract AGENTOPS_* vars from values.yaml
HELM_VARS=$(grep -ohE 'AGENTOPS_[A-Z_]+' charts/agentops/values.yaml 2>/dev/null | sort -u)

# Combine unique vars
ALL_VARS=$(echo -e "${CONFIG_VARS}\n${HELM_VARS}" | sort -u | grep -v '^$')

if [ ! -f "$MATRIX" ]; then
  echo "ERROR: $MATRIX not found"
  exit 1
fi

for var in $ALL_VARS; do
  if ! grep -q "$var" "$MATRIX"; then
    echo "DRIFT: $var found in source but missing from $MATRIX"
    EXIT_CODE=1
  fi
done

if [ $EXIT_CODE -eq 0 ]; then
  echo "✅ No env drift detected."
fi
exit $EXIT_CODE
```

### 7.5 Script: `scripts/check-doc-freshness.sh`

```bash
#!/usr/bin/env bash
# Warn if any doc has "Last reviewed" date older than 90 days.
set -euo pipefail

WARN_DAYS=90
TODAY=$(date +%s)
EXIT_CODE=0

for dir in docs/devops docs/deployment docs/security; do
  [ -d "$dir" ] || continue
  for file in "$dir"/*.md; do
    [ -f "$file" ] || continue
    REVIEWED=$(grep -oP '(?<=\*\*Last reviewed\*\* \| )\d{4}-\d{2}-\d{2}' "$file" 2>/dev/null || true)
    if [ -z "$REVIEWED" ]; then
      continue  # header check sẽ bắt missing field
    fi
    REVIEWED_TS=$(date -d "$REVIEWED" +%s 2>/dev/null || date -j -f "%Y-%m-%d" "$REVIEWED" +%s 2>/dev/null || continue)
    DIFF_DAYS=$(( (TODAY - REVIEWED_TS) / 86400 ))
    if [ "$DIFF_DAYS" -gt "$WARN_DAYS" ]; then
      echo "WARNING: $file last reviewed $REVIEWED ($DIFF_DAYS days ago, threshold: ${WARN_DAYS}d)"
      EXIT_CODE=0  # warn only, không fail
    fi
  done
done

echo "✅ Freshness check complete."
exit $EXIT_CODE
```


---

## 8. Image Scan Policy

> **TARGET STATE (§1.1 supersedes).** Không có job build/scan image nào trong
> `.gitlab-ci.yml` hiện hành, và merge không bị chặn bởi pipeline. Cột `Action`
> dưới đây là policy mong muốn khi các job đó được cấu hình.

### 8.1 Trivy gate

| Severity | Action |
|----------|--------|
| CRITICAL | ❌ Fail pipeline — block merge/deploy |
| HIGH | ❌ Fail pipeline — block merge/deploy |
| MEDIUM | ⚠️ Warning — log nhưng không block |
| LOW | ℹ️ Info only |

### 8.2 Allow-list (`.trivyignore`)

Khi CVE đã được acknowledge và có mitigation plan:

```
# .trivyignore
# Format: CVE-ID  # reason + ticket + expiry date

# Example:
# CVE-2024-XXXXX  # mitigated by WAF rule, tracked in JIRA-123, expires 2026-07-01
```

**Quy trình thêm allow-list entry**:
1. Security Lead review và approve.
2. Ghi rõ reason, mitigation, ticket number, expiry date.
3. Expiry date tối đa 90 ngày — sau đó phải fix hoặc re-approve.

### 8.3 Scan frequency

- **Mỗi MR/push**: scan images vừa build.
- **Nightly** (planned): scan images đang chạy trên prod registry để phát hiện CVE mới.

Chi tiết: xem `image-build-and-promotion.md`.

---

## 9. Pages Preview Governance

### 9.1 Hiện trạng

- Bất kỳ merge vào `main` thay đổi `docs/` → tự động publish lên GitLab Pages.
- Không có approval riêng cho docs publish.
- Tất cả docs đều public trên Pages URL.

### 9.2 Recommendations

| Option | Mô tả | Pros | Cons |
|--------|--------|------|------|
| **A** | Protect main + require approval cho docs changes | Kiểm soát chặt | Chậm iteration |
| **B** | Tách `docs/_internal/` vs `docs/public/` | Linh hoạt | Cần update build_pages.py |
| **C** | Pages chỉ publish từ tag (không từ main) | Chỉ release docs | Miss draft docs |

**Recommendation**: Option B — tách folder, `build_pages.py` chỉ copy `docs/public/` content. Internal docs (runbooks, secrets) không publish.

### 9.3 Implementation plan

1. Tạo `docs/public/` cho user-facing docs.
2. Update `scripts/build_pages.py` để chỉ copy từ `docs/public/`.
3. Move sensitive docs (deployment runbooks, security) ra khỏi publish scope.
4. Giữ `docs/_internal/` cho team-only docs.

---

## 10. Failure Recovery

### 10.1 Common failures và recovery

| Failure | Nguyên nhân thường gặp | Recovery |
|---------|------------------------|----------|
| Image build fail | Dependency download timeout, Dockerfile syntax | Retry job; check base image availability |
| Image push fail | Registry auth expired, network timeout | Refresh registry token; retry |
| Trivy scan timeout | Large image, slow DB update | Increase timeout; pre-pull Trivy DB |
| Trivy scan fail (CVE) | New CVE in base image | Update base image hoặc add to allow-list (với approval) |
| Cosign sign fail | Vault token expired, transit key unavailable | Renew Vault token; check Vault health |
| Helm lint fail | Schema change in values.yaml | Fix values.yaml; update chart version |
| Pages publish fail | Python script error, missing HTML | Check `build_pages.py` output; verify HTML files exist |
| Postgres service unavailable | GitLab runner Docker-in-Docker issue | Retry; check runner Docker daemon |

### 10.2 Escalation path

1. **Auto-retry**: GitLab CI retry 1 lần cho infrastructure failures.
2. **Developer fix**: Lint/test failures → developer sửa code.
3. **DevOps Lead**: Registry/signing/runner issues.
4. **Security Lead**: CVE gate failures cần allow-list.

---

## 11. Verification

### 11.1 Local pipeline dry-run

```bash
# Lint Python locally
ruff check services/ scripts/

# Lint Dockerfiles
hadolint infra/docker/*.Dockerfile

# Lint shell scripts
shellcheck scripts/*.sh

# Helm lint
helm lint charts/agentops/

# Kube-linter on rendered manifests
helm template agentops charts/agentops/ -f charts/agentops/values.yaml | kube-linter lint -

# Run tests
pytest services/tests -q
cd services/ui && npm run test:fe

# Build images locally
docker build -t agentops-api:local -f infra/docker/api.Dockerfile .
docker build -t agentops-worker:local -f infra/docker/worker.Dockerfile .

# Scan locally
trivy image agentops-api:local --severity HIGH,CRITICAL

# Doc lint
bash scripts/check-doc-headers.sh
bash scripts/check-env-drift.sh
bash scripts/check-doc-freshness.sh
```

### 11.2 GitLab CI local simulation

```bash
# Dùng gitlab-runner exec (limited support)
gitlab-runner exec docker lint:python

# Hoặc dùng act cho GitHub Actions
act pull_request -W .github/workflows/doc-lint.yml
```

### 11.3 Verify pipeline status

```bash
# GitLab — check pipeline status
glab ci status

# GitHub — check workflow runs
gh run list --workflow=ci.yml
gh run list --workflow=doc-lint.yml
```

---

## 12. Cross-references

| Document | Relationship |
|----------|-------------|
| [image-build-and-promotion.md](./image-build-and-promotion.md) | Chi tiết Dockerfile, multi-stage build, registry promotion |
| [release-and-versioning.md](./release-and-versioning.md) | Semver policy, changelog, tag creation |
| [gitlab-runner-and-pages-setup.md](./gitlab-runner-and-pages-setup.md) | Runner config, Pages domain, executor setup |
| [production-deployment-runbook.md](./production-deployment-runbook.md) | Deploy steps, rollback, health checks |
| [secrets-architecture.md](./secrets-architecture.md) | Vault transit key cho cosign, registry credentials |
| [env-and-secrets-matrix.md](./env-and-secrets-matrix.md) | Env vars matrix — target of drift check |
| [observability-standard.md](./observability-standard.md) | Pipeline metrics, alerting on failures |
| [capacity-and-sizing.md](./capacity-and-sizing.md) | Runner sizing, registry storage |
