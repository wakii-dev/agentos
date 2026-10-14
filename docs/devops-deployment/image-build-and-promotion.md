# Image Build & Promotion Pipeline

| Metadata | |
|----------|---|
| **Owner** | Release Lead + Security |
| **Trạng thái** | Draft |
| **Ngày tạo** | 2026-05-20 |
| **Companion docs** | [cicd-pipeline.md](./cicd-pipeline.md), [secrets-architecture.md](./secrets-architecture.md), [workload-security.md](./workload-security.md) |

---

## 1. Mục đích

Tài liệu này định nghĩa quy trình build, scan, sign và promote container image cho hệ thống AgentOps. Mục tiêu:

- **Reproducibility**: mọi image đều trace được về commit + build time.
- **Security**: image được scan CVE, ký số, chỉ image đã verify mới deploy được.
- **Size optimization**: loại bỏ dependency thừa, multi-stage build giảm attack surface.
- **Supply chain integrity**: SBOM đính kèm mỗi release, cosign verify trước deploy.
- **Promotion gates**: image phải qua sandbox → staging → prod với gate rõ ràng.

---

## 2. Image Inventory

| Image | Base Image (hiện tại) | Size baseline | Size target | Dependencies chính | Tag policy |
|-------|----------------------|---------------|-------------|-------------------|------------|
| `api` | `python:3.12-slim` | ~1.4 GB | ~350 MB | FastAPI, uvicorn, psycopg, temporalio, pydantic, httpx | `<semver>-<sha7>` |
| `worker` | `python:3.12-slim` | ~1.5 GB | ~1.2 GB (giữ Playwright) | Temporalio, Playwright+Chromium, pandas, boto3 | `<semver>-<sha7>` |
| `browser-worker` | `mcr.microsoft.com/playwright/python:v1.49.1-jammy` | ~1.8 GB | ~1.5 GB | Playwright, Chromium (pre-installed) | `<semver>-<sha7>` |
| `ui` | `node:20-alpine` (build) + `nginx:alpine` (runtime) | ~40 MB | ~35 MB | Vite, React, nginx | `<semver>-<sha7>` |

> **TECH DEBT**: `api` image hiện cài Playwright + Chromium (~700 MB) nhưng KHÔNG sử dụng — browser tasks do `browser-worker` xử lý. Xem §4.

---

## 3. Dockerfile Guidelines

### 3.1 Multi-stage build (bắt buộc)

Mọi Dockerfile phải tách tối thiểu 2 stage:

- **builder**: cài build tools, compile, install dependencies.
- **runtime**: chỉ copy artifacts cần thiết, base image slim/distroless.

### 3.2 Base image pinning

Pin base image bằng digest để đảm bảo reproducibility:

```dockerfile
FROM python:3.12-slim@sha256:abc123... AS builder
```

Cập nhật digest hàng tháng qua Renovate/Dependabot hoặc manual review.

### 3.3 Non-root user

```dockerfile
RUN adduser --disabled-password --uid 10001 --gecos "" appuser
USER 10001
```

UID 10001 consistent với `runAsUser` trong PodSecurityContext (xem workload-security.md).

### 3.4 Minimal layers

```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 curl \
    && rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*
```

- Combine RUN commands liên quan.
- Clean apt/pip cache trong cùng layer.
- Không để file tạm giữa các layer.

### 3.5 No secrets baked

**TUYỆT ĐỐI KHÔNG**:
- `COPY .env /app/`
- `ENV SECRET_KEY=xxx`
- `ARG` chứa token rồi persist trong layer

Secrets inject runtime qua environment variables hoặc mounted volumes (xem secrets-architecture.md).

### 3.6 HEALTHCHECK

```dockerfile
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1
```

Dùng cho local debug. Kubernetes dùng livenessProbe/readinessProbe riêng.

### 3.7 OCI Labels

```dockerfile
ARG VCS_REF
ARG BUILD_DATE
ARG VERSION

LABEL org.opencontainers.image.source="https://gitlab.fpt.com.vn/agentops/frt-aix-bo" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.created="${BUILD_DATE}"
```

### 3.8 Mẫu: api.Dockerfile — Current vs Improved

**Current** (single-stage, ~1.4 GB, có Playwright thừa):

```dockerfile
FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y build-essential libpq-dev curl ...
RUN pip install ... "playwright==1.59.0"
RUN playwright install chromium --with-deps   # ← KHÔNG CẦN cho API
COPY services /app/services
CMD ["uvicorn", "services.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
```

**Improved** (multi-stage, ~350 MB, không Playwright):

```dockerfile
# ============ BUILDER ============
FROM python:3.12-slim@sha256:<pin-digest> AS builder

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY services/api/requirements.txt ./
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ============ RUNTIME ============
FROM python:3.12-slim@sha256:<pin-digest> AS runtime

ARG VCS_REF
ARG BUILD_DATE
ARG VERSION

LABEL org.opencontainers.image.source="https://gitlab.fpt.com.vn/agentops/frt-aix-bo" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.created="${BUILD_DATE}"

RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 curl \
    && rm -rf /var/lib/apt/lists/* \
    && adduser --disabled-password --uid 10001 --gecos "" appuser

COPY --from=builder /install /usr/local

WORKDIR /app
COPY services /app/services
COPY templates /app/templates
COPY policies /app/policies

ENV PYTHONPATH=/app \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

USER 10001
EXPOSE 8000
CMD ["uvicorn", "services.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
```

---

## 4. Specific Dockerfile Improvements

> ⚠️ **TECH DEBT** — các mục dưới đây cần thực hiện trong sprint tiếp theo.

### 4.1 api.Dockerfile — REMOVE Playwright/Chromium

| Vấn đề | Giải pháp | Impact |
|---------|-----------|--------|
| Cài `playwright==1.59.0` + `playwright install chromium --with-deps` | Xóa hoàn toàn 2 dòng này | Giảm ~700 MB |
| API không chạy browser task | Browser tasks route sang `browser-worker` | Không ảnh hưởng logic |
| Single-stage | Chuyển multi-stage (xem mẫu §3.8) | Giảm thêm ~100 MB |

### 4.2 worker.Dockerfile — KEEP Playwright (tạm thời)

| Vấn đề | Giải pháp | Timeline |
|---------|-----------|----------|
| Worker hiện chạy browser task in-process | GIỮ Playwright + Chromium | Hiện tại |
| Khi tách browser-worker thành process riêng | REMOVE Playwright từ worker | Future (Q3 2026) |
| Single-stage | Chuyển multi-stage, Playwright ở builder stage | Sprint tiếp |

### 4.3 ui.Dockerfile — Build-arg thay ENV

**Hiện tại** (hard-code):
```dockerfile
ENV VITE_AGENTOPS_UI_NEXT=true
```

**Cải thiện** (override được):
```dockerfile
ARG UI_NEXT=true
ENV VITE_AGENTOPS_UI_NEXT=${UI_NEXT}
```

Build command:
```bash
docker build --build-arg UI_NEXT=false -f infra/docker/ui.Dockerfile .
```

### 4.4 Tất cả Dockerfiles — Thêm .dockerignore

Hiện tại **KHÔNG có `.dockerignore`** → build context gửi toàn bộ repo (bao gồm `.git/`, `node_modules/`, docs, tests).

**Mẫu `.dockerignore`** (đặt tại repo root):

```gitignore
# Version control
.git
.gitignore

# Dependencies (rebuild trong container)
node_modules
__pycache__
*.pyc
.venv
venv

# Build artifacts
dist
build
*.egg-info

# IDE & OS
.idea
.vscode
*.swp
.DS_Store

# Documentation & tests (không cần trong image)
docs
tests
*.md
LICENSE

# Secrets (TUYỆT ĐỐI không vào image)
.env
.env.*
*.pem
*.key

# Infrastructure (không cần trong app image)
infra/terraform
infra/helm
infra/docker/*.Dockerfile

# CI/CD
.gitlab-ci.yml
.github
```

---

## 5. Build Process

### 5.1 Build context

Build context = repo root (để COPY services/, templates/, policies/ hoạt động).

```bash
docker build \
    -f infra/docker/api.Dockerfile \
    -t registry.example.fpt.com.vn/agentops/api:${VERSION}-${GIT_SHA:0:7} \
    --build-arg VCS_REF=$(git rev-parse HEAD) \
    --build-arg BUILD_DATE=$(date -u +%Y-%m-%dT%H:%M:%SZ) \
    --build-arg VERSION=${VERSION} \
    .
```

### 5.2 Tag convention

```
<registry>/<image>:<semver>-<git-sha-7>
```

Ví dụ: `registry.example.fpt.com.vn/agentops/api:1.2.3-a1b2c3d`

- `semver`: từ git tag hoặc CI variable.
- `git-sha-7`: 7 ký tự đầu của commit SHA.
- **KHÔNG dùng** `:latest` hay `:dev` cho bất kỳ environment nào.

### 5.3 BuildKit

Bật BuildKit để tận dụng cache mount và parallel builds:

```bash
export DOCKER_BUILDKIT=1

# Hoặc với buildx
docker buildx build \
    --cache-from type=registry,ref=registry.example.fpt.com.vn/agentops/cache/api \
    --cache-to type=registry,ref=registry.example.fpt.com.vn/agentops/cache/api,mode=max \
    -f infra/docker/api.Dockerfile \
    -t registry.example.fpt.com.vn/agentops/api:${TAG} \
    --push \
    .
```

### 5.4 Multi-platform (tùy chọn)

Nếu cần ARM64 (Apple Silicon dev):

```bash
docker buildx build --platform linux/amd64,linux/arm64 ...
```

> Hiện tại production chỉ cần `linux/amd64`. ARM64 cho dev convenience.

### 5.5 Post-build verification

```bash
# Verify size
docker images registry.example.fpt.com.vn/agentops/api:${TAG} --format "{{.Size}}"

# Verify labels
docker inspect registry.example.fpt.com.vn/agentops/api:${TAG} \
    --format '{{index .Config.Labels "org.opencontainers.image.revision"}}'

# Verify non-root
docker run --rm registry.example.fpt.com.vn/agentops/api:${TAG} whoami
# Expected: appuser (uid 10001)
```

---

## 6. Image Scan — Trivy

### 6.1 Image scan (gate trong CI)

```bash
trivy image \
    --severity HIGH,CRITICAL \
    --exit-code 1 \
    --format sarif \
    --output trivy-image-report.sarif \
    registry.example.fpt.com.vn/agentops/api:${TAG}
```

- `--exit-code 1`: pipeline FAIL nếu có HIGH/CRITICAL.
- `--format sarif`: upload lên GitLab Security Dashboard.

### 6.2 Source scan (filesystem)

```bash
trivy fs \
    --severity HIGH,CRITICAL \
    --exit-code 1 \
    --format sarif \
    --output trivy-fs-report.sarif \
    .
```

Chạy trước build để catch sớm.

### 6.3 SARIF upload (GitLab)

```yaml
# .gitlab-ci.yml snippet
trivy-scan:
  stage: security
  script:
    - trivy image --severity HIGH,CRITICAL --exit-code 1 --format sarif --output gl-container-scanning-report.sarif ${IMAGE}
  artifacts:
    reports:
      container_scanning: gl-container-scanning-report.sarif
```

### 6.4 Allow-list — `.trivyignore`

Khi CVE là false positive hoặc accepted risk, thêm vào `.trivyignore`:

```
# .trivyignore
# CVE-2024-XXXXX: libfoo - not exploitable in our context
# Accepted by: security-lead@fpt.com.vn
# Expires: 2026-08-01
CVE-2024-XXXXX

# CVE-2024-YYYYY: transitive dep, no fix available
# Accepted by: security-lead@fpt.com.vn
# Expires: 2026-07-15
CVE-2024-YYYYY
```

Quy tắc:
- Mỗi CVE phải có comment giải thích lý do.
- Phải có người approve (email).
- Phải có ngày hết hạn (review lại).
- Review `.trivyignore` hàng tháng.

---

## 7. SBOM — Syft

### 7.1 Generate SBOM

```bash
syft registry.example.fpt.com.vn/agentops/api:${TAG} \
    -o spdx-json \
    > sbom-api-${TAG}.json
```

### 7.2 Lưu trữ

Đính kèm SBOM vào release artifact:

```bash
# Upload lên GitLab Generic Package Registry
curl --header "PRIVATE-TOKEN: ${GITLAB_TOKEN}" \
     --upload-file sbom-api-${TAG}.json \
     "https://gitlab.fpt.com.vn/api/v4/projects/${PROJECT_ID}/packages/generic/sbom/${TAG}/sbom-api.json"
```

Hoặc attach dưới dạng OCI artifact cùng image:

```bash
oras attach \
    registry.example.fpt.com.vn/agentops/api:${TAG} \
    --artifact-type application/spdx+json \
    sbom-api-${TAG}.json
```

### 7.3 Mục đích

- Audit: biết chính xác dependencies trong mỗi image tại mỗi thời điểm.
- Supply chain compliance: đáp ứng yêu cầu SBOM cho enterprise customers.
- Incident response: khi CVE mới xuất hiện, query SBOM để biết image nào affected.

---

## 8. Signing — Cosign

### 8.1 Key management

Cosign key pair lưu trong Vault transit backend:

- Path: `transit/keys/cosign-key` (xem [secrets-architecture.md](./secrets-architecture.md))
- Public key export: `vault read -field=public_key transit/keys/cosign-key > cosign.pub`

### 8.2 Sign image

```bash
cosign sign \
    --key vault://transit/cosign-key \
    registry.example.fpt.com.vn/agentops/api@sha256:${DIGEST}
```

> **Quan trọng**: sign bằng digest (`@sha256:...`), KHÔNG bằng tag. Tag mutable, digest immutable.

### 8.3 Verify trước deploy

```bash
cosign verify \
    --key cosign.pub \
    registry.example.fpt.com.vn/agentops/api@sha256:${DIGEST}
```

Verify phải pass trước khi Helm deploy (enforce trong CI pipeline).

### 8.4 Admission control (cluster-level)

Enforce tại Kubernetes cluster bằng một trong:

- **Sigstore Policy Controller**: native cosign verification.
- **Kyverno**: ClusterPolicy verify image signatures.

Chi tiết cấu hình xem [workload-security.md](./workload-security.md).

```yaml
# Kyverno policy example
apiVersion: kyverno.io/v1
kind: ClusterPolicy
metadata:
  name: verify-image-signature
spec:
  validationFailureAction: Enforce
  rules:
    - name: verify-cosign
      match:
        any:
          - resources:
              kinds: ["Pod"]
      verifyImages:
        - imageReferences:
            - "registry.example.fpt.com.vn/agentops/*"
          attestors:
            - entries:
                - keys:
                    publicKeys: |-
                      -----BEGIN PUBLIC KEY-----
                      <cosign-public-key>
                      -----END PUBLIC KEY-----
```

---

## 9. Registry Layout

### 9.1 Registry base

```
registry.example.fpt.com.vn/agentops/
```

> **D8 placeholder** — thay bằng registry thực khi hạ tầng sẵn sàng.

### 9.2 Image paths theo environment

| Environment | Path pattern | Ví dụ |
|-------------|-------------|-------|
| Sandbox | `registry.example.fpt.com.vn/agentops/sandbox/<image>:<tag>` | `.../sandbox/api:1.2.3-a1b2c3d` |
| Staging | `registry.example.fpt.com.vn/agentops/staging/<image>:<tag>` | `.../staging/api:1.2.3-a1b2c3d` |
| Production | `registry.example.fpt.com.vn/agentops/<image>:<tag>` | `.../api:1.2.3-a1b2c3d` |

### 9.3 Full inventory

```
registry.example.fpt.com.vn/agentops/sandbox/api:<tag>
registry.example.fpt.com.vn/agentops/sandbox/worker:<tag>
registry.example.fpt.com.vn/agentops/sandbox/browser-worker:<tag>
registry.example.fpt.com.vn/agentops/sandbox/ui:<tag>

registry.example.fpt.com.vn/agentops/staging/api:<tag>
registry.example.fpt.com.vn/agentops/staging/worker:<tag>
registry.example.fpt.com.vn/agentops/staging/browser-worker:<tag>
registry.example.fpt.com.vn/agentops/staging/ui:<tag>

registry.example.fpt.com.vn/agentops/api:<tag>
registry.example.fpt.com.vn/agentops/worker:<tag>
registry.example.fpt.com.vn/agentops/browser-worker:<tag>
registry.example.fpt.com.vn/agentops/ui:<tag>
```

### 9.4 Mirror via skopeo

```bash
# Copy image giữa các registry path (không cần pull/push local)
skopeo copy \
    docker://registry.example.fpt.com.vn/agentops/sandbox/api:${TAG} \
    docker://registry.example.fpt.com.vn/agentops/staging/api:${TAG}
```

---

## 10. Promotion Process

### 10.1 Flow tổng quan

```
Build → Scan → Sign → Push sandbox/
                          │
                          ▼ (auto sau merge main, scan green)
                      staging/
                          │
                          ▼ (manual approval, checklist pass)
                      prod (no prefix)
```

### 10.2 Sandbox → Staging (tự động — target state)

> **TARGET STATE.** `.gitlab-ci.yml` hiện hành không có job build/scan/sign/push, và
> pipeline chỉ được tạo khi operator đặt `RUN_CI=true` (xem `cicd-pipeline.md` §1.1) —
> không có promotion tự động nào đang chạy sau merge.

Trigger: merge vào `main` + pipeline pass.

Điều kiện tự động:
- [x] Build thành công.
- [x] Trivy scan: 0 HIGH/CRITICAL.
- [x] SBOM generated.
- [x] Cosign signed.
- [x] Unit + integration tests pass.

```bash
# CI job: promote-to-staging
skopeo copy \
    docker://registry.example.fpt.com.vn/agentops/sandbox/${IMAGE}:${TAG} \
    docker://registry.example.fpt.com.vn/agentops/staging/${IMAGE}:${TAG}
```

### 10.3 Staging → Production (manual gate)

Trigger: manual approval trong GitLab CI (protected environment).

**Checklist trước approve**:

| # | Kiểm tra | Cách verify |
|---|----------|-------------|
| 1 | Image scan green ≥ 24h | Kiểm tra timestamp scan report |
| 2 | SBOM available | `oras discover` hoặc check package registry |
| 3 | Cosign signature valid | `cosign verify --key cosign.pub <image>@sha256:...` |
| 4 | Staging smoke test pass | E2E test suite trên staging environment |
| 5 | No rollback trong 24h staging | Check deployment history |
| 6 | Release notes reviewed | CHANGELOG.md updated |

```bash
# CI job: promote-to-prod (manual trigger)
skopeo copy \
    docker://registry.example.fpt.com.vn/agentops/staging/${IMAGE}:${TAG} \
    docker://registry.example.fpt.com.vn/agentops/${IMAGE}:${TAG}
```

### 10.4 Update Helm values

Sau promote, cập nhật Helm values cho target environment:

```yaml
# values-prod.yaml
image:
  repository: registry.example.fpt.com.vn/agentops/api
  tag: "1.2.3-a1b2c3d"
  digest: "sha256:..."  # prefer digest over tag
```

Deploy qua ArgoCD sync hoặc `helm upgrade` trong CI.

---

## 11. Retention Policy

| Environment | Retention | Lý do |
|-------------|-----------|-------|
| Sandbox | 30 ngày | Dev/test images, rotate nhanh |
| Staging | 90 ngày | Cần giữ để rollback staging |
| Production | Vô thời hạn (hoặc 2 năm rolling) | Audit trail, rollback bất kỳ lúc nào |

### 11.1 Cleanup automation

```yaml
# CronJob: registry-cleanup (chạy hàng ngày 02:00 UTC)
apiVersion: batch/v1
kind: CronJob
metadata:
  name: registry-cleanup
  namespace: agentops-system
spec:
  schedule: "0 2 * * *"
  jobTemplate:
    spec:
      template:
        spec:
          containers:
            - name: cleanup
              image: ghcr.io/regclient/regctl:latest
              command:
                - /bin/sh
                - -c
                - |
                  # Xóa sandbox images > 30 ngày
                  regctl tag ls registry.example.fpt.com.vn/agentops/sandbox/api | \
                    while read tag; do
                      created=$(regctl image inspect registry.example.fpt.com.vn/agentops/sandbox/api:$tag --format '{{.Created}}')
                      if [ $(date -d "$created" +%s) -lt $(date -d "30 days ago" +%s) ]; then
                        regctl tag rm registry.example.fpt.com.vn/agentops/sandbox/api:$tag
                      fi
                    done
          restartPolicy: OnFailure
```

> Tương tự cho staging (90 ngày) và các image khác.

---

## 12. Anti-patterns

| ❌ Anti-pattern | ✅ Correct approach | Severity |
|----------------|---------------------|----------|
| Dùng `:latest` tag | Dùng `:<semver>-<sha7>` | **P0** — không trace được version |
| Dùng `:dev` tại production | Chỉ promote image đã qua staging | **P0** — untested code |
| Chạy container với root | `USER 10001` + PodSecurityContext `runAsNonRoot: true` | **P0** — security |
| Bake secrets vào image | Inject runtime qua env/volume | **P0** — credential leak |
| Không scan image | Trivy gate bắt buộc trong CI | **P1** — unknown vulnerabilities |
| Không sign image | Cosign sign + verify admission | **P1** — supply chain risk |
| Không có SBOM | Syft generate mỗi build | **P2** — audit gap |
| Build context quá lớn (no .dockerignore) | `.dockerignore` loại .git, node_modules, docs | **P2** — slow build, leak risk |
| Single-stage Dockerfile | Multi-stage: builder + runtime | **P2** — image bloat |
| Cài dependency thừa (Playwright trong API) | Chỉ cài dependency cần thiết cho service | **P2** — attack surface |
| Không pin base image digest | Pin `@sha256:...` + monthly update | **P3** — reproducibility |

---

## 13. Cross-references

| Document | Liên quan |
|----------|-----------|
| [cicd-pipeline.md](./cicd-pipeline.md) | Pipeline stages gọi build/scan/sign/promote |
| [secrets-architecture.md](./secrets-architecture.md) | Cosign key storage, runtime secret injection |
| [workload-security.md](./workload-security.md) | PodSecurityContext, admission control, Kyverno policies |
| [capacity-and-sizing.md](./capacity-and-sizing.md) | Resource limits cho containers |
| [observability-standard.md](./observability-standard.md) | Health check endpoints, metrics |

---

*Document generated: 2026-05-20. Review cycle: hàng quý hoặc khi thay đổi Dockerfile/registry.*
