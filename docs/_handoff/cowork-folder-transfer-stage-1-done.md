# cowork-folder-transfer · stage 1 (T-1 … T-6) — done

> Spec: `docs/specs/cowork-folder-transfer.html` · ADR-0113 · Issues #3264–#3268
> Nhánh `feat/3264-cowork-folder-transfer` . Chưa chạy E2E trên CI (T-7).

## Contract

| Cửa | Hình dạng |
|---|---|
| `POST /devices/{id}/client` | Cowork báo tính năng. Máy chưa báo `folder_transfer` không nhận trường hay loại việc mới |
| `GET/PUT /devices/upload-hosts` | host được gửi tới, theo đơn vị; chỉ vai trò quản lý thiết bị |
| `POST /devices/jobs/{id}/folder` | `{device_id, root}`: cấp thư mục vừa chọn và cho việc chạy |
| Bước `edge_dispatch` `kind=file_list` | vào `{done_dir}`; ra `{job_id, device_id, grant_id, count, files[{name, bytes, modified_at}], done_dir, …}` |
| Bước `folder_transfer` | vào `folder_job` (`${<bước đọc>.job_id}`), `files`, `skipped`, `skipped_label`, `to_fix`, `server`, `tool`, `destination` (bắt buộc), `arguments`, `argument_fields`, `url_field`, `headers_field`, `max_bytes`, `rate_per_minute`, `timeout_s`; ra `{count, done, skipped, to_fix, failed, rows[]}` |
| `for_each.batch` | gọi một lần cho mỗi nhóm tối đa N mục; gộp bằng `gather`, bước sau đọc `${<bước>.<tên trong gather>}` |
| Bước duyệt trước `folder_transfer` | phải khai guard và không dùng `amount_expr`. Cách đơn giản nhất là `guard: "True"`; guard trùng hoặc được suy ra từ guard của bước gửi cũng được. Thiếu bước duyệt hoặc thiếu guard đều bị từ chối `ERR_MCP_APPROVAL_REQUIRED` |

## Kiểm chứng

- Server: `test_folder_transfer_devices.py`, `test_folder_transfer_steps.py`, `test_folder_transfer_run.py`,
  `test_for_each_batch.py`.
- Cowork: `cargo test` (575 test thư viện + bộ tích hợp), clippy, vitest (483).
- Hồi quy máy chủ (các file test có chạm tool, việc trên máy, chính sách, migration, OpenAPI): 3.296 đạt,
  27 đỏ. Cả 27 cũng đỏ trên bản gốc sạch.
- Rà độc lập hai lượt: không còn P0, P1, P2 nào mở. Xem Reviewer Log của spec.

## Còn lại

- T-7: hệ thống đích giả lập và E2E trên CI, sau khi nhánh được deploy.
- Thử hộp thoại chọn thư mục và lệnh chuyển file trên máy Mac và Windows thật.
- T-8 (aegis #576), T-10 (#3269), OQ-1, OQ-3 chờ bên ngoài.
