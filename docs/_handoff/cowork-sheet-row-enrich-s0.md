# cowork-sheet-row-enrich — S0 feasibility (extension đọc số Facebook)

> Spec: `docs/specs/cowork-sheet-row-enrich.html` (S0). Ngày 2026-10-25. Không có code production nào đổi.
> Môi trường: Chrome for Testing 1248 (Playwright, headed), extension **production `src/`** qua harness
> `apps/cowork-extension/tests/e2e/dist-harness` (build bằng `tests/e2e/build-harness.mjs`), profile mới,
> **chưa đăng nhập Facebook**. Script tạm ở scratchpad (không vào repo): `probe-dom.mjs`, `s0-record-replay.mjs`,
> `probe-anchors.mjs`, `capture-html.mjs`.

## Câu hỏi S0
Extension có đọc đúng 3 số (reaction / comment / share) trên 3 link của file mẫu không, và bản ghi dạy trên link 1
có dùng lại được cho link khác không?

## Kết quả

### 1. Đọc chữ trên giao diện (đường "dạy bằng Alt+bấm" hiện có) — KHÔNG ĐẠT
Ghi thật bằng recorder production trên link 1 (đóng popup đăng nhập → Alt+bấm 3 số): `navigate → click → read_text ×3`.
Selector của `read_text` chỉ có `css` theo vị trí + `xpath`; **cả 3 bước cùng một xpath**, css của comment và share trùng nhau.
Resolver production áp lên từng trang:

| Trang | reaction | comment | share |
|---|---|---|---|
| link 1 (chính trang dạy) | "2,3K" ✓ | "" ✗ | "" ✗ |
| link 2 (post) | null ✗ | "Xem thêm từ Thông tin Chính phủ" ✗ | cùng chữ ✗ |
| link 3 (reel khác) | "45,5K" ✓ | "" ✗ | "" ✗ |

Thêm:
- Replay ⇒ `login_required` ở bước 1 trên cả 3 link: popup đăng nhập của Facebook có ô mật khẩu ⇒ bộ phát hiện đăng nhập
  (`src/login.ts`) chặn — đúng thiết kế (fail-closed), nghĩa là **đọc khi chưa đăng nhập không đi qua replay hiện tại**.
- Giao diện chỉ hiện số làm tròn khi ≥1000 ("2,3K" thay vì 2346); ngôn ngữ trang theo Facebook ("2.3K"/"Close" trên
  Chrome for Testing, "2,3K"/"Đóng" ở máy tiếng Việt).
- Reel: 3 số là `span` trơn, **không có mốc ổn định** (không aria-label/role trong 8 cấp cha). Post: aria-label chứa
  chính con số; trang post còn hiện **số của bài khác** ("48 bình luận", "58 lượt chia sẻ") ⇒ đọc theo chữ dễ đọc nhầm bài.

**Gốc (generic, không riêng FB):** recorder sinh selector cho `read_text` không kiểm tính duy nhất và không neo vào mốc
không đổi; không có bước tự kiểm "selector vừa ghi có đọc lại đúng giá trị người dùng vừa bấm không" ⇒ silent-wrong.
**Vì sao trước giờ không bắt được:** `read_text` chỉ được dùng ở trang biểu mẫu nội bộ có id/label ổn định (mcp-enablement R-8).

### 2. Đọc dữ liệu trang trong trình duyệt + trích xuất ở server — ĐẠT
HTML lấy từ chính tab Chromium (cả `page.content()` lẫn body phản hồi chính), chạy qua engine data-driven
`services/runtime/operations/_page_extract.py::extract` + hồ sơ `facebook-public-post.json` của nhánh
`feat/v3-row-fetch-writeback-ci` (worktree tạm `--detach`, đã gỡ):

| Link | reaction | comment | share | Spike (2026-10-20) |
|---|---|---|---|---|
| 1 reel | **2346** | **4** | **19** | 2346 / 4 / 19 ✓ khớp |
| 2 share/p → post | **4718** | ⚠ `comments_restricted` | ✗ `missing` | 4385 / ⚠ / 164 |
| 3 share/v → reel | **45480** | **472** | **~1600** (approx) | 37485 / 391 / ~1,3K |

- Số chính xác (không làm tròn) + **gắn đúng bài theo ID** (không đọc nhầm bài bên cạnh) + dòng 2 comment đúng ca "page giới hạn".
- `missing` ở share dòng 2 là **lỗ hồ sơ** của nhánh row-fetch: trang có `"share_count":{"count":171}` nhưng anchor `post`
  chỉ đọc `share_count_reduced` (spike đọc `share_count.count`). Sửa = thêm đường dẫn vào hồ sơ JSON (data, không code).
- `dom` và `src` cho cùng kết quả ⇒ đủ để extension gửi `document.documentElement.outerHTML` (hoặc các khối
  `script[type="application/json"]`) lên server qua presigned PUT như artifact `download` hiện có.

## Kết luận
- Exit S0 theo spec: **đường đọc chữ trên giao diện không đạt ⇒ dừng, đổi thiết kế P3 trước O1** (spec §Tasks S0).
- Đường khả thi đã chứng minh: **extension mở trang trong Chrome của người dùng, gửi dữ liệu trang; server trích xuất bằng
  engine + hồ sơ data-driven có sẵn ở nhánh row-fetch**, rồi xác minh + ghi theo khoá dòng (cũng có ở nhánh đó).
- Chưa đo: phiên **đã đăng nhập** Facebook (cần người dùng tự đăng nhập — Cowork không bao giờ gõ mật khẩu).

## Phát hiện phụ
- Nhánh `feat/v3-row-fetch-writeback-ci` (spec `v3-row-fetch-writeback`, duyệt 2026-10-20, review APPROVED 0 P0/P1)
  **chưa merge vào `ci`** (sau `ci` 123 commit) — chứa `update_cells_by_key`, `excel_hyperlinks`, engine trích xuất,
  luật xác minh, `file_write` máy. Spec này phải dùng lại (§13 canonical path), không viết bản thứ hai.
