# CI — bật "Kiểm tra và tạo đơn nghỉ phép" qua aegis

> **Spec:** `docs/specs/leave-request-aegis.html` · **ADR:** 0095, 0096 · **MR:** !64 (nhánh `feat/leave-request-aegis` → `ci`)
> **Cluster:** CI, namespace `agentos`. Chỉ làm **sau khi MR !64 đã merge vào `ci`** và pipeline deploy api/worker xong.

## Việc 1 — `env.ci` (api **và** worker)

Mọi key thêm vào repo DevOps `ci-configuration/bo/<service>.git` (`env.ci`). Không `kubectl set env` riêng lẻ (rules §5.10).

| Key | Giá trị | Service | Vì sao |
|---|---|---|---|
| `AGENTOS_MCP_AEGIS_BASE_URL` | CI: `http://ci-aegis.frt.local` (`frt.local` là mạng nội bộ, chỉ phục vụ `http`; `https` trả cert tự ký của ingress, không dùng) | api, worker | Seed đổi `base_url` của hai server `lc-leave` / `lc-leave-request` thành `<giá trị>/mcp/<server>` (`workforce_seed/writers._aegis_base_url`). Đổi giá trị ⇒ pack sync cài lại pack ở lần deploy kế (URL nằm trong fingerprint); refresh danh mục và lời gọi tool luôn dùng giá trị env, không dùng URL cũ trong dòng |
| `AGENTOS_MCP_HTTP_INTERNAL_SUFFIXES` (chỉ khi gọi aegis bằng `http`) | `.frt.local` | api, worker | Cho phép `http://ci-aegis.frt.local` qua luật `assert_safe_mcp_base_url` (ADR-0097). Prod không đặt |
| `AGENTOS_MCP_CA_BUNDLE` (chỉ khi aegis là `https` với cert tự ký) | đường dẫn PEM CA nội bộ đã mount, vd `/etc/agentos/ca/frt-internal-ca.pem` | api, worker | Cert của `ci-aegis.frt.local` tự ký (TD-1894). Không có CA ⇒ lỗi kết nối `http`. Đường dẫn khai mà không tồn tại ⇒ lỗi `policy` |

Mount CA: Secret hoặc ConfigMap chứa PEM của CA nội bộ, mount read-only vào cả api và worker tại đường dẫn trên.

**Gọi aegis bằng `http`:** chỉ được khi host là tên Service trong cụm (`*.svc.cluster.local`, luật `tools/mcp_credentials_url.assert_safe_mcp_base_url` — request mang Bearer của nhân viên). Khi đó đặt `AGENTOS_MCP_AEGIS_BASE_URL=http://<service>.<ns>.svc.cluster.local[:port]` và bỏ trống `AGENTOS_MCP_CA_BUNDLE`. Host khác với `http` bị từ chối lúc seed (`insecure_scheme`) — trừ host dưới hậu tố khai trong `AGENTOS_MCP_HTTP_INTERNAL_SUFFIXES` (ADR-0097; CI dùng `.frt.local`, Bearer đi chữ thường qua LAN — rủi ro đã chấp nhận).

**Yêu cầu phía aegis:** CI aegis phải đã giao bản kong-routes có hai server `lc-leave` (đọc) và `lc-leave-request` (ghi) — commit `f59d436`, delivery thủ công `kong-routes:deliver-ci` — và use case của `agentops-web` phải được cấp cả hai server trên Console.

Kiểm 3 tầng (§5.10):
```bash
for d in agentos-api agentos-worker; do
  kubectl -n agentos get deploy $d -o json | grep -E 'AGENTOS_MCP_(AEGIS_BASE_URL|CA_BUNDLE)'   # direct-env có ghi đè không
  kubectl -n agentos exec deploy/$d -c python -- sh -c 'echo $AGENTOS_MCP_AEGIS_BASE_URL; ls -l "$AGENTOS_MCP_CA_BUNDLE"'
done
```

## Việc 2 — seed pack `hr-leave-request` (tự động từ 1.3.1)

```bash
kubectl -n agentos exec deploy/agentos-api -c python -- \
  python scripts/seed_worker_pack.py --pack hr-leave-request --tenant long_chau
```
Từ 1.3.1 pack nằm trong `packs/sync/manifest.json` (`workers`) và khai `tenant_id=long_chau`, nên pack-sync tự nạp sau deploy (`AGENTOS_PACK_SYNC_MODE=auto`); lệnh trên chỉ để nạp tay khi sync tắt.
Chạy lại lần 2 phải không lỗi (idempotent). Kết quả mong đợi: hai server `lc-leave` (`getLeaveTypes`, `getLeaveRequests`) và `lc-leave-request` (`createLeaveRequest`, `getEmployeeWarehouses`, `getSubstituteEmployees`), cả hai `transport=aegis`, `base_url=<AGENTOS_MCP_AEGIS_BASE_URL>/mcp/<server>`; `createLeaveRequest` = write, **L2**, không destructive.

## Việc 3 — refresh catalog từ aegis

Trang quản trị "Kết nối hệ thống" ⇒ làm mới, hoặc `POST https://<host CI>/api/admin/mcp/refresh` (route `services/api/routes_mcp_servers.py`, quyền admin). Sau refresh, `createLeaveRequest.input_schema` vẫn còn `x-agentos-date-format` và `x-agentos-options-from` (giữ bởi `mcp_contract_keys`). Nếu metric `agentos_mcp_contract_keys_dropped_total{server="lc-leave-request"}` tăng thì aegis đã đổi tên trường; báo lại đội AgentOS.

## Việc 4 — smoke (người có tài khoản nhân viên thật, OQ-6)

Đăng nhập portal CI bằng tài khoản nhân viên (realm `ain-dev`), trong chat:
1. "Cho em xem các loại phép" ⇒ danh sách loại phép thật.
2. "Cho em xem đơn nghỉ phép của em" ⇒ danh sách đơn (hoặc "(không có)").
3. "Em xin nghỉ phép năm từ <ngày> đến <ngày>, lý do: test AgentOS" ⇒ form điền sẵn ⇒ xác nhận ⇒ "đã nộp" (hoặc lỗi kèm `mess` của Inside).
4. **Huỷ đơn thử đó thủ công trong Inside.**

Ghi kết quả (mã trạng thái, số mục; **không** ghi tên, mã nhân viên hay lý do) vào `docs/_handoff/leave-request-aegis-stage-4-done.md`.

## Rollback

```bash
kubectl -n agentos rollout undo deployment/agentos-api
kubectl -n agentos rollout undo deployment/agentos-worker
```
Gỡ hai key ở Việc 1 khỏi `env.ci` nếu rollback hẳn. Pack 1.2.0 không seed lại được (phiên bản bất biến), nên muốn quay lại thì seed bản sửa có `pack_version` mới.
