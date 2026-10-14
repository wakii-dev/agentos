# Handoff — admin.platform cross-tenant RBAC + recording test-run (heartbeat / step-progress / crash)

> **Cluster:** `fke-ci-finops-agent-9em48zmb` · **ns:** `ho-agentops` · **KC (auth thật):** `https://ci-keycloak.frt.vn` · **ngày:** 2026-07-01
> **kubeconfig:** `env-ci/ci-finops-agent-9em48zmb-kubeconfig` (gitignored). Creds CI: `env-ci/ci-agentops.txt` (gitignored — chứa nhiều secret sống).
> **Nhánh:** tất cả đã merged `ci`. Chờ pipeline oneclick-v4 build+deploy tag mới cho **!314**.

---

## TL;DR — cần làm ngay

| # | Việc | Trạng thái |
|---|------|-----------|
| 1 | **Deploy lại `agentops-api` + `agentops-ui`** từ `ci` (có !314 crash-fix) | ⏳ **BLOCKER** — UI test-run đang crash tới khi lên |
| 2 | Xác nhận `AGENTOPS_DEV_FULL_ACCESS_ENABLED=1` nằm trong **helm values CI** (không chỉ live-patch) | ⚠️ cần verify độ bền |
| 3 | Gỡ role TEMP `dev.full_access` + tắt kill-switch **khi xong UAT** | 📌 nhắc |

---

## 1. Bối cảnh — 2 Keycloak (gotcha #1, mất nhiều giờ)

- **In-cluster keycloak** pod: `KC_HOSTNAME=aix-ci-keycloak.frt.vn` (ingress duy nhất trong cluster). kcadm vào pod này = **SAI chỗ**.
- **App auth thật** dùng issuer `ci-keycloak.frt.vn` (settings `keycloak_issuer`, `iss` của mọi token). **KHÔNG ở trong cluster này** (không ingress). Admin creds ở `env-ci/ci-agentops.txt` (`admin / …`, realm master).
- ⇒ Mọi thao tác role/user phải trên **`ci-keycloak.frt.vn`**. API pod reach được host này (JWKS egress) → gán role qua admin REST (`admin-cli` password grant → `POST /admin/realms/ho-agentops/...`) chạy từ API pod.

## 2. Các thay đổi đã merge `ci`

| MR | Nội dung | Service | Deploy |
|----|----------|---------|--------|
| !309 | admin.platform VIEW cross-tenant team/workflow/run **detail** (read-only bypass) | api | ✅ live (ci-8259+) |
| !304/!305 (DevOps) | browser-worker image/launcher + POD_IP; overlay fix duplicate-port `http:9333` | browser-worker | ✅ live (ci-8324) |
| !312 | **fix heartbeat PG**: `jsonb_build_object('heartbeat_at', %s::text)` — untyped param → `IndeterminateDatatype` mỗi tick → replay chết kẹt "running" 90′ | api | ✅ live (ci-8323) |
| !313 | **live step-progress**: replay đẩy `steps_completed/current_step_seq` qua dict chia sẻ → heartbeat tick (20s→5s) stamp vào `test_result`; FE spinner theo `seq` | api + ui | ✅ live |
| !314 | **fix crash** do !313: running payload thiếu `screenshots` → FE `.screenshots.length` trên undefined → error boundary. Backend payload đủ shape + FE optional-chaining | api + ui | ⏳ **CHỜ DEPLOY** |

## 3. Recording cross-tenant cho admin (TEMP, chỉ UAT)

- Recording READ endpoints scope cứng `tenant_of(p)`; admin.platform có perm `recording.manage` nhưng khác tenant → 404. **Không** có `is_admin` bypass như team/workflow.
- Mở qua cơ chế TEMP `dev.full_access` (`_dev_full_access.py`, commit 072362e4) — cần **CẢ HAI**:
  1. kill-switch env `AGENTOPS_DEV_FULL_ACCESS_ENABLED=1` (đã set; verify còn sau deploy),
  2. realm role `dev.full_access` trên **ci-keycloak** gán cho `admin.platform` (đã tạo+gán; role tự tạo tay, KHÔNG nằm trong VALID_ROLES).
- **Vault tenant-gate tuyệt đối** (`session_vault.py:166` `tenant mismatch`) — KHÔNG có admin bypass (chỉ ownership-gate mới có). ⇒ **test-run cross-tenant phải dùng session THUỘC tenant của recording**, không phải session của admin. FE session picker chỉ hiện `status='captured'` và không hiện owner/tenant → dễ chọn nhầm (403 tenant mismatch). Chọn đúng session cùng tenant recording thì chạy.

## 4. Verify đã làm (trên ci-8323/8324, TRƯỚC !314)

| Item | Kết quả |
|------|---------|
| admin GET team/workflow/run detail cross-tenant | ✅ 200 (workflow `usecase5_web_export`) |
| admin GET recording cross-tenant | ✅ 200 (`rec_f7803987f853`) |
| heartbeat_at nhích mỗi 5s khi replay | ✅ (0 `IndeterminateDatatype`) |
| step-progress backend: `steps_completed`/`current_step_seq` nhích live | ✅ (seq=11 do session_phase_end bỏ 11 bước login) |
| browser-worker run-server `:9333` up, pool được API dùng | ✅ |
| **FE render running result** | ❌ **crash** → root của !314 (đã fix, chờ deploy) |

## 5. Open items / follow-up

- **[P1] Retire `dev.full_access`** bằng hướng bền: thêm `is_admin` read-bypass cho recording READ + endpoint list-session scoped theo tenant-của-recording (hiện `GET /sessions` admin trả mọi tenant nhưng picker lọc `captured` + không show tenant). Khi có, gỡ role TEMP + kill-switch.
- **[P2] Recording `report_frt` fail ở bước "Xuất Excel"** (`Element is not visible`) — lỗi selector/recording, KHÔNG liên quan hạ tầng. Cần re-record hoặc sửa selector/wait bước Xuất Excel.
- **[P2] Stranded run `rec_1eb774a49c9d`** kẹt "running" (task chết trước khi !312 lên) — tự hết sau ~90′ hoặc reset tay: `UPDATE agent_recordings SET test_result = test_result || jsonb_build_object('status','failed'::text,'error','stranded reset'::text) WHERE id='rec_1eb774a49c9d' AND test_result->>'status'='running'`.
- **[P3] FE session picker**: hiện owner+tenant, scope theo tenant recording khi admin oversight cross-tenant.
- **Bảo mật**: `env-ci/ci-agentops.txt` chứa secret sống (DB/S3/vault/KC admin) — đã hiện trong phiên làm việc; nếu log/transcript share ra ngoài, cân nhắc rotate.

## 6. Lệnh verify sau deploy !314

```bash
export KUBECONFIG=env-ci/ci-finops-agent-9em48zmb-kubeconfig
# images mới (api+ui > ci-8323/8321)
kubectl get deploy -n ho-agentops -o custom-columns='NAME:.metadata.name,IMAGE:.spec.template.spec.containers[0].image,READY:.status.readyReplicas'
# kill-switch còn ON?
kubectl exec -n ho-agentops deploy/agentops-api -- python -c "from services.api.config import settings; print(settings.dev_full_access_enabled)"
# E2E: login admin.platform trên UI → mở recording (đúng tenant session) → Test run:
#   - trang KHÔNG lỗi trong lúc running (fix !314)
#   - các step ở trên có spinner "đang chạy" nhích dần; heartbeat_at advance
```
