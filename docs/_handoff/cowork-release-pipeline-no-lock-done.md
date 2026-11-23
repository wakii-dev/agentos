# cowork-release-pipeline no-lock — done

B 2026-11-20: Jenkins không có plugin Lockable Resources (build #2: `Invalid option type "lock"`). Jenkinsfile đã bỏ `lock('mac-studio-signing')`; phần này chỉ đồng bộ tài liệu.

Tệp đổi (chỉ tài liệu):
- `docs/specs/cowork-release-pipeline.html`: R-1, sơ đồ + aria-label, §Design 1/4/5/9, AD-21, AD-28, bảng plugin, T-5, Verification R-1, OQ-6, OQ-18, D-2; thêm dòng Changelog và Pass 10. Dòng cũ của Changelog/Reviewer Log giữ nguyên (lịch sử).
- `docs/roadmap/decisions/0109-desktop-release-native-runners.md`: giới hạn 3, rủi ro còn lại, phần chưa kiểm, danh sách tệp.
- `docs/devops-deployment/cowork-release-pipeline.md`, `cowork-release-d2-d3-guide.md`.
- `cowork-updates-runbook.md`: không có chỗ nhắc lock, không đổi.

Rủi ro còn lại giữ: job có thể chạy cùng lúc với build mobile trên cùng Mac (4 executor); cách ly dựa vào stage 1-3 không có bí mật và bước dọn. OQ-18 còn mở: cùng user macOS với job mobile.
