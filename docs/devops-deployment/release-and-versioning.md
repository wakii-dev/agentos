# Release & Versioning Policy — HO AgentOps Multi-Agent Platform

| Field | Value |
|-------|-------|
| **Owner** | Release Lead |
| **Version** | 1.0 |
| **Last reviewed** | 2026-05-20 |
| **Next review** | 2026-08-20 |
| **Companion docs** | [cicd-pipeline.md](./cicd-pipeline.md), [image-build-and-promotion.md](./image-build-and-promotion.md), [production-deployment-runbook.md](./production-deployment-runbook.md) |

---

## 1. Mục đích

Tài liệu này định nghĩa:

- **Versioning scheme** — quy tắc đánh version cho toàn bộ platform (monorepo).
- **Git tag policy** — convention cho tag, branch release.
- **Release process** — luồng từ commit đến production deployment.
- **Changelog convention** — format commit message và auto-generate changelog.
- **Version endpoint** — API endpoint để verify deployed version.
- **Image labels** — OCI-compliant labels cho container images.
- **Hotfix process** — fast-path khi production gặp sự cố.

Mục tiêu: mọi deployment đều traceable, reproducible, và auditable.

---

## 2. Versioning Scheme

### 2.1 SemVer (Semantic Versioning 2.0.0)

Format: `MAJOR.MINOR.PATCH`

| Loại | Khi nào bump | Ví dụ |
|------|-------------|-------|
| **MAJOR** | Breaking API/contract changes — remove field, rename endpoint, incompatible schema migration | `1.0.0` → `2.0.0` |
| **MINOR** | Feature additions, backward-compatible changes — new endpoint, new optional field | `1.4.0` → `1.5.0` |
| **PATCH** | Bug fix, hot-patch, security patch — không thay đổi behavior | `1.5.0` → `1.5.1` |

### 2.2 Pre-release identifiers

Format: `MAJOR.MINOR.PATCH-<stage>.<number>`

```
1.5.0-alpha.1    # Internal testing
1.5.0-beta.1     # Extended testing
1.5.0-rc.1       # Release candidate — feature-complete, final QA
1.5.0-rc.2       # RC fix iteration
```

Thứ tự precedence: `alpha` < `beta` < `rc` < release.

### 2.3 Build metadata

Format: `MAJOR.MINOR.PATCH+<gitsha>.<YYYYMMDD>`

```
1.5.0+abc1234.20260520
1.5.0-rc.1+def5678.20260519
```

Build metadata **KHÔNG** ảnh hưởng version precedence — chỉ dùng cho traceability.

### 2.4 Monorepo — unified version

Tất cả 4 images chạy **cùng version** cho mỗi release:

| Image | Registry path |
|-------|--------------|
| `agentops-api` | `<registry>/agentops/api:<version>` |
| `agentops-worker` | `<registry>/agentops/worker:<version>` |
| `agentops-browser-worker` | `<registry>/agentops/browser-worker:<version>` |
| `agentops-ui` | `<registry>/agentops/ui:<version>` |

> **Lý do**: Monorepo style — các component share contracts, deploy cùng lúc. Unified version giảm confusion khi debug cross-service issues.

---

## 3. Git Tag Policy

### 3.1 Tag format

| Loại | Format | Ví dụ |
|------|--------|-------|
| Production release | `v<MAJOR>.<MINOR>.<PATCH>` | `v1.5.0` |
| Pre-release | `v<MAJOR>.<MINOR>.<PATCH>-<stage>.<n>` | `v1.5.0-rc.1` |
| Hotfix | `v<MAJOR>.<MINOR>.<PATCH>` (patch bump) | `v1.5.1` |

### 3.2 Quy tắc

- **Annotated tag** — bắt buộc (không dùng lightweight tag).
- **GPG-signed** — bắt buộc cho production tags.
- **Immutable** — KHÔNG force-update tag đã push. Nếu sai → delete + re-tag với version mới.
- **Force-push deny** — server-side hook reject `git push --force` trên tags.

### 3.3 Release branch

Format: `release/<MAJOR>.<MINOR>.x`

```
release/1.5.x    # Cho hotfix 1.5.1, 1.5.2, ...
release/2.0.x    # Cho hotfix 2.0.1, 2.0.2, ...
```

Branch `release/*` chỉ nhận cherry-pick từ `main`. Không develop trực tiếp trên release branch.

### 3.4 Mẫu commands

```bash
# Tạo annotated, signed tag
git tag -s v1.5.0 -m "Release v1.5.0: <summary>"

# Push tag
git push origin v1.5.0

# Tạo release branch cho hotfix
git checkout -b release/1.5.x v1.5.0

# Verify tag signature
git tag -v v1.5.0

# List tags theo pattern
git tag -l "v1.5.*"
```


---

## 4. Release Process — Từ Commit đến Production

### Tổng quan flow

```
Feature branch → main → CI build → sandbox → staging → prod
                                                         ↓
                                              Git tag + Changelog + Release page
```

### Chi tiết 10 bước

#### Step 1: Merge feature → main

- Feature branch pass CI (lint, test, scan).
- Code review approved (≥1 reviewer).
- Squash merge hoặc merge commit (team convention).
- Commit message tuân thủ [Conventional Commits](#5-changelog-convention).

#### Step 2: Trigger CI build → image tag

CI pipeline tự động:
- Build 4 images.
- Tag format: `<semver>-<git-sha-short>` (ví dụ: `1.5.0-abc1234`).
- Push to registry sandbox path.

```
<registry>/agentops/api:1.5.0-abc1234
<registry>/agentops/worker:1.5.0-abc1234
<registry>/agentops/browser-worker:1.5.0-abc1234
<registry>/agentops/ui:1.5.0-abc1234
```

#### Step 3: Auto-promote sandbox registry path (target state)

> **TARGET STATE.** Không có job build/promote nào trong `.gitlab-ci.yml` hiện hành và
> pipeline chỉ tồn tại khi operator đặt `RUN_CI=true` (xem `cicd-pipeline.md` §1.1).

- CI tự động promote images vào sandbox environment.
- Smoke tests chạy tự động (health check, basic API call).
- Nếu smoke fail → block promotion, notify team.

#### Step 4: QA verify in staging (manual gate)

- QA team deploy lên staging environment.
- Chạy regression test suite.
- Verify new features theo acceptance criteria.
- Sign-off document (Jira ticket / approval comment).

#### Step 5: Manual promotion staging → prod registry

- Release Lead approve promotion.
- Copy image (by digest) từ staging registry path → prod registry path.
- **KHÔNG rebuild** — dùng exact same image digest.

```bash
# Promote by digest (ví dụ với crane)
crane copy \
  <registry>/agentops/api@sha256:<digest> \
  <registry>/agentops/api:1.5.0
```

#### Step 6: Tag git `v1.5.0` (signed)

```bash
git tag -s v1.5.0 -m "Release v1.5.0

Features:
- feat: add workflow template system
- feat: add batch approval API

Fixes:
- fix: session timeout handling
- fix: artifact download race condition"

git push origin v1.5.0
```

#### Step 7: Generate changelog

- Auto-generate từ conventional commits since last tag.
- Tool: `git-cliff` hoặc `commitizen`.
- Manual review + edit nếu cần.
- Commit CHANGELOG.md update vào `main`.

```bash
git-cliff --tag v1.5.0 --output CHANGELOG.md
```

#### Step 8: Release page

Tạo GitLab/GitHub release với:
- Changelog (từ step 7).
- SBOM artifact (CycloneDX format).
- Image signature artifact (cosign).
- Link to deployment runbook.

#### Step 9: Deploy via production script

```bash
# Deploy với image digest (không dùng mutable tag)
./scripts/deploy/deploy-prod.sh \
  --version 1.5.0 \
  --digest sha256:abc123def456... \
  --env prod
```

- Script thực hiện: Helm upgrade, wait for rollout, verify health.
- Xem chi tiết: [production-deployment-runbook.md](./production-deployment-runbook.md).

#### Step 10: Monitor + sign-off

- Monitor 30 phút post-deploy:
  - Error rate không tăng > 1% so với baseline.
  - Latency P99 không tăng > 20%.
  - No crash loops.
- Sign-off bởi Release Lead + On-call SRE.
- Nếu anomaly → rollback theo runbook.

---

## 5. Changelog Convention

### 5.1 Conventional Commits

Format commit message:

```
<type>(<scope>): <description>

[optional body]

[optional footer(s)]
```

| Type | Mô tả | SemVer impact |
|------|--------|---------------|
| `feat` | Feature mới | MINOR |
| `fix` | Bug fix | PATCH |
| `docs` | Documentation only | — |
| `style` | Formatting, no logic change | — |
| `refactor` | Code change, no feature/fix | — |
| `perf` | Performance improvement | PATCH |
| `test` | Add/update tests | — |
| `ci` | CI/CD changes | — |
| `chore` | Maintenance tasks | — |

**Breaking change**: Thêm `!` sau type hoặc footer `BREAKING CHANGE:`.

```
feat(api)!: rename /workflows endpoint to /flows

BREAKING CHANGE: /workflows endpoint removed, use /flows instead.
```

### 5.2 Auto-generate tool

Ưu tiên dùng **git-cliff** (Rust-based, fast, configurable):

```toml
# cliff.toml (config mẫu)
[changelog]
header = "# Changelog\n\n"
body = """
{% for group, commits in commits | group_by(attribute="group") %}
### {{ group | upper_first }}
{% for commit in commits %}
- {{ commit.message | upper_first }} ({{ commit.id | truncate(length=7, end="") }})\
{% endfor %}
{% endfor %}\n
"""
trim = true

[git]
conventional_commits = true
filter_unconventional = true
commit_parsers = [
    { message = "^feat", group = "Features" },
    { message = "^fix", group = "Bug Fixes" },
    { message = "^doc", group = "Documentation" },
    { message = "^perf", group = "Performance" },
    { message = "^refactor", group = "Refactor" },
    { body = ".*security", group = "Security" },
]
```

### 5.3 Mẫu CHANGELOG.md

```markdown
# Changelog

## [1.5.0] - 2026-05-20

### Features
- Add workflow template system (#142)
- Add batch approval API (#156)
- Add session replay viewer (#161)

### Bug Fixes
- Fix session timeout handling (#158)
- Fix artifact download race condition (#160)

### Performance
- Optimize workflow list query with pagination (#155)

### Breaking Changes
- None

---

## [1.4.0] - 2026-05-06

### Features
- Add audit log export (#138)
- Add multi-language support (#140)

### Bug Fixes
- Fix CORS headers for UI domain (#139)
```


---

## 6. /version Endpoint Requirement

> ⚠️ **GAP CODE**: Endpoint này chưa được implement. Cần thêm vào `services/api/app.py`.

### 6.1 Specification

| Field | Value |
|-------|-------|
| **Method** | `GET` |
| **Path** | `/version` |
| **Auth** | None (public) |
| **Rate limit** | Standard |

### 6.2 Response body

```json
{
  "version": "1.5.0",
  "git_sha": "abc1234def5678",
  "build_date": "2026-05-20T10:00:00Z",
  "image_digest": "sha256:a3b4c5d6e7f8..."
}
```

### 6.3 Inject mechanism

Giá trị được inject tại **build time** qua Dockerfile ARG → ENV:

```dockerfile
# Build args
ARG APP_VERSION=0.0.0-dev
ARG GIT_SHA=unknown
ARG BUILD_DATE=unknown

# Runtime env
ENV APP_VERSION=${APP_VERSION}
ENV GIT_SHA=${GIT_SHA}
ENV BUILD_DATE=${BUILD_DATE}
```

`image_digest` được inject tại **deploy time** qua Helm values hoặc environment variable (container không biết digest của chính nó tại build time).

### 6.4 Use cases

- **Ops verification**: Sau deploy, curl `/version` để confirm đúng version.
- **Smoke gate**: CI/CD pipeline verify version match expected sau rollout.
- **Debugging**: Khi investigate issue, biết chính xác git sha đang chạy.
- **Monitoring**: Dashboard hiển thị version per pod.

### 6.5 Implementation notes

```python
# Pseudo-code — cần implement trong services/api/app.py
import os

@app.get("/version")
async def get_version():
    return {
        "version": os.getenv("APP_VERSION", "0.0.0-dev"),
        "git_sha": os.getenv("GIT_SHA", "unknown"),
        "build_date": os.getenv("BUILD_DATE", "unknown"),
        "image_digest": os.getenv("IMAGE_DIGEST", "unknown"),
    }
```

---

## 7. Image Labels — OCI Standard

### 7.1 Required labels

Tuân thủ [OCI Image Spec — Annotations](https://github.com/opencontainers/image-spec/blob/main/annotations.md):

| Label | Giá trị | Ví dụ |
|-------|---------|-------|
| `org.opencontainers.image.title` | Tên component | `agentops-api` |
| `org.opencontainers.image.version` | SemVer version | `1.5.0` |
| `org.opencontainers.image.revision` | Git SHA (full) | `abc1234def5678...` |
| `org.opencontainers.image.created` | Build timestamp ISO 8601 | `2026-05-20T10:00:00Z` |
| `org.opencontainers.image.source` | Git repository URL | `https://gitlab.fpt.com.vn/ho-agentops/frt-aix-bo` |
| `org.opencontainers.image.description` | Mô tả ngắn | `HO AgentOps API service` |
| `org.opencontainers.image.vendor` | Tổ chức | `FPT Retail` |

### 7.2 Custom labels

| Label | Giá trị |
|-------|---------|
| `agentops.fpt.com.vn/component` | `api` / `worker` / `browser-worker` / `ui` |
| `agentops.fpt.com.vn/environment` | `sandbox` / `staging` / `prod` |

### 7.3 Mẫu Dockerfile LABEL block

```dockerfile
# === OCI Labels ===
ARG APP_VERSION=0.0.0-dev
ARG GIT_SHA=unknown
ARG BUILD_DATE=unknown

LABEL org.opencontainers.image.title="agentops-api" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${GIT_SHA}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.source="https://gitlab.fpt.com.vn/ho-agentops/frt-aix-bo" \
      org.opencontainers.image.description="HO AgentOps API service" \
      org.opencontainers.image.vendor="FPT Retail" \
      agentops.fpt.com.vn/component="api"
```

### 7.4 CI build command

```bash
docker build \
  --build-arg APP_VERSION=1.5.0 \
  --build-arg GIT_SHA=$(git rev-parse HEAD) \
  --build-arg BUILD_DATE=$(date -u +"%Y-%m-%dT%H:%M:%SZ") \
  -t <registry>/agentops/api:1.5.0 \
  -f services/api/Dockerfile .
```

---

## 8. Helm Chart Versioning

### 8.1 Quy tắc

File `Chart.yaml` có 2 version fields:

| Field | Ý nghĩa | Khi nào bump |
|-------|----------|-------------|
| `version` | Chart artifact version | Khi thay đổi chart templates, values, hoặc app release |
| `appVersion` | Application version bên trong | Khi release app version mới |

```yaml
# infra/helm/agentops-api/Chart.yaml
apiVersion: v2
name: agentops-api
description: HO AgentOps API service
type: application
version: 1.5.0        # Chart version — bump mỗi release
appVersion: "1.5.0"   # App version — match git tag
```

### 8.2 Bump rules

- **App release** (code change): bump cả `version` + `appVersion`.
- **Chart-only change** (thêm env var, adjust resources): bump `version` only.
- **Chart version** cũng follow SemVer:
  - Breaking values.yaml change → MAJOR.
  - New optional values → MINOR.
  - Fix template bug → PATCH.

### 8.3 Tất cả charts bump cùng lúc

Vì monorepo unified version, khi release `v1.5.0`:

```
infra/helm/agentops-api/Chart.yaml      → version: 1.5.0, appVersion: "1.5.0"
infra/helm/agentops-worker/Chart.yaml   → version: 1.5.0, appVersion: "1.5.0"
infra/helm/agentops-ui/Chart.yaml       → version: 1.5.0, appVersion: "1.5.0"
```


---

## 9. Hotfix Process — Fast-path

Khi production gặp bug critical cần fix ngay (P0/P1):

### 9.1 Flow tổng quan

```
Tag v1.5.0 → branch release/1.5.x → cherry-pick fix → v1.5.1 → deploy → backport main
```

### 9.2 Steps chi tiết

```bash
# Step 1: Tạo release branch từ production tag
git checkout -b release/1.5.x v1.5.0

# Step 2: Fix bug trên branch (hoặc cherry-pick từ main nếu đã fix)
git cherry-pick <fix-commit-sha>
# Hoặc: commit fix trực tiếp trên release branch

# Step 3: Bump version
# Sửa Chart.yaml, pyproject.toml, etc. → 1.5.1

# Step 4: Tag hotfix release
git tag -s v1.5.1 -m "Hotfix v1.5.1: fix critical session crash"
git push origin release/1.5.x v1.5.1

# Step 5: CI build + security scan + sign
# Pipeline tự động trigger trên tag push:
# - Build images: agentops/*:1.5.1-<sha>
# - Trivy scan
# - Cosign sign
# - Push to registry

# Step 6: Manual deploy to production
./scripts/deploy/deploy-prod.sh \
  --version 1.5.1 \
  --digest sha256:<new-digest> \
  --env prod

# Step 7: Verify
curl -s https://api.agentops.fpt.com.vn/version | jq .version
# Expected: "1.5.1"

# Step 8: Backport fix sang main
git checkout main
git cherry-pick <fix-commit-sha>
git push origin main
```

### 9.3 Quy tắc hotfix

- **Scope tối thiểu** — chỉ fix bug, không kèm feature.
- **Review vẫn bắt buộc** — ít nhất 1 reviewer (có thể expedited).
- **Test bắt buộc** — unit test cho fix + smoke test post-deploy.
- **Thời gian target** — từ report đến deploy < 4 giờ cho P0.
- **Backport bắt buộc** — fix PHẢI được merge vào `main` sau khi deploy.

---

## 10. Backward Compatibility — API Contract

### 10.1 Quy tắc version bump theo thay đổi

| Thay đổi | Version bump | Ghi chú |
|----------|-------------|---------|
| Thêm field mới (optional) | MINOR | Client cũ ignore field mới |
| Thêm endpoint mới | MINOR | Không ảnh hưởng endpoint cũ |
| Xóa/rename field | **MAJOR** | Client cũ sẽ break |
| Xóa/rename endpoint | **MAJOR** | Client cũ sẽ break |
| Thay đổi URL/path | **MAJOR** | Client cũ sẽ break |
| Thay đổi response format | **MAJOR** | Client cũ parse fail |
| DB schema — add column (nullable) | MINOR | Backward-compatible |
| DB schema — remove/rename column | **MAJOR** | Cần migration plan |
| DB schema — change type | **MAJOR** | Cần migration plan |

### 10.2 Deprecation policy

Khi cần breaking change:

1. **Announce** — Mark deprecated trong docs + response header `Deprecation: true`.
2. **Grace period** — Giữ endpoint cũ ít nhất 2 minor releases (≈ 4 tuần).
3. **Migration guide** — Cung cấp hướng dẫn migrate cho consumers.
4. **Remove** — Xóa trong MAJOR release tiếp theo.

### 10.3 API versioning (future)

Hiện tại: single version, no URL prefix.
Khi cần: adopt URL prefix `/v2/` cho breaking changes, giữ `/v1/` trong grace period.

---

## 11. Release Cadence

### 11.1 Baseline schedule

| Loại | Tần suất | Trigger |
|------|----------|---------|
| **PATCH** | Ad-hoc | Hotfix khi có bug P0/P1 trên production |
| **MINOR** | Bi-weekly (2 tuần/lần) | Sprint completion, feature batch |
| **MAJOR** | Quarterly (3 tháng/lần) | Breaking changes, major architecture shift |

### 11.2 Release window

- **Minor releases**: Thứ 3 hoặc Thứ 4, 9:00–11:00 AM (VN time).
- **Không deploy**: Thứ 6 chiều, cuối tuần, trước/trong ngày lễ.
- **Hotfix**: Bất kỳ lúc nào (emergency).

### 11.3 Release freeze

- 2 ngày trước major release: code freeze trên `main`.
- Chỉ accept bug fix commits trong freeze period.
- Release Lead quyết định extend freeze nếu cần.

---

## 12. Cross-references

| Tài liệu | Liên quan |
|-----------|-----------|
| [cicd-pipeline.md](./cicd-pipeline.md) | CI/CD pipeline chi tiết — build, test, scan stages |
| [image-build-and-promotion.md](./image-build-and-promotion.md) | Image build, signing, promotion flow |
| [production-deployment-runbook.md](./production-deployment-runbook.md) | Step-by-step deploy + rollback |
| [observability-standard.md](./observability-standard.md) | Monitoring post-deploy |
| [capacity-and-sizing.md](./capacity-and-sizing.md) | Resource planning cho releases |

---

*Document generated: 2026-05-20. Next review: 2026-08-20.*
