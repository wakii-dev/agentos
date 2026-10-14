# Disaster Recovery Runbook — HO AgentOps

> **Owner:** SRE Lead + Technical Architect + Product Owner
> **Audience:** SRE on-call, DevOps engineers, DBA, Product Owner (sign-off RTO/RPO tradeoff)
> **Pre-requisites:** Đã đọc [Deployment hub](./README.md), có production Kubernetes context, Helm 3, kubectl, `kubectl-cnpg` plugin, Vault CLI, Ceph S3 credentials
> **Version:** 1.0
> **Last reviewed:** 2026-05-20
> **Next review:** 2026-08-20
> **Companion docs:** [`database-operations.md`](./database-operations.md), [`stateful-infra-bootstrap.md`](./stateful-infra-bootstrap.md), [`production-deployment-runbook.md`](./production-deployment-runbook.md)

---

## §1 Mục đích

Tài liệu này định nghĩa:

1. **RPO / RTO commitment** cho từng loại sự cố.
2. **10 failure scenarios** cụ thể với detection → response → recovery → post-incident.
3. **AZ-down recovery procedure** chi tiết (worst-case single-AZ).
4. **Restore drill schedule** hàng quý.
5. **Communications tree** và escalation path.
6. **Business continuity tradeoff** khi chọn single-AZ.

Dùng tài liệu này khi: hệ thống gặp sự cố ngoài khả năng tự phục hồi (pod restart, HPA scale), hoặc khi cần restore data từ backup.

---

## §2 RPO / RTO Commitment

### 2.1 Bảng cam kết

| Metric | Target | Áp dụng cho | Cách đạt được |
|--------|--------|-------------|---------------|
| **RPO 15 phút** | ≤ 15 phút data loss | Postgres data (WAL archive), audit_events, S3 artifacts | CNPG WAL archive → Ceph S3 off-AZ (D5); S3 versioning + cross-bucket replication (D7) |
| **RTO 1 giờ** | ≤ 60 phút downtime | Pod fail, node fail, single workload deploy regression | Helm rollback (`scripts/deploy/rollback-prod.sh`), pod restart, HPA auto-scale |
| **RTO 2–4 giờ** | 2–4 giờ downtime | AZ-level outage (toàn bộ cluster mất) | Cluster rebuild hoặc đợi AZ recover; restore Postgres từ off-AZ backup; restart application |
| **RTO N/A** | Không xác định trước | Logical corruption (data sai do application bug) | PITR đến timestamp ngay trước bug; re-process workflow events. Thời gian phụ thuộc scope corruption |

### 2.2 Single-AZ tradeoff (Design Decision D9)

> ⚠️ **ACCEPTED RISK — Product Owner sign-off required**
>
> Hệ thống deploy trên **single Availability Zone** tại FPT Smart Cloud. Khi AZ down:
> - **Toàn bộ hệ thống mất** (cluster, Postgres, Ceph local, Vault).
> - RTO 1h **KHÔNG áp dụng** — RTO thực tế là **2–4 giờ**.
> - Recovery phụ thuộc off-AZ backup (Ceph S3 cross-bucket replication).
>
> Đây là **design choice có chấp nhận** từ Product Owner để tối ưu chi phí. Xem §8 Business Continuity cho mitigation plan.

---

## §3 Failure Scenarios & Procedures

Mỗi scenario có 4 phần: **Detection** → **Immediate Response** → **Recovery Steps** → **Post-incident**.

---

### 3.1 Pod / Node Fail

| | Chi tiết |
|---|---|
| **Severity** | P1 |
| **RTO** | 5–15 phút |
| **Detection** | Alert: `KubePodCrashLooping`, `KubeNodeNotReady`, `KubeDeploymentReplicasMismatch`. Grafana dashboard pod status. |
| **Impact** | Một hoặc nhiều pod không phục vụ request. HPA có thể tự scale nếu node còn capacity. |

**Immediate Response:**

1. Kiểm tra pod status:
   ```bash
   kubectl get pods -n ho-agentops -o wide
   kubectl describe pod <pod-name> -n ho-agentops
   ```
2. Nếu pod CrashLoopBackOff do config/secret sai → fix config, restart:
   ```bash
   kubectl delete pod <pod-name> -n ho-agentops
   ```
3. Nếu node NotReady → kiểm tra node, drain nếu cần:
   ```bash
   kubectl get nodes
   kubectl drain <node-name> --ignore-daemonsets --delete-emptydir-data
   ```

**Recovery Steps:**

1. Nếu pod không tự recover sau 5 phút → Helm rollback:
   ```bash
   scripts/deploy/rollback-prod.sh
   ```
2. Verify rollback:
   ```bash
   scripts/deploy/smoke-prod.sh
   ```

**Post-incident:**
- Ghi incident report: root cause (OOM? liveness fail? node hardware?).
- Update alert threshold nếu cần.
- Review HPA min replicas.

---

### 3.2 Deploy Regression (G6/G7 fail sau deploy)

| | Chi tiết |
|---|---|
| **Severity** | P1 |
| **RTO** | ~10 phút |
| **Detection** | Smoke test G6/G7 fail ngay sau deploy. Alert `TargetDown` hoặc HTTP 5xx spike. |
| **Impact** | Version mới deploy có bug, user bị ảnh hưởng. |

**Immediate Response:**

1. **Rollback ngay** — không debug trên production:
   ```bash
   scripts/deploy/rollback-prod.sh
   ```
   Script sẽ rollback cả 3 releases: `agentops-api`, `agentops-worker`, `agentops-ui` về revision trước.

2. Nếu cần rollback về revision cụ thể:
   ```bash
   scripts/deploy/rollback-prod.sh --revision-api 5 --revision-worker 3 --revision-ui 4
   ```

**Recovery Steps:**

1. Verify rollback thành công:
   ```bash
   scripts/deploy/smoke-prod.sh
   ```
2. Kiểm tra Helm history:
   ```bash
   helm history agentops-api -n ho-agentops --max 5
   ```

**Post-incident:**
- Root cause analysis trên staging (reproduce bug).
- Fix → re-deploy qua pipeline bình thường.
- Update test coverage cho regression case.

---

### 3.3 Postgres Replica Lag / Fail

| | Chi tiết |
|---|---|
| **Severity** | P1 (replica fail) / P0 (primary fail) |
| **RTO** | 1–5 phút (automatic failover) |
| **Detection** | Alert: `CNPGClusterHAWarning`, `CNPGClusterReplicaLag > 30s`. CNPG operator logs. |
| **Impact** | Read replica mất → read traffic dồn về primary. Primary mất → automatic failover. |

**Immediate Response:**

1. Kiểm tra cluster status:
   ```bash
   kubectl cnpg status agentops-pg -n ho-agentops-infra
   ```
2. Nếu replica lag cao nhưng primary OK → monitor, CNPG tự catch up.
3. Nếu primary down → CNPG operator **tự động promote replica** thành primary mới.

**Recovery Steps (primary fail):**

1. Verify automatic failover đã xảy ra:
   ```bash
   kubectl cnpg status agentops-pg -n ho-agentops-infra
   # Expect: new primary elected, old primary marked as failed
   ```
2. Kiểm tra application reconnect (connection pool tự retry):
   ```bash
   kubectl logs -n ho-agentops deployment/agentops-api --tail=50 | grep -i "database\|connection"
   ```
3. Nếu old primary node recover → CNPG tự rejoin as replica.
4. Nếu old primary không recover → xóa PVC, CNPG tạo replica mới từ backup:
   ```bash
   kubectl delete pvc <old-primary-pvc> -n ho-agentops-infra
   ```

**Post-incident:**
- Verify WAL archive không bị gap.
- Kiểm tra RPO: data loss = 0 nếu synchronous replication, ≤ WAL archive interval nếu async.
- Review CNPG cluster spec (syncReplicas setting).

---

### 3.4 Postgres Logical Corruption (data sai do application bug)

| | Chi tiết |
|---|---|
| **Severity** | P0 |
| **RTO** | N/A — phụ thuộc scope corruption |
| **Detection** | User report data sai, audit log bất thường, reconciliation mismatch. Không có alert tự động cho logical corruption. |
| **Impact** | Data trong DB không chính xác. Có thể ảnh hưởng business decisions, báo cáo tài chính. |

**Immediate Response:**

1. **STOP** — không deploy, không restart, không xóa gì.
2. Xác định timestamp corruption bắt đầu (từ audit_events, application logs).
3. Thông báo stakeholders: data integrity issue, đang investigate.

**Recovery Steps (PITR — Point-in-Time Recovery):**

1. Xác định target timestamp (ngay TRƯỚC khi bug chạy):
   ```bash
   # Tìm timestamp từ audit_events
   kubectl exec -n ho-agentops-infra agentops-pg-1 -- psql -c \
     "SELECT created_at FROM audit_events WHERE action='<suspicious_action>' ORDER BY created_at LIMIT 5;"
   ```

2. Tạo PITR cluster mới (KHÔNG overwrite cluster hiện tại):
   ```bash
   kubectl apply -f - <<EOF
   apiVersion: postgresql.cnpg.io/v1
   kind: Cluster
   metadata:
     name: agentops-pg-pitr
     namespace: ho-agentops-infra
   spec:
     instances: 1
     bootstrap:
       recovery:
         source: agentops-pg
         recoveryTarget:
           targetTime: "2026-05-20T10:00:00Z"  # ← thay bằng timestamp thực
     externalClusters:
       - name: agentops-pg
         barmanObjectStore:
           destinationPath: "s3://agentops-backup-offaz/postgres/"
           s3Credentials:
             accessKeyId:
               name: ceph-s3-backup-creds
               key: ACCESS_KEY_ID
             secretAccessKey:
               name: ceph-s3-backup-creds
               key: SECRET_ACCESS_KEY
   EOF
   ```

3. Verify data trên PITR cluster:
   ```bash
   kubectl exec -n ho-agentops-infra agentops-pg-pitr-1 -- psql -c \
     "SELECT count(*) FROM <affected_table> WHERE <condition>;"
   ```

4. Nếu data PITR đúng → export affected tables → import vào cluster chính:
   ```bash
   # Export từ PITR
   kubectl exec -n ho-agentops-infra agentops-pg-pitr-1 -- pg_dump -t <table> > /tmp/table_restore.sql
   # Import vào primary
   kubectl exec -i -n ho-agentops-infra agentops-pg-1 -- psql < /tmp/table_restore.sql
   ```

5. Nếu corruption quá rộng → switchover toàn bộ sang PITR cluster:
   - Update application connection string.
   - Re-process workflow events từ timestamp PITR đến hiện tại.

6. Cleanup PITR cluster sau khi xong:
   ```bash
   kubectl delete cluster agentops-pg-pitr -n ho-agentops-infra
   ```

**Post-incident:**
- Root cause: bug nào gây corruption, fix bug trước khi re-enable feature.
- Data reconciliation report: rows affected, rows restored.
- Review: cần thêm data validation layer không?

---

### 3.5 Ceph S3 Outage

| | Chi tiết |
|---|---|
| **Severity** | P1 |
| **RTO** | Phụ thuộc FPT Smart Cloud — thường 30ph–2h |
| **Detection** | Alert: `S3UploadFailureRate > 5%`, application logs `ConnectionError` khi upload. Smoke test static asset fail. |
| **Impact** | Upload evidence/artifact fail. Existing files vẫn serve được nếu CDN cache còn. WAL archive có thể bị block → RPO risk. |

**Immediate Response:**

1. Confirm S3 outage (không phải app bug):
   ```bash
   # Test từ trong cluster
   kubectl exec -n ho-agentops deployment/agentops-api -- \
     python -c "import boto3; s3=boto3.client('s3', endpoint_url='<CEPH_ENDPOINT>'); print(s3.list_buckets())"
   ```
2. Kiểm tra CNPG WAL archive status:
   ```bash
   kubectl cnpg status agentops-pg -n ho-agentops-infra
   # Check: Last archived WAL, archive lag
   ```

**Recovery Steps:**

1. Application có retry logic cho upload — monitor retry success rate.
2. Nếu S3 down > 15 phút → **RPO at risk** (WAL archive blocked):
   - Thông báo DBA + SRE Lead.
   - KHÔNG restart Postgres (WAL vẫn accumulate trên local disk).
   - Monitor disk usage trên Postgres PVC.
3. Liên hệ FPT Smart Cloud support team qua hotline/ticket.
4. Khi S3 recover → verify WAL archive catch up:
   ```bash
   kubectl cnpg status agentops-pg -n ho-agentops-infra
   # Verify: archive lag giảm về < 15ph
   ```
5. Verify static asset serving:
   ```bash
   curl -I https://<domain>/static/test-asset.png
   ```

**Post-incident:**
- Confirm WAL archive gap = 0 (no data loss).
- Review: cần local WAL buffer lớn hơn không?
- Comms với FPT Smart Cloud: SLA review.

---

### 3.6 Vault Outage

| | Chi tiết |
|---|---|
| **Severity** | P2 (nếu pod không restart) / P0 (nếu pod cần restart) |
| **RTO** | 0 (nếu pod stable) / phụ thuộc Vault recovery |
| **Detection** | Alert: `VaultSealed`, `VaultDown`. ESO logs: `failed to get secret from provider`. |
| **Impact** | ESO mất kết nối → **K8s Secret vẫn sống** (last sync value). Pod đang chạy KHÔNG bị ảnh hưởng. Pod mới hoặc restart SẼ fail nếu cần mount secret mới. |

**Immediate Response:**

1. **KHÔNG restart pod** — secret hiện tại vẫn valid trong K8s Secret objects.
2. Kiểm tra Vault status:
   ```bash
   kubectl exec -n vault vault-0 -- vault status
   ```
3. Nếu Vault sealed → unseal:
   ```bash
   kubectl exec -n vault vault-0 -- vault operator unseal <key-1>
   kubectl exec -n vault vault-0 -- vault operator unseal <key-2>
   kubectl exec -n vault vault-0 -- vault operator unseal <key-3>
   ```
4. Nếu Vault pod down → check Raft cluster:
   ```bash
   kubectl get pods -n vault
   kubectl exec -n vault vault-0 -- vault operator raft list-peers
   ```

**Recovery Steps:**

1. Nếu Vault cluster mất quorum (2/3 node down):
   - Restore từ Raft snapshot (xem §4 step 5).
2. Nếu Vault recover → verify ESO sync:
   ```bash
   kubectl get externalsecrets -n ho-agentops
   # Expect: all status = SecretSynced
   ```
3. Nếu pod cần restart trong lúc Vault down:
   - **Kiểm tra Vault status TRƯỚC** khi cho phép restart.
   - Nếu Vault vẫn down → pod sẽ fail mount secret → block restart.

**Post-incident:**
- Review Vault HA: đủ 3 node? Anti-affinity rule?
- Verify unseal keys backup location.
- Test ESO reconnect behavior.

---

### 3.7 Keycloak Outage

| | Chi tiết |
|---|---|
| **Severity** | P1 |
| **RTO** | 15–60 phút |
| **Detection** | Alert: `KeycloakDown`. Application `/healthz` vẫn OK nhưng **login fail**. User report "không đăng nhập được". |
| **Impact** | User mới không login được. User đã có session (JWT chưa expire) vẫn dùng bình thường. API calls với valid token vẫn hoạt động. |

**Immediate Response:**

1. Confirm Keycloak down:
   ```bash
   kubectl get pods -n ho-agentops-infra -l app=keycloak
   curl -s https://<keycloak-domain>/realms/agentops/.well-known/openid-configuration | head -5
   ```
2. Thông báo user: "Hệ thống đang hoạt động, tạm thời không login mới được. User đã login vẫn dùng bình thường."

**Recovery Steps:**

1. Restart Keycloak pod:
   ```bash
   kubectl rollout restart deployment/keycloak -n ho-agentops-infra
   kubectl rollout status deployment/keycloak -n ho-agentops-infra --timeout=5m
   ```
2. Nếu Keycloak DB corrupt → restore từ backup (Keycloak dùng chung Postgres cluster hoặc riêng — check deployment).
3. **Emergency access** (nếu Keycloak down kéo dài > 30ph):
   - Sử dụng standby admin token (pre-generated, stored in Vault path `secret/emergency/admin-token`).
   - Emergency role bypass cho critical operations — **mọi action phải ghi audit log**.
   ```bash
   # Get emergency token từ Vault
   vault kv get secret/emergency/admin-token
   ```
   > ⚠️ Emergency token bypass Keycloak auth. Chỉ dùng khi Keycloak down > 30ph VÀ có business-critical operation cần thực hiện. Mọi usage phải report trong post-incident.

**Post-incident:**
- Review Keycloak HA: replicas, DB connection pool.
- Audit tất cả emergency token usage.
- Rotate emergency token sau khi dùng.

---

### 3.8 Cloudflare Outage / DDoS

| | Chi tiết |
|---|---|
| **Severity** | P1 (CF outage) / P0 (active DDoS) |
| **RTO** | 15–60 phút |
| **Detection** | Alert: external uptime monitor (Pingdom/UptimeRobot) fail nhưng origin healthy. Cloudflare status page incident. Spike traffic bất thường. |
| **Impact** | User không truy cập được qua domain. Origin server vẫn healthy. |

**Immediate Response (Cloudflare outage):**

1. Confirm CF outage vs origin issue:
   ```bash
   # Direct to origin (bypass CF)
   curl -H "Host: <domain>" https://<origin-ip>/healthz
   ```
2. Nếu origin OK + CF down → chờ CF recover (thường < 30ph).

**Immediate Response (DDoS):**

1. Enable Cloudflare "Under Attack Mode":
   - Cloudflare Dashboard → Security → Under Attack Mode → ON.
2. Nếu CF không chặn được → tạm thời tăng WAF rules.

**Recovery Steps (CF outage kéo dài > 30ph):**

1. **Origin direct access cho admin** (security tradeoff):
   ```bash
   # Chỉ cho admin IPs — update /etc/hosts hoặc internal DNS
   <origin-ip>  admin.<domain>
   ```
   > ⚠️ **Security tradeoff**: bypass CF = mất DDoS protection + WAF. Chỉ cho admin IPs, KHÔNG public.

2. Nếu cần public access mà CF down:
   - Disable IP allowlist tạm thời trên origin (cho phép direct access).
   - Update DNS record TTL thấp, point trực tiếp origin.
   - **Chấp nhận risk**: không có DDoS protection trong thời gian này.

3. Khi CF recover:
   - Revert DNS về CF proxy.
   - Re-enable IP allowlist.
   - Verify CF caching hoạt động.

**Recovery Steps (DDoS):**

1. Cloudflare "Under Attack Mode" + challenge page.
2. Nếu DDoS bypass CF:
   - Rate limit tại origin (nginx/ingress level).
   - Block source IPs tại firewall level.
   - Liên hệ Cloudflare Enterprise support (nếu có plan).
3. "Pause Cloudflare" option (last resort): route traffic direct, apply origin-level protection.

**Post-incident:**
- DDoS: analyze attack pattern, update WAF rules.
- CF outage: review SLA, consider backup CDN.
- Document direct-access procedure cho team.

---

### 3.9 AZ-Level Outage (P0 — Worst Case)

| | Chi tiết |
|---|---|
| **Severity** | P0 |
| **RTO** | 2–4 giờ |
| **Detection** | Tất cả monitoring mất signal. FPT Smart Cloud status page báo AZ outage. Không SSH/kubectl được vào cluster. |
| **Impact** | **TOÀN BỘ HỆ THỐNG MẤT** — single-AZ deployment (D9). Không có service nào hoạt động. |

**Immediate Response:**

1. Confirm AZ outage (không phải network issue phía mình):
   - Check FPT Smart Cloud status page.
   - Liên hệ FPT Smart Cloud support hotline.
   - Thử access từ nhiều network khác nhau.
2. **Communicate stakeholders ngay** (xem §7 Communications Tree):
   - "AZ outage confirmed. Estimated RTO: 2–4 giờ. Toàn bộ hệ thống down."
3. Quyết định recovery path:
   - **(a)** Đợi AZ recover (nếu FPT Smart Cloud estimate < 2h).
   - **(b)** Failover sang AZ khác nếu có standby (Future — chưa available).
   - **(c)** Rebuild cluster từ scratch trong AZ khác.

**Recovery Steps:** → Xem chi tiết **§4 AZ-Down Recovery Procedure**.

**Post-incident:**
- Full post-mortem với FPT Smart Cloud.
- Review: cần multi-AZ không? Cost-benefit analysis.
- Update RTO actual vs target.

---

### 3.10 Total Cluster Lost

| | Chi tiết |
|---|---|
| **Severity** | P0 |
| **RTO** | 4–8 giờ (rebuild from scratch) |
| **Detection** | Cluster không respond, etcd corrupt, hoặc accidental deletion. Khác AZ outage: infra provider OK nhưng cluster riêng mất. |
| **Impact** | Tương tự AZ outage nhưng infra provider vẫn available → có thể rebuild ngay. |

**Immediate Response:**

1. Confirm cluster state:
   ```bash
   kubectl cluster-info
   # Nếu timeout/refused → cluster lost
   ```
2. Communicate stakeholders (RTO estimate 4–8h).

**Recovery Steps:**

1. **Rebuild cluster từ Infrastructure-as-Code:**
   ```bash
   # Terraform provision new K8s cluster
   cd infra/terraform
   terraform apply -var="cluster_name=agentops-prod-rebuild"
   ```

2. **Restore Postgres từ off-AZ backup:**
   ```bash
   # Apply CNPG cluster with recovery bootstrap
   kubectl apply -f infra/k8s/cnpg-restore-from-offaz.yaml
   kubectl cnpg status agentops-pg -n ho-agentops-infra --watch
   ```

3. **Restore S3 evidence từ cross-bucket replica:**
   - Cross-bucket replication (D7) đảm bảo data tồn tại ở bucket off-AZ.
   - Update application config point to replica bucket (hoặc sync ngược về bucket mới).

4. **Restore Vault:**
   - Deploy Vault cluster mới.
   - Restore từ Raft snapshot (stored off-AZ).
   - Unseal + verify policies.

5. **Redeploy application:**
   ```bash
   cd scripts/deploy
   ./render-helm.sh production
   ./deploy-prod.sh
   ```

6. **Update DNS:**
   - Cloudflare DNS → new origin IP.

7. **Verify:**
   ```bash
   scripts/deploy/smoke-prod.sh
   ```

**Post-incident:**
- Root cause: tại sao cluster mất? (etcd corruption, human error, provider issue).
- Review IaC: có đủ để rebuild không? Gap nào?
- Verify backup integrity: data loss assessment.

---

## §4 AZ-Down Recovery Procedure (Chi tiết)

> Procedure này áp dụng khi AZ hosting cluster bị outage hoàn toàn và quyết định rebuild (path c trong §3.9).

### Prerequisites

- Access vào FPT Smart Cloud alternate AZ (hoặc AZ gốc đã recover).
- Off-AZ backup accessible: Ceph S3 cross-bucket replica, Vault Raft snapshot.
- IaC repository available (Git).
- Cloudflare account access.

### Step-by-step

| Step | Action | Command / Detail | Verify |
|------|--------|-----------------|--------|
| 1 | **Confirm AZ outage** | Check FPT Smart Cloud status page + support hotline | AZ status = "Outage" hoặc "Degraded" |
| 2 | **Communicate stakeholders** | Gửi thông báo qua FPT Chat + email (template §7). RTO estimate: 2–4h. | Stakeholders acknowledged |
| 3 | **Provision new K8s cluster** | Terraform apply hoặc FPT Smart Cloud console tạo cluster mới trong AZ available | `kubectl cluster-info` success |
| 4 | **Restore CNPG Postgres** | Apply CNPG cluster manifest với `bootstrap.recovery` từ off-AZ S3 backup | Schema + data sample verified |
| 5 | **Restore Vault** | Deploy Vault 3-node Raft cluster → restore snapshot → unseal → verify policies | `vault status` = unsealed, `vault policy list` correct |
| 6 | **Re-create namespaces + ESO** | Apply namespace manifests, ESO operator, ClusterSecretStore pointing to new Vault | `kubectl get externalsecrets -A` = SecretSynced |
| 7 | **Deploy applications** | `scripts/deploy/render-helm.sh production && scripts/deploy/deploy-prod.sh` | All deployments Ready |
| 8 | **Update Cloudflare DNS** | Cloudflare Dashboard → DNS → update A record to new origin IP. TTL = 1 min. | `dig <domain>` resolves to new IP |
| 9 | **Verify smoke G6/G7** | `scripts/deploy/smoke-prod.sh` | All checks pass |
| 10 | **Post-incident review** | Schedule post-mortem within 48h. Update DR doc nếu có gap. | Post-mortem document created |

### Step 4 Detail: CNPG Restore

```bash
# 1. Tạo namespace
kubectl create namespace ho-agentops-infra

# 2. Tạo S3 credentials secret
kubectl create secret generic ceph-s3-backup-creds -n ho-agentops-infra \
  --from-literal=ACCESS_KEY_ID=<key> \
  --from-literal=SECRET_ACCESS_KEY=<secret>

# 3. Apply CNPG restore manifest
kubectl apply -f - <<EOF
apiVersion: postgresql.cnpg.io/v1
kind: Cluster
metadata:
  name: agentops-pg
  namespace: ho-agentops-infra
spec:
  instances: 3
  bootstrap:
    recovery:
      source: offaz-backup
  externalClusters:
    - name: offaz-backup
      barmanObjectStore:
        destinationPath: "s3://agentops-backup-offaz/postgres/"
        s3Credentials:
          accessKeyId:
            name: ceph-s3-backup-creds
            key: ACCESS_KEY_ID
          secretAccessKey:
            name: ceph-s3-backup-creds
            key: SECRET_ACCESS_KEY
  storage:
    size: 50Gi
    storageClass: ceph-block
EOF

# 4. Monitor restore progress
kubectl cnpg status agentops-pg -n ho-agentops-infra --watch

# 5. Verify data
kubectl exec -n ho-agentops-infra agentops-pg-1 -- psql -c "SELECT count(*) FROM audit_events;"
kubectl exec -n ho-agentops-infra agentops-pg-1 -- psql -c "\\dt"
```

### Step 5 Detail: Vault Restore

```bash
# 1. Deploy Vault cluster (Helm)
helm install vault hashicorp/vault -n vault --create-namespace \
  --set server.ha.enabled=true \
  --set server.ha.replicas=3 \
  --set server.ha.raft.enabled=true

# 2. Initialize (nếu cluster mới hoàn toàn)
kubectl exec -n vault vault-0 -- vault operator init -key-shares=5 -key-threshold=3

# 3. Restore từ Raft snapshot
# Download snapshot từ off-AZ storage
aws s3 cp s3://agentops-backup-offaz/vault/latest.snap /tmp/vault-snapshot.snap --endpoint-url <CEPH_ENDPOINT>

# Restore
kubectl cp /tmp/vault-snapshot.snap vault/vault-0:/tmp/vault-snapshot.snap
kubectl exec -n vault vault-0 -- vault operator raft snapshot restore /tmp/vault-snapshot.snap

# 4. Unseal all nodes
for i in 0 1 2; do
  kubectl exec -n vault vault-$i -- vault operator unseal <key-1>
  kubectl exec -n vault vault-$i -- vault operator unseal <key-2>
  kubectl exec -n vault vault-$i -- vault operator unseal <key-3>
done

# 5. Verify
kubectl exec -n vault vault-0 -- vault status
kubectl exec -n vault vault-0 -- vault policy list
kubectl exec -n vault vault-0 -- vault kv list secret/ho-agentops/
```

---

## §5 Restore Drill — Quarterly Schedule

> Mỗi quý thực hiện 1 drill thực tế trên staging environment. Mục đích: verify backup integrity, đo RTO actual, train team.

### Schedule

| Quarter | Drill | Scope | Owner | Environment |
|---------|-------|-------|-------|-------------|
| **Q1** | Postgres PITR drill | Restore DB đến timestamp cụ thể, verify data integrity | DBA + SRE | Staging |
| **Q2** | Ceph S3 cross-bucket restore | Restore artifacts từ off-AZ replica bucket, verify file integrity | SRE + Storage | Staging |
| **Q3** | Vault snapshot restore | Restore Vault từ Raft snapshot, verify policies + secrets accessible | SRE + Security | Staging |
| **Q4** | Full AZ-down simulation | Chaos test: kill toàn bộ staging cluster, rebuild from scratch theo §4 | SRE + DevOps + DBA | Staging (destroy + rebuild) |

### Drill Report Template

Mỗi drill phải tạo report tại `docs/drills/YYYY-QN-<drill-type>.md`:

```markdown
# Restore Drill Report — YYYY-QN

## Summary
- **Drill type:** [Postgres PITR / S3 restore / Vault restore / AZ-down sim]
- **Date:** YYYY-MM-DD
- **Participants:** [names]
- **Environment:** staging

## Execution
- **Start time:** HH:MM
- **End time:** HH:MM
- **RTO actual:** XX minutes
- **RTO target:** XX minutes
- **Result:** PASS / FAIL

## What worked
- [bullet points]

## What didn't work
- [bullet points]

## Action items
| # | Action | Owner | Due date |
|---|--------|-------|----------|
| 1 | ... | ... | ... |

## RTO comparison
| Metric | Target | Actual | Delta |
|--------|--------|--------|-------|
| Recovery time | Xh | Yh | ±Zh |
| Data loss (RPO) | 15ph | Xph | ±Yph |
```

### Drill Rules

1. **Không báo trước** cho team thực hiện (trừ Q4 full AZ-down — cần coordination).
2. Drill trên **staging** — KHÔNG BAO GIỜ trên production.
3. Nếu drill FAIL → schedule re-drill trong 2 tuần.
4. Drill result là input cho production-readiness-checklist G10.

---

## §6 Pre-deploy Backup Gate (G9)

> Trước mỗi production deploy, verify backup state đủ điều kiện rollback/restore.

### Checklist (phải pass trước khi deploy)

| # | Check | Command | Expected | Block deploy nếu fail? |
|---|-------|---------|----------|----------------------|
| 1 | CNPG backup completed within 1h | `kubectl get backup -n ho-agentops-infra --sort-by=.status.startedAt \| tail -1` | `completionTime` < 1h ago | ✅ Yes |
| 2 | Ceph S3 cross-bucket replication healthy | Check replication lag metric | Lag < 5 phút | ✅ Yes |
| 3 | Vault snapshot fresh | `vault operator raft snapshot` timestamp | < 24h | ✅ Yes |
| 4 | Helm rollback dry-run pass | `scripts/deploy/rollback-prod.sh --dry-run` | Exit 0, previous revision exists | ✅ Yes |
| 5 | Previous image version pullable | `cosign verify <previous-image>` | Signature valid | ⚠️ Warning |

### Automation

G9 checks được tích hợp trong `scripts/deploy/deploy-prod.sh` (pre-flight section). Nếu bất kỳ check nào fail → script dừng, yêu cầu `--force` flag để override (với audit log).

Chi tiết backup operations: xem [`database-operations.md §Pre-deploy backup`](./database-operations.md).

---

## §7 Communications Tree

### Escalation Order

```
┌─────────────────────────────────────────────────────────────┐
│  On-call SRE (phát hiện / nhận alert)                       │
│    ↓ (5 phút không resolve)                                 │
│  SRE Lead                                                   │
│    ↓ (15 phút hoặc P0)                                     │
│  DevOps Lead                                                │
│    ↓ (30 phút hoặc P0 AZ-down)                             │
│  Technical Architect                                        │
│    ↓ (business impact confirmed)                            │
│  Product Owner                                              │
│    ↓ (external user impact > 1h)                            │
│  Stakeholders (Management)                                  │
└─────────────────────────────────────────────────────────────┘
```

### Communication Channels

| Channel | Dùng khi | SLA response |
|---------|----------|--------------|
| **FPT Chat group** (primary) | Mọi incident P0–P2 | < 5 phút |
| **Email** (backup) | FPT Chat down, hoặc cần formal record | < 15 phút |
| **Phone call** | P0 AZ-down, không response trên chat > 10ph | Immediate |
| **Status page** | External user impact > 30ph | Update mỗi 30ph |

### Notification Templates

**P0 — AZ Down:**
```
🔴 [P0] AZ OUTAGE — HO AgentOps TOÀN BỘ DOWN
- Thời điểm phát hiện: HH:MM
- Impact: Toàn bộ hệ thống không truy cập được
- RTO estimate: 2–4 giờ
- Action: Đang thực hiện recovery procedure §4
- Next update: 30 phút
- On-call: [tên]
```

**P1 — Service Degraded:**
```
🟡 [P1] SERVICE DEGRADED — HO AgentOps
- Thời điểm: HH:MM
- Component: [API/Worker/UI/Keycloak/...]
- Impact: [mô tả user impact]
- RTO estimate: < 1 giờ
- Action: [đang thực hiện gì]
- Next update: 15 phút
```

**Resolved:**
```
✅ [RESOLVED] HO AgentOps — Service restored
- Thời điểm resolve: HH:MM
- Downtime total: XX phút
- Root cause: [brief]
- Data loss: [none / X phút / đang assess]
- Post-mortem: scheduled [date]
```

---

## §8 Business Continuity (Single-AZ Tradeoff)

### Acknowledged Risk

| Aspect | Detail |
|--------|--------|
| **Architecture** | Single-AZ deployment tại FPT Smart Cloud (D9) |
| **Consequence** | AZ down = **full system outage** — không có failover tự động |
| **RTO khi AZ down** | 2–4 giờ (rebuild + restore) |
| **RPO khi AZ down** | ≤ 15 phút (off-AZ backup via Ceph S3 cross-bucket replication) |
| **Accepted by** | Product Owner (sign-off required trước go-live) |
| **Rationale** | Chi phí multi-AZ cao (2–3x infra cost), chưa justify với scale hiện tại |

### Mitigation Plan (hiện tại)

1. **Off-AZ backup** (đã implement):
   - CNPG WAL archive → Ceph S3 bucket off-AZ (D5).
   - Ceph cross-bucket replication cho artifacts (D7).
   - Vault Raft snapshot → off-AZ storage.

2. **Manual failover playbook** (document này — §4):
   - Step-by-step rebuild trong AZ khác.
   - Tested quarterly (§5 Q4 drill).

3. **Contractual acceptance**:
   - SLA internal: 99.5% uptime (cho phép ~44h downtime/năm).
   - AZ outage frequency estimate: 1–2 lần/năm, mỗi lần 1–4h.
   - Fit within SLA budget.

### Future Mitigation (khi scale justify cost)

| Option | Cost estimate | RTO improvement | Trigger to implement |
|--------|--------------|-----------------|---------------------|
| **Warm standby cluster** (AZ khác) | +60–80% infra cost | RTO giảm từ 2–4h → 30–60ph | User base > 500 DAU hoặc revenue-critical |
| **Active-active multi-AZ** | +150–200% infra cost | RTO < 5ph (automatic failover) | Contractual SLA 99.99% required |
| **Cross-region DR** | +200–300% infra cost | Survive region failure | Regulatory requirement |

### Decision Log

| Date | Decision | By | Rationale |
|------|----------|-----|-----------|
| 2026-05-20 | Accept single-AZ, RTO 2–4h cho AZ-down | Product Owner + Technical Architect | Cost optimization, scale chưa justify multi-AZ |

---

## §9 Verification & RTO/RPO Measurement

### Monitoring Metrics

| Metric | Source | Target | Alert threshold | Action khi breach |
|--------|--------|--------|-----------------|-------------------|
| **WAL archive lag** | CNPG metrics / Prometheus | < 15 phút (p99) | > 10 phút | Investigate S3 connectivity, disk I/O |
| **CNPG replica lag** | `pg_stat_replication` | < 30 giây | > 60 giây | Check network, replica health |
| **Cross-bucket replication lag** | Ceph metrics | < 5 phút | > 10 phút | Check Ceph cluster health, bandwidth |
| **Backup freshness** | CNPG backup CRD | < 24h (scheduled daily) | > 25h | Trigger manual backup, investigate |
| **Vault snapshot age** | Vault metrics | < 24h | > 25h | Trigger manual snapshot |
| **Last successful DR drill** | Manual tracking | < 90 ngày | > 90 ngày | Schedule drill immediately |

### Grafana Dashboard

Dashboard `DR Health` hiển thị:
- WAL archive lag (time series).
- Last backup timestamp (stat panel).
- Cross-bucket replication status (traffic light).
- Vault seal status (traffic light).
- Next scheduled drill date (text panel).

### RPO Verification Query

```sql
-- Chạy trên Postgres primary: verify WAL archive không bị gap
SELECT
  archived_count,
  failed_count,
  last_archived_wal,
  last_archived_time,
  now() - last_archived_time AS archive_lag
FROM pg_stat_archiver;
```

### RTO Measurement (từ drill results)

| Scenario | Target RTO | Last drill RTO | Status | Drill date |
|----------|-----------|----------------|--------|------------|
| Pod/node fail | 1h | TBD | ⏳ Chưa drill | — |
| Deploy regression | 10ph | TBD | ⏳ Chưa drill | — |
| Postgres PITR | N/A | TBD | ⏳ Chưa drill | — |
| AZ-down rebuild | 2–4h | TBD | ⏳ Chưa drill | — |

> Bảng này được update sau mỗi drill (§5). Target: tất cả scenarios đã drill ít nhất 1 lần trước go-live.

---

## §10 Cross-references

| Document | Liên quan đến section |
|----------|----------------------|
| [`database-operations.md`](./database-operations.md) | §3.3, §3.4 (Postgres recovery), §4 step 4 (CNPG restore), §6 (backup gate) |
| [`stateful-infra-bootstrap.md`](./stateful-infra-bootstrap.md) | §4 (rebuild cluster), §3.10 (total cluster lost) |
| [`production-deployment-runbook.md`](./production-deployment-runbook.md) | §3.2 (deploy regression → rollback), §6 (G9 gate) |
| [`production-readiness-checklist.md`](./production-readiness-checklist.md) | §6 (G9 backup gate), §9 (G10 RTO/RPO verification) |
| [`secrets-architecture.md`](./secrets-architecture.md) | §3.6 (Vault outage), §4 step 5 (Vault restore) |
| [`healthcheck-and-smoke-tests.md`](./healthcheck-and-smoke-tests.md) | §3.1, §3.2 (smoke verify after recovery) |
| [`ingress-and-tls.md`](./ingress-and-tls.md) | §3.8 (Cloudflare/DNS), §4 step 8 (DNS update) |
| [`network-and-egress.md`](./network-and-egress.md) | §3.8 (origin direct access) |
| [`../devops/observability-standard.md`](./observability-standard.md) | §9 (monitoring metrics, alerting) |
| [`../devops/README.md`](./README.md) | Decision log D4, D5, D7, D9, D10 |

---

*Document generated: 2026-05-20. Review cycle: quarterly hoặc sau mỗi P0 incident.*
