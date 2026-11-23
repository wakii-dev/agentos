# cowork-release-pipeline — all stages on MacStudio-iOS-Agent (docs) — done

Quyết định B 2026-11-20: cả 5 stage của job `cowork-release-ci` chạy trên `MacStudio-iOS-Agent`; không agent Linux. Chỉ sửa tài liệu. Công cụ trên Mac nằm trong `~/cowork-tools` (lệnh cài: `docs/_handoff/cowork-release-pipeline-all-on-mac-code-done.md`, do agent code viết).

| File | Trước | Sau |
|---|---|---|
| ADR 0109 | Giới hạn 4: không bao giờ có khoá updater/S3 trên Mac. 5: artifact "rời Mac". 6: phần còn lại ở Linux. Mục "agent linux không tới được Vault". | Dòng "Sửa đổi 2026-11-20". Giới hạn 4: stage build không có khoá/S3/Vault. 5: artifact giữa các stage. 6: cùng Mac, tách theo stage, `withVault` chỉ stage 4 sau version gate, Vault role chỉ hai path. Rủi ro còn lại mới (bộ nhớ/env, user cục bộ khác, giảm nhẹ), thêm A8 (agent Linux cho publish, bị loại vì B chọn đơn giản) và điều kiện xem lại (d2). Status giữ "Accepted — B ký 2026-11-20". |
| Spec | R-1, R-4, R-9, §Design 2/4/5/9, sơ đồ, T-4, T-5, T-7, D-2a/2c/5, OQ-15 nói publish ở agent `linux`, image Docker | Mọi stage `MacStudio-iOS-Agent`, không Docker, công cụ `~/cowork-tools`; OQ-15 đã chốt; Changelog thêm dòng cuối; Reviewer Log thêm Pass 9. Số R/T không đổi. |
| `cowork-release-d2-d3-guide.md` | Bảng 2.1 có hàng "Agent Linux"; việc IT gồm nhãn Linux/Docker | Hàng Linux bỏ; IT: tạo job, cấp đọc Vault 2 path, bảo đảm Mac tới Vault (chưa kiểm) và S3 (đã kiểm) |
| `cowork-release-pipeline.md` | Stage 1,2,4,5 nhãn Linux (OQ-15), `minisign_missing` ở agent Linux | Tất cả `MacStudio-iOS-Agent`; `aws`/`minisign` ở `~/cowork-tools/bin` |
| `cowork-updates-runbook.md` | "ký updater và upload trên agent Linux" | "tất cả các stage chạy trên MacStudio-iOS-Agent"; quyền Vault nêu path và trạng thái kiểm |
| `.kiro/steering/rules.md` P8.1 | "Job build macOS trên agent MacStudio-iOS-Agent" | "Mọi stage chạy trên MacStudio-iOS-Agent (không agent Linux)…" (P2.4 không đổi: chỉ trỏ P8.1) |
| `CLAUDE.md` | "macOS on MacStudio-iOS-Agent" | "all stages run on MacStudio-iOS-Agent (no Linux agent)" |

Chưa kiểm: Mac `MacStudio-iOS-Agent` tới được Vault (D-5). Tới S3: đã kiểm qua job mobile.
