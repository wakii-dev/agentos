# DevOps + Deployment Documentation — HO AgentOps

> 🚀 **Cần deploy ngay? Bắt đầu từ [`DEVOPS-HANDOFF.md`](./DEVOPS-HANDOFF.md)** — 1 trang: 5 việc bắt buộc + thứ tự chạy + link tới từng doc.

> **Owner:** DevOps Lead + Technical Architect (joint stewardship)
> **Audience:** DevOps team chuẩn bị deploy production · SRE on-call · Security/Audit · DBA · Product Owner ký off go-live
> **Pre-requisites:** Comfortable với Kubernetes, Helm, Linux, Cloudflare basics; có quyền `kubectl` + Vault + Ceph S3 client + image registry; đã đọc plan deep refresh trong `docs/plans/devops-deployment-docs-deep-refresh-plan.html`
> **Version:** 2.0 (unified hub)
> **Last reviewed:** 2026-05-20
> **Next review:** 2026-08-20
> **Source:** Trước đây tách `docs/devops/` + `docs/deployment/`. Đã gom vào folder duy nhất này 2026-05-20 để tiện handoff cho DevOps team.

---

## Mục đích folder này

Đây là **single handoff package** cho việc đưa HO AgentOps Multi-Agent Platform lên production. 18 docs (~10,500 lines) cover toàn bộ vòng đời production:

- **Build / pipeline** — cách build image, scan, sign, promote, release.
- **Operate** — runbook deploy, healthcheck, observability, capacity.
- **Architect / Security** — secrets, ingress, network, workload security, DR, database, stateful infra.

Folder này tự đủ để đọc & follow — không phụ thuộc vào doc nào khác trong repo (ngoại trừ link tham chiếu code/infra ở `../../scripts/`, `../../infra/`, `../../services/`).

## Đối tượng đọc theo persona

| Persona | Bắt đầu từ | Đọc thêm khi… |
|---|---|---|
| **DevOps Lead trước go-live D-7** | [`production-readiness-checklist.md`](./production-readiness-checklist.md) → [`env-and-secrets-matrix.md`](./env-and-secrets-matrix.md) → [`secrets-architecture.md`](./secrets-architecture.md) → [`stateful-infra-bootstrap.md`](./stateful-infra-bootstrap.md) → [`production-deployment-runbook.md`](./production-deployment-runbook.md) | — |
| **DevOps engineer ngày deploy** | [`production-deployment-runbook.md`](./production-deployment-runbook.md) → [`healthcheck-and-smoke-tests.md`](./healthcheck-and-smoke-tests.md) → (nếu fail) [`disaster-recovery.md`](./disaster-recovery.md) | — |
| **Build / Release engineer** | [`cicd-pipeline.md`](./cicd-pipeline.md) → [`image-build-and-promotion.md`](./image-build-and-promotion.md) → [`release-and-versioning.md`](./release-and-versioning.md) | Đụng tới release tag, registry, scan/SBOM. |
| **SRE / On-call (3 AM rollback)** | [`healthcheck-and-smoke-tests.md`](./healthcheck-and-smoke-tests.md) → [`production-deployment-runbook.md` §6 Rollback](./production-deployment-runbook.md) → [`disaster-recovery.md`](./disaster-recovery.md) → [`database-operations.md`](./database-operations.md) | Trace 5xx, alert paged, rollout regression. |
| **SRE Observability** | [`observability-standard.md`](./observability-standard.md) → [`observability-stack.md`](./observability-stack.md) | SLO, alert tuning, dashboard. |
| **Capacity / performance** | [`capacity-and-sizing.md`](./capacity-and-sizing.md) | HPA tuning, load test, sizing review. |
| **Security / Audit** | Hub này → [`secrets-architecture.md`](./secrets-architecture.md) → [`ingress-and-tls.md`](./ingress-and-tls.md) → [`network-and-egress.md`](./network-and-egress.md) → [`workload-security.md`](./workload-security.md) | Pre-go-live security review, audit checklist. |
| **DBA** | [`database-operations.md`](./database-operations.md) → [`disaster-recovery.md`](./disaster-recovery.md) → [`stateful-infra-bootstrap.md` §Postgres](./stateful-infra-bootstrap.md) → [`env-and-secrets-matrix.md`](./env-and-secrets-matrix.md) (DB rows) | — |
| **Product Owner / Sign-off** | [`production-readiness-checklist.md` §7](./production-readiness-checklist.md) → [`production-deployment-runbook.md` §7 Handoff](./production-deployment-runbook.md) → [`disaster-recovery.md` §2 RPO/RTO](./disaster-recovery.md) | — |
| **Doc reviewer** (Pages preview) | [`gitlab-runner-and-pages-setup.md`](./gitlab-runner-and-pages-setup.md) | Pipeline `pages` failed, runner offline. |

## Doc index (18 files)

### Reference (đọc bất cứ lúc nào)

| File | Mục đích |
|---|---|
| [`production-readiness-checklist.md`](./production-readiness-checklist.md) | Checklist 7 nhóm phải pass + ký trước G5 deploy. |
| [`env-and-secrets-matrix.md`](./env-and-secrets-matrix.md) | Inventory mọi env/secret + nguồn + validate. Source of truth cho config. |
| [`healthcheck-and-smoke-tests.md`](./healthcheck-and-smoke-tests.md) | Catalog probes + smoke tests cho G6–G8. |

### Procedure (chạy trong change window)

| File | Mục đích |
|---|---|
| [`production-deployment-runbook.md`](./production-deployment-runbook.md) | G0–G10 gates, command literal, expected output, rollback path. |
| [`disaster-recovery.md`](./disaster-recovery.md) | RPO/RTO commitment, scenarios (AZ down, DB corruption, lost cluster), restore drill. |
| [`database-operations.md`](./database-operations.md) | Schema migration, backup tool, restore, vacuum, pooling, PITR. |

### Operational Runbooks

| File | Mục đích |
|---|---|
| [`load-test-runbook.md`](./load-test-runbook.md) | k6 profile A/B/C validate HPA defaults (CPU 70 % / mem 80 % / min 2 / max 5) + PDB; PM ký D2 từ artifact này. Scripts tại [`scripts/load-test/`](../../scripts/load-test/). |
| [`kb-chat-ci-deploy-runbook.md`](./kb-chat-ci-deploy-runbook.md) | **Đưa KB chatbot lên cluster CI để test chat** (`fke-ci-finops-agent`, ns `ho-agentops`): chọn đường cấp LLM khi không có GPU, khối `env.ci` copy-paste cho api + worker, NetworkPolicy egress 443, Keycloak, nạp kho văn bản, 4 lệnh smoke, rollback. |
| [`kb-selfhost-deploy-runbook.md`](./kb-selfhost-deploy-runbook.md) | KB chatbot lên **cluster thật** (self-host LLM): vLLM composer + guard trên GPU, ExternalSecrets/Vault, migration, backfill, Keycloak mapper, cổng nghiệm thu (golden + bake-off R-7), go-live/soak, rollback — Phase 0–12. |
| [`ci-mcp-external-deploy-steps.md`](./ci-mcp-external-deploy-steps.md) | **Đưa vùng MCP ngoài `agentos-mcp-external-gateway` lên CI** (ns `agentos-external`): hiện trạng CI, việc chặn, Keycloak scope, build adapter, render values, helm `--atomic`, env worker, 9 bước kiểm (gồm nghiệm thu CNI A10/P3/P4), Jenkins job, ghi chú uat/prod, rollback. |

### Architecture (đọc 1 lần để hiểu, refer khi review)

| File | Mục đích |
|---|---|
| [`secrets-architecture.md`](./secrets-architecture.md) | ESO + Vault topology, ExternalSecret CRD, rotation procedures, emergency drill. |
| [`ingress-and-tls.md`](./ingress-and-tls.md) | Cloudflare Flexible edge ↔ ingress-nginx, IP allowlist, security headers, large-file handling. |
| [`network-and-egress.md`](./network-and-egress.md) | NetworkPolicy matrix, portal allowlist (CQT/BI/E-Invoice), proxy config, DNS. |
| [`workload-security.md`](./workload-security.md) | ServiceAccount, RBAC, PodSecurityContext, PSA labels, image pull-secret, supply chain. |
| [`stateful-infra-bootstrap.md`](./stateful-infra-bootstrap.md) | Postgres (CNPG) + Temporal + Keycloak + Ceph S3 client + OTel — managed vs self-host topology. |

### Build / pipeline

| File | Mục đích |
|---|---|
| [`cicd-pipeline.md`](./cicd-pipeline.md) | GitLab CI primary (build/test/scan/sign/push) + GitHub Actions (PR validation + nightly portal) + doc-lint. |
| [`image-build-and-promotion.md`](./image-build-and-promotion.md) | Dockerfile guidelines, multi-stage, scan (Trivy), SBOM (syft), sign (cosign), registry promotion. |
| [`release-and-versioning.md`](./release-and-versioning.md) | SemVer scheme, tag policy, changelog, `/version` endpoint requirement, hotfix process. |
| [`gitlab-runner-and-pages-setup.md`](./gitlab-runner-and-pages-setup.md) | One-off setup runbook cho GitLab Runner + Pages publishing docs preview. |

### Observability

| File | Mục đích |
|---|---|
| [`observability-standard.md`](./observability-standard.md) | Structured logging keys, OTel span naming, RED/USE metrics, sampling, retention. |
| [`observability-stack.md`](./observability-stack.md) | Tempo + Loki + Mimir + Grafana self-host configuration, alert catalog, dashboards, SLO. |
| [`capacity-and-sizing.md`](./capacity-and-sizing.md) | Resource baseline per workload, HPA derivation, load test plan (k6). |

## Tech stack chốt (D1–D10)

Đọc kỹ trước khi follow bất kỳ procedure nào — mọi doc trong folder này đã pin vào các quyết định này:

| Dim | Chốt | Ảnh hưởng tới docs |
|---|---|---|
| Browser worker (D1) | **In-process queue** trong `agentops-worker` + **HTTP callback** sang API `/progress` `/finish` (Bearer `BROWSER_WORKER_INTERNAL_TOKEN`). KHÔNG WebSocket. | observability-standard, healthcheck, env-and-secrets-matrix, secrets-architecture |
| Secrets (D2) | **External Secrets Operator + HashiCorp Vault** (KV v2 mount `kv/agentops/*`). | secrets-architecture, env-and-secrets-matrix |
| Telemetry (D3) | **Tempo + Loki + Mimir + Grafana** self-host (Ceph S3 backend). | observability-stack |
| RPO / RTO (D4) | **RPO 15ph / RTO 1h** cho pod/node fail; **AZ-down RTO thực 2–4h**. | disaster-recovery, database-operations |
| Postgres (D5) | **CloudNativePG (CNPG)**, primary + 2 replicas (single-AZ), WAL archive Ceph S3. | database-operations, stateful-infra-bootstrap |
| Temporal (D6) | **Self-host, Postgres-backed** (chia sẻ CNPG cluster, db `temporal`). | stateful-infra-bootstrap |
| Object store (D7) | **FPT Smart Cloud — Ceph RGW** (S3-compatible, sigv4, `addressing_style=path`). | env-and-secrets-matrix, ingress-and-tls (presigned URL), database-operations (WAL archive). |
| Image registry (D8) | Doc dùng placeholder `registry.example.fpt.com.vn/agentops/*`; DevOps team thay path thật khi deploy. | image-build-and-promotion, cicd-pipeline |
| Cluster topology (D9) | **Single-AZ** single-cluster. AZ down = full outage. | disaster-recovery, capacity-and-sizing |
| Edge (D10) | **Cloudflare Flexible mode** (TLS terminate ở CF, CF↔origin = HTTP). IP allowlist CF ranges là **mandatory**. | ingress-and-tls, network-and-egress |

## Critical risks (nhắc nhanh, đọc trước go-live)

1. **Cloudflare Flexible mode** → origin chỉ nhận HTTP. Cluster ingress phải có annotation `nginx.ingress.kubernetes.io/whitelist-source-range` = CF IPv4 + IPv6 ranges, sync định kỳ qua CronJob (xem [`ingress-and-tls.md`](./ingress-and-tls.md)). Cookie `Secure` rely vào CF terminate. Trade-off vs Full Strict trong [`ingress-and-tls.md` §"Migration to Full Strict (future)"](./ingress-and-tls.md).
2. **Single-AZ cluster** → AZ outage = full system down. Off-AZ Ceph cross-bucket replication là single line of defense. RTO 1h chỉ đạt được cho pod/node fail; AZ outage có RTO thực tế **2–4h** ([`disaster-recovery.md` §3.10](./disaster-recovery.md)).
3. **Ceph RGW** ≠ AWS S3 100 %. Khác ở `x-amz-checksum-*` headers, multipart part-size, addressing-style. Code dùng `boto3` phải `addressing_style="path"` ([`env-and-secrets-matrix.md`](./env-and-secrets-matrix.md), [`stateful-infra-bootstrap.md` §Object store](./stateful-infra-bootstrap.md)).
4. **Browser worker** = in-process queue + HTTP callback. Cần `BROWSER_WORKER_INTERNAL_TOKEN` trong Vault `kv/agentops/browser-worker` + `AGENTOPS_API_BASE` set cho worker pod. Hai biến này hiện tại có **tech debt code task** — xem [`production-deployment-runbook.md` §8](./production-deployment-runbook.md).

## Gates → docs map

Plan deploy chia thành G0–G10 gates trong [`production-deployment-runbook.md`](./production-deployment-runbook.md). Map gate → doc deep dive:

| Gate | Mục tiêu | Deep dive doc |
|---|---|---|
| G0 Access | Operator có quyền + tool | [`workload-security.md` §RBAC for operators](./workload-security.md) |
| G1 Infra | Namespace, ingress, DNS, TLS | [`ingress-and-tls.md`](./ingress-and-tls.md), [`network-and-egress.md`](./network-and-egress.md) |
| G2 Middleware | DB, Temporal, Keycloak, S3, OTel ready | [`stateful-infra-bootstrap.md`](./stateful-infra-bootstrap.md), [`database-operations.md`](./database-operations.md) |
| G3 Secrets/config | Không dev defaults / plaintext | [`secrets-architecture.md`](./secrets-architecture.md), [`env-and-secrets-matrix.md`](./env-and-secrets-matrix.md) |
| G4 Render/diff | Manifest review trước apply | [`production-deployment-runbook.md` §5 Bước 2](./production-deployment-runbook.md), [`workload-security.md`](./workload-security.md) |
| G5 Deploy | Helm upgrade theo thứ tự | [`production-deployment-runbook.md` §5 Bước 4](./production-deployment-runbook.md) |
| G6 Health | API/UI/pods alive | [`healthcheck-and-smoke-tests.md`](./healthcheck-and-smoke-tests.md) |
| G7 Smoke | Login + workflow nghiệp vụ | [`healthcheck-and-smoke-tests.md` §Business workflow smoke](./healthcheck-and-smoke-tests.md) |
| G8 Observability | Logs/traces/alerts | [`observability-stack.md`](./observability-stack.md), [`observability-standard.md`](./observability-standard.md) |
| G9 Backup/Rollback | Có đường quay lại | [`disaster-recovery.md`](./disaster-recovery.md), [`database-operations.md` §Restore drill](./database-operations.md) |
| G10 Sign-off | Bàn giao | [`production-readiness-checklist.md` §7](./production-readiness-checklist.md) |

## Doc convention (bắt buộc)

Mọi doc trong folder này phải tuân thủ:

```markdown
# <Title>

> **Owner:** <role/team — không phải tên cá nhân>
> **Audience:** <ai đọc>
> **Pre-requisites:** <kiến thức/quyền cần có để follow doc>
> **Version:** <semver, bắt đầu 1.0>
> **Last reviewed:** YYYY-MM-DD
> **Next review:** YYYY-MM-DD (≤ 90 ngày sau Last reviewed)
> **Companion docs:** <links nếu có>
```

Sau header: Mục đích · Pre-requisites · Procedure (command literal + expected output) · Verification · Failure modes · Cross-references.

**Anti-pattern**: doc claim trạng thái không tồn tại trong code/infra (ví dụ "browser worker WebSocket service") đã bị eliminate hoàn toàn trong v2.0. Nếu thêm doc mới, mọi claim phải verify được bằng `kubectl`/`helm`/`grep`. Nếu chưa verify, dùng pill "FUTURE" hoặc "TECH DEBT" + link sang task fix.

## Ownership & review cadence

| Doc nhóm | Owner team | Review cadence | Trigger ngoài lịch |
|---|---|---|---|
| `cicd-pipeline.md`, `image-build-and-promotion.md`, `release-and-versioning.md` | DevOps Lead | quarterly | Khi đổi registry, đổi pipeline gates, đổi tag policy. |
| `observability-standard.md`, `observability-stack.md` | SRE Lead | quarterly | Khi đổi backend, thêm alert, thêm SLO. |
| `capacity-and-sizing.md` | SRE Lead | quarterly | Sau mỗi load test, sau mỗi HPA tuning. |
| `production-readiness-checklist.md`, `production-deployment-runbook.md`, `healthcheck-and-smoke-tests.md` | DevOps Lead + Technical Architect | quarterly | Sau mỗi go-live event. |
| `secrets-architecture.md`, `workload-security.md`, `ingress-and-tls.md`, `network-and-egress.md` | Security Lead | quarterly | Khi đổi secret backend, đổi CF mode, audit. |
| `database-operations.md`, `disaster-recovery.md`, `stateful-infra-bootstrap.md` | DBA + SRE Lead | quarterly | Sau mỗi DR drill. |
| `env-and-secrets-matrix.md` | Security + DevOps (joint) | quarterly + every PR adding env var | Mỗi commit thêm/xóa env. |
| `gitlab-runner-and-pages-setup.md` | DevOps Lead | yearly | Khi GitLab instance migrate/upgrade. |

Owner phải re-confirm Last reviewed date khi review pass. Doc quá hạn `Next review` quá 30 ngày sẽ bị flag bởi CI doc-lint job (xem [`cicd-pipeline.md`](./cicd-pipeline.md)).

## Quick links

- [Plan deep refresh (HTML)](../plans/devops-deployment-docs-deep-refresh-plan.html) — bối cảnh đầy đủ về 24 gaps đã đóng + decisions D1–D10 + senior review verdict.
- Source code/infra (read-only references):
  - Helm charts: [`../../infra/helm/`](../../infra/helm/)
  - Dockerfiles: [`../../infra/docker/`](../../infra/docker/), [`../../infra/browser-worker/Dockerfile`](../../infra/browser-worker/Dockerfile)
  - Deploy scripts: [`../../scripts/deploy/`](../../scripts/deploy/)
  - CI: [`../../.gitlab-ci.yml`](../../.gitlab-ci.yml), [`../../.github/workflows/`](../../.github/workflows/)
  - App config: [`../../services/api/config.py`](../../services/api/config.py)

## Status (2026-05-20)

- ✅ 18 docs hoàn thành (~10,500 lines)
- ✅ 24/24 gaps đã đóng
- ✅ Senior platform engineer review APPROVED with conditions (xem plan HTML §6)
- ⏳ Code tasks ngoài scope doc cần follow-up: `AGENTOPS-SEC-003` (P0, provision `BROWSER_WORKER_INTERNAL_TOKEN`), `AGENTOPS-SEC-001`, `AGENTOPS-CLEAN-001`, `AGENTOPS-CLEAN-002`, `AGENTOPS-NET-001`. Sau khi SEC-003 hoàn thành → verdict upgrades thành APPROVED unconditional.

---

> Khi tài liệu nào trong folder mâu thuẫn với code/infra hiện tại, **code/infra là source of truth**, doc phải sửa. Ngược lại, khi doc nói FUTURE/TECH DEBT thì code có thể chưa khớp; theo dõi qua link sang task tương ứng.
