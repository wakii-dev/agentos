# Video HDSD — AMS INC-21.1 · Không in được boom giá / hotsale / cấu hình

![thumbnail](thumbnail.png)

| Bản | File |
|---|---|
| Ngang 16:9 (1920×1080) | `ams-inc-21-1-boom-print.mp4` |
| Dọc 9:16 (1080×1920) | `ams-inc-21-1-boom-print-vertical.mp4` |
| Ảnh bìa | `thumbnail.png`, `thumbnail-vertical.png` |

Thời lượng ≈ 1 phút 28 giây, lồng tiếng tiếng Việt (ElevenLabs "Adam", `eleven_v4`).

## Nội dung
**Kịch bản 1 — Ticket đủ thông tin** (ticket test FADS-52079 `[AI TEST]`, clone FADS-40114)
1. Hỏi đáp → «Câu hỏi mới».
2. Gõ `FADS-52079 shop báo không in được boom giá`.
3. Thẻ xác nhận: trợ lý tự đọc mã shop + SKU trong ticket.
4. «Đồng ý».
5. Trợ lý tra In Bom, ngành hàng PIM, tồn kho theo kho của shop.
6. Kết quả từng SKU: nhóm boom có / thiếu, giá, CTKM hotsale, giờ cập nhật boom so với lúc tạo ticket.
7. Kết luận: dữ liệu đã đủ ⇒ shop chỉ cần in lại (nhánh 8b).
8. Ghi lên ticket chỉ khi AMS duyệt; «Xem lượt chạy» để theo dõi bước chuyển team chờ duyệt.

**Kịch bản 2 — Ticket thiếu thông tin** (FADS-33283, ticket ghi «All shop», không SKU)
1. Gõ mã ticket như bình thường.
2. Trợ lý hỏi lại Mã shop + SKU ngay trong chat; điền rồi «Tiếp tục» (video dừng trước khi bấm — không chạy trên ticket thật).

## Ghi hình
- Môi trường: `https://ci-agentos.frt.vn` (dev EKS), workflow `wf_ams_inc_21_1.fptshop` 1.3.0 lúc quay (1.3.1 sau !519 — chỉ đổi cách đọc mã shop).
- Tài khoản: nhân viên AMS (SSO «FPTShop»), tên thật đã che («Nhân viên AMS», người duyệt «ams.approver»).
- Ngày quay: 15/11/2026.
- Lượt chạy: `run_7973877cb6fb434a` (INC-21.1, `succeeded`, 8b) → chuyển W1-02 `run_9abe89a1877d4234` (chờ duyệt, **chưa ghi** gì lên Jira).
- Ghi thật vào hệ thống khi quay: 1 lượt chạy đọc (không ghi Jira). Ticket test FADS-52079 do AgentOS tạo để quay.

## Tài liệu liên quan
- Spec: `docs/specs/ams-inc-21-1-aegis.html`
- Handoff: `docs/_handoff/ams-inc-21-1-aegis-stage-8-t8-dryrun.md`, `docs/_handoff/ams-inc-21-1-aegis-video-handoff.md`

## Dựng lại
`source/` = project Remotion (`src/data.ts` timeline, `lines.json` lời thoại, `r-k1.mjs` / `r-k2.mjs` kịch bản Playwright).
```bash
cd source && npm i
python3 ~/.claude/skills/hdsd-video/scripts/tts.py ../source/lines.json public/vo --env <file .env có ELEVENLABS_API_KEY>
npx remotion render src/index.ts Landscape out.mp4 --codec=h264 --crf=20
npx remotion render src/index.ts Portrait out-vertical.mp4 --codec=h264 --crf=20
```
Clip gốc (`public/clips/*.webm`) và file mp4 không commit vào git (nặng); lưu ở thư mục này trên máy quay.
