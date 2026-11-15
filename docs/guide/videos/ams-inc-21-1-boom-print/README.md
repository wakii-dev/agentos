# Video HDSD — AMS INC-21.1 · Không in được boom giá / hotsale / cấu hình

![thumbnail](thumbnail.png)

| Bản | File |
|---|---|
| Ngang 16:9 (1920×1080) | `ams-inc-21-1-boom-print.mp4` |
| Dọc 9:16 (1080×1920) | `ams-inc-21-1-boom-print-vertical.mp4` |
| Ảnh bìa | `thumbnail.png`, `thumbnail-vertical.png` |

Thời lượng ≈ 2 phút, lồng tiếng tiếng Việt (ElevenLabs "Adam", `eleven_v4`).

## Nội dung
**1. Ticket đủ thông tin** — ticket test FADS-52079 `[AI TEST]` (clone FADS-40114)
Hỏi đáp → «Câu hỏi mới» → gõ `FADS-52079 shop báo không in được boom giá` → thẻ xác nhận (trợ lý tự đọc mã shop + SKU) → «Đồng ý» → trợ lý tra In Bom, PIM, tồn kho → kết quả từng SKU (nhóm boom, giá, CTKM hotsale, «dữ liệu boom cập nhật … (trước khi tạo ticket 311 ngày)») → kết luận: dữ liệu đủ, shop chỉ cần in lại (8b).

**2. Ticket thiếu thông tin** — FADS-33283 (ticket ghi «All shop», không SKU)
Gõ mã ticket → trợ lý báo «Em đã đọc «FADS-33283» nhưng chưa thấy «Mã shop» …» → điền shop + SKU → «Tiếp tục» (video dừng trước khi bấm — không chạy trên ticket thật).

**3. Lỗi thật → chuyển đúng đội** — ticket test FADS-52082 `[AI TEST]` «in ra trắng»
Hỏi + «Đồng ý» → kết luận «Chuyển be-rsa: nghi cấu hình in» → phiếu chuyển team chờ AMS duyệt → người duyệt AMS bấm **«Xem và duyệt» ngay trong khung chat**: xem trước thông tin ticket, ảnh bằng chứng sẽ đính kèm, comment tóm tắt cho đội dự án, giao «Người đội RSA», PL, hạn xử lý → «Đồng ý duyệt» (video dừng trước khi bấm — không ghi Jira).

## Ghi hình
- Môi trường `https://ci-agentos.frt.vn` (dev EKS), `wf_ams_inc_21_1.fptshop` **1.3.2**, sau !519 (#2107), !522 (#2114), !523 (#2113), !524 (#2111). Quay 15/11/2026.
- Tài khoản: nhân viên AMS (SSO «FPTShop») và người duyệt AMS; tên thật đã che («Nhân viên AMS», «Người duyệt AMS», «Người đội RSA»).
- Lượt chạy: `run_75e28f87b9254598` (cảnh 1, 8b), `run_d3ac70e985ce49b7` (cảnh 3, be-rsa, phía người hỏi), cảnh duyệt trong chat quay bằng tài khoản người duyệt được giao của nhân viên số W1. Không ghi gì lên Jira: các phiếu W1-02 chưa duyệt.
- Người duyệt: nhân viên số W1 hiện có danh sách người duyệt được giao (4 người) ⇒ chỉ họ thấy nút duyệt; muốn «AMS ai cũng duyệt» thì người sở hữu W1 gỡ danh sách (config-audit #6/#7).
- Ghi Jira sau duyệt chạy bằng PAT của **Monitor của ticket** trong danh sách `ams_monitors` (spec ams-w1-03-monitor-pat-auto); ticket test không có Monitor trong danh sách nên không quay cảnh ghi.
- Chưa có trong video: nhánh chuyển đội **Dữ liệu** (API tồn kho của môi trường ICT CI trả rỗng — cache Redis chưa nạp tồn) và nhánh **8d** (cần báo cáo MasterdataBomGia).

## Tài liệu liên quan
- Spec `docs/specs/ams-inc-21-1-aegis.html` · handoff `docs/_handoff/ams-inc-21-1-aegis-stage-8-t8-dryrun.md`

## Dựng lại
`source/` = project Remotion (`src/data.ts` timeline, `lines.json` lời thoại, `r-k1…k5.mjs` kịch bản Playwright).
```bash
cd source && npm i
python3 ~/.claude/skills/hdsd-video/scripts/tts.py lines.json public/vo --env <file .env có ELEVENLABS_API_KEY>
npx remotion render src/index.ts Landscape out.mp4 --codec=h264 --crf=20
npx remotion render src/index.ts Portrait out-vertical.mp4 --codec=h264 --crf=20
```
Clip gốc (`public/clips/*.webm`) và 2 file mp4 không commit vào git (nặng).
