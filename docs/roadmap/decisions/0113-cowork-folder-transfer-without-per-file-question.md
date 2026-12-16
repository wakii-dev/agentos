# ADR-0113 — Cowork gửi file ra ngoài không hỏi từng file, trong bốn điều kiện

**Status:** Accepted (chủ dự án đồng ý lúc duyệt spec, OQ-2)
**Date:** 2026-12-16
**Decider:** Chủ dự án (Builder)
**Nới:** ADR-0066 (Cowork hỏi người dùng trước mọi việc gửi ra ngoài)
**Spec / issue:** `docs/specs/cowork-folder-transfer.html` D-5 · #3264, #3266

---

## Context

Chính sách trên máy luôn hỏi người dùng khi một việc gửi dữ liệu ra ngoài (`send_external`), kể cả
khi `write_effects = "grant"` (`apps/cowork/src-tauri/src/enforcer.rs`, `decide_effect`). Với một
thư mục vài trăm hồ sơ, luật này thành vài trăm câu hỏi giống nhau. Người dùng sẽ bấm đồng ý theo
thói quen, nên câu hỏi không còn bảo vệ gì.

## Decision

Cowork được gửi một file (`file_upload`) mà không hỏi riêng file đó khi **đủ cả bốn** điều kiện:

1. **Thư mục:** người dùng đã tự chọn thư mục bằng hộp thoại của hệ điều hành, và file nằm ngay
   trong thư mục đó (không qua liên kết mềm, không vào thư mục con).
2. **Nơi nhận:** host của link có trong `allowlist.upload_hosts` của chính sách do máy chủ ký. Chỉ
   vai trò được quản lý thiết bị mới khai danh sách này, theo từng đơn vị. Chỉ https, không theo
   chuyển hướng. Host do nhiều bên dùng chung (S3 công cộng) thì phải khai kèm đoạn đầu đường dẫn
   (`host/kho`), vì chỉ khai host là cho gửi tới kho của mọi bên trên đó. Máy chủ và Cowork cùng kiểm
   (spec D-25, #3293, 2026-12-16).
3. **Duyệt:** bước `folder_transfer` có bước duyệt đứng trước trong quy trình, và lượt chạy đó đã
   được duyệt. Kiểm hai lần: lúc cài quy trình (`tools/mcp_gate.py`) và lúc chạy
   (`activities/folder_transfer.py`).
4. **Quyền máy:** máy có quyền `file.upload`, do chính người dùng bật. Chọn thư mục cho ca làm là
   hành động bật quyền đó (cùng `file.read`, `file.write`); Cowork nói rõ điều này trước và trong
   hộp thoại chọn. Quyền và thư mục còn hiệu lực tới khi người dùng bỏ ở trang Thiết bị.

Thiếu một điều kiện thì việc bị từ chối, không chuyển sang hỏi. `write_effects = "deny"` vẫn chặn
tất cả. Mọi việc gửi ra ngoài khác giữ nguyên luật hỏi của ADR-0066.

## Consequences

### Positive
- Một lần duyệt cho cả thư mục, người duyệt thấy đủ danh sách trước khi gửi.
- Nơi nhận bị giới hạn bằng dữ liệu có chữ ký, không bằng phản xạ bấm nút.

### Negative
- Khai nhầm một host thì mọi quy trình đã duyệt của đơn vị gửi được tới đó. Vì vậy mỗi lần đổi danh
  sách ghi sự kiện audit `device.upload_hosts.updated`.
- Cowork bản cũ không hiểu trường mới. Máy chủ chỉ gửi trường và loại việc mới cho máy đã báo hỗ trợ.

### Neutral
- Bước `folder_transfer` luôn ở mức ủy quyền L3 dù tool xin link chỉ là tool đọc.

## Alternatives Considered

| # | Phương án | Lý do không chọn |
|---|---|---|
| A1 | Hỏi từng file như cũ | Vài trăm câu hỏi giống nhau, không ai đọc |
| A2 | Hỏi một lần cho mỗi lượt ngay trên máy | Trùng với bước duyệt của quy trình, và không hiện được danh sách đầy đủ |
| A3 | Cho gửi tới mọi host mà link trỏ tới | Một link sai hoặc bị sửa sẽ đưa dữ liệu ra ngoài |
