# cowork-release-pipeline — stage 2, quyết định A (tài liệu) — done

Docs only. Không sửa script, test, `infra/jenkins/*`. Không commit.

## Files
- `docs/specs/cowork-release-pipeline.html`: Changelog (hàng 2026-11-20), §Context (Mac cho build), R-9, §Design 1, 5, 9, 16, AD-21, T-3, D-10, Verification R-9, OQ-17 (chốt), OQ-18 (chốt một phần), OQ-21, OQ-22 mới, Reviewer Log Pass 6.
- `docs/devops-deployment/cowork-release-pipeline.md`: A2 (stage 3), A4 (sự thật Mac), A4a mới (mở khoá keychain), A5 (credential, biến), bảng lỗi, A11.
- `docs/devops-deployment/cowork-release-d2-d3-guide.md`: bảng máy, mục 2.1, 2.2 (bước 2a).
- `docs/devops-deployment/cowork-updates-runbook.md`: dòng Agent macOS.
- `docs/roadmap/decisions/0109-desktop-release-native-runners.md`: Context, giới hạn 4, rủi ro còn lại của quyết định A, A6/A7, Implementation Tasks.

## Quyết định tự đưa ra
- Bỏ hẳn đường `.p12` dự phòng (thay vì giữ "không dùng") và ghi nó là phương án bị loại A6 trong ADR.
- OQ-22 (mật khẩu keychain của nhóm mobile lộ trong log của họ) tách riêng khỏi OQ-21; không ghi giá trị.
- "Cùng user với job mobile" ghi là suy ra (inferred) từ khớp đường dẫn workspace.
- Reviewer Log: thêm Pass 6 (log có mẫu append-only). Các hàng Changelog/Pass cũ giữ nguyên.
- Hai exit gate đầu (`updater_not_configured`, `--channel ci` ở runbook) đã rỗng từ trước, không cần sửa.
- Chưa kiểm: nội dung thật của `cowork-macos-build.sh` (orchestrator viết song song); docs theo hợp đồng đã giao.
