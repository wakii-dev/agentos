# agentos-api-skill — stage 2 done (2026-12-10)

## Thử ghi trên CI (ci-agentos.frt.vn, tài khoản thử dạng mật khẩu, hồ sơ `ci`)
| Bước | Lệnh | Kết quả |
|---|---|---|
| Đọc bảng | `GET /admin/pack-tables/hr_bhxh_insurance_rate_codes?tenant_id=long_chau` | 1.1.0, 3 dòng, gắn HR-12a/b/e/f |
| Lưu version | `POST /admin/pack-tables/hr_bhxh_insurance_rate_codes/versions --write` (thêm dòng `32pt` = 32) | 1.1.1 |
| Xuất bản lại | `POST /workflows/wf_hr_12a.long_chau/republish-latest-tables --write` | `published`, version 2.6.0, `changed: 1.1.0→1.1.1` |
| Kiểm | `GET /workflows/wf_hr_12a.long_chau`, `/versions` | 2.6.0 published; 2.5.1 (seed) là bản trước |

## Trạng thái để lại trên CI
- Bảng `hr_bhxh_insurance_rate_codes` (long_chau) ở 1.1.1.
- `wf_hr_12a.long_chau` ở 2.6.0. `wf_hr_12b/e/f.long_chau` còn gắn bảng 1.1.0 (bảng báo `stale`), chưa xuất bản lại.
- Pack `hr-h6-social-insurance` trong repo vẫn mang bảng 1.1.0 và HR-12a 2.5.1: lần sync sau giữ bản DB (bảng cùng version cùng nội dung là idempotent; quy trình DB mới hơn được giữ).

## T-5
`CLAUDE.md` (Key commands) + `.kiro/steering/rules.md` P7 + ghi chú #3048.

## Chưa làm
Công thức thêm kết nối và chạy run chưa gửi lên CI. Hồ sơ production chưa thử. Chưa mở phiên Claude Code mới để nhìn skill trong danh sách.
