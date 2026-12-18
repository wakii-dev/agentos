# cowork-folder-transfer · stage 2 (T-11, T-12, T-13) — done

> Spec: `docs/specs/cowork-folder-transfer.html` R-11…R-13, D-24…D-36 · ADR-0113 · #3293
> Nhánh `feat/3293-cowork-folder-transfer`. Chưa chạy E2E trên CI (T-7), chưa phát hành lại Cowork (T-14).

## Contract

| Cửa | Hình dạng |
|---|---|
| `external_upload` (việc `file_upload`) | thêm `method` (`PUT` mặc định, `POST`), `fields` (tối đa 30), `file_field` |
| `upload_hosts` | nhận thêm `host/đoạn[/đoạn…]`; máy chưa báo `folder_transfer_form` không nhận mục có đường dẫn |
| Tính năng Cowork | `folder_transfer_form` |
| Bước `folder_transfer`, đọc câu trả lời xin link | `url_field`, `headers_field`, `method_field` (mặc định `method`), `form_field` (`fields`), `form_file_field` (`file_field`) |
| Bước `folder_transfer`, `confirm` (tùy chọn) | `{tool, arguments, argument_fields, receipt_fields, not_received_codes}`; tool cùng `server`, ghi tên cố định; `receipt_fields` = `{tham số: đường dẫn trong câu trả lời xin link}`, bắt buộc |
| Việc `file_move` | thêm `confirmed` `{bytes, modified_at}`, chỉ tới máy đã báo `folder_transfer_form` |
| `file_transfers` | trạng thái `confirmed`, cột `receipt` (JSONB), `wire_id` |

Ví dụ cho hai tool aegis của HR-17 (tên do aegis báo, chưa có trên CI):

```json
{"server": "lc-employee-file-write", "tool": "createEmployeeFileUploadUrl",
 "arguments": {"category": "GKSK2026"}, "argument_fields": {"employeeCode": "ma_nv"},
 "url_field": "upload.url", "method_field": "upload.method",
 "form_field": "upload.fields", "form_file_field": "upload.fileField",
 "confirm": {"tool": "confirmEmployeeFile", "arguments": {"category": "GKSK2026"},
             "argument_fields": {"employeeCode": "ma_nv"},
             "receipt_fields": {"fileId": "fileId"}, "not_received_codes": ["FILE_NOT_FOUND"]}}
```

## Đã kiểm

- Máy chủ: 219 test của phần gửi file xanh (EKS). Hồi quy rộng (mcp, aegis, devices, migrate…): 4.571 xanh,
  20 đỏ và 5 lỗi nạp. Chạy lại các file đó trên `ci` sạch và trên nhánh: danh sách đỏ trùng hoàn toàn.
- Cowork: 585 test và clippy xanh trên Linux. edge-gateway: test xanh.
- Rà độc lập: Pass 4, 5 và phần chênh trong spec; không còn lỗi mở.
- Chưa kiểm: nơi nhận thật, máy Mac và Windows, E2E trên CI.

## Còn lại

- T-7: hệ thống đích giả lập và E2E trên CI, sau khi nhánh được deploy.
- T-14: phát hành lại Cowork kênh ci (bản 1.0.4 chưa gửi được form).
- Server `lc-employee-file-write` chưa khai trong gói quy trình HR: làm khi aegis có tool trên CI.
- Khai host kèm bucket cho đơn vị ở `PUT /devices/upload-hosts`.
- Thứ tự phát hành: api, worker và edge-gateway lên bản mới trước; sau đó mới khai host kèm bucket; Cowork
  sau cùng. Cowork mới nối vào máy chủ cũ thì chỉ được ghi nhận `folder_transfer_form` ở lần kết nối sau.
