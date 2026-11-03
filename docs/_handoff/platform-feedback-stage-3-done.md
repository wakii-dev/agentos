# platform-feedback — Stage 3-D (tài liệu người dùng, T-11) handoff

Spec `docs/specs/platform-feedback.html` (APPROVED) · GitLab #1809 · **chưa commit**. Nhãn lấy từ `platform-feedback-stage-2-done.md` + `services/ui-v2/src/i18n/{vi.json,en/feedback.json}`.

## Files
| File | Thay đổi |
|---|---|
| `docs/guide/user-guide.html` (VI) | + `<section id="feedback" class="feature">` "Báo lỗi &amp; góp ý" cuối nhóm **Bắt đầu** (`grp-start`, sau `#login`); + dòng mục lục trong toc-group "Bắt đầu"; badge "35 → 36 mục hướng dẫn" (đếm lại `class="feature"` = 36). |
| `docs/guide/agentops-user-guide.html` (EN/VI) | File này không dùng `section.feature` — theo cấu trúc sẵn có: `<h3 id="feedback">` trong §2 Bắt đầu (sau `#s2-tenant`) + ô `.who` "Who can use it" + 4 `<h4>` (`feedback-attachments`, `feedback-context`, `feedback-mine`, `feedback-reply`), callout `blockquote.note`; + dòng mục lục dưới §2. Nhãn UI ghi VI kèm EN trong ngoặc như các mục EN khác. |

## Nội dung (cả 2 file)
Mở nút **Báo lỗi** → panel **Báo lỗi & góp ý**; Loại (Lỗi hệ thống · Không biết cách dùng · Góp ý); Mức độ (Chặn công việc · Nghiêm trọng · Nhỏ); Mô tả ≤ 4000; bảng 4 nút đính kèm (Chụp màn hình · Quay màn hình (tối đa 60 giây) + thanh Đang quay n/60 giây / Dừng quay · Tải ảnh lên · Đính kèm tệp) + loại tệp cho phép; giới hạn 5 tệp / 50 MB / 60 s; **di động: không chụp/quay được ⇒ dùng "Tải ảnh lên"** (callout); xem trước "Thông tin gửi kèm (đã che dữ liệu nhạy cảm)" 8 trường, che token/email/SĐT; cảnh báo ảnh/video có thể chứa dữ liệu màn hình và **không** được che; "Đã ghi nhận – FB-xxxx" + Gửi báo cáo khác; bản nháp giữ khi đóng panel; trang `/feedback` (Mã/Loại/Trạng thái/Cập nhật, Xem thêm, Dòng thời gian Bạn/Team AI/Hệ thống); bảng 8 trạng thái; trả lời khi "Cần thêm thông tin" (Trả lời team AI · Gửi trả lời, ≤ 4000, kèm tệp; trả lời của người báo ⇒ tự về "Đang xem xét" — theo `store.py` reply/`reopened`); Đã đóng ⇒ không trả lời được. Callout quyền: mọi người dùng đã đăng nhập, chỉ thấy báo cáo của mình; quản trị nền tảng tắt tính năng ⇒ không thấy nút, `/feedback` không mở.

## Exit gate (nguyên văn, cwd worktree)
```
$ grep -c 'id="feedback"' docs/guide/user-guide.html docs/guide/agentops-user-guide.html
docs/guide/user-guide.html:1
docs/guide/agentops-user-guide.html:1
$ grep -o 'id="feedback"' <file> | wc -l      → user-guide: 1 · agentops-user-guide: 1
$ grep -o ' id="[^"]*"' <file> | sort | uniq -d → (rỗng cả 2 file — không id trùng)
$ git diff -U0 docs/guide/ | grep '^+' | sed -E 's/href="[^"]*"//g' | grep -ciE '\bagents?\b|trợ lý'
0
  (không lọc href thì 1 khớp: anchor có sẵn `#agents` trên dòng mục lục user-guide mà D chỉ chèn thêm 1 <li> — không phải chữ mới)
$ python html.parser smoke (stack tag, bỏ qua void + thẻ đóng tuỳ chọn)
docs/guide/user-guide.html stray_end= [] unclosed= []
docs/guide/agentops-user-guide.html stray_end= [] unclosed= []
$ node scripts/lint-copy-jargon.mjs docs/guide/user-guide.html docs/guide/agentops-user-guide.html
[copy-jargon] quét 0 file (docs/guide/user-guide.html, docs/guide/agentops-user-guide.html)
[copy-jargon] OK — 0 chuỗi hiển thị chứa jargon.   (exit 0 — script chỉ quét .ts/.tsx/.js/.jsx nên 0 file; kiểm thật bằng grep ở trên)
$ git diff --stat docs/guide/
 docs/guide/agentops-user-guide.html | 54 ++++++++++++++++++++++++++++++-
 docs/guide/user-guide.html          | 64 +++++++++++++++++++++++++++++++++++--
```

## Chưa kiểm / ghi chú
- Không mở trình duyệt xem render; chỉ parse HTML.
- Câu "quản trị nền tảng tắt tính năng" viết chung — công tắc thật là biến môi trường `AGENTOS_FEEDBACK_ENABLED` (không có trên màn Cấu hình nền tảng), nên không trỏ tới `#admin-settings`.
- Ý nghĩa từng trạng thái (cột "Ý nghĩa") do D tự viết; nhãn trạng thái khớp i18n.
