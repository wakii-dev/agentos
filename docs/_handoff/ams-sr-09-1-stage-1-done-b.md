# ams-sr-09-1 — Stage 1 lane B (bảng W1) — done
Issue #2757, spec `docs/specs/ams-sr-09-1.html` (R-1, R-5, R-7, R-8, OQ-4, OQ-6, OQ-8, OQ-12). Chỉ dữ liệu bảng W1 + version + test. Không đổi bước/biểu thức nào của W1-01/02/03/04. Không commit, không push, không đụng `connectors/aegis`.

## Files đổi (phần của lane B)
- `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` (pack hoàn chỉnh, chứa cả bốn bảng và W1-01) + dòng `_comment` #2757.
- `services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json`: overlay chỉ mang version W1-01 + `_comment` (đúng tiền lệ SR-18.1, `cee273c2`); bảng nằm ở pack hoàn chỉnh, không chạy `--finish` (pack W1 không phải pack dựng từ template).
- `services/tests/test_ams_2757_sr091_w1.py` (mới, 75 ca).
- `services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl`: ca `sr09_complete_hands_to_use_case` có mô tả viết theo bốn mục cũ nên giờ bị chặn ở cổng 2.1; đổi đúng một chuỗi mô tả (ghi hệ thống + link, User 40003 + mail mẫu, chức danh, mục đích). Không đổi `expect`.
- 38 file test chỉ đổi literal version (xem dưới) + 3 file đổi nội dung: `test_ams_2333_required_data.py` (bỏ 4 dòng `SR-09.1` khỏi `OLD_RULES`: dòng cũ dùng trường do bộ trích điền), `test_s1_w1_pack.py` (loại SR-09.1 khỏi danh sách dòng fields đã ghim, như SR-04.2), `test_ams_2332_monitor_gate_by_route.py` (`>= 28` → `>= 27` route chưa có dòng fields).
- Các file khác trong `git status` (`docs/specs/_tools/*`, `infra/eks/mcp-mocks.yaml`, `test_mcp_*`, `library-lc-iam.json`, `test_lc_iam_library_defs.py`, `tools/mcp_mock/fixtures/iam-*.json`, `ams-sr-09-1-stage-1-done-a.md`) là của lane A, tôi không sửa.

## Version trước → sau
| Mục | Trước | Sau |
|---|---|---|
| `ams_required_fields` | 1.12.2 | **1.13.0** |
| `ams_use_case_keywords` | 1.33.2 | **1.34.0** |
| `ams_use_case_fields` | 1.38.0 | **1.39.0** |
| `ams_use_case_routes` | 1.19.0 | 1.19.0 (không đổi) |
| `wf_ams_w1_01` (pack + overlay) | 1.95.6 | **1.95.7** |
| `wf_ams_w1_02/03/04` | 1.58.1 / 1.10.7 / 1.14.1 | không đổi (không đọc ba bảng này; chỉ W1-01 tham chiếu `table.ams_*`) |

**Cần xử lý khi merge: `origin/ci` đã đi tiếp.** Ở `origin/ci` 86932727 (lúc kiểm): W1-01 **1.95.8**, `ams_required_fields` 1.12.3 (102 dòng, #2746 / #2755 đã vào), bảng keywords 1.33.2, fields 1.38.0. Tôi giữ nền 9aeaa03b như đề bài, nên W1-01 = 1.95.7 sẽ trùng/thấp hơn ci. Khi rebase: giữ nội dung ci, nâng W1-01 lên 1.95.9, nâng `ams_required_fields` lên ≥ 1.13.0 sau khi gộp dòng 1.12.3, sửa lại các literal version trong test (cùng bộ file đã đổi). `check_pack_versions --base origin/ci` hiện báo W1-01 + ba bảng "không tăng version" chính vì chênh nền này, không phải lỗi dữ liệu.

## Dòng đã thêm
### `ams_required_fields` (bỏ `target_user`, `requested_role`, `approval_confirmation`, `requested_scope`; thêm 5 dòng, source `text`, tier `""`, đòi đủ cả 5)
Mẫu chạy trên chữ đã fold (`fold_text`: không dấu, chữ thường).
| field | label | pattern | ask |
|---|---|---|---|
| `system` | hệ thống cần phân quyền | `https?://\|\.(?:png\|jpe?g\|gif\|webp\|heic\|bmp)\b\|\banh\s*(?:chup\|minh\s*hoa\|man\s*hinh\|dinh\s*kem)\|\bhinh\s*(?:chup\|anh\|minh\s*hoa)\|\bdinh\s*kem\|\b(?:clip\|video\|screenshot)\b` | Anh/chị gửi giúp em đường dẫn của hệ thống cần phân quyền, hoặc kèm một bức ảnh của hệ thống đó vào ticket ạ |
| `inside_code` | mã Inside | `\b(?:inside\|user\|nv\|nhan\s*vien\|mnv\|acc(?:ount)?\|ma\s*(?:nv\|so\|nhan\s*vien))\b[^a-z0-9\n]{0,12}\d{4,6}(?!\d)` | Anh/chị bổ sung giúp em mã Inside của người cần phân quyền |
| `email` | mail @fpt.com | `[a-z0-9._-]+@fpt\.com` | Anh/chị bổ sung giúp em mail công ty (đuôi fpt.com) của người cần phân quyền |
| `job_title` | chức danh | `chuc\s*danh[\s\S]{0,120}?(?<!\d)\d{5}(?!\d)\|chuc\s*danh\s*:\s*\S` | Anh/chị cho em biết chức danh của người cần phân quyền (mã và tên chức danh) ạ |
| `purpose` | mục đích | `\b(?:muc\s*dich\|ly\s*do\|phuc\s*vu)\b\|\bde\s+(?:xem\|lam\|thao\s*tac\|truy\s*cap\|tra\s*cuu\|kiem\s*tra\|su\s*dung\|quan\s*ly)\|\bvi\s+(?:can\|phai\|dang)\|\bnen\b` (151 ký tự) | Anh/chị cho em biết xin quyền này cho công việc nào ạ |

Tất cả pattern ≤ 200 ký tự. Bài học #2394: test kiểm ask không khớp pattern nào của chính 5 dòng (từng câu và cả chuỗi ghép), và `test_ams_2126::test_sr231_question_never_supplies…` (không câu hỏi/comment của W1-01 nào khớp bất kỳ pattern nào trong bảng) xanh.
Quyết định cho từng dòng:
- **`system` (link HOẶC ảnh): một dòng KHÔNG diễn đạt được.** `ams_ticket_required_check` chỉ đọc ảnh đính kèm ở dòng `source = image_attachment` (dòng này bỏ qua `pattern`), dòng `text` chỉ đọc chữ, và `complete = 1` chỉ khi MỌI dòng của use case đều có mặt (không có OR giữa các dòng, kể cả cùng `field`). `provided` chỉ nhận các khoá W1-01 đã nối sẵn. Tôi chọn **một dòng `text` rộng**: có URL http/https, hoặc tên tệp ảnh chèn trong mô tả (`!image-….png!` khi dán ảnh), hoặc câu nhắc tới ảnh / clip / đính kèm. Lý do: link là vế đầu của sheet, mô tả vài ticket mẫu nhắc tới ảnh ("ảnh minh họa" ở VADS-34660). **Hạn chế:** ticket chỉ đính kèm ảnh mà mô tả không nhắc gì (đúng dạng ticket tạo từ form, vd ca golden cũ) sẽ bị hỏi lại một lần. Phương án còn lại (`image_attachment` đơn lẻ) lại hỏi nhầm mọi ticket chỉ có link. Muốn đúng 100%: thêm vào skill một `source` kiểu "text hoặc ảnh" (`library-ams-intake`, nằm ngoài phạm vi lane này, tôi không đổi skill).
- `inside_code`: bắt buộc nhãn (inside / user / nv / nhân viên / mã nv…) đứng TRƯỚC 4–6 chữ số, để không nhầm với mã chức danh (5 số: 01096, 00510) và `[~100442]` (mention Jira) ở ticket mẫu. "User 47447 …" khớp, "chức danh 01096 - NV Taskforce" không khớp.
- `email`: `[a-z0-9._-]+@fpt.com`. Mail mẫu "tương tự acc: …@fpt.com" ở TADS-66653 tính là có mail (chấp nhận).
- `job_title`: chữ "chức danh" kèm mã 5 số trong 120 ký tự (cả danh sách bảng ở FADS-48640) hoặc "chức danh: …". "cho chức danh này" không đủ.
- `purpose`: các ticket mẫu hầu như không nêu mục đích, nên không thể dùng pattern rỗng (pattern rỗng + `source text` ⇒ luôn bị hỏi, trừ khi bộ trích điền, mà R-11 cấm LLM). Chọn từ nêu mục đích / lý do / phục vụ, "để + động từ làm việc", "vì cần / phải / đang", "nên". **Không dùng "để" trần**: lời mở đầu câu hỏi của W1-01 ("Để xử lý tiếp, nhờ anh/chị…") sẽ tự thoả dòng này (test `test_ams_2333` lượt quét kế tiếp bắt được). "nhầm/nhằm" cũng bị loại vì fold về `nham` (xuất hiện trong ask của SR-23.1).

Kết quả cổng trên 3 ticket mẫu (tổng hợp từ nội dung đọc qua RAI, không chép tên/mail/mã thật): FADS-48640 thiếu `inside_code`, `email`; TADS-66653 thiếu `system`, `inside_code`, `purpose`; VADS-34660 thiếu `purpose`. (Đúng OQ-12: ticket chỉ nêu chức danh bị hỏi bổ sung ở Bước 1.)

### `ams_use_case_keywords` (4 dòng cũ SR-09.1 → 5 dòng, project `""`)
| all_of | weight |
|---|---|
| `(?i)ph[aâ]n\ quy[eề]n` | 3 |
| `(?i)(?:check\|ki[eể]m\ tra)\ (?:l[aạ]i\ )?quy[eề]n` | 3 |
| `(?i)ph[aâ]n\s*quy[eề]n\|c[aấ]p\s*quy[eề]n\|quy[eề]n\s+truy\s*c[aậ]p` + `(?i)\bIAM\b` | 3 |
| `(?i)role` | 0.25 |
| `(?i)permission` | 0.25 |
**Lệch yêu cầu "dạng đã fold" (cần biết):** skill `ams_use_case_route` 1.1.0 (`library-ams-intake.json`) chỉ gập dấu MẪU khi cả ticket không có dấu (`kw_plain`); ticket có dấu (cả 3 ticket mẫu) so mẫu THÔ với chữ thô. Mẫu thuần ASCII ("phan quyen") sẽ không bao giờ khớp "Phân quyền". K1 của spec `ams-use-case-contract` (fold cả hai phía) chưa có trong skill. Nên mẫu viết dạng lớp ký tự `[aâ]`, `[eề]`: chỉ ký tự có dấu là lớp, phần còn lại ASCII; khớp cả ticket có dấu lẫn không dấu (đã test cả hai). Hai dòng `role`/`permission` vốn đã không dấu, giữ nguyên. Hai dòng cũ `phân quyền IAM` (1) và `phân quyền|cấp quyền|quyền truy cập + IAM` (3) được gộp vào dòng thứ ba.
Điểm thực đo bằng `s07a_project_key` thật (`_score_row`):
| ticket | kết quả |
|---|---|
| FADS-48640 (tiêu đề + mô tả) | **SR-09.1 3.0**; SR-04.1 1.0, INC-18.1 0.25 |
| TADS-66653 | **SR-09.1 3.25** (không UC khác) |
| VADS-34660 | **SR-09.1 3.0**; INC-05.1 1.0, INC-18.1 0.25 |
| chỉ tiêu đề từng ticket | SR-09.1, biên ≥ 2 so với UC khác |
| cùng 3 ticket viết không dấu | vẫn SR-09.1 |
| "phân quyền Confluence space cho user mới" | **SR-10.1 6.25** vs SR-09.1 3.0 |
| "Cấp quyền Jira project mới" | SR-10.1 4.25 vs SR-09.1 3.0 |
| "Phân quyền truy cập tailieu space" | SR-10.1 6.25 vs SR-09.1 3.0 |
| "check quyền…", "kiểm tra quyền truy cập…" (3 project) | SR-09.1 |
Không hoà điểm. Ghi chú: ticket vừa "phân quyền" vừa Confluence/Jira/tài liệu luôn về SR-10.1 (cũ lẫn mới).

### `ams_use_case_fields` (+3 dòng, cột theo thứ tự `project, use_case, pl, epic, assignee, monitor_only, monitor_ams_required`)
| project | pl | epic | assignee | monitor_only | monitor_ams_required |
|---|---|---|---|---|---|
| TADS | `PL2.1` | `TADS-2521` | `monitor` | true | false |
| FADS | `PL8. Hệ thống khác` | `FADS-815` | `monitor` | true | false |
| VADS | `Vaccine` | `VADS-604` | `monitor` | true | false |
- PL đối chiếu `ams_pl_tenant`/`ams_pl_chain`: `PL2.1` (TADS) và `Vaccine` (VADS) đúng chính tả. **Lệch ở FADS:** spec/ticket mẫu ghi `8.ICT - Hệ thống khác` (Jira hiện giá trị này ở FADS-48640) nhưng bảng W1 chỉ có `PL8. Hệ thống khác` cho FADS (cả `ams_pl_tenant`, `ams_pl_chain`, `ams_assignee_by_pl`; cùng chính tả với dòng TADS · SR-10.1), không có `8.ICT - …` và cũng không có `ICT. Hệ thống khác` mà spec OQ-4 nhắc từ Masterdata. Theo yêu cầu đề bài tôi dùng chính tả W1. **Chưa xác minh** giá trị nào Jira FADS nhận khi W1-02 ghi PL; nếu là `8.ICT - Hệ thống khác` thì cần đổi dòng FADS + 3 bảng PL cùng lúc (một quyết định cho chủ bảng). Epic khớp định dạng các dòng khác (`<PROJECT>-<số>`).
- `assignee = monitor` cả ba (B 2026-12-07). `monitor_only = true` theo tiền lệ SR-04.2 (và SR-18.1): lượt quét đầu chỉ gắn Monitor, W1-01 chuyển W1-02 không kèm PL/Assignee, không ghi Due date; PL/Epic/Due date/Assignee = Monitor ghi một lần ở kết luận (R-5 "một lần bàn giao W1-02 gắn PL, Epic, Due date"). SR-10.1 (`false`) ghi tất cả ngay lúc quét, trái ý R-5. `monitor_ams_required = false` như SR-04.2: cổng Monitor chung của W1-01 đã bảo đảm có Monitor, không cần Monitor thuộc `ams_monitors`.

### `ams_use_case_routes`
SR-09.1 giữ nguyên: `wf_ams_sr_09_1`, `needs_confirmation 0`. `concludes` = **false**: SR-04.2, SR-10.1 và SR-18.1 (các UC kết luận qua W1-02 với PL lấy từ bảng fields) đều `false`; `true` dành cho workflow tự gửi PL/đội từ kết quả của chính nó và test `test_ams_2515_pl_classification` tính lại từ pack để khớp từng dòng. SR-09.1 dùng dòng fields theo project nên `false`. Không đổi bảng routes, không bump.

## Test
Chạy offline bằng venv, `--noconftest -o addopts='' -n 6`. Bộ gồm `test_ams_2757_sr091_w1.py`, 41 file đã sửa, + `test_s1_w1_pack.py`, `test_ams_2333_required_data.py`, `test_s1c_route_handoff.py`, `test_s1c_fix_rule_table.py`, `test_s1_w6_pack.py`, `test_ams_2201_w1_01_chat_confirm.py`.
- Lần cuối (45 file, 1483 ca): **7 failed, 1457 passed, 1 xfailed, 18 errors** (1634 s). Một trong bảy là ca version trong file mới của tôi, đã sửa literal và chạy lại: `test_ams_2757_sr091_w1.py` **75 passed** (33 s).
- Sáu ca đỏ còn lại **cũng đỏ trên `origin/ci` sạch** (worktree tạm tại 1c731fde, đã xoá; chạy lại đúng các file đó: 6 failed, 198 passed, 1 error): `test_ams_2126_sr231_pack` ×2 (`test_d9_the_goldens_pin_the_finish_sentence…`, `test_w1_sr231_golden_passes_offline`), `test_ams_2121_sr23_gapfix::test_b1_f9_…byte_equal_to_the_generator`, `test_ams_2389_inc022_w1_routing::test_w1_01_does_not_hand_off_to_inc022_when_tested`, `test_ams_w1_access_confirmation::test_confirmation_feeds_the_existing_ask_back…`, `test_s1_w6_pack::test_the_pack_lints_clean_and_needs_only_the_rai_item_from_ci`.
- 18 errors: fixture `store`/PG không có dưới `--noconftest` (`test_ams_2345_ticket_lock` ×9, `test_ams_2333_table_owner_pg` ×2, `test_s1_w6_pack::test_installs_in_both_tenants…`, `test_s1c_route_handoff` ×6). Cùng loại lỗi với các lần chạy offline của SR-18.1. Không chạy lại các file này trên nền sạch (chưa chứng minh từng ca; lỗi là "fixture not found", không phải lỗi dữ liệu).
- `test_s1_w1_pack::test_golden_passes_offline[wf_ams_w1_01]` và `test_ams_2201…scanner_golden_unchanged…` xanh sau khi sửa mô tả ca `sr09_complete_hands_to_use_case`.
- `scripts/pack_lint.py` trên pack W1: `OK (0 finding(s))`, rc 0.
- `scripts/check_pack_versions.py --base 9aeaa03b <pack> <overlay>`: rc 0. Lưu ý: không truyền file thì script chỉ xét file staged nên luôn rc 0; phải truyền đường dẫn. Với `--base origin/ci` (đã đi tiếp) rc 1 vì chênh nền, xem mục version.
- Test mới (`test_ams_2757_sr091_w1.py`): 5 dòng + thứ tự + label; đủ → không hỏi; thiếu từng mục → hỏi đúng mục đó; 3 ticket mẫu; hệ thống (link, ảnh, clip…); mã Inside (có/không nhãn, chức danh không bị nhầm); mail; chức danh; mục đích (kể cả lời mở đầu của W1-01 không thoả); ask không khớp pattern nào; comment requester bổ sung; đỏ khi gỡ dòng SR-09.1 (cổng không hỏi gì, ba ticket mẫu rời SR-09.1); 3 ticket mẫu (tiêu đề + mô tả, chỉ tiêu đề, không dấu) về SR-09.1 có biên; 3 ca Confluence/Jira về SR-10.1 ở cả 3 project; 3 dòng fields (PL thuộc `ams_pl_tenant`); route không đổi; version.

## Chưa xác minh / để ý
- Chính tả PL của FADS (xem trên).
- Hành vi golden/E2E thật của W1-01 với SR-09.1 (chạy `scripts/test-eks.sh`): offline chỉ chạy được evaluator + golden offline của W1.
- Ticket chỉ đính kèm ảnh, mô tả không nhắc: bị hỏi lại (hạn chế của `system`).
- Sự cố nhỏ trong phiên: một lệnh dọn tiến trình `python` (Stop-Process) của tôi có thể đã dừng cả tiến trình pytest của agent khác chạy cùng máy; nếu lane A thấy lượt test bị ngắt đột ngột thì chạy lại.

## B2 — FADS PL
Quyết định (user, theo ticket mẫu; Jira JQL 2026-12-07: FADS nhận cả `PL8. Hệ thống khác` và `8.ICT - Hệ thống khác`; 90 ngày gần nhất 95 vs 3 ticket, FADS-815 11/14): PL của FADS · SR-09.1 = `8.ICT - Hệ thống khác`. Chỉ dữ liệu; không xoá/sửa dòng cũ. Mục "Chưa xác minh: chính tả PL của FADS" ở trên đã được giải quyết.

### Dòng đổi / thêm (pack `ams-w1-ticket-coordination.json`)
| Bảng | Thay đổi | Version |
|---|---|---|
| `ams_use_case_fields` | dòng FADS · SR-09.1: `pl` `PL8. Hệ thống khác` → `8.ICT - Hệ thống khác` | 1.39.0 (giữ; chưa merge, `check_pack_versions` rc 0) |
| `ams_pl_tenant` | +`{project FADS, pl "8.ICT - Hệ thống khác", tenant fptshop}` (như dòng PL8) | 1.1.0 → **1.2.0** |
| `ams_pl_chain` | +`{project FADS, pl "8.ICT - Hệ thống khác", chain ""}` (như dòng PL8, chain trống) | 1.1.0 → **1.2.0** |
| `ams_assignee_by_pl` | +`{project FADS, pl "8.ICT - Hệ thống khác", assignee LinhNH15, assignee_role "Dev phụ trách FPTChat, ePurchase, ePayment – FADS"}` | 1.6.0 → **1.7.0** (38 dòng) |
Về assignee: tiền lệ là dòng `PL8` đã có username đã kiểm (`LinhNH15`, một dòng cho PL này), nên sao nguyên (cùng người, cùng vai) thay vì để trống; với SR-09.1 assignee vẫn là Monitor (`assignee = monitor`) nên dòng này chỉ có tác dụng khi ticket mang PL đó mà không do SR-09.1 gắn.
Đã rà mọi nơi đọc PL theo project: chỉ W1-02 đọc `ams_assignee_by_pl` (s01), `ams_pl_chain` (s07), `ams_pl_tenant` (s09). W1-01 chỉ đọc `ams_pl_placeholders` (không đổi). `ams_team_pic` không khoá theo PL.

### Version workflow
- `wf_ams_w1_02` 1.58.1 → **1.58.2** (pack + overlay `authoring/`), vì đọc ba bảng đổi.
- `wf_ams_w1_01` giữ 1.95.7 (không đọc bảng nào đổi trong B2).
- `check_pack_versions.py --base 9aeaa03b <pack> <overlay>`: rc 0. `pack_lint` W1: 0 finding.
- Khi rebase lên `origin/ci` (đã đi tiếp): cộng thêm vào ghi chú ở mục "Cần xử lý khi merge": W1-02 cần cao hơn bản ci, và ba bảng PL cần cao hơn bản ci nếu ci cũng đổi chúng.

### Test
- `test_ams_2757_sr091_w1.py`: FADS pl đổi; ca mới `test_every_pl_of_the_fields_rows_is_accepted_by_every_w1_pl_table` (mọi PL của dòng fields SR-09.1 có trong `ams_pl_tenant`, `ams_pl_chain`, `ams_assignee_by_pl`; dòng mới của FADS trùng giá trị với dòng PL8). 76 ca.
- Literal `"1.58.1"` → `"1.58.2"` ở 20 file test; `test_s1_w1_pack` (37 → 38 dòng `ams_assignee_by_pl`), `test_s1_w1_02_pic_evidence` (`ams_assignee_by_pl` 1.7.0).
- `test_ams_2757_sr091_w1.py` + `test_s1_w1_pack.py` + `test_s1_w1_02_pic_evidence.py`: **143 passed**. 58 file test đã sửa (offline, `--noconftest`): đỏ còn lại là loại đã biết (PG fixture thiếu: `test_ams_2333_table_owner_pg`, `test_ams_2345_ticket_lock`; các ca đã chứng minh đỏ trên nền sạch ở mục Test phía trên) và hai ca đỏ cả trên worktree sạch 9aeaa03b (đã chứng minh, đã xoá worktree): `test_ams_2587_w1_02_keep_assignee[uc_unassigned-M1_to_empty]`, `test_ams_2474_comment_one_conclusion[ams-w4-channel-integration-check-wf_ams_inc_02_3-1.9.0]`.
