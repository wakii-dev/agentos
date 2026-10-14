# Workload Security — AgentOps Platform

| Meta | Giá trị |
|------|---------|
| **Owner** | Security Lead · Platform Team |
| **Status** | Draft |
| **Ngày tạo** | 2026-05-20 |
| **Companion docs** | [secrets-architecture.md](./secrets-architecture.md) · [network-and-egress.md](./network-and-egress.md) · [image-build-and-promotion.md](./image-build-and-promotion.md) |
| **Decisions** | D2 (ESO + Vault) · D8 (Image registry placeholder) |

---

## 1. Mục đích

Tài liệu này định nghĩa **baseline bảo mật workload** cho namespace `ho-agentops` trên Kubernetes, bao gồm:

- ServiceAccount riêng cho từng workload (least-privilege RBAC).
- PodSecurityContext hardening (non-root, read-only FS, drop capabilities).
- Pod Security Admission (PSA) ở mức `restricted`.
- Image pull-secret quản lý qua ESO + Vault.
- Supply-chain verification (cosign).
- Resource constraints (LimitRange, ResourceQuota).
- Audit log forwarding.

**Nguyên tắc cốt lõi**: Mọi workload PHẢI chạy với quyền tối thiểu. Không có ngoại lệ cho `default` ServiceAccount, root user, hoặc privileged container.

---

## 2. ServiceAccount per Workload

### 2.1 Ma trận ServiceAccount

| ServiceAccount | Workload | Quyền K8s API | Ghi chú |
|---|---|---|---|
| `agentops-api` | API server | Đọc ConfigMap, Secret cùng ns; đọc Pod cùng ns | Pod read cho healthcheck endpoint |
| `agentops-worker` | Celery worker | Đọc ConfigMap, Secret cùng ns; đọc Pod cùng ns | Pod read cho workflow log retrieval |
| `agentops-browser-worker` | Browser worker | Đọc ConfigMap, Secret cùng ns | Hiện tại in-process trên worker; deploy riêng để chuẩn bị tách |
| `agentops-ui` | Frontend (Next.js) | Không cần cluster API access | Chỉ pull image |
| `agentops-eso` | ExternalSecret Operator | Tạo/cập nhật Secret cùng ns; đọc ExternalSecret | ESO refresh ExternalSecret → K8s Secret |

### 2.2 Mẫu YAML — ServiceAccount + Role + RoleBinding cho `agentops-api`

```yaml
# templates/serviceaccount.yaml
apiVersion: v1
kind: ServiceAccount
metadata:
  name: agentops-api
  namespace: ho-agentops
  labels:
    app.kubernetes.io/name: agentops-api
    app.kubernetes.io/component: api
automountServiceAccountToken: true
---
# templates/role.yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: agentops-api-role
  namespace: ho-agentops
rules:
  - apiGroups: [""]
    resources: ["configmaps", "secrets"]
    verbs: ["get", "list", "watch"]
  - apiGroups: [""]
    resources: ["pods"]
    verbs: ["get", "list"]
---
# templates/rolebinding.yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata:
  name: agentops-api-rolebinding
  namespace: ho-agentops
subjects:
  - kind: ServiceAccount
    name: agentops-api
    namespace: ho-agentops
roleRef:
  kind: Role
  name: agentops-api-role
  apiGroup: rbac.authorization.k8s.io
```

### 2.3 Mẫu cho `agentops-ui` (minimal — chỉ pull image)

```yaml
apiVersion: v1
kind: ServiceAccount
metadata:
  name: agentops-ui
  namespace: ho-agentops
automountServiceAccountToken: false   # Không cần API access
imagePullSecrets:
  - name: agentops-registry-credentials
```

---

## 3. RBAC cho Operators (CI/CD Deploy Role)

Operator role dùng cho CI/CD pipeline hoặc human operator deploy workload. **KHÔNG có cluster-admin.**

### 3.1 Quyền hạn

| Resource | API Group | Verbs |
|----------|-----------|-------|
| Deployment, Service, Ingress | `apps/v1`, `v1`, `networking.k8s.io/v1` | create, get, list, update, patch, delete |
| ConfigMap, Secret | `v1` | create, get, list, update, patch, delete |
| CNPG Cluster, Backup | `postgresql.cnpg.io/v1` | get, list, watch |
| ExternalSecret | `external-secrets.io/v1beta1` | get, list, watch |
| HPA, PDB | `autoscaling/v2`, `policy/v1` | create, get, list, update, patch, delete |
| NetworkPolicy | `networking.k8s.io/v1` | create, get, list, update, patch, delete |

### 3.2 Mẫu YAML — Deploy Operator Role

```yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: agentops-deploy-operator
  namespace: ho-agentops
rules:
  # Workload management
  - apiGroups: ["apps"]
    resources: ["deployments"]
    verbs: ["create", "get", "list", "update", "patch", "delete"]
  - apiGroups: [""]
    resources: ["services", "configmaps", "secrets"]
    verbs: ["create", "get", "list", "update", "patch", "delete"]
  - apiGroups: ["networking.k8s.io"]
    resources: ["ingresses", "networkpolicies"]
    verbs: ["create", "get", "list", "update", "patch", "delete"]
  # Autoscaling & disruption
  - apiGroups: ["autoscaling"]
    resources: ["horizontalpodautoscalers"]
    verbs: ["create", "get", "list", "update", "patch", "delete"]
  - apiGroups: ["policy"]
    resources: ["poddisruptionbudgets"]
    verbs: ["create", "get", "list", "update", "patch", "delete"]
  # Read-only: CNPG
  - apiGroups: ["postgresql.cnpg.io"]
    resources: ["clusters", "backups"]
    verbs: ["get", "list", "watch"]
  # Read-only: ExternalSecret status
  - apiGroups: ["external-secrets.io"]
    resources: ["externalsecrets"]
    verbs: ["get", "list", "watch"]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata:
  name: agentops-deploy-operator-binding
  namespace: ho-agentops
subjects:
  - kind: ServiceAccount
    name: agentops-deployer        # SA dùng bởi CI/CD pipeline
    namespace: ho-agentops
roleRef:
  kind: Role
  name: agentops-deploy-operator
  apiGroup: rbac.authorization.k8s.io
```

> **Lưu ý**: Nếu cần cross-namespace (ví dụ đọc cert-manager Certificate), tạo ClusterRole + RoleBinding scoped, KHÔNG dùng ClusterRoleBinding bind cluster-admin.

---

## 4. PodSecurityContext Baseline

### 4.1 Pod-level securityContext

Thêm vào **mọi** Deployment `spec.template.spec`:

```yaml
securityContext:
  runAsNonRoot: true
  runAsUser: 10001
  runAsGroup: 10001
  fsGroup: 10001
  seccompProfile:
    type: RuntimeDefault
```

### 4.2 Container-level securityContext

Thêm vào **mọi** container trong `spec.template.spec.containers[*]`:

```yaml
securityContext:
  allowPrivilegeEscalation: false
  readOnlyRootFilesystem: true
  capabilities:
    drop: ["ALL"]
```

### 4.3 Xử lý write tạm thời

Nếu application cần ghi file tạm (cache, upload buffer, tmp):

```yaml
volumes:
  - name: tmp-dir
    emptyDir:
      sizeLimit: 256Mi
  - name: data-dir
    emptyDir:
      sizeLimit: 1Gi

containers:
  - name: api
    volumeMounts:
      - name: tmp-dir
        mountPath: /tmp
      - name: data-dir
        mountPath: /app/data    # AGENTOPS_DATA_DIR
```

> **Quy tắc**: `AGENTOPS_DATA_DIR` PHẢI là emptyDir hoặc PVC. Không bao giờ ghi trực tiếp vào container filesystem.

### 4.4 Mẫu Deployment hoàn chỉnh (api)

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: agentops-api
  namespace: ho-agentops
spec:
  template:
    spec:
      serviceAccountName: agentops-api
      securityContext:
        runAsNonRoot: true
        runAsUser: 10001
        runAsGroup: 10001
        fsGroup: 10001
        seccompProfile:
          type: RuntimeDefault
      containers:
        - name: api
          image: "REGISTRY_PLACEHOLDER/agentops-api:latest"
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities:
              drop: ["ALL"]
          volumeMounts:
            - name: tmp-dir
              mountPath: /tmp
      volumes:
        - name: tmp-dir
          emptyDir:
            sizeLimit: 256Mi
```

---

## 5. Pod Security Admission (PSA)

### 5.1 Namespace Labels

Áp dụng mức `restricted` cho namespace `ho-agentops`:

```bash
kubectl label namespace ho-agentops \
  pod-security.kubernetes.io/enforce=restricted \
  pod-security.kubernetes.io/enforce-version=latest \
  pod-security.kubernetes.io/audit=restricted \
  pod-security.kubernetes.io/audit-version=latest \
  pod-security.kubernetes.io/warn=restricted \
  pod-security.kubernetes.io/warn-version=latest \
  --overwrite
```

### 5.2 Verify

```bash
kubectl get ns ho-agentops -o jsonpath='{.metadata.labels}' | jq .
```

Kết quả mong đợi:

```json
{
  "pod-security.kubernetes.io/enforce": "restricted",
  "pod-security.kubernetes.io/enforce-version": "latest",
  "pod-security.kubernetes.io/audit": "restricted",
  "pod-security.kubernetes.io/audit-version": "latest",
  "pod-security.kubernetes.io/warn": "restricted",
  "pod-security.kubernetes.io/warn-version": "latest"
}
```

### 5.3 Lưu ý

- Mức `restricted` yêu cầu: non-root, drop ALL capabilities, read-only rootfs, seccomp RuntimeDefault — tất cả đã cover ở §4.
- Nếu có workload cần exemption (ví dụ init container mount volume), dùng namespace exemption annotation hoặc tách namespace riêng.

---

## 6. Image Pull-Secret via ESO + Vault

### 6.1 Vault Path

```
kv/agentops/registry
```

Chứa key:
- `.dockerconfigjson` — base64-encoded Docker config JSON cho registry placeholder.

### 6.2 ExternalSecret

```yaml
apiVersion: external-secrets.io/v1beta1
kind: ExternalSecret
metadata:
  name: agentops-registry-credentials
  namespace: ho-agentops
spec:
  refreshInterval: 1h
  secretStoreRef:
    name: vault-backend
    kind: ClusterSecretStore
  target:
    name: agentops-registry-credentials
    template:
      type: kubernetes.io/dockerconfigjson
      data:
        .dockerconfigjson: "{{ .dockerconfigjson }}"
  data:
    - secretKey: dockerconfigjson
      remoteRef:
        key: kv/agentops/registry
        property: dockerconfigjson
```

### 6.3 Bind vào ServiceAccount

```yaml
apiVersion: v1
kind: ServiceAccount
metadata:
  name: agentops-api
  namespace: ho-agentops
imagePullSecrets:
  - name: agentops-registry-credentials
```

> Tất cả ServiceAccount trong §2 đều bind `imagePullSecrets` tương tự.

---

## 7. Supply Chain — Cosign Verify

### 7.1 Admission Control

Sử dụng **Kyverno** với cosign verification (hoặc Sigstore Policy Controller):

```yaml
apiVersion: kyverno.io/v1
kind: ClusterPolicy
metadata:
  name: verify-agentops-images
spec:
  validationFailureAction: Enforce
  background: true
  rules:
    - name: verify-cosign-signature
      match:
        any:
          - resources:
              kinds: ["Pod"]
              namespaces: ["ho-agentops"]
      verifyImages:
        - imageReferences:
            - "REGISTRY_PLACEHOLDER/agentops-*"
          attestors:
            - entries:
                - keys:
                    publicKeys: |-
                      -----BEGIN PUBLIC KEY-----
                      <COSIGN_PUBLIC_KEY>
                      -----END PUBLIC KEY-----
          required: true
```

### 7.2 Pre-deploy Verification (CI/CD)

```bash
# Verify image trước khi deploy
cosign verify \
  --key cosign.pub \
  REGISTRY_PLACEHOLDER/agentops-api@sha256:<digest>

# Verify tất cả images trong manifest
for img in $(grep -oP 'image: "\K[^"]+' deployment.yaml); do
  cosign verify --key cosign.pub "$img"
done
```

### 7.3 Policy Rules

1. **Chỉ cho phép** image từ `REGISTRY_PLACEHOLDER/*`.
2. **Bắt buộc** cosign signature hợp lệ.
3. **Reject** image không ký hoặc từ registry khác.
4. Image tag `latest` bị **cấm** trong production — phải dùng digest hoặc semver tag.

---

## 8. Resource Constraints

```yaml
# LimitRange
apiVersion: v1
kind: LimitRange
metadata:
  name: agentops-limit-range
  namespace: ho-agentops
spec:
  limits:
    - type: Container
      default:       { cpu: 500m, memory: 512Mi }
      defaultRequest: { cpu: 100m, memory: 128Mi }
      max:           { cpu: "4", memory: 4Gi }
      min:           { cpu: 50m, memory: 64Mi }
    - type: PersistentVolumeClaim
      max: { storage: 50Gi }
      min: { storage: 1Gi }
---
# ResourceQuota
apiVersion: v1
kind: ResourceQuota
metadata:
  name: agentops-resource-quota
  namespace: ho-agentops
spec:
  hard:
    requests.cpu: "16"
    requests.memory: 32Gi
    limits.cpu: "32"
    limits.memory: 64Gi
    pods: "50"
    persistentvolumeclaims: "20"
    services: "15"
    secrets: "40"
    configmaps: "30"
```

---

## 9. Audit Log Forwarding

### 9.1 Tổng quan

```
kube-apiserver audit policy → Audit logs → OTel Collector → Loki
```

### 9.2 Audit Policy (trích)

```yaml
apiVersion: audit.k8s.io/v1
kind: Policy
rules:
  # Log mọi thay đổi trong ho-agentops namespace ở mức RequestResponse
  - level: RequestResponse
    namespaces: ["ho-agentops"]
    verbs: ["create", "update", "patch", "delete"]
    resources:
      - group: ""
        resources: ["secrets", "configmaps", "serviceaccounts"]
      - group: "apps"
        resources: ["deployments"]
      - group: "rbac.authorization.k8s.io"
        resources: ["roles", "rolebindings"]
  # Log read access to secrets ở mức Metadata
  - level: Metadata
    namespaces: ["ho-agentops"]
    verbs: ["get", "list"]
    resources:
      - group: ""
        resources: ["secrets"]
```

> Chi tiết pipeline OTel → Loki xem [observability-stack.md](./observability-stack.md).

---

## 10. Anti-patterns — KHÔNG BAO GIỜ

| # | Anti-pattern | Lý do |
|---|---|---|
| 1 | Dùng `default` ServiceAccount | Không kiểm soát được quyền; có thể bị escalate |
| 2 | `runAsUser: 0` (root) | Container escape → full node access |
| 3 | Mount `docker.sock` | Cho phép tạo container tùy ý trên host |
| 4 | `hostNetwork: true` | Bypass NetworkPolicy, sniff traffic |
| 5 | `hostPID: true` | Thấy mọi process trên node, kill process |
| 6 | `privileged: true` | Tương đương root trên host |
| 7 | `allowPrivilegeEscalation: true` | SUID binary exploit |
| 8 | Không set resource limits | Noisy neighbor, OOM kill cascade |
| 9 | Image tag `latest` trong production | Không reproducible, không audit được |
| 10 | Skip cosign verify | Supply-chain attack vector |

---

## 11. Verification Commands

### 11.1 Audit Script — Kiểm tra compliance

```bash
#!/usr/bin/env bash
# workload-security-audit.sh — Kiểm tra mọi pod trong ho-agentops tuân thủ baseline
set -euo pipefail
NS="ho-agentops"; FAIL=0

check() { # $1=label $2=jq-filter (returns names of violating resources)
  local result
  result=$(kubectl get pods -n "$NS" -o json | jq -r "$2")
  if [ -n "$result" ]; then echo "  FAIL [$1]: $result"; FAIL=1; else echo "  PASS [$1]"; fi
}

echo "=== Workload Security Audit — $NS ==="
check "no-default-SA" \
  '.items[] | select(.spec.serviceAccountName == "default" or .spec.serviceAccountName == null) | .metadata.name'
check "runAsNonRoot" \
  '.items[] | select(.spec.securityContext.runAsNonRoot != true) | .metadata.name'
check "readOnlyRootFilesystem" \
  '.items[].spec.containers[] | select(.securityContext.readOnlyRootFilesystem != true) | .name'
check "no-privilege-escalation" \
  '.items[].spec.containers[] | select(.securityContext.allowPrivilegeEscalation != false) | .name'
check "no-privileged" \
  '.items[].spec.containers[] | select(.securityContext.privileged == true) | .name'
check "no-hostNetwork-hostPID" \
  '.items[] | select(.spec.hostNetwork == true or .spec.hostPID == true) | .metadata.name'
check "resource-limits" \
  '.items[].spec.containers[] | select(.resources.limits == null) | .name'

# PSA label check
ENFORCE=$(kubectl get ns "$NS" -o jsonpath='{.metadata.labels.pod-security\.kubernetes\.io/enforce}')
if [ "$ENFORCE" != "restricted" ]; then echo "  FAIL [PSA]: enforce=$ENFORCE"; FAIL=1; else echo "  PASS [PSA]"; fi

echo -e "\n=== $([ $FAIL -eq 0 ] && echo 'PASSED' || echo 'FAILED') ==="
exit $FAIL
```

### 11.2 Quick Checks

```bash
# Liệt kê SA đang dùng bởi mỗi pod
kubectl get pods -n ho-agentops -o custom-columns=\
  'POD:.metadata.name,SA:.spec.serviceAccountName'

# Kiểm tra securityContext của deployment
kubectl get deploy -n ho-agentops -o json | \
  jq '.items[] | {name: .metadata.name, podSec: .spec.template.spec.securityContext}'

# Verify image pull-secret tồn tại
kubectl get secret agentops-registry-credentials -n ho-agentops -o jsonpath='{.type}'
# Expected: kubernetes.io/dockerconfigjson

# Verify ExternalSecret sync status
kubectl get externalsecret -n ho-agentops
```

---

## 12. Cross-references

| Tài liệu | Liên quan |
|-----------|-----------|
| [secrets-architecture.md](./secrets-architecture.md) | ESO + Vault setup, secret rotation |
| [network-and-egress.md](./network-and-egress.md) | NetworkPolicy, egress control |
| [image-build-and-promotion.md](./image-build-and-promotion.md) | Image build pipeline, cosign signing |
| [observability-stack.md](./observability-stack.md) | Audit log → OTel → Loki pipeline |
| [production-readiness-checklist.md](./production-readiness-checklist.md) | Pre-deploy checklist bao gồm security items |
| [env-and-secrets-matrix.md](./env-and-secrets-matrix.md) | Danh sách secrets cần inject |

---

*Cập nhật lần cuối: 2026-05-20*
