# cowork-release-pipeline — App Center (docs) — done

> Phạm vi: chỉ tài liệu. Không đụng script, test, `infra/jenkins/*` (agent khác sửa song song).
> Quyết định (B, 2026-11-23): job `cowork-release-ci` phân phối bản macOS qua App Center của công ty (như job mobile của mRSA) bằng `.zip` của `.app` đã ký. AppId/OsId/base URL là tham số job, điền sau. ci và prod là hai job riêng (chỉ ci bây giờ). Feed S3 (Tauri updater) là target `s3-feed`, mặc định tắt.

## Lệch so với yêu cầu (cần biết)
Spec đã có T-9 (review senior, G8/G9). Để giữ số cũ, task script + zip là **T-10** và task tham số job/stage là **T-11** (yêu cầu ghi T-9/T-10). Tên file test `scripts/ci/tests/test_cowork_appcenter.py` là tên dự kiến, chưa kiểm là agent code đặt đúng tên. OQ mới: OQ-23…OQ-26.

## Trước / sau
| Nơi | Trước | Sau |
|---|---|---|
| Spec Changelog, Reviewer Log | — | thêm dòng 2026-11-23 cuối bảng và Pass 12 (append-only) |
| Spec R-1, R-3, R-4, R-5, R-9 | job luôn build + ký updater + publish feed S3; khoá updater/S3 ở stage 4 | nói rõ: mặc định target `appcenter` (stage 1, 3, "4 · App Center"; không khoá/credential S3); chuỗi S3 thuộc `s3-feed` tùy chọn |
| Spec R-15 (mới), §Design 20 (mới) | không có | yêu cầu + tiêu chí; 4 lời gọi API, tham số job, mã lỗi, vì sao không credential, ci/prod hai job |
| Spec §Design 4, 5, 9 | bảng stage / ký updater / bí mật chỉ nói S3 | thêm hàng stage "4 · App Center", đoạn "Target phát hành", ghi chú các hàng 2/4/5 và đoạn khoá chỉ áp dụng `s3-feed`; rủi ro Jenkins credentials chỉ khi `s3-feed` |
| Spec Tasks, Verification, OQ | T-1…T-9, OQ-1…OQ-22 | thêm T-10, T-11; T-9 phụ thuộc thêm T-10, T-11; hàng Verification R-15; OQ-23…OQ-26 |
| ADR 0109 | rủi ro khoá updater/S3 qua Mac áp dụng mặc định | dòng "Sửa đổi 2026-11-23": đường mặc định không cần bí mật; rủi ro đó chỉ áp dụng `s3-feed` |
| `cowork-release-pipeline.md` | chỉ mô tả đường S3 | ghi chú đầu phần A + mục A12 (luồng 4 lời gọi, bảng tham số, bảng mã lỗi `appcenter_*`/`zip_*` và cách xử lý, IT phải làm gì) + OQ-23…26 ở A11 |
| `cowork-release-d2-d3-guide.md` | IT phải tạo credential khoá updater/S3 | ghi chú: target `appcenter` IT không làm gì ngoài notary; bước credential S3/khoá chỉ khi `s3-feed` |
| `cowork-updates-runbook.md` mục 2 | macOS ci luôn ghi feed S3 | ghi chú đầu mục: mặc định App Center; feed S3 chỉ khi `s3-feed` |
| rules P8.1, P2.4; CLAUDE.md | "chỉ publish lên feed ci khi version tăng", khoá/S3 ở stage publish | mệnh đề App Center (như mRSA, tham số job), feed S3 tùy chọn, ci/prod hai job |

## Chưa kiểm / còn mở
Chưa gọi App Center nào (hợp đồng API lấy từ đọc script và log job mobile ngày 2026-11-23, theo yêu cầu). AppId, OsId macOS, việc App Center nhận `.zip`, App Center không-prod hay prod cho ci, và đường tự cập nhật trong app (OQ-23…OQ-26) đều chưa chốt. Mục A12 nằm trước A11 trong file (đánh số giữ để không đổi tham chiếu A11). Không có host/URL nội bộ nào ghi vào repo.
