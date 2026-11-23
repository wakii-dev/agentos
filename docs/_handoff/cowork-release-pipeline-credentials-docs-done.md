# cowork-release-pipeline — Jenkins credentials thay Vault (docs) — done

> Phạm vi: chỉ tài liệu. Không đụng script, test, `infra/jenkins/*`. Số R/T/OQ không đổi.
> Quyết định (B, 2026-11-20): Jenkins không có plugin HashiCorp Vault (không có `withVault`), nên stage 4 đọc khoá updater và credential S3 từ Jenkins credentials (`withCredentials`). Giá trị hiện ở Vault, IT sao vào Jenkins; Vault vẫn là nguồn gốc khi xoay khoá.

## Credential (tên, không giá trị)
`cowork-updater-key-ci` (Secret text → `TAURI_SIGNING_PRIVATE_KEY`) · `cowork-updater-key-password-ci` (→ `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`) · `cowork-s3-release` (Username with password → `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY`) · chỉ bridge: `cowork-updater-key-prev`, `cowork-updater-key-password-prev` → `COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY(_PASSWORD)`. Biến job `COWORK_UPDATER_KEY_PATH_CI` / `COWORK_UPDATER_PREV_KEY_PATH_CI` không còn; `COWORK_FEED_S3_ENDPOINT_CI` giữ.

## Trước / sau
| Nơi | Trước | Sau |
|---|---|---|
| Spec Changelog, Reviewer Log | — | thêm 1 dòng Changelog cuối bảng và Pass 11 (append-only) |
| Spec R-3, R-4, R-9, R-12, Verification | `withVault` ở stage 4, "không gọi vault" | `withCredentials` ở stage 4; test: credential khoá/S3 chỉ ở stage 4, không plugin Vault |
| Spec §Design 1 (sơ đồ), 3, 4, 5, 9 | Vault path + `withVault` + hai biến path | bảng credential Jenkins; rủi ro còn lại nêu rõ (kho credential Jenkins, Mac dùng chung); code mẫu `withCredentials([...])` |
| Spec §Design 14/15/16/18, T-3/T-5/T-6/T-7/T-8, D-2c/D-5/D-6/D-7, OQ-5/12/15 | đường Vault, quyền Vault, Mac tới Vault | Jenkins credentials; D-5 không còn áp dụng; OQ-5 không còn áp dụng; OQ-12 đổi thành tên credential |
| ADR 0109 | `withVault`, Vault role, "Mac tới Vault chưa kiểm" | giới hạn 4/6, Negative (rủi ro còn lại), Alternatives A9, "Sửa đổi 2026-11-20 (lần 2)" |
| `cowork-release-pipeline.md` A2-A10 | Vault path, `withVault`, biến path | bảng credential Jenkins, mã lỗi đổi sang `updater_key_missing`/`updater_prev_key_missing`, bridge dùng `-prev` |
| `cowork-release-d2-d3-guide.md` 2.1-2.3, 3 | quyền Vault, plugin Vault, biến path | IT tạo Jenkins credentials từ giá trị ở Vault; không cần plugin Vault |
| `cowork-updates-runbook.md` | job đọc Vault, Mac tới Vault | job đọc Jenkins credentials; Vault là nguồn gốc |
| `.kiro/steering/rules.md` P8.1 | "`withVault` chỉ ở stage publish" | "Jenkins credentials ... `withCredentials` chỉ ở stage publish" |
| `CLAUDE.md` | không nhắc Vault cho Cowork | không đổi |

## Còn nhắc Vault (có chủ đích)
Dòng Changelog/Reviewer Log cũ (lịch sử), dòng Changelog và Pass 11 mới, và các câu "giá trị hiện ở Vault, sao vào Jenkins credentials" hoặc đường Vault cho kênh uat/prod/Windows chưa có job.

## Chưa làm / phụ thuộc
Jenkinsfile, scripts, test do agent khác sửa; tài liệu này chỉ mô tả. IT chưa tạo credential (ITBU-12603).
