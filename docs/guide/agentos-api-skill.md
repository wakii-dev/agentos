# Hướng dẫn sử dụng skill `agentos-api`

> Đối tượng: dev và BA của team AgentOS dùng Claude Code trong repo này.
> Hiện trạng ghi theo `origin/ci` ngày 11/12/2026. Khi tài liệu này lệch với
> `.claude/skills/agentos-api/`, thư mục skill đúng.

Skill cho Claude Code gọi các API có sẵn của AgentOS bằng một tài khoản thử, để xem và sửa
một số thứ trên môi trường CI mà không phải bấm trên Portal, không sửa pack và không deploy lại.

## 1. Skill làm được gì

| Việc | Ghi chú |
|---|---|
| Xem quy trình: danh sách, định nghĩa, lịch sử version, so sánh hai version | chỉ đọc |
| Sửa câu chữ hiển thị của quy trình đang xuất bản | ra version MINOR mới |
| Sửa bước của quy trình thuộc pack: thêm, đổi, chép bước; đổi ô nhập, cột kết quả; gắn bảng | chỉ ghép từ kỹ năng, bảng, kết nối đã có; ra version MINOR mới |
| Sửa bảng tra cứu của pack, rồi xuất bản lại quy trình gắn với bảng | bảng lên version PATCH, quy trình lên MINOR |
| Xem, thêm, sửa, kiểm tra kết nối hệ thống (MCP server) và địa chỉ theo môi trường | không nhập được bí mật |
| Chạy thử một quy trình và đọc ca chạy, các bước, file kết quả | chạy thử chỉ trên CI |

Không làm được: sửa bước của quy trình không thuộc pack nào; dùng kỹ năng, bảng, kết nối chưa
có ở tenant; tạo quy trình mới; chọn số version; nhập credential. Các việc này vẫn làm qua pack
trong repo hoặc Portal.

## 2. Cài đặt một lần

Skill nằm sẵn trong repo (`.claude/skills/agentos-api/`), Claude Code tự nhận khi mở repo.
Bạn chỉ cần tạo file tài khoản ngay trong thư mục skill (git bỏ qua file này):

```bash
cp .claude/skills/agentos-api/env.example .claude/skills/agentos-api/.env.ci
chmod 600 .claude/skills/agentos-api/.env.ci     # Windows: không cần chmod
# mở file và điền 4 dòng: AGENTOS_URL, AGENTOS_TIER=ci, AGENTOS_USERNAME, AGENTOS_PASSWORD
```

- Chỉ dùng được tài khoản đăng nhập bằng mật khẩu. Tài khoản SSO công ty không dùng được.
- Skill làm việc với đúng quyền của tài khoản đó: tài khoản không có quyền xuất bản thì skill
  cũng không xuất bản được.
- File phải ở quyền `600`; để rộng hơn thì skill từ chối chạy.
- Không dán mật khẩu vào cuộc trò chuyện với Claude, không đưa file này vào repo.

Kiểm tra:

```bash
python3 .claude/skills/agentos-api/scripts/agentos_api.py --whoami   # tên và quyền của tài khoản
python3 .claude/skills/agentos-api/scripts/agentos_api.py --routes   # các route skill được gọi
```

## 3. Cách dùng: nói với Claude Code

Mở Claude Code ở thư mục gốc repo và nói việc cần làm bằng lời thường. Ví dụ:

- "Dùng skill agentos-api xem quy trình HR-12a của long_chau đang ở version nào."
- "So sánh version 2.6.0 và 2.8.0 của `wf_hr_12a.long_chau`."
- "Liệt kê các câu chữ sửa được của HR-12a, rồi đổi tiêu đề bước 1 thành «…»."
- "Thêm dòng mã tỷ lệ 32pt, tỷ lệ 32 vào bảng `hr_bhxh_insurance_rate_codes` của long_chau, rồi
  xuất bản lại các quy trình đang gắn bảng này."
- "Chạy thử HR-12a trên CI với từ ngày 2026-11-30 đến ngày 2026-12-31, rồi cho tôi xem ca chạy."

Với việc có ghi, Claude sẽ nêu rõ sẽ đổi gì, ở môi trường nào, gửi nội dung gì, rồi chờ bạn
đồng ý. Mỗi lần đồng ý chỉ áp dụng cho đúng thay đổi vừa nêu.

## 4. Các việc hay làm

### 4.1. Sửa câu chữ hiển thị của quy trình đang xuất bản

Sửa được: tiêu đề bước; nhãn và ghi chú của ô nhập; tiêu đề, câu tóm tắt và gợi ý người duyệt
trên thẻ duyệt. Kết quả là một version MINOR mới, version cũ còn nguyên trong lịch sử.

Cần biết trước khi sửa:

- Giữ nguyên mọi chỗ điền giá trị trong câu (`${...}`, `{{...}}`). Thiếu, thừa hay đổi một chỗ
  là bị từ chối và không ghi gì.
- Nhãn ô nhập còn là gợi ý để chat gán giá trị người dùng nói vào đúng ô. Đổi cách diễn đạt
  thì giữ nguyên nghĩa, và thử một ca chạy từ chat sau khi sửa.
- Lịch chạy đang ghim một version cũ tiếp tục chạy version đó, không thấy câu mới.
- Câu sửa nằm trên DB. Khi pack trong repo nâng version quy trình đó lên cao hơn, bản của pack
  thay bản trên DB và câu đã sửa mất. Câu nào muốn giữ lâu dài thì chép vào pack.
- Muốn quay lại câu cũ: sửa lại về câu cũ, ra thêm một version mới (không xóa version).

Ví dụ đã làm trên CI ngày 11/12/2026 với `wf_hr_12a.long_chau`: sửa ba câu, 2.6.0 → 2.7.0;
đưa ba câu về như cũ, 2.7.0 → 2.8.0; so sánh 2.6.0 với 2.8.0 cho kết quả giống hệt.

### 4.2. Sửa bước của quy trình thuộc pack

Dùng khi mọi thứ cần ghép đã có sẵn ở tenant: kỹ năng đã xuất bản trong thư viện, bảng đã cài,
kết nối và tool pack của quy trình đã khai. Claude đọc **bản nguồn** của quy trình (dạng tác giả
viết trong pack: bước gọi kỹ năng bằng `skill_ref` + `params`, bảng gọi bằng `${table.<tên>}`),
sửa, cho xem trước diff, rồi xuất bản thành version MINOR mới. Không sửa pack, không deploy.

Câu nhờ mẫu: "Thêm vào `wf_x.long_chau` một bước kiểm trường bắt buộc giống bước `s00r_required`
của `wf_y.long_chau`, đặt trước bước `s01`. Cho tôi xem diff trước khi ghi."

Cần biết trước khi sửa:

- Máy chủ biên dịch và kiểm bản nguồn bằng đúng các phép kiểm lúc cài pack. Kỹ năng, bảng hay
  tool chưa có thì bị từ chối, nêu tên bước; thứ đó phải thêm bằng pack trước.
- Luôn chạy xem trước (`dry_run`) và đọc diff rồi mới ghi thật. Cổng xuất bản (ví dụ thiếu
  credential của chủ quy trình) chỉ chạy ở lần ghi thật.
- Bước mới gọi một hệ thống bằng kết nối của chủ quy trình (ví dụ Jira) thì chưa có kết nối.
  Lần xem trước liệt kê các bước đó ở `credentials_missing`. Claude gửi kèm
  `reuse_credentials` để bước mới dùng lại kết nối mà một bước đang chạy đã gắn cho cùng hệ
  thống. Cách này không nhập bí mật nào và không đưa kết nối mới vào quy trình.
- Khối dùng chung (`include_blocks`) chỉ có trong file dựng pack. Qua API thì chép các bước đã
  bung (id `ib_*`) từ một quy trình đang có khối đó.
- Mỗi bảng được gắn version mới nhất của bảng tại lúc ghi.
- Nếu sau bản nguồn đã có sửa câu chữ, cập nhật bảng hay Publish (`stale: true`), ghi thật bị từ
  chối cho tới khi đồng ý ghi đè; câu chữ đã sửa ở mục 4.1 sau bản nguồn sẽ mất, cần sửa lại.
- Thay đổi nằm trên DB. Pack trong repo nâng version quy trình đó lên cao hơn thì bản của pack
  thay bản trên DB. Muốn giữ lâu dài: chép bản nguồn ngược về pack.
- Muốn quay lại: gửi lại bản nguồn cũ, ra thêm một version mới.

### 4.3. Sửa bảng tra cứu của pack

Claude đọc bảng, gửi lại toàn bộ dòng (đã sửa) thành version mới của bảng, rồi xuất bản lại
từng quy trình đang gắn version cũ của bảng. Quy trình chưa xuất bản lại vẫn chạy với bảng cũ.
Ô trong bảng chỉ chứa vai trò hoặc nhóm, không chứa tên hay liên hệ cá nhân.

### 4.4. Chạy thử và xem ca chạy

Chạy thử chỉ được với profile có `AGENTOS_TIER=ci`. Đọc ca chạy, các bước và file kết quả thì
môi trường nào cũng được.

## 5. Các chốt an toàn

- **Mặc định chỉ đọc.** Lời gọi ghi phải có cờ `--write`; thiếu thì bị từ chối trước khi gửi.
- **Chỉ các route trong danh sách** `routes.json`. Không có route nào nhận credential.
- **Không chạy ca trên production.** Thiếu `AGENTOS_TIER` hoặc ghi giá trị khác `ci` được coi
  là production.
- **Không nhầm sang AgentOps v2.** Địa chỉ có chữ `agentops` bị từ chối.
- **Không lộ bí mật.** Skill không in tên đăng nhập, mật khẩu, token; các khóa trông giống bí
  mật trong kết quả bị che.
- **Lời gọi ghi không tự gửi lại** khi lỗi hoặc quá thời gian. Claude báo lỗi và hỏi bạn.
- Mọi thay đổi đi qua đúng phân quyền, phạm vi tenant và nhật ký của API như khi làm trên Portal.

## 6. Tự chạy bằng lệnh (không bắt buộc)

```bash
A="python3 .claude/skills/agentos-api/scripts/agentos_api.py"     # chạy từ thư mục gốc repo
$A GET /workflows --query q=12a --query page_size=50
$A GET /workflows/<wf_id>/texts
$A GET /workflows/<wf_id>/versions/diff --query from=2.6.0 --query to=2.8.0
$A POST /workflows/<wf_id>/text-edits --write --data edits.json
```

- Đường dẫn không có `/api` ở đầu. Tham số đưa qua `--query k=v`.
- `--profile <tên>` chọn file tài khoản khác (mặc định `ci`).
- Kết quả là JSON, cắt ở 20 000 byte. Kết quả dài bị cắt thì không còn là JSON hợp lệ: thu hẹp
  bằng tham số lọc trước, cần thì thêm `--max-bytes N`.
- Mã thoát: `0` xong · `1` API báo lỗi (có mã, mô tả, cách xử lý) · `2` skill từ chối, chưa gửi
  gì · `3` đăng nhập thất bại.

Thân request và kết quả của từng việc: `.claude/skills/agentos-api/recipes.md`.

## 7. Lỗi hay gặp

| Hiện tượng | Nguyên nhân | Cách xử lý |
|---|---|---|
| Mã thoát 3 | sai tài khoản, mật khẩu, hoặc tài khoản SSO | sửa file profile; dùng tài khoản mật khẩu |
| Từ chối vì quyền file | file profile không ở quyền `600` | `chmod 600 .claude/skills/agentos-api/.env.<profile>` (Windows: chạy lệnh `icacls` mà skill in ra) |
| 403 | tài khoản thiếu quyền cho việc đó | dùng tài khoản có quyền, hoặc xin quyền |
| 409 khi sửa | version nền đã cũ, hoặc không có gì thay đổi | đọc lại rồi sửa lại trên version mới |
| 422 khi sửa câu chữ | đổi chỗ điền giá trị, đường dẫn không được phép, câu rỗng hoặc quá dài | sửa từng mục lỗi được liệt kê |
| 422 "Mã tenant không hợp lệ" | quản trị nền tảng gọi route bảng, kết nối mà thiếu tenant | thêm `--query tenant_id=<tenant>` |
| Danh sách quy trình thiếu | kết quả phân trang, mặc định 20 dòng | thêm `--query q=…` hoặc `--query page_size=50` |

## 8. Thêm việc mới cho skill

Skill chỉ gọi API đã có. Việc chưa có route thì làm theo thứ tự: mở issue và spec cho route
mới ở backend, sau khi route vào `ci` thì thêm một dòng vào `routes.json`, một công thức vào
`recipes.md` và một test vào `tests/`. Tham khảo: spec `agentos-api-skill` (#3049) và
`workflow-text-edit` (#3053).
