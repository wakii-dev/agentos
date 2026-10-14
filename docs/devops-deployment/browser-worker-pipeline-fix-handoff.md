# Handoff DevOps — `agentops-browser-worker` pipeline deploy fix

> **Cluster:** `fke-ci-finops-agent-9em48zmb` · **ns:** `ho-agentops` · **ngày:** 2026-06-30
> **Repo cần sửa:** `oneclick-v4` (`devops-common/cicd/oneclick-v4`) — chủ yếu **1 file overlay**.
> **Phía code (frt-aix-bo):** đã fix xong + merged `ci` (MR !304 image/launcher, MR !305 api POD_IP). Không cần đụng code nữa.

---

## TL;DR

`agentops-browser-worker` build OK (image `agentops-browser-worker:ci-8185`) nhưng **pipeline `helm upgrade` luôn FAIL** vì bug **duplicate port `http`** trong manifest — đây là gốc khiến service này xưa nay phải **live-patch tay**. Sửa = thêm **1 dòng** `containerPorts.http: 9333` vào overlay. Kèm 2 việc nhỏ (`/dev/shm` tmpfs, ngừng live-patch cũ) + 1 hardening (NetworkPolicy).

| # | Việc | File | Ưu tiên |
|---|------|------|---------|
| P0 | `containerPorts.http: 9333` (gỡ duplicate-port → helm hết fail) | overlay | **BLOCKER** |
| P1 | Ngừng re-apply live-patch image `agentops-worker:ci-7683`; để chart đứng | deployment/cron | Cao |
| P2 | `/dev/shm` tmpfs (chromium renderer) | overlay | Trung bình |
| P3 | NetworkPolicy `:9333` (run-server unauthenticated) | overlay / manifest rời | Hardening |

---

## Bối cảnh (đã verify trực tiếp trên cluster)

- Service `agentops-browser-worker` = pool **`playwright run-server`** ở **:9333**, API `chromium.connect()` tới qua Service.
- Build từ `infra/browser-worker/Dockerfile` (repo `frt-aix-bo`) → image `harbor.frt.vn/frt/agentops-browser-worker:<tag>`. Image **đã đúng** (playwright 1.59 + tini + run-server) sau MR !304.
- Deploy: `helm upgrade --install agentops-browser-worker frt/python-v3 -f .../python-v3.yaml -f .../custom/ci/ho-agentops-browser-worker.yaml`.

**Bằng chứng helm fail** (release v69, v70 — đều `failed`):
```
Upgrade "agentops-browser-worker" failed: cannot patch "agentops-browser-worker" with kind Deployment:
Deployment.apps "agentops-browser-worker" is invalid:
spec.template.spec.containers[0].ports[1].name: Duplicate value: "http"
```

---

## P0 — Gỡ bug duplicate-`http` port  **(BLOCKER)**

### Nguyên nhân
| Nguồn | Port khai báo | name |
|-------|---------------|------|
| Chart base `helm_template/default/nonprod/python-v3.yaml` | **8000** | `http` |
| Deployment đang chạy (đúng với run-server) | **9333** | `http` |
| Service `agentops-browser-worker:80` | `targetPort: http` → container port | — |

`run-server` listen **9333**; Service route `80 → http → containerPort`. Helm 3-way-merge các container port **theo số `containerPort`** → `{http,8000}` (chart) và `{http,9333}` (live) là 2 entry khác nhau → giữ cả hai → **2 port cùng tên `http`** → k8s reject → `helm upgrade` fail, pod mới không bao giờ được tạo.

### Fix — thêm vào `helm_template/custom/ci/ho-agentops-browser-worker.yaml`
```yaml
containerPorts:
  http: 9333
```
→ chart render `http=9333` = live `9333` → merge thành **một** port → helm thành công. Đồng thời khớp Service `targetPort: http` → API tới được run-server.

> ⚠️ Đừng "sửa" bằng cách để chart render 8000 rồi recreate deployment: khi đó Service `80 → http → 8000` nhưng run-server listen 9333 → API **mất kết nối** pool. Port phải là **9333**.

### Verify
```bash
helm history agentops-browser-worker -n ho-agentops | tail -1
#   STATUS = deployed  (không còn 'failed')
kubectl -n ho-agentops get deploy agentops-browser-worker \
  -o jsonpath='{range .spec.template.spec.containers[0].ports[*]}{.name}={.containerPort} {end}{"\n"}'
#   → chỉ MỘT dòng:  http=9333
```

---

## P1 — Ngừng live-patch cũ, để chart đứng

Deployment hiện tại là **live-patch tay** (trước đây set `agentops-worker:ci-7683` + `args` để né bug P0). Sau khi áp P0, pipeline `helm upgrade` sẽ render đúng:
- image `agentops-browser-worker:<tag build>` (KHÔNG phải `agentops-worker`)
- `command: ["/bin/sh","-c","python -m services.runtime.browser_worker"]` (code repo tự exec `tini -s -- playwright run-server` — đã verify live)

**Việc:**
- Không set lại `agentops-worker:ci-7683` / `args` nữa.
- Nếu có cron/script auto-re-apply live-patch sau mỗi deploy → **tắt**.

### Verify
```bash
kubectl -n ho-agentops get deploy agentops-browser-worker \
  -o jsonpath='IMG={.spec.template.spec.containers[0].image}{"\n"}CMD={.spec.template.spec.containers[0].command}{"\n"}'
#   IMG=...agentops-browser-worker:<tag>
#   CMD=[/bin/sh -c python -m services.runtime.browser_worker]

kubectl -n ho-agentops exec deploy/agentops-browser-worker -- sh -c 'cat /proc/1/cmdline | tr "\0" " "; echo'
#   → cây tiến trình có:  tini ... playwright run-server --host 0.0.0.0 --port 9333 --max-clients 16
kubectl -n ho-agentops logs deploy/agentops-browser-worker | grep "entrypoint: exec"
#   → "browser-worker entrypoint: exec /usr/bin/tini -s -- playwright run-server ..."
kubectl -n ho-agentops exec deploy/agentops-browser-worker -- sh -c 'ps -eo stat,comm | grep -c defunct'
#   → 0   (tini reap zombie chromium)
```

---

## P2 — `/dev/shm` tmpfs (chromium renderer)

`/dev/shm` mặc định 64MB → chromium renderer crash/treo khi trang nặng. `run-server` **không** nhận `--disable-dev-shm-usage` (connect không mang launch args), nên **bắt buộc** mount tmpfs.

### Thêm vào cùng overlay `ho-agentops-browser-worker.yaml`
```yaml
extraVolumes:
  - name: dshm
    emptyDir:
      medium: Memory
      sizeLimit: 1Gi
extraVolumeMounts:
  - name: dshm
    mountPath: /dev/shm
```
(Chart generic `frt/python-v3` honor `extraVolumes`/`extraVolumeMounts` — đã xác nhận ở các service khác trong oneclick.)

### Verify
```bash
kubectl -n ho-agentops exec deploy/agentops-browser-worker -- df -h /dev/shm
#   → Size ~1.0G  (không phải 64M)
```

---

## P3 — NetworkPolicy `:9333` (hardening, không gấp)

`playwright run-server` ở `:9333` **không authentication** — pod bất kỳ trong cluster gọi được. Ingress là access-control duy nhất → cần NetworkPolicy chỉ cho `agentops-api` tới `:9333`.

- Nếu chart `frt/python-v3` có value `networkPolicy.*` → bật trong overlay, allow from `app=agentops-api`.
- Nếu chart **không** template NetworkPolicy → apply manifest rời. Tham chiếu shape: `infra/helm/agentops-worker/templates/browser-networkpolicy.yaml` (repo `frt-aix-bo`):

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: agentops-browser-worker-ingress
  namespace: ho-agentops
spec:
  podSelector:
    matchLabels:
      app: agentops-browser-worker
  policyTypes: [Ingress]
  ingress:
    - from:
        - podSelector:
            matchLabels:
              app: agentops-api
      ports:
        - protocol: TCP
          port: 9333
```

---

## Ngoài phạm vi DevOps — POD_IP cho `agentops-api`

Fix routing multi-replica ("browser đứng" khi api >1 replica) đã làm **code-side** (MR !305, merged `ci`): `self_pod_addr()` **tự suy pod IP runtime** khi env vắng. Nên DevOps **không cần** inject `AGENTOPS_POD_IP`.

- **Việc của team code:** build lại `agentops-api` (branch `ci`) để fix lên CI.
- **Tuỳ chọn DevOps (đúng layer, không bắt buộc):** thêm vào overlay api `ho-agentops-api.yaml`:
  ```yaml
  extraEnvVars:
    - name: AGENTOPS_POD_IP
      valueFrom:
        fieldRef:
          fieldPath: status.podIP
  ```
  Code ưu tiên env này; nếu không có thì tự self-discover.

---

## Checklist nghiệm thu (sau P0–P2)

- [ ] `helm history agentops-browser-worker` → `deployed` (hết `failed`)
- [ ] Deployment: image `agentops-browser-worker:<tag>`, command `python -m services.runtime.browser_worker`, **một** port `http=9333`
- [ ] `cat /proc/1/cmdline` → có `tini ... playwright run-server --port 9333`; `defunct = 0`
- [ ] `df -h /dev/shm` → ~1.0G
- [ ] Record từ UI: preview lên, lặp nhiều lần không lag/treo
- [ ] (P3) NetworkPolicy tồn tại, chỉ `agentops-api` tới `:9333`

---

*Nguồn: kiểm tra trực tiếp CI cluster + giải mã helm release v63/v69/v70 + oneclick-v4 catalog/overlay. Liên hệ team AgentOps (KhoiPD) nếu cần làm rõ.*
