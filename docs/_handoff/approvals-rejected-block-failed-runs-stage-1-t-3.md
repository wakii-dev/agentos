# approvals-rejected-block-failed-runs — Stage 1 · T-3 (S3 Quyền xem) — handoff

> Spec: `docs/specs/approvals-rejected-block-failed-runs.html` §D-4, R-6. Status trong spec: 🔶 (chờ gate).
> **Chưa chạy được lệnh nào** (shell bị từ chối ở chế độ non-interactive): không có kết quả pytest / ruff / `wc -l` thật. Mọi "xanh" dưới đây là CHƯA KIỂM.

## Files changed

| File | Thay đổi |
|---|---|
| `services/api/_approval_scope.py` | **mới**, 191 dòng |
| `services/api/permissions.py` | +2 quyền trong `_PERMISSION_LIST` (433 → 442 dòng) |
| `services/api/routes_approvals.py` | `_visible_rows` đi qua `scope_rows` (384 → 385 dòng) |
| `services/tests/test_approval_scope.py` | **mới**, 419 dòng |
| `services/tests/test_rbac_matrix.py` | +2 dòng kỳ vọng trong `_EXPECTED_DEFAULTS` |
| `docs/specs/approvals-rejected-block-failed-runs.html` | chỉ ô Status của T-3: ⬜ → 🔶 |

Không migration, không chạm bảng `auto_run_failures` (chỉ dùng tên cột `domain`, `monitor_email` theo §Design).

## Contract (T-4 dùng lại)

Quyền mới (mặc định, sửa được ở `/admin/rbac`, không admin-floor, không open-to-all):

- `approvals.view_domain` = `("ams.lead", "ams.auditor")`
- `approvals.failed_runs.act` = `("ams.lead", "ams.operator", "ams.approver")` (admin luôn được, xử lý trong code)

`services/api/_approval_scope.py` (đều nhận `p: Principal`; đều dùng `membership.is_admin`):

| Hàm | Ý nghĩa |
|---|---|
| `view_domains(p) -> frozenset[str]` | domain mà `p` đọc được: có `approvals.view_domain` **và** rank `lead`/`auditor` trong `authz_evaluator.principal_pairs`. Service principal ⇒ rỗng. Chữ thường. |
| `lead_domains(p)` | như trên nhưng chỉ rank `lead` |
| `domains_of_runs(store, run_ids) -> {run_id: domain}` | MỘT câu SQL (`runs ⟕ workflows.domain`); domain rỗng ⇒ rơi về `definition.domain` của bản đã pin (`_approval_visibility._definition_for`); đọc lỗi ⇒ `""` + warning (ẩn riêng dòng đó, không 500). Chữ thường, `""` = không xác định. |
| `scope_decided(store, p, rows)` | phiếu đã quyết `p` thấy: admin = tất cả; domain ∈ `view_domains`; hoặc `decided_by == p.username` (username rỗng không khớp gì). Giữ thứ tự, không copy dòng. |
| `scope_rows(store, p, rows, pending_filter)` | pending ⇒ `pending_filter` (đường cũ `_only_assigned`, chỉ nhận các dòng pending); còn lại ⇒ `scope_decided`; trả theo thứ tự gốc, khoá theo `approval_id`. |
| `can_release(p, approval, domain, *, leads=None) -> bool` | admin, hoặc `decided_by == p.username`, hoặc `domain ∈ lead_domains(p)`. Auditor không. Batch: truyền `leads=lead_domains(p)` tính một lần (không có thì mỗi lời gọi hỏi ma trận một lần). |
| `failed_run_visible(p, row, *, domains=None)` | `row` cần khoá `domain`, `monitor_email`. Admin; `row.domain ∈ view_domains(p)`; hoặc `lower(strip(p.email)) == lower(strip(row.monitor_email))` (cả hai không rỗng). Service principal không khớp Monitor. Batch: truyền `domains=view_domains(p)`. |
| `can_act(p, row, *, domains=None)` | `failed_run_visible` **và** (admin hoặc `approvals.failed_runs.act`) |

T-4 cần: enrich `scan_block.can_release` ⇒ gọi `domains_of_runs(store, run_ids)` một lần cho cả danh sách, `lead_domains(p)` một lần, rồi `can_release(p, row, domains[run_id], leads=...)`. Với `GET /approvals/failed-runs`: `domains = view_domains(p)` một lần, rồi `failed_run_visible(p, row, domains=domains)` / `can_act(..., domains=domains)` cho từng dòng.

`routes_approvals._visible_rows`: sau `xt.merge(...)` (tenant + cross-tenant giữ nguyên ở trước) thay `return _only_assigned(rows, p)` bằng `scope_rows(store, p, rows, lambda pending: _only_assigned(pending, p))`. List, facets, `_notification_approvals` dùng chung `_visible_rows` nên nhất quán. Tab Chờ duyệt (`status=pending`) trả đúng kết quả cũ (có test so sánh trực tiếp với `_only_assigned` cũ).

## Tests đã viết (chưa chạy)

`services/tests/test_approval_scope.py`, 2 tầng:

- offline (seam `_allowed` = ma trận ở mặc định code, `_pairs` = `virtual_assignments(roles)`, `fetch_rows`): ma trận admin / lead / auditor / operator / approver / lead mảng khác / người thường × approved / rejected / cancelled / miền không xác định; người quyết thấy phiếu của mình; sub rỗng không khớp `decided_by` rỗng; thiếu quyền `approvals.view_domain` ⇒ không thấy; có quyền nhưng rank không phải lead/auditor ⇒ không thấy; ma trận mở rộng cho lead mảng khác; so domain không phân biệt hoa/thường; service principal; đọc domain đúng 1 câu cho cả lô và không đọc khi admin / không có domain / tự quyết; fallback `definition.domain`; definition lỗi chỉ ẩn dòng đó; `scope_rows` (pending chỉ qua luật cũ, giữ thứ tự, không gọi luật cũ khi không có pending, tab pending == luật cũ); `can_release` (admin, lead đúng mảng, lead mảng khác, domain rỗng, auditor, người từ chối); `failed_run_visible` (kể cả email rỗng ≠ `monitor_email` rỗng, khác hoa/thường, NULL, service); `can_act`; dùng lại `domains` cho cả lô không gọi ma trận lại.
- PostgreSQL (`pg_store`): `domains_of_runs` trên bảng thật; `_visible_rows` qua tenant + pending + decided: lead/auditor thấy đúng mảng trong tenant mình, không thấy tenant khác, người thường chỉ thấy phiếu mình quyết, admin thấy mọi tenant, `status=rejected/cancelled`; tab pending bằng đúng `_only_assigned` cũ cho 5 loại người xem.
- `test_rbac_matrix.py`: 2 quyền mới vào `_EXPECTED_DEFAULTS` (test sẵn có kiểm đủ/ không thừa/ ⊆ `VALID_ROLES`).

Không viết test trực tiếp cho `authz_evaluator.authorize` thật (cần cờ `rbac.parameterized` + DB RBAC): các test thay `_allowed` bằng ma trận mặc định của `PERMISSIONS`. `authorize` thật chỉ được chạm khi route chạy (T-4 / E2E).

## Cần quyết định / báo (ngoài FILES TO WRITE của T-3)

1. **`services/tests/test_approval_filters.py` sẽ đỏ** (file không thuộc T-3, đã KHÔNG sửa; gate của T-3 chạy file này). Fixture `seeded` ở đó tạo phiếu đã quyết bởi `alice`/`bob`/`hidden.decider` rồi liệt kê bằng người xem `finance.approver` (không phải admin, không phải người quyết, không có `approvals.view_domain`). Theo R-6(c) người đó giờ không còn thấy các phiếu đã quyết của người khác. Dự kiến đỏ (đọc tĩnh, chưa chạy): `test_route_without_filter_returns_the_rows_of_the_pre_filter_pipeline`, `test_route_priority_group`, `test_route_project_group`, `test_route_ticket_search`, `test_route_decided_by_group`, `test_route_created_group_takes_offset_datetimes`, `test_route_groups_and_together_and_combine_with_status`, `test_route_filter_applies_to_cross_tenant_rows_too`, `test_route_facets_cover_the_visible_rows`, `test_route_facets_ignore_the_filter_parameters`, và có thể vài test facets khác. Đây là hành vi mới theo spec, không phải lỗi của đoạn mã. Cần chọn: (a) thêm file đó vào FILES TO WRITE của T-3 và đổi người xem trong test thành admin / người có quyền (vd cấp `approvals.view_domain` + domain), hoặc (b) B xác nhận hướng khác. Chưa có baseline sạch để chứng minh các test này xanh trước thay đổi.
2. `_visible_rows` đổi cho **mọi** người gọi, gồm `_notification_approvals` (chỉ dùng `status="pending"` ⇒ không đổi).

## Điểm chưa chắc

- **Chưa chạy gì**: không pytest, không ruff, không đo `wc -l` bằng lệnh (số dòng ở trên đo bằng `grep -c`). Cần chạy gate T-3 trên EKS.
- **SQL kiểm `workflows.domain` trên DB dev: KHÔNG chạy** (đúng chỉ thị; Claude chạy). Phần mã đã giả định `workflows.domain` có `ams` cho quy trình AMS; nếu cột trống mà `definition.domain` cũng trống thì phiếu chỉ admin + người quyết thấy.
- `test_approval_scope.py` PG: giả định `store.create_run(..., {"chain": tenant}, ...)` gán `tenant_id` cho run và `create_approval` thừa hưởng (theo mẫu `test_approval_filters.py`), và `set_run_status("awaiting_approval")` rồi `"cancelled"` đóng phiếu pending thành `cancelled` (mẫu `test_approval_run_ended.py`).
- Phạm vi "lead của domain" lấy theo `principal_pairs` (cùng khuôn `routes_feedback._lead_domains`): người có `ams.lead` cộng một vai `hr.auditor` thì đọc được cả `hr` khi có quyền `approvals.view_domain`, vì quyền không gắn với từng cặp. Đúng spec D-4, nhưng rộng hơn "chỉ mảng của vai đang giữ quyền".
- `decided_by` là người quyết cuối. Với phiếu quorum, người đã ký duyệt nhưng không phải người đóng quorum không thấy phiếu (spec ghi đúng `decided_by`, không dùng `signatures`).
- Mỗi lần `_visible_rows` gọi `authorize(p, "approvals.view_domain")` có telemetry (như `routes_feedback._allowed`), mỗi lần list/facets/poll thêm một lần ghi metric quyết định. Có thể đổi `_telemetry=False` nếu thấy ồn.
- `_definition_domain` bắt `Exception` rộng (log + trả `""`): một definition hỏng chỉ ẩn dòng của nó với lead. Nếu muốn fail-loud thì bỏ try/except (đổi lại: một run hỏng làm 500 cả hộp thư).
