# Production Readiness Checklist — HO AgentOps

> **Owner:** Technical Architect (gate keeper) + DevOps Lead
> **Audience:** DevOps, SRE, Security, DBA, Product Owner cần ký off go-live
> **Pre-requisites:** [Deployment hub](./README.md) + [`production-deployment-runbook.md`](./production-deployment-runbook.md)
> **Version:** 2.1
> **Last reviewed:** 2026-06-07
> **Next review:** 2026-08-20
> **Companion docs:** [`production-deployment-runbook.md`](./production-deployment-runbook.md) (G0–G10), tất cả docs deep dive được link cột "Linked doc".

---

> ## ⚠️ v2.1 RECONCILIATION (2026-06-07)
>
> v2.0 (2026-05-20) was reconciled against the actual charts/code/live cluster. Corrected: **DB topology** (single standalone Bitnami Postgres, NOT CNPG; no WAL archive → audit/RPO rows fixed), **RBAC** (17 roles / 28 permissions DB-SoT, NOT operator/approver/auditor). Added: a **§8 Quality / CI pillar**, **reliability-fix rows** (advisory-lock boot serialization, probe timeouts ≠1s, pure-ASGI middleware), a **multi-tenant isolation sign-off row**, and **open security-board conditions** (SSE/approvals endpoints not tenant-gated). The **audit-retention row is now honest (DEFERRED/not-met)** — Phase-3b partitioning/retention is deferred and `retention_class='audit_7y'` is declared-but-unenforced.

## Mục đích

Checklist phải pass đầy đủ + ký bởi owner tương ứng **trước G5 deploy**. Mọi mục `Fail` cần ticket, người xử lý, thời hạn, và quyết định Go/No-Go rõ ràng. Checklist này là tóm tắt; deep dive nằm ở "Linked doc" để verify chi tiết.

## Quy ước

- **Gate** — gate trong [runbook G0–G10](./production-deployment-runbook.md). Item phải pass trước gate đó.
- **Linked doc** — đọc doc này để hiểu pass criteria + verify command đầy đủ.
- **Ký** — owner ghi tên + ngày khi pass; sau khi ký, không re-ký mà mở verification mới.
- **Status placeholder**: ô `Pass` để trống, owner tick `✓` + date khi đạt; nếu fail, ghi ticket ID + ETA.

## 1. Hạ tầng Kubernetes

| Mục | Gate | Cách kiểm tra | Linked doc | Pass | Owner | Ký |
|---|---|---|---|---|---|---|
| Namespace app/infra tồn tại | G1 | `kubectl get ns ho-agentops ho-agentops-infra` → cả hai `Active` | [stateful-infra-bootstrap.md](./stateful-infra-bootstrap.md) | | DevOps | |
| RBAC operator deploy | G0 | `kubectl auth can-i create deployments -n ho-agentops` → `yes` | [workload-security.md §RBAC for operators](./workload-security.md) | | Platform | |
| Workload ServiceAccount + RBAC | G2 | `kubectl get sa,role,rolebinding -n ho-agentops` | [workload-security.md](./workload-security.md) | | Platform | |
| Ingress controller | G1 | `kubectl get ingressclass; kubectl get pods -n ingress-nginx` → Pod Ready | [ingress-and-tls.md](./ingress-and-tls.md) | | Network | |
| DNS production (Cloudflare) | G1 | `dig +short $PROD_HOST @1.1.1.1` → trỏ về CF anycast IP | [ingress-and-tls.md §Cloudflare DNS](./ingress-and-tls.md) | | Network | |
| Cloudflare Flexible mode + WAF + rate limit | G1 | CF dashboard: SSL/TLS = Flexible; WAF = Active; rate limit rules deployed | [ingress-and-tls.md](./ingress-and-tls.md) | | Network + Security | |
| Cluster ingress IP allowlist = CF ranges | G1 | `kubectl get ingress -n ho-agentops -o yaml | grep whitelist-source-range` → khớp CF IPv4+IPv6 | [network-and-egress.md §IP allowlist](./network-and-egress.md) | | Network | |
| StorageClass | G1 | `kubectl get sc` → có class HA/backup được duyệt | [stateful-infra-bootstrap.md §Storage](./stateful-infra-bootstrap.md) | | Platform | |
| Quota / LimitRange | G1 | `kubectl get quota,limitrange -n ho-agentops` | [capacity-and-sizing.md](./capacity-and-sizing.md) | | Platform | |
| NetworkPolicy default-deny + allow rules | G1 | `kubectl get networkpolicy -n ho-agentops` → có default-deny + allow specific | [network-and-egress.md](./network-and-egress.md) | | Security | |
| PodSecurityAdmission labels | G1 | `kubectl get ns ho-agentops -o jsonpath='{.metadata.labels}'` → `pod-security.kubernetes.io/enforce=restricted` | [workload-security.md §PSA](./workload-security.md) | | Security | |
| Metrics-server (cho HPA) | G1 | `kubectl top pod -n ho-agentops` → trả CPU/mem | [capacity-and-sizing.md §HPA](./capacity-and-sizing.md) | | Platform | |

## 2. Middleware (stateful infra)

| Mục | Gate | Cách kiểm tra | Linked doc | Pass | Owner | Ký |
|---|---|---|---|---|---|---|
| **PostgreSQL standalone StatefulSet ready (NOT CNPG)** | G2 | `kubectl get sts postgres-postgresql -n ho-agentops-infra` → `1/1`; `kubectl get cluster -A` → no `cluster` resource type | [runbook §2.3](./production-deployment-runbook.md), [database-operations.md](./database-operations.md) ⚠️*stale-CNPG* | | DBA | |
| **pgvector extension present** (image `…pgvector0.8.2` / managed enable) | G2 | `psql "$AGENTOPS_DB_URL" -tAc "SELECT extversion FROM pg_extension WHERE extname='vector'"` → `0.8.2` (or ≥0.5.0 managed) | [runbook §2.3](./production-deployment-runbook.md) | | DBA | |
| Postgres reachable từ pod | G2 | `psql "$AGENTOPS_DB_URL" -c 'select 1'` từ test pod → `1` | [database-operations.md §Connectivity](./database-operations.md) | | DBA | |
| **Postgres backup = pg_dump / volume snapshot (NO WAL archive)** | G9 | `pg_dump … → object store` OR `kubectl get volumesnapshot -n ho-agentops-infra` ; age < 1h. ⚠️ **No PITR — RPO = dump/snapshot interval** | [runbook §2.3 + Bước 8](./production-deployment-runbook.md) | | DBA | |
| **Single-Postgres SPOF accepted (sign-off) OR CNPG go-live gate met** | G10 | Signed risk acceptance for standalone PG **or** CNPG/replication deployed | [runbook §2.3](./production-deployment-runbook.md) | | DBA + Architect + Product | |
| Postgres restore drill (≤ 90 ngày) | G9 | Verify restore-from-`pg_dump`/snapshot test report exists (no PITR) | [disaster-recovery.md §Restore drill](./disaster-recovery.md) ⚠️*stale-CNPG* | | DBA + SRE | |
| **Temporal frontend reachable (HARD prereq)** | G2 | `temporal operator namespace list --address $AGENTOPS_TEMPORAL_HOST`; worker polling `agentops-default`. ⚠️ Unreachable Temporal = silent non-durable in-process fallback (runbook §2.6) | [runbook §2.6](./production-deployment-runbook.md) | | Platform | |
| Temporal persistence = standalone Postgres (db `temporal`) | G2 | Helm values verified; not Cassandra single-node | [stateful-infra-bootstrap.md](./stateful-infra-bootstrap.md) | | Platform | |
| **Keycloak provisioned BEFORE first API boot** | G2 | `infra/keycloak/provision-keycloak.sh` run; `curl -fsS "$AGENTOPS_KEYCLOAK_JWKS_URL" | jq .keys` → array; per-chain confidential clients `agentops-runtime-<chain>` exist | [runbook §2.8](./production-deployment-runbook.md) | | IAM | |
| **Keycloak realm roles == `VALID_ROLES` (17)** | G7 | Realm roles match `services/api/auth.py:VALID_ROLES` (drift test green); login smoke per role family (finance/hr/legal/platform.admin) | [runbook §2.8](./production-deployment-runbook.md) | | IAM + Product | |
| Ceph S3 bucket `agentops-artifacts-prod` | G2 | `aws --endpoint-url $AGENTOPS_S3_ENDPOINT s3 ls s3://$AGENTOPS_S3_BUCKET` | [env-and-secrets-matrix.md](./env-and-secrets-matrix.md), [stateful-infra-bootstrap.md §Object store](./stateful-infra-bootstrap.md) | | Storage | |
| Ceph S3 encryption at rest + lifecycle | G2 | `aws s3api get-bucket-encryption --bucket $BUCKET --endpoint-url $EP`; lifecycle policy applied | [stateful-infra-bootstrap.md](./stateful-infra-bootstrap.md) | | Storage + Security | |
| OTel collector + Tempo + Loki + Mimir | G2/G8 | Collector pod Ready; query Tempo trace `ho-agentops-api`; Loki log query | [observability-stack.md](./observability-stack.md) | | SRE | |
| Vault + External Secrets Operator | G2/G3 | `kubectl get clustersecretstore vault-prod -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}'` → `True` | [secrets-architecture.md](./secrets-architecture.md) | | Security | |

## 3. Bảo mật & secrets

| Mục | Gate | Cách kiểm tra | Linked doc | Pass | Owner | Ký |
|---|---|---|---|---|---|---|
| `AGENTOPS_DEV_AUTH=0` ở mọi pod | G3 | `kubectl get cm agentops-api-config -o jsonpath='{.data.AGENTOPS_DEV_AUTH}'` → `0` | [env-and-secrets-matrix.md](./env-and-secrets-matrix.md) | | Security | |
| Không có dev/demo secret | G3 | `scripts/deploy/preflight.sh --strict` → PASS không match `minioadmin\|demo\|dev-secret` | [secrets-architecture.md](./secrets-architecture.md) | | Security | |
| ExternalSecret cho mọi secret bắt buộc | G3 | `kubectl get externalsecret -n ho-agentops` → tất cả `Ready=True` | [secrets-architecture.md](./secrets-architecture.md) | | Security | |
| Rotation owner gán cho từng secret | G3 | Soát [`env-and-secrets-matrix.md` §Rotation calendar](./env-and-secrets-matrix.md) | [env-and-secrets-matrix.md](./env-and-secrets-matrix.md) | | Security | |
| JWT issuer/audience strict | G3 | `pytest services/tests/test_production_hardening.py -q` → PASS | [secrets-architecture.md](./secrets-architecture.md) | | Technical Architect | |
| CORS allow chỉ `https://$PROD_HOST` | G3 | render-helm output không chứa `agentops.test` ngoài comment | [ingress-and-tls.md §CORS](./ingress-and-tls.md) | | Security | |
| `AGENTOPS_VAULT_KEY` từ Vault transit | G3 | `kubectl get secret agentops-api-secret -o jsonpath='{.data.AGENTOPS_VAULT_KEY}' | base64 -d | wc -c` ≥ 44 bytes | [secrets-architecture.md §Session vault key](./secrets-architecture.md) | | Security | |
| Image pull-secret cấp & gắn vào pod | G3 | `kubectl get sa default -o jsonpath='{.imagePullSecrets}'` | [workload-security.md §Image pull](./workload-security.md) | | DevOps | |
| Container chạy non-root, read-only FS | G3 | `kubectl get deploy -o jsonpath='{.spec.template.spec.securityContext}'` | [workload-security.md](./workload-security.md) | | Security | |
| Image scan + sign verified | G4 | Cosign verify pass cho mỗi image digest | [image-build-and-promotion.md](./image-build-and-promotion.md) | | Release | |
| SBOM lưu trữ + truy xuất được | G4 | SBOM artifact có cho mỗi tag | [image-build-and-promotion.md §SBOM](./image-build-and-promotion.md) | | Release + Security | |

## 4. Dữ liệu, auth, nghiệp vụ

| Mục | Gate | Cách kiểm tra | Linked doc | Pass | Owner | Ký |
|---|---|---|---|---|---|---|
| Schema DB lên đầy đủ (boot-time migrations) | G2/G5 | API/worker rollout không lỗi migration (advisory-lock serialized, §2.5); CI `phase4-postgres-contract` green trên `main` | [runbook §2.5](./production-deployment-runbook.md) | | DBA + App | |
| **Audit retention policy** — ⚠️ **DEFERRED / NOT MET** | G10 | Phase-3b partitioning + retention on append-only tables (audit_events / ai_invocations / agent_invocations / policy_decisions / contributions / handoff_events) is **deferred**; `evidence_refs.retention_class='audit_7y'` is **declared but UNENFORCED** (no retention job). **This is NOT a green.** Owner + window required before go-live, or risk-accept. | [runbook §2.5](./production-deployment-runbook.md), [database-operations.md](./database-operations.md) | ❌ DEFERRED — owner: Compliance, window: 2026-Q3 | Compliance | |
| **5 `policy_decisions` orphans reconciled** (audit-chain FK) | G5 | Orphan rows deleted/repaired so the orphan-guarded audit-chain FK installs (else it skips+logs, leaving the chain un-enforced) | [runbook §2.5](./production-deployment-runbook.md) | | DBA | |
| **RBAC matrix: 17 roles / 28 permissions, fail-safe DENY** | G7 | `VALID_ROLES` (17) + `PERMISSIONS` (28) match code; `require_permission` denies by default; admin-floor honored; login smoke per role family + check `chain`/`roles` in JWT | [runbook §2.8](./production-deployment-runbook.md) | | IAM + Product + Security | |
| Portal live credentials (CQT/BI/E-Invoice) | G7 | UAT user xác nhận login portal pass; nightly portal workflow green ≥ 7 ngày | [network-and-egress.md §Portal allowlist](./network-and-egress.md) | | Business | |
| Evidence PII handling | G10 | Bucket policy + lifecycle + access log enabled | [stateful-infra-bootstrap.md §Object store](./stateful-infra-bootstrap.md) | | Compliance | |
| Browser worker mode = `real` | G6 | Worker logs: `browser_mode=real` | [env-and-secrets-matrix.md](./env-and-secrets-matrix.md) | | DevOps + Product | |

## 5. Observability & vận hành

| Mục | Gate | Cách kiểm tra | Linked doc | Pass | Owner | Ký |
|---|---|---|---|---|---|---|
| Logs có structured keys (run_id/task_id/correlation_id) | G8 | Loki query `{service="ho-agentops-api"} | json | run_id != ""` | [`observability-standard.md`](./observability-standard.md) | | SRE | |
| Trace `agent.invoke` + `agentops.api.request` xuất hiện | G8 | Tempo query by service.name | [`observability-standard.md`](./observability-standard.md) | | SRE | |
| Metrics + alerts | G8 | Mimir alert rules deployed; test fire bằng `amtool` | [`observability-stack.md §Alerts`](./observability-stack.md) | | SRE | |
| Dashboards Grafana | G8 | Dashboards `agentops-api`, `agentops-worker`, `agentops-business` provisioned | [`observability-stack.md`](./observability-stack.md) | | SRE | |
| On-call runbook đã handoff | G10 | On-call team review + ack | [`production-deployment-runbook.md §6 Rollback`](./production-deployment-runbook.md), [`disaster-recovery.md`](./disaster-recovery.md) | | SRE | |
| Capacity baseline (replicas, HPA, PDB) | G1/G8 | Helm values khớp baseline; HPA scale up under load test | [`capacity-and-sizing.md`](./capacity-and-sizing.md) | | SRE | |

## 6. Backup, restore, rollback

| Mục | Gate | Cách kiểm tra | Linked doc | Pass | Owner | Ký |
|---|---|---|---|---|---|---|
| DB backup trước deploy (pg_dump → object store, ref ghi lại) | G9 | `pg_dump` uploaded to `s3://$AGENTOPS_S3_BUCKET/db-backups/…`; key recorded | [`runbook §Bước 8`](./production-deployment-runbook.md) | | DBA | |
| Object store snapshot/versioning | G9 | Bucket versioning enabled + cross-bucket replication off-AZ | [`disaster-recovery.md`](./disaster-recovery.md) | | Storage | |
| Helm rollback dry-run pass | G9 | `scripts/deploy/rollback-prod.sh --dry-run` | [`production-deployment-runbook.md §6`](./production-deployment-runbook.md) | | DevOps | |
| Image previous version pull được | G9 | Promotion record + cosign verify cho version trước | [`image-build-and-promotion.md`](./image-build-and-promotion.md) | | Release | |
| RTO cho pod/node fail (single standalone PG) | G10 | DR drill report: reschedule + PVC reattach time measured (no replica failover) | [`disaster-recovery.md §Drills`](./disaster-recovery.md) ⚠️*stale-CNPG* | | SRE + DBA | |
| RTO cho AZ-down (single-AZ tradeoff) | G10 | DR drill report cho AZ-down scenario (restore-from-backup, not replica promote) | [`disaster-recovery.md §AZ-down`](./disaster-recovery.md) | | SRE + Product | |
| **RPO confirmed = backup interval (NO WAL archive → NO 15-min RPO)** | G10 | RPO = `pg_dump`/snapshot interval, measured + signed off. ⚠️ v2.0's "RPO 15ph via continuous WAL archive" is **fictional** — no WAL archive exists (runbook §2.3) | [`runbook §2.3`](./production-deployment-runbook.md) | | DBA + Product | |

## 7. Quality / CI (release-gate)

> New pillar (v2.1). Gate on the **release SHA / RC tag** — not on an arbitrary green build.

| Mục | Gate | Cách kiểm tra | Linked doc | Pass | Owner | Ký |
|---|---|---|---|---|---|---|
| `conformance-gate` green on release SHA | G4 | CI `conformance-gate` job green on the exact SHA being shipped | [`../devops/cicd-pipeline.md`](./cicd-pipeline.md) | | Release + QA | |
| All mandatory MR gates green | G4 | Every required MR gate (lint, type, unit, contract) green on the release commit | [`../devops/cicd-pipeline.md`](./cicd-pipeline.md) | | QA | |
| `be-checks` pytest **blocking** (no `|| true`) | G4 | `.gitlab-ci.yml` `be-checks` runs `pytest -k "not integration"` as a hard gate — a backend regression in the DB-free subset fails the MR | [`../devops/cicd-pipeline.md`](./cicd-pipeline.md) | | QA | |
| RC tag triggers `e2e-full` + `perf-gate` (blocking); MRs run `e2e-smoke` + unit/conformance gates | G7 | RC/release tag (`v<X>.<Y>.<Z>-rc.<n>` and `v<X>.<Y>.<Z>`) fires the full Playwright matrix + k6 SLO gate; MRs get only the lighter gates (heavy suites do NOT run on MRs) | [`../devops/cicd-pipeline.md`](./cicd-pipeline.md) | | QA | |
| `e2e-full` green on RC tag | G7 | Full E2E suite run on the RC tag (not just `main` nightly) | [`../devops/cicd-pipeline.md`](./cicd-pipeline.md) | | QA | |
| `perf-gate` (k6): **p95 < 500ms, err < 1%** on RC tag | G7 | k6 load test on RC tag meets SLO | [`load-test-runbook.md`](./load-test-runbook.md) | | SRE + QA | |
| **No `test.fixme` on critical paths** | G4 | grep: zero `test.fixme` on approval / RBAC / run-detail / team-creation specs | [`../devops/cicd-pipeline.md`](./cicd-pipeline.md) | | QA | |
| Egress allowlist hygiene | G4 | Allowlist reviewed — no wildcard/stale entries | [network-and-egress.md](./network-and-egress.md) | | Security | |

### 7.1 Reliability-fix verification (v2.1)

| Mục | Gate | Cách kiểm tra | Linked doc | Pass | Owner | Ký |
|---|---|---|---|---|---|---|
| Boot migration serialized by advisory lock `0x41474F50` | G5 | Concurrent api+worker boot → no migration deadlock/double-apply; lock held during DDL | [runbook §2.5](./production-deployment-runbook.md) | | App + DBA | |
| **Probe timeouts ≠ 1s (exit-137 crash-loop fix)** | G1 | `kubectl get deploy agentops-api -o yaml` → liveness `timeoutSeconds:5, failureThreshold:6`, readiness `timeoutSeconds:3` (api + worker) | [runbook §1](./production-deployment-runbook.md) | | DevOps + SRE | |
| **Pure-ASGI `_TraceMiddleware`** (SSE + /health stay alive) | G6 | Middleware is pure-ASGI, NOT `BaseHTTPMiddleware`; SSE streams + `/health` respond under concurrent SSE load | [runbook §2.4](./production-deployment-runbook.md) | | App | |
| Connection-pool budget safe | G5 | `(api+worker pods)×AGENTOPS_DB_POOL_MAX_SIZE` < Postgres `max_connections` (live=100) | [runbook §2.5](./production-deployment-runbook.md) | | DBA | |
| Browser-worker callback wiring (Gaps #9/#10) | G6 | `BROWSER_WORKER_INTERNAL_TOKEN` shared api↔worker; API base resolves to in-cluster API; live-fetch callback succeeds (not 401, not localhost) | [runbook §2.7](./production-deployment-runbook.md) | | Security + DevOps | |

## 8. Multi-tenant isolation (sign-off)

> Tenant = JWT `chain` claim via `tenant_of(p)`, server-authoritative. Registry + FE selector are NOT the boundary (runbook §2.8).

| Mục | Gate | Cách kiểm tra | Linked doc | Pass | Owner | Ký |
|---|---|---|---|---|---|---|
| Cross-tenant read returns empty (runs / contributions / audit / inbox) | G7 | Tenant-A principal reading B's `/runs`, contributions, audit, `/inbox` → empty/403 | [runbook §2.8](./production-deployment-runbook.md) | | Security + App | |
| **🔴 OPEN — SSE/approvals NOT tenant-gated** | G7 | Security board: `/runs/{id}/events`, `/runs/stream`, `/approvals/stream` gate on **role only, NOT tenant** → cross-tenant event leak. **GO-LIVE BLOCKER** until each filters by `tenant_of(p)`. (`/inbox` IS tenant-gated.) | [runbook §2.8 + Gap #12](./production-deployment-runbook.md) | ❌ OPEN — owner: Security, blocker | Security + App | |

## 9. Compliance & sign-off cuối

| Vai trò | Điều kiện ký | Người ký | Thời điểm |
|---|---|---|---|
| DevOps Lead | G0–G6 pass + tất cả Linked doc references đã verify | | |
| Security Lead / IAM | G2–G3 pass + secrets architecture review + **SSE/approvals tenant-leak (Gap #12) closed** + RBAC 17/28 verified | | |
| DBA / Storage | DB backup (pg_dump/snapshot), restore drill ≤ 90 ngày, **single-PG SPOF risk-accept OR CNPG gate**, RPO=interval signed | | |
| SRE Lead | Observability G8 pass + alert/dashboard/runbook handoff + **perf-gate p95<500ms on RC** | | |
| Product Owner | Business smoke G7 + UAT account list signed | | |
| Compliance / Audit | PII handling pass; **audit-retention DEFERRED accepted with owner+window (§4)** | | |
| QA Lead | §7 Quality/CI pillar green on release SHA/RC tag | | |
| Technical Architect | Review cuối, gaps được chấp nhận hoặc patched, decision log up to date | | |

## Linked doc verification (v2.1 — re-verified 2026-06-07)

Mục tiêu: mọi cột "Linked doc" phải trỏ tới file thật. Line counts re-measured 2026-06-07.

| File | Tồn tại | Lines | Reconciliation status |
|---|---|---|---|
| [`production-deployment-runbook.md`](./production-deployment-runbook.md) | ✓ | 707 | **v2.1 reconciled** (DB/SSE/migration/browser/Temporal/RBAC) |
| [`healthcheck-and-smoke-tests.md`](./healthcheck-and-smoke-tests.md) | ✓ | 288 | unchanged |
| [`env-and-secrets-matrix.md`](./env-and-secrets-matrix.md) | ✓ | 232 | unchanged |
| [`secrets-architecture.md`](./secrets-architecture.md) | ✓ | 501 | unchanged |
| [`ingress-and-tls.md`](./ingress-and-tls.md) | ✓ | 649 | unchanged |
| [`network-and-egress.md`](./network-and-egress.md) | ✓ | 736 | unchanged |
| [`workload-security.md`](./workload-security.md) | ✓ | 582 | unchanged |
| [`database-operations.md`](./database-operations.md) | ✓ | 1072 | ⚠️ **STALE — still describes fictional CNPG topology; reconcile next (see banner added at top)** |
| [`disaster-recovery.md`](./disaster-recovery.md) | ✓ | 925 | ⚠️ **STALE — CNPG/WAL/RPO-15m assumptions; reconcile next** |
| [`stateful-infra-bootstrap.md`](./stateful-infra-bootstrap.md) | ✓ | 1016 | ⚠️ **partially stale — CNPG bootstrap; reconcile next** |
| [`load-test-runbook.md`](./load-test-runbook.md) | ✓ | 459 | perf SLO source for §7 Quality/CI |
| [`../devops/capacity-and-sizing.md`](./capacity-and-sizing.md) | ✓ | 541 lines, P4 |
| [`../devops/observability-standard.md`](./observability-standard.md) | ✓ | 355 lines, P2 rewrite |
| [`../devops/observability-stack.md`](./observability-stack.md) | ✓ | 1174 lines, P5 |
| [`../devops/image-build-and-promotion.md`](./image-build-and-promotion.md) | ✓ | 702 lines, P5 |
| [`../devops/cicd-pipeline.md`](./cicd-pipeline.md) | ✓ | 886 lines, P5 |
| [`../devops/release-and-versioning.md`](./release-and-versioning.md) | ✓ | 642 lines, P5 |
| [`../devops/README.md`](./README.md) | ✓ | 129 lines, P1 hub |
| [`./README.md`](./README.md) | ✓ | 116 lines, P1 hub |

**P6 cross-link script** verified 398 relative markdown links across 20 docs — 0 broken.

## Cross-references

- [Deployment hub](./README.md) — đầu vào cho mọi reviewer.
- [`production-deployment-runbook.md`](./production-deployment-runbook.md) — gates G0–G10 (sẽ rewrite ở P2).
- [Plan deep refresh](../plans/devops-deployment-docs-deep-refresh-plan.html) — context 24 gaps.

---

> Checklist là điều kiện cần. Pass 100% checklist không đảm bảo go-live an toàn — phải kết hợp với DR drill (G10), staged rollout (canary nếu có), và go/no-go meeting với Technical Architect.


---

## 10. Wave 1–3 self-host release (KB chatbot · LLM tự host · guardrails · cache · entity layer · 25k-scale)

> **Added 2026-10-12 (append-only).** Các hạng mục go-live cho wave 1–3 (DELTA chính xác cần áp lên hệ thống đang chạy, env.ci keys, thứ tự deploy, cổng nghiệm thu, scale ngang API, rủi ro/nợ) được gom trong một guide riêng — verify trực tiếp trên repo:
>
> 👉 [`release-wave1-3-selfhost-guide.html`](./release-wave1-3-selfhost-guide.html)

| Mục | Gate | Cách kiểm tra | Linked doc | Pass | Owner | Ký |
|---|---|---|---|---|---|---|
| **vLLM self-host endpoint sống (composer+guard) HOẶC Anthropic risk-accept** | G2 | `curl .../health` → 200 trên cả 2 release vLLM; `/v1/models` đúng id. ⚠️ Chưa có GPU (TD-0306) ⇒ CI/prod chạy Anthropic — trái mục tiêu ADR-0057, cần risk-accept | [guide §2, §4 bước 4](./release-wave1-3-selfhost-guide.html) | | DevOps + GPU | |
| **env.ci LLM tiers set api+worker cùng lúc (TD-0307)** | G5 | `kubectl exec deploy/agentops-{api,worker} -- sh -c 'echo $LLM_BASE_URL_STANDARD'` trỏ vLLM; verify ConfigMap + direct-env + pod env | [guide §3.1](./release-wave1-3-selfhost-guide.html) | | DevOps | |
| **Migrations wave 1–3 on-boot (guard_tables + kb_entity_layer)** | G5 | boot api+worker đồng thời không deadlock (advisory lock `0x41474F50`); bảng guard/entity tồn tại | [guide §4 bước 7](./release-wave1-3-selfhost-guide.html) | | App + DBA | |
| **Backfill `fact_normalize --apply`** | G5 | dry-run rồi apply từ pod api; idempotent (giữ junk history, không auto-resolve kb_conflict) | [guide §4 bước 8](./release-wave1-3-selfhost-guide.html) | | App | |
| **RBAC `guard.admin` seeded (admin-floor)** | G7 | `PERMISSIONS['guard.admin']` hiện diện; `platform.admin` floor không gỡ được | [guide §4 bước 10](./release-wave1-3-selfhost-guide.html) | | IAM + Security | |
| **Keycloak `departments` mapper trong realm thật** | G7 | JWT user có claim `departments` (list); Inside IdP broker import mã phòng ban SSO | [guide §4 bước 9](./release-wave1-3-selfhost-guide.html) | | IAM | |
| **Data tier HA (reader + Redis HA) — prod equivalents** | G2 | reader endpoint (CNPG/RDS replica) + Redis HA (ElastiCache/Sentinel) sống; local charts chỉ kind | [guide §4 bước 3](./release-wave1-3-selfhost-guide.html) | | DBA + Platform | |
| **Scale ngang API: điều kiện §6 đạt trước khi >1 replica** | G5 | Redis HA sống + `AGENTOPS_SSE_BUS_MODE=redis` + TD-0320 fix deploy + TD-0315 commit; HPA sở hữu count | [guide §6](./release-wave1-3-selfhost-guide.html) | | SRE + App | |
| **Observability SLO stack (api/worker/vLLM)** | G8 | ServiceMonitor/PodMonitor discovered; recording rules + burn-rate alerts loaded | [guide §4 bước 5](./release-wave1-3-selfhost-guide.html) | | SRE | |
| **Cổng nghiệm thu: golden vLLM + guard R-7 + load SLO + casan** | G7 | golden ≥ ADR ±1đ/0 leak/100% citation (A ký); guard bake-off R-7 exit 0; k6 SLO; `casan-assess --floor 3.5` | [guide §5](./release-wave1-3-selfhost-guide.html) | | QA + SRE + A | |

> **Action items tài liệu (không sửa trong guide):** cập nhật `production-deployment-runbook.md` v2.1 §1/§2.4 (bỏ pin "API 1 replica" — SSE nay Redis-backed) và rà §7.1 của checklist này. render-helm.sh **không** pin 1 replica (đã verify: mặc định `API_REPLICAS=2`, HPA sở hữu count) — xem guide §6.

---

## 11. IAM — danh tính & quyền truy cập v3 (realm dùng chung)

> **Added 2026-10-22 (append-only).** Spec [`v3-identity-access-layer.html`](../specs/v3-identity-access-layer.html). Các bước IT chi tiết + cách đọc output: [`identity-access-runbook.md`](./identity-access-runbook.md). Thay mục "gán client role `agentos-api` bằng tay" (K-3) của CI vòng 4. Áp cho mọi môi trường dùng realm công ty (`ain-dev`, UAT, `ain-prod`).

| Mục | Gate | Cách kiểm tra | Linked doc | Pass | Owner | Ký |
|---|---|---|---|---|---|---|
| **Realm v3 = desired state (provisioner)** | G2 | `provision_ain_realm.py --realm <realm> --web-origin <portal> --plan` → diff gửi M/B → `--apply` (kết thúc `verify OK`) → `--plan` lại: **toàn `= ok`** | [runbook IA-1](./identity-access-runbook.md) | | IAM | |
| **`agentos-bff`: Direct access grants ON, post-logout `<origin>/login`, fullScopeAllowed ON, mapper groups/identity_provider/audience/departments** | G2 | `--plan` báo `= ok` cho client + 4 mapper (không xem checklist tay cũ "DAG OFF") | [runbook IA-1](./identity-access-runbook.md) | | IAM | |
| **Secret `agentos-bff` khớp `AGENTOS_BFF_OIDC_CLIENT_SECRET`** | G5 | Nếu provisioner **tạo mới** client ⇒ đưa secret mới vào Vault/Secret bff, restart; đăng nhập không lỗi `invalid_client` | [runbook IA-1](./identity-access-runbook.md) | | IAM + DevOps | |
| **Chuyển role v2 → v3 MỘT LẦN (OQ-2)** | G5 | `migrate_client_roles_v2_to_v3.py --dry-run` → B duyệt UNKNOWN + WARNING (`platform.admin` qua group) → `--apply` → dry-run lại `to_assign=0`. Exit 2 = UNKNOWN, 3 = thiếu role trên `agentos-api` | [runbook IA-2](./identity-access-runbook.md) | | IAM + B | |
| **Quyền nền `tenant.member`** | G7 | User mới (1 group `/chains/*`, 0 role) đăng nhập ⇒ `/bff/api/auth/me` có `tenant.member` + `kb.read`; chat KB được; `/kb-admin` hiện khung "Chưa có quyền". 0 hoặc ≥2 group ⇒ "chưa gán đơn vị" | [runbook IA-4](./identity-access-runbook.md) | | IAM + Product | |
| **`platform.admin` chỉ gán theo từng người (OQ-4)** | G7 | Không group nào cấp `platform.admin` trên `agentos-api`; mỗi người có role này được B duyệt | [runbook IA-2](./identity-access-runbook.md) | | IAM + Security | |
| **SSO smoke chỉ đọc** | G7 | `scripts/sso-smoke.sh <portal>` exit 0 cho mọi IdP (hop `bff-start` → `keycloak-auth` → `broker` → `idp-login`) | [runbook IA-4a](./identity-access-runbook.md) | | DevOps + IAM | |
| **Đổi người dùng sau logout** | G7 | Đăng nhập A → đăng xuất → SSO/mật khẩu bằng B ⇒ Portal là B. IdP công ty bắt gõ lại mật khẩu mỗi lần ⇒ tắt "Pass prompt" | [runbook IA-3](./identity-access-runbook.md) | | IAM + QA | |
| **Kiểm bằng tài khoản test, không service account (OQ-3)** | G7 | Xác minh dùng tài khoản test của môi trường (credential ngoài repo); không có SA chỉ đọc cho agent | [runbook IA-4](./identity-access-runbook.md) | | B | |
