# Network Policy & Egress Allowlist

| Field | Value |
|-------|-------|
| **Owner** | Network Lead, Security |
| **Status** | Draft |
| **Cập nhật** | 2026-05-20 |
| **Companion docs** | [ingress-and-tls.md](./ingress-and-tls.md), [workload-security.md](./workload-security.md), [env-and-secrets-matrix.md](./env-and-secrets-matrix.md) |

---

## 1. Mục đích

Tài liệu này định nghĩa chiến lược **default-deny + explicit allow** cho toàn bộ network traffic trong cluster Kubernetes của hệ thống AgentOps (HO).

Nguyên tắc:
- Mọi namespace ứng dụng áp dụng **default-deny** cả ingress lẫn egress.
- Mỗi workload chỉ được phép giao tiếp với đích đã khai báo rõ ràng.
- Egress ra internet phải pin theo **FQDN/IP allowlist** — không chấp nhận `0.0.0.0/0`.
- Mọi thay đổi network policy phải qua PR review bởi Security + Network Lead.

---

## 2. Namespace Topology

| Namespace | Workloads | Vai trò |
|-----------|-----------|---------|
| `ho-agentops` | agentops-api, agentops-worker, agentops-browser-worker, agentops-ui | Application layer |
| `ho-agentops-infra` | PostgreSQL (CNPG), Temporal, Keycloak, OTel Collector, Vault, Tempo, Loki, Mimir | Infrastructure / stateful services |
| `ingress-nginx` | NGINX Ingress Controller | Ingress traffic termination |
| `external-secrets` | External Secrets Operator (ESO) | Secret sync từ Vault/external stores |
| `cnpg-system` | CloudNativePG Operator | Quản lý PostgreSQL clusters |

**Lưu ý**: Single-AZ deployment (Decision D9) — không cần cross-AZ network considerations.

---

## 3. NetworkPolicy Matrix

### 3.1 Ingress Matrix

| Workload | Allowed Sources | Port |
|----------|----------------|------|
| agentops-api | Pods trong `ho-agentops` (same ns), `ho-agentops-infra`, `ingress-nginx` | 3000/TCP |
| agentops-worker | Pods trong `ho-agentops` (same ns), `ho-agentops-infra` | — (không expose port) |
| agentops-browser-worker | Pods trong `ho-agentops` (same ns), `ho-agentops-infra` | — (không expose port) |
| agentops-ui | `ingress-nginx` | 80/TCP |

### 3.2 Egress Matrix

| Workload | Allowed Destinations | Port | Lý do |
|----------|---------------------|------|-------|
| agentops-api | `ho-agentops-infra` (Postgres, Temporal, Keycloak) | various | DB, workflow, auth |
| agentops-api | Cluster DNS | 53/UDP+TCP | Name resolution |
| agentops-worker | `ho-agentops-infra` (Postgres, Temporal, OTel) | various | DB, workflow, telemetry |
| agentops-worker | `ho-agentops` (browser-worker) | various | Dispatch browser tasks |
| agentops-worker | Portal allowlist (§6) | 443/TCP | CQT, BI, E-Invoice |
| agentops-worker | Cluster DNS | 53/UDP+TCP | Name resolution |
| agentops-browser-worker | `ho-agentops-infra` (Temporal, OTel) | various | Workflow, telemetry |
| agentops-browser-worker | Portal allowlist (§6) | 80/TCP, 443/TCP | Browser automation targets |
| agentops-browser-worker | Cluster DNS | 53/UDP+TCP | Name resolution |
| agentops-ui | `ingress-nginx` (response) | — | Static assets serve only |
| agentops-ui | Cluster DNS | 53/UDP+TCP | Name resolution |

---

## 4. Default-Deny Baseline

Áp dụng cho namespace `ho-agentops`. Mọi pod trong namespace này bị deny tất cả traffic trừ khi có NetworkPolicy explicit allow.

```yaml
# default-deny-ingress.yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: default-deny-ingress
  namespace: ho-agentops
spec:
  podSelector: {}
  policyTypes:
    - Ingress

---
# default-deny-egress.yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: default-deny-egress
  namespace: ho-agentops
spec:
  podSelector: {}
  policyTypes:
    - Egress
```

> **Quan trọng**: Sau khi apply default-deny, mọi workload sẽ mất connectivity cho đến khi per-workload policy được deploy. Rollout theo thứ tự: deploy per-workload policies TRƯỚC, rồi mới apply default-deny.

---

## 5. Per-Workload NetworkPolicy

### 5.1 agentops-api

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: agentops-api
  namespace: ho-agentops
  labels:
    app: agentops-api
spec:
  podSelector:
    matchLabels:
      app: agentops-api
  policyTypes:
    - Ingress
    - Egress
  ingress:
    - from:
        - podSelector: {}
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: ho-agentops-infra
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: ingress-nginx
  egress:
    # Infra namespace (Postgres, Temporal, Keycloak, OTel)
    - to:
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: ho-agentops-infra
    # DNS
    - to:
        - namespaceSelector: {}
      ports:
        - protocol: UDP
          port: 53
        - protocol: TCP
          port: 53
```

### 5.2 agentops-worker

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: agentops-worker
  namespace: ho-agentops
  labels:
    app: agentops-worker
spec:
  podSelector:
    matchLabels:
      app: agentops-worker
  policyTypes:
    - Ingress
    - Egress
  ingress:
    - from:
        - podSelector: {}
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: ho-agentops-infra
  egress:
    # Infra namespace
    - to:
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: ho-agentops-infra
    # Same namespace (browser-worker dispatch)
    - to:
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: ho-agentops
    # DNS
    - to:
        - namespaceSelector: {}
      ports:
        - protocol: UDP
          port: 53
        - protocol: TCP
          port: 53
    # Portal egress — PINNED allowlist (xem §6)
    # TODO: Replace 0.0.0.0/0 with specific IPs khi FQDN-based policy available
    # Tạm thời dùng IP blocks resolved từ CronJob
    - to:
        - ipBlock:
            cidr: 0.0.0.0/0
            except:
              - 10.0.0.0/8
              - 172.16.0.0/12
              - 192.168.0.0/16
              - 169.254.0.0/16
      ports:
        - protocol: TCP
          port: 443
        - protocol: TCP
          port: 80
```

> ⚠️ **GAP hiện tại**: Egress rule cuối vẫn là `0.0.0.0/0` except RFC1918. Cần chuyển sang FQDN-based policy (§7) hoặc IP pinning qua CronJob.

### 5.3 agentops-browser-worker

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: agentops-browser-worker
  namespace: ho-agentops
  labels:
    app: agentops-browser-worker
spec:
  podSelector:
    matchLabels:
      app: agentops-browser-worker
  policyTypes:
    - Ingress
    - Egress
  ingress:
    - from:
        - podSelector: {}
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: ho-agentops-infra
  egress:
    # Infra namespace (Temporal, OTel)
    - to:
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: ho-agentops-infra
    # Same namespace
    - to:
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: ho-agentops
    # DNS
    - to:
        - namespaceSelector: {}
      ports:
        - protocol: UDP
          port: 53
        - protocol: TCP
          port: 53
    # Portal egress — browser automation targets (pinned allowlist)
    - to:
        - ipBlock:
            cidr: 0.0.0.0/0
            except:
              - 10.0.0.0/8
              - 172.16.0.0/12
              - 192.168.0.0/16
              - 169.254.0.0/16
      ports:
        - protocol: TCP
          port: 443
        - protocol: TCP
          port: 80
```

> ⚠️ **GAP**: Tương tự worker — cần pin IP allowlist.

### 5.4 agentops-ui

> 🚨 **GAP**: Hiện tại KHÔNG có NetworkPolicy cho agentops-ui. File `infra/helm/agentops-ui/templates/` chỉ có deployment, service, ingress — thiếu networkpolicy.yaml.

```yaml
# PROPOSED — cần tạo file infra/helm/agentops-ui/templates/networkpolicy.yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: agentops-ui
  namespace: ho-agentops
  labels:
    app: agentops-ui
spec:
  podSelector:
    matchLabels:
      app: agentops-ui
  policyTypes:
    - Ingress
    - Egress
  ingress:
    # Chỉ nhận traffic từ ingress controller
    - from:
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: ingress-nginx
      ports:
        - protocol: TCP
          port: 80
  egress:
    # UI là static SPA — chỉ cần DNS (cho health checks nếu có)
    - to:
        - namespaceSelector: {}
      ports:
        - protocol: UDP
          port: 53
        - protocol: TCP
          port: 53
```

> **Action item**: Tạo PR thêm networkpolicy.yaml cho agentops-ui chart. Owner: DevOps team.

---

## 6. Egress Allowlist

Bảng dưới liệt kê TẤT CẢ external endpoints mà workloads trong `ho-agentops` cần truy cập. Mọi egress khác phải bị DENY.

| # | Tên | FQDN | Port | Protocol | Consumer | Owner | Lý do |
|---|-----|------|------|----------|----------|-------|-------|
| 1 | CQT Portal (Hóa đơn điện tử) | `hoadondientu.gdt.gov.vn` | 443 | HTTPS | worker, browser-worker | Tax Team | Tra cứu/đối soát hóa đơn thuế |
| 2 | BI Portal | `bi.fptshop.com.vn` | 443 | HTTPS | worker, browser-worker | BI Team | Lấy báo cáo BI |
| 3 | E-Invoice Portal | `einvoice-app.frt.vn` | 443 | HTTPS | worker, browser-worker | Finance | Xuất/tra cứu hóa đơn điện tử nội bộ |
| 4 | Ceph S3 (FPT Smart Cloud) | `s3.fptcloud.com` (placeholder) | 443 | HTTPS | worker, api | Infra Team | Object storage — file upload/download (Decision D7) |
| 5 | Cloudflare API | `api.cloudflare.com` | 443 | HTTPS | ESO / CronJob | Network Lead | Secret refresh, DNS record sync, IP allowlist update |
| 6 | Vault (nếu external) | `vault.internal.frt.vn` (placeholder) | 8200 | HTTPS | ESO, api | Security | Secret management (nếu Vault ngoài cluster) |
| 7 | Keycloak (nếu external) | Trong `ho-agentops-infra` hoặc external SSO | 443 | HTTPS | api, ui (redirect) | IAM Team | Authentication / SSO |
| 8 | FPT Chat API | `api-chat.fpt.com` | 443 | HTTPS | worker | AI Team | Chat integration cho agent |
| 9 | Image Registry | `registry.example.fpt.com.vn` (placeholder) | 443 | HTTPS | kubelet (node-level) | Infra Team | Pull container images |
| 10 | Anthropic API | `api.anthropic.com` | 443 | HTTPS | worker | AI Team | LLM mapping agent (optional) |
| 11 | OTel Collector | Trong cluster (`ho-agentops-infra`) | 4317, 4318 | gRPC/HTTP | api, worker, browser-worker | Observability | Telemetry export (không cần egress external) |

### 6.1 Ghi chú

- **Entry #4 (Ceph S3)**: FPT Smart Cloud endpoint — nếu private network peering thì traffic không ra internet, chỉ cần allow IP range của FPT Cloud.
- **Entry #6 (Vault)**: Nếu Vault deploy trong `ho-agentops-infra` thì không cần egress rule external — đã cover bởi namespace selector.
- **Entry #7 (Keycloak)**: Self-hosted trong `ho-agentops-infra` — egress đã cover. Nếu dùng external IdP thì cần thêm FQDN.
- **Entry #9 (Registry)**: Thường là node-level pull, không cần pod-level NetworkPolicy. Chỉ cần nếu pod tự pull images (kaniko, etc.).
- **Entry #10 (Anthropic)**: Optional — chỉ enable khi feature mapping agent được activate.
- **Entry #11 (OTel)**: Intra-cluster — đã cover bởi namespace egress rule tới `ho-agentops-infra`.

---

## 7. FQDN-based NetworkPolicy

### 7.1 Vấn đề

Kubernetes NetworkPolicy native chỉ hỗ trợ **IP-based** rules (`ipBlock.cidr`). Các portal endpoint (CQT, BI, E-Invoice) dùng domain name mà IP có thể thay đổi → cần giải pháp FQDN-aware.

### 7.2 Option A: Cilium DNS-aware Policy

```yaml
# Yêu cầu: CNI = Cilium
apiVersion: cilium.io/v2
kind: CiliumNetworkPolicy
metadata:
  name: worker-portal-egress
  namespace: ho-agentops
spec:
  endpointSelector:
    matchLabels:
      app: agentops-worker
  egress:
    - toFQDNs:
        - matchName: "hoadondientu.gdt.gov.vn"
        - matchName: "bi.fptshop.com.vn"
        - matchName: "einvoice-app.frt.vn"
        - matchName: "api.anthropic.com"
      toPorts:
        - ports:
            - port: "443"
              protocol: TCP
```

**Ưu điểm**:
- Native FQDN support, tự động resolve + cache DNS
- Không cần CronJob update IP
- Audit log chi tiết (L7 visibility)

**Nhược điểm**:
- Yêu cầu Cilium làm CNI (thay thế kube-proxy)
- Migration effort nếu cluster đang dùng Calico/Flannel
- Cilium DNS proxy thêm latency nhỏ (~1-2ms)

### 7.3 Option B: Calico GlobalNetworkPolicy + DNS Policy

```yaml
# Yêu cầu: CNI = Calico Enterprise hoặc Calico Open Source v3.14+
apiVersion: projectcalico.org/v3
kind: GlobalNetworkPolicy
metadata:
  name: worker-portal-egress
spec:
  selector: app == 'agentops-worker' && projectcalico.org/namespace == 'ho-agentops'
  types:
    - Egress
  egress:
    - action: Allow
      destination:
        domains:
          - "hoadondientu.gdt.gov.vn"
          - "bi.fptshop.com.vn"
          - "einvoice-app.frt.vn"
      protocol: TCP
      destination:
        ports:
          - 443
```

**Ưu điểm**:
- Calico phổ biến hơn trong on-prem/private cloud
- GlobalNetworkPolicy áp dụng cross-namespace
- Không cần thay CNI nếu đã dùng Calico

**Nhược điểm**:
- Domain-based policy là feature của Calico Enterprise (trả phí) hoặc cần Calico v3.14+ OSS
- DNS resolution cache ngắn hơn Cilium
- Cần Calico DNS policy controller

### 7.4 Option C: CronJob IP Resolution (Fallback)

Nếu không dùng Cilium/Calico FQDN policy:

```yaml
# CronJob resolve DNS → update NetworkPolicy ipBlock
apiVersion: batch/v1
kind: CronJob
metadata:
  name: portal-ip-resolver
  namespace: ho-agentops
spec:
  schedule: "*/30 * * * *"  # Mỗi 30 phút
  jobTemplate:
    spec:
      template:
        spec:
          serviceAccountName: netpol-updater
          containers:
            - name: resolver
              image: bitnami/kubectl:latest
              command:
                - /bin/sh
                - -c
                - |
                  # Resolve portal domains
                  CQT_IPS=$(dig +short hoadondientu.gdt.gov.vn | grep -E '^[0-9]')
                  BI_IPS=$(dig +short bi.fptshop.com.vn | grep -E '^[0-9]')
                  EINV_IPS=$(dig +short einvoice-app.frt.vn | grep -E '^[0-9]')
                  # Patch NetworkPolicy với resolved IPs
                  # (script chi tiết tùy implementation)
          restartPolicy: OnFailure
```

**Ưu điểm**:
- Hoạt động với bất kỳ CNI nào
- Không cần license/enterprise features

**Nhược điểm**:
- Race condition: IP thay đổi giữa 2 lần resolve → traffic bị deny
- Phức tạp hóa operations (thêm CronJob, RBAC cho netpol-updater)
- Không real-time

### 7.5 Khuyến nghị

| Tiêu chí | Cilium | Calico | CronJob |
|----------|--------|--------|---------|
| FQDN native | ✅ | ✅ (Enterprise) | ❌ |
| Effort | Cao (CNI migration) | Trung bình | Thấp |
| Reliability | Cao | Cao | Trung bình |
| Cost | Free (OSS) | Có thể trả phí | Free |
| Phù hợp FPT Cloud | Cần verify | Likely available | Luôn hoạt động |

> 🏁 **ACTION REQUIRED**: DevOps team cần chốt CNI strategy. Nếu FPT Smart Cloud K8s cluster đã dùng Calico → ưu tiên Option B. Nếu greenfield → xem xét Cilium (Option A). Fallback luôn là Option C.

---

## 8. Proxy Egress (Corporate Proxy)

Nếu cluster nằm sau corporate forward proxy (FPT internal network), cấu hình proxy cho workloads cần egress external:

### 8.1 Environment Variables

```yaml
# Trong Deployment spec
env:
  - name: HTTP_PROXY
    value: "http://proxy.internal.frt.vn:3128"
  - name: HTTPS_PROXY
    value: "http://proxy.internal.frt.vn:3128"
  - name: NO_PROXY
    value: >-
      localhost,127.0.0.1,
      .ho-agentops.svc.cluster.local,
      .ho-agentops-infra.svc.cluster.local,
      .svc.cluster.local,
      .cluster.local,
      10.0.0.0/8,
      172.16.0.0/12,
      192.168.0.0/16,
      .fptcloud.com
```

### 8.2 Lưu ý

- `NO_PROXY` phải bao gồm tất cả cluster CIDR ranges + internal services.
- Nếu Ceph S3 (FPT Smart Cloud) accessible qua private network → thêm vào `NO_PROXY`.
- Proxy credentials (nếu có) lưu trong Secret, mount qua env.
- Một số runtime (Java, .NET) cần config proxy riêng ngoài env vars.

### 8.3 NetworkPolicy khi có Proxy

Khi dùng proxy, egress rule thay đổi:

```yaml
egress:
  # Thay vì allow 0.0.0.0/0:443, chỉ allow tới proxy
  - to:
      - ipBlock:
          cidr: 10.x.x.x/32  # IP của proxy server
    ports:
      - protocol: TCP
        port: 3128
```

> Proxy giúp thu hẹp egress rule — chỉ cần allow tới proxy IP, proxy sẽ enforce allowlist ở layer riêng.

---

## 9. DNS Strategy

### 9.1 Cluster DNS

- **CoreDNS** là cluster DNS mặc định.
- Mọi pod resolve internal services qua `<svc>.<ns>.svc.cluster.local`.
- NetworkPolicy phải LUÔN allow egress UDP/TCP port 53 tới CoreDNS.

### 9.2 External DNS Resolution

| Scenario | DNS Server | Ghi chú |
|----------|-----------|---------|
| Portal domains (CQT, BI, E-Invoice) | CoreDNS → upstream forwarder | CoreDNS forward external queries |
| FPT internal domains | FPT Internal DNS (e.g., `10.x.x.x`) | Cấu hình trong CoreDNS Corefile |
| Fallback | `8.8.8.8`, `8.8.4.4` | Google Public DNS |

### 9.3 CoreDNS Corefile (ví dụ)

```
.:53 {
    errors
    health
    kubernetes cluster.local in-addr.arpa ip6.arpa {
        pods insecure
        fallthrough in-addr.arpa ip6.arpa
    }
    # Forward FPT internal domains
    forward frt.vn fptshop.com.vn fptcloud.com 10.x.x.x
    # Forward everything else
    forward . 8.8.8.8 8.8.4.4
    cache 30
    loop
    reload
    loadbalance
}
```

### 9.4 DNS và FQDN-based Policy

- Nếu dùng Cilium: DNS queries đi qua Cilium DNS proxy → tự động populate IP cho FQDN rules.
- Nếu dùng Calico: cần đảm bảo DNS response được Calico DNS controller capture.
- Nếu dùng CronJob: resolve dùng `dig` từ trong cluster (dùng CoreDNS upstream).

---

## 10. Cloudflare Integration

### 10.1 Ingress: CF IP Ranges

Cloudflare Flexible TLS (Decision D10) — ingress controller chỉ accept traffic từ Cloudflare IP ranges.

- Chi tiết: xem [ingress-and-tls.md](./ingress-and-tls.md)
- CronJob cập nhật CF IP ranges: `https://api.cloudflare.com/client/v4/ips`

### 10.2 Egress: CF API Access

Workloads/CronJobs cần egress tới Cloudflare API:

| Use case | Endpoint | Consumer |
|----------|----------|----------|
| IP range sync | `api.cloudflare.com` | CronJob `cf-ip-sync` |
| DNS record update | `api.cloudflare.com` | CronJob hoặc ExternalDNS |
| ESO secret refresh | `api.cloudflare.com` | External Secrets Operator |

NetworkPolicy cho CronJob:

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: cf-ip-sync-egress
  namespace: ho-agentops  # hoặc namespace chứa CronJob
spec:
  podSelector:
    matchLabels:
      app: cf-ip-sync
  policyTypes:
    - Egress
  egress:
    - to:
        - ipBlock:
            cidr: 104.16.0.0/13  # Cloudflare API range (verify)
        - ipBlock:
            cidr: 172.64.0.0/13  # Cloudflare API range (verify)
      ports:
        - protocol: TCP
          port: 443
    - to:
        - namespaceSelector: {}
      ports:
        - protocol: UDP
          port: 53
```

> **Lưu ý**: Cloudflare API IP có thể thay đổi — dùng FQDN-based policy nếu available (§7).

---

## 11. Verification

### 11.1 Test Connectivity (Allow)

```bash
# Test từ worker pod tới CQT portal
kubectl run test-curl --rm -it --image=curlimages/curl \
  -n ho-agentops \
  --labels="app=agentops-worker" \
  -- curl -sI https://hoadondientu.gdt.gov.vn

# Test từ api pod tới Postgres
kubectl exec -n ho-agentops deploy/agentops-api -- \
  nc -zv postgres-rw.ho-agentops-infra.svc.cluster.local 5432
```

### 11.2 Test Deny

```bash
# Test UI pod KHÔNG thể truy cập external (expected: timeout/deny)
kubectl run test-deny --rm -it --image=curlimages/curl \
  -n ho-agentops \
  --labels="app=agentops-ui" \
  -- curl -sI --connect-timeout 5 https://google.com
# Expected: connection timeout

# Test worker KHÔNG thể truy cập non-allowlisted domain
kubectl run test-deny2 --rm -it --image=curlimages/curl \
  -n ho-agentops \
  --labels="app=agentops-worker" \
  -- curl -sI --connect-timeout 5 https://evil.com
# Expected: connection timeout (nếu FQDN policy active)
```

### 11.3 Network Policy Testing Tools

```bash
# Dùng netpol-viewer để visualize policies
kubectl get networkpolicy -n ho-agentops -o yaml | npv

# Dùng kubectl-np-viewer plugin
kubectl np-viewer -n ho-agentops

# Cyclonus — automated NetworkPolicy testing
# https://github.com/mattfenwick/cyclonus
cyclonus generate --include ho-agentops --perturbation-wait-seconds 10
```

### 11.4 Checklist sau deploy

- [ ] Default-deny applied cho `ho-agentops`
- [ ] Mỗi workload có NetworkPolicy riêng
- [ ] API pod connect được tới Postgres, Temporal, Keycloak
- [ ] Worker pod connect được tới portal allowlist
- [ ] UI pod KHÔNG connect được ra external
- [ ] DNS resolution hoạt động cho tất cả pods
- [ ] Ingress traffic từ NGINX → api, ui hoạt động
- [ ] Monitoring/OTel traffic không bị block

---

## 12. Anti-patterns & Gaps Hiện Tại

### 12.1 🚨 `0.0.0.0/0` except RFC1918 (CRITICAL)

**Trạng thái hiện tại**: `agentops-worker` NetworkPolicy cho phép egress tới `0.0.0.0/0` (trừ private ranges) trên port 80/443.

**Vấn đề**:
- Worker có thể exfiltrate data tới BẤT KỲ endpoint nào trên internet.
- Nếu worker bị compromise (supply chain attack, dependency vulnerability) → attacker có full outbound access.
- Vi phạm principle of least privilege.

**Remediation**:
1. Short-term: Document allowlist (§6) — đã done.
2. Medium-term: Implement FQDN-based policy (§7) hoặc CronJob IP pinning.
3. Long-term: Migrate sang Cilium/Calico FQDN-native policy.

### 12.2 🚨 Missing UI NetworkPolicy (HIGH)

**Trạng thái**: `agentops-ui` không có NetworkPolicy → pod có full network access (cả ingress lẫn egress) khi default-deny chưa apply.

**Remediation**: Tạo networkpolicy.yaml trong Helm chart (xem §5.4).

### 12.3 ⚠️ Missing Default-Deny

**Trạng thái**: Namespace `ho-agentops` chưa có default-deny policy. Per-workload policies chỉ restrict pods CÓ matching labels — pods mới deploy mà chưa có policy sẽ có full access.

**Remediation**: Apply default-deny (§4) sau khi tất cả per-workload policies đã deploy.

### 12.4 ⚠️ Browser-worker chưa có NetworkPolicy riêng

**Trạng thái**: Chưa có file `infra/helm/agentops-browser-worker/templates/networkpolicy.yaml` (hoặc browser-worker dùng chung chart với worker).

**Remediation**: Verify chart structure, tạo policy riêng nếu browser-worker là deployment riêng.

---

## 13. Cross-references

| Document | Liên quan |
|----------|-----------|
| [ingress-and-tls.md](./ingress-and-tls.md) | Cloudflare → NGINX → backend flow, CF IP ranges |
| [workload-security.md](./workload-security.md) | Pod security context, RBAC, service accounts |
| [env-and-secrets-matrix.md](./env-and-secrets-matrix.md) | Proxy credentials, API keys cho external services |
| [stateful-infra-bootstrap.md](./stateful-infra-bootstrap.md) | D7 (Ceph S3), D9 (single-AZ), D10 (Cloudflare Flexible) |
| `infra/helm/agentops-api/templates/networkpolicy.yaml` | Current API NetworkPolicy |
| `infra/helm/agentops-worker/templates/networkpolicy.yaml` | Current Worker NetworkPolicy (có gap) |

---

## Changelog

| Date | Author | Change |
|------|--------|--------|
| 2026-05-20 | Network Lead | Initial draft — full NetworkPolicy matrix + egress allowlist |
