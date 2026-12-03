# Bàn giao — hàng việc AMS của DatNM11 (sheet «Team AMS») · 30/11/2026 ~14:00 VN

Repo: `frt-public-projects/aix-bo/agentos` · nhánh tích hợp `ci` (merge = tự deploy lên dev EKS `eks-agentos-dev`) · `ci` lúc viết: `dfb16f42`.
Bản đang chạy trên CI: `wf_ams_w1_01` 1.84.0 (bản 1.82–1.84 do người khác merge) · `wf_ams_w1_02` 1.53.0 · SR-23.3 1.3.0 · SR-23.1 1.1.1 · SR-02.1 VAC 1.0.2 · SR-02.2 VAC 1.1.0 · INC-11.1 2.1.0 · SR-13.1 2.2.2.

## 1. Use case — bàn giao cho AMS test được (đủ hai luồng: quét Jira tự động + chat)

| UC | Tự động | Chat | Phiếu test hôm nay | Nhánh CHƯA chạy thật |
|---|---|---|---|---|
| INC-11.1 | đạt | đạt | VADS-34785 | «2 mã thanh toán → chọn mã → chạy lại» (VADS-34784) |
| SR-23.1 | đạt | đạt | FADS-52835 | — |
| SR-23.3 | đạt | đạt | FADS-52792 (hai số đơn ⇒ hỏi lại) | đơn đã xuất hóa đơn + so số/ngày hóa đơn (CI chưa có đơn nào đã xuất HĐĐT) |
| SR-02.1 VAC | đạt | đạt | VADS-34793, VADS-34812 | — |
| SR-02.2 VAC | đạt | đạt | VADS-34803, VADS-34807 (hai mã đơn), VADS-34813, VADS-34828 | mã khuyến mãi CÓ thật (mỗi đơn một ảnh bằng chứng) |
| SR-02.3 | chưa làm | chưa làm | — | hoãn: chờ chủ API hóa đơn VAC (einvoice-integration-api, CI trả 503; cờ `isHasInvoice` không tin được) |

Lưu ý khi AMS test:
- Monitor phải thuộc đội AMS và đang có phiên SSO công ty trên ci-agentos (VADS: «Đăng nhập Long Châu»; FADS: «Đăng nhập FPTShop»). Phiên ~30 phút; hết phiên thì lượt chạy chờ đăng nhập rồi hỏng.
- Không ghi chữ «SR-02.1» lên phiếu VADS: sẽ ra «AMS chọn quy trình và chạy tay» (đúng thiết kế sau #2559).
- Người dán phiếu vào chat hiện KHÔNG tự duyệt được thẻ («Bạn là người tạo yêu cầu này…») — xem mục 4.
- Ghi chú AMS có thể hiện câu «Phần tóm tắt tự động đã được bỏ vì có mã hoặc số chưa khớp…» thay cho câu tóm tắt (#2570); phần kết luận bên dưới vẫn đủ.
- Câu hỏi lại của SR-23.3 liệt kê cả các trường phiếu đã có (năm trường dùng chung một câu từ #2554) — chưa sửa, chưa có issue.

## 2. Đã merge + deploy trong đợt 29–30/11 (giữ nhiều commit, không squash trừ !887)

| Issue | MR | Nội dung | Chạy thật |
|---|---|---|---|
| #2561 | !887 | đăng ký hand-off SR-02.2 VAC / SR-23.1 / SR-23.3 trong test 2474 | — (test) |
| #2560 | !888 | sổ lệnh gọi công cụ giữ nguyên mã ticket (hết lặp comment) | không lặp trên 3 phiếu VADS |
| #2562 | !889, !891 | hợp đồng «ghi chú lịch sử bình luận»; SR-13.1 2.2.2 | — |
| #2558 | !890 | SR-02.2 VAC tra tới 3 mã đơn | VADS-34807 |
| #2559 | !892, !895 | phép kiểm nền tảng `target_readiness`; W1-01 để AMS chọn tay khi quy trình đích không chạy được | VADS-34806 (quét + chat) |
| #2556 | !893 | SR-23.3 hỏi lại khi số đơn không rõ; ngữ pháp số/ngày hóa đơn | FADS-52792 (quét + chat) |
| #2571 | !903 | yêu cầu «mang ít thông tin hơn» không hủy thẻ đang chờ của người (bộ quét không chen thẻ chat) | VADS-34828 |
| #2570 | !906 | bỏ câu tóm tắt do mô hình viết khi số/mã lệch phiếu; W1-02 1.53.0, `text_draft@1.1.0` | VADS-34812 (phép kiểm đã bắt lỗi thật) |
| #2565 | !910 | bộ quét ticket dùng chung một luật «đích chạy được» | bộ quét vẫn chạy, 0 lượt bị từ chối |

## 3. Đang dở / còn mở

- **#2573** (chọn Monitor ngoài đội AMS ⇒ phiếu kẹt, FADS-52819 đang kẹt với Monitor 31184): gốc lỗi đã xác định (`single_card_done:same_version` — yêu cầu gắn lại trùng trường so sánh với lần trước nên không mở thẻ mới; câu lý do không đọc kết quả chuyển giao; lúc duyệt không kiểm Monitor thuộc đội AMS). Thiết kế đầu (Codex) bị trả vì quá rộng; **design-v2 (4 phần) đang được một worker viết** → `handoff/kiro-work/issue-2573-2026-11-30/design-v2.md` (chưa có lúc viết bàn giao). Tiếp theo: rà thiết kế → code (W1-01 → 1.85.0, W1-02 → 1.54.0, một cờ nền tảng mặc định tắt) → rà code → merge → chạy thật.
- **#2577** (bộ quét chạy use case trước lượt chat ⇒ kết quả không hiện trong chat; nhận biết «người khởi» là danh sách loại trừ): có thiết kế `issue-2577-2026-11-30/design.md`, khuyến nghị ĐO TRƯỚC. Số đo đã ghi trong issue. **Đo lại Q1/Q2 ngày 07/12** rồi mới quyết định code phần hành vi; phần `is_person_initiator` là một lát nhỏ riêng, chưa làm.
- **#2563** (đơn cần AMS trong phiếu trả lời hỗn hợp SR-02.2 chưa có ghi chú riêng cho AMS) — chưa làm, chờ có phiếu thật.
- **#2564** (SR-23.1/23.2: số 20–25 chữ số duy nhất luôn được nhận là số đơn) — cần chủ nghiệp vụ quyết giữ hay đổi luật.
- **#2555** (chat xếp nhầm câu «Nhờ kiểm tra giúp ticket <link FADS-…>» sang quy trình BHXH) — mở từ trước, chưa làm.
- **#2570 theo dõi 24 giờ**: tỉ lệ câu tóm tắt bị thay ≤2% là ổn; >10% trên ≥30 lượt hoặc nhánh kết luận mất kết luận ⇒ lùi hai bước về `text_draft@1.0.0` (W1-02 1.53.1). Lượt thật đầu tiên đã bị thay câu (1/1) — nếu tỉ lệ cao, bước tiếp là chèn số từ dữ liệu đã trích thay vì để mô hình chép.
- **INC-15.1**: thay đổi một ký tự (`?`) từ !883 là bản sửa lỗi thật (khối người yêu cầu trống làm hỏng chuyển giao) — đã đề nghị KHÔNG hoàn; chủ dự án chưa trả lời.

## 4. Chờ chủ dự án / người khác

1. **Bốn chính sách thẻ chat đang «cũ»** trên cả hai tenant (`wf_ams_w1_01`: `s06_chat_confirm`, `s06m_chat_confirm_monitor`, id 64–67) do #2569 đổi nội dung thẻ ⇒ người chat không tự duyệt được. Đã ghi vào #2569; cần quản trị nền tảng lưu lại ở /admin/auto-approval, hoặc chủ dự án cho phép lưu lại.
2. **Codex**: workspace Team hết credit (hai tài khoản Team dùng chung số dư), tài khoản cá nhân chạm giới hạn. Khi có lại: model `gpt-6.2-sol` mặc định, không fast.
3. **Bảo mật** xác nhận việc lưu rõ mã ticket trong sổ lệnh gọi công cụ (!888).
4. **SR-02.3**: ai là chủ API hóa đơn tiêm chủng; kết luận gửi rsa_vaccine hay chuongnv16; AMS có được xem dữ liệu thuế người mua không.
5. **Dữ liệu test**: một đơn FPT Shop trên CI đã xuất HĐĐT (SR-23.3); một mã khuyến mãi VAC có thật (SR-02.2).

## 5. Cách làm / công cụ (cho người nhận việc)

- Quy trình: playbook `docs/guide/ams-use-case-playbook.md` (skill `/ams-uc`) + ROOT (`~/.claude/rules/root.md`): tái hiện → thiết kế → rà thiết kế → code → rà code độc lập → rà phần chênh → merge → kiểm sau deploy → chạy thật HAI luồng.
- Luật repo: không `--no-verify`; không commit/push `ci`/`main`; không dòng Co-Authored-By / ghi công AI; nhận issue bằng `scripts/gitlab/claim.sh <n>`; merge: `glab mr merge N --squash=false --remove-source-branch --sha <sha> --yes` sau khi `detailed_merge_status=mergeable`.
- Hồ sơ từng issue: `handoff/kiro-work/issue-<n>-<ngày>/` (design*, review*, report*, eks-*.log).
- Bộ test thật: `handoff/kiro-work/e2e-ict/` — `login_sso_btn.mjs` (SSO công ty; mật khẩu test truyền qua biến môi trường, KHÔNG lưu), `whoami.mjs` (luôn kiểm trước khi chat), `chat.mjs`, `admin_api.mjs` (duyệt thẻ; chỉ trên phiếu [AI TEST]). Tạo/comment phiếu qua RAI MCP Jira. Đọc `runs` / `approvals` / `audit_events` trên CI chỉ bằng SELECT.
- Mẹo chat: phiếu phải có Monitor sẵn; thêm comment người yêu cầu ngay sau một nhịp quét (phút chia hết cho 3) rồi dán mã phiếu vào chat liền.
- Monitor test: long_chau = duytt37 (106178); fptshop = ngannn10 (106123). datnm11 (31184) KHÔNG thuộc đội AMS.
- Đỏ sẵn trên `ci` khi chạy EKS (không phải lỗi của nhánh): test_ams_2474 ×10 (image không có ref `origin/ci`), test_s1c_route_handoff ×5, test_handoff_input_derive ×1, s3_w2_golden `wf_ams_inc_15_2`, 2333_table_owner_pg, 2054 ×3, s3_w2_pack ×6, 2121 b1_f9, 2132 fragment-verbatim, 2538, s1c_fix_rule_table null_field, test_workflow_golden_run[wf_ams_sr_13_1], s2a published_in_both_tenants, 2335 baseline_is_current.
- Sau merge, lần nạp đầu của pack W1 có thể báo thiếu kỹ năng thư viện; đồng bộ pack cài thư viện vài phút sau — chờ ~6 phút rồi mới đánh giá.

## 6. Phiếu [AI TEST] cần đóng sau nghiệm thu
FADS-52089, 52769, 52771–52784, 52792, 52819 (đang kẹt Monitor), 52835 · VADS-34784, 34785, 34793–34795, 34802, 34803, 34805–34807, 34812, 34813, 34828.
Thẻ đang chờ duyệt trên phiếu test: thẻ chat của VADS-34806 (run_433a0f0a529f4ba9) — để tự hết hạn.

---

# CẬP NHẬT 30/11/2026 ~14:47 VN (thay cho các mục tương ứng ở trên)

`ci`: dfb16f42 Merge branch 'feat/2568-dc-on-eks' into 'ci' · phiên bản W1 trên `ci`: {'wf_ams_w1_01': '1.84.0', 'wf_ams_w1_02': '1.53.0'}

## A. Đổi so với bản ở trên
- **SR-23.1 đã chạy lại đủ hai luồng** (FADS-52835) ⇒ cả 5 UC (INC-11.1, SR-23.1, SR-23.3, SR-02.1 VAC, SR-02.2 VAC) đạt quét Jira + chat trên bản đang chạy.
- **#2565 đã merge + deploy (!910)**, issue đóng. Phạm vi đã thu hẹp: phần «luồng chat của #2559 còn hở» KHÔNG phải lỗi (dán mã phiếu vào chat đi qua W1-01 `s07b_route` nên #2559 đã phủ — đã chạy thật VADS-34806); MR chỉ cho bộ quét ticket dùng chung luật `targets.unrunnable`. Sau deploy: 2 bộ quét hoạt động, 0 lượt bị từ chối.
- **Sheet «Team AMS» đã cập nhật** (6 dòng của DatNM11, 14 ô, đã tải về so lại): SR-02.1 và SR-02.2 Doing → Testing (+ workflow id, chuỗi VAC), SR-02.3 → Pending, ghi chú 30/11 cho INC-11.1 / SR-23.1 / SR-23.3. Cột «Ticket test» không chọn được nên chưa ghi. Quy ước: Testing = đạt hai luồng trên CI, chờ AMS; Done chỉ khi AMS nghiệm thu.
- **Báo cáo rà các API của aegis** (dựng lại, bản cũ không có trên máy này): `handoff/aegis-upstream-review-2026-11-30.md` — 37 API / 176 tool / 65 MCP server trên `main` dbd45bd8; 9 không duyệt, 11 có điều kiện, 17 kèm ghi chú; service-application đếm lại = 24 (không phải 25). Điểm chặn đang chạy PROD: `lc-inside-hr` (5–6 tool nhân sự không lọc trường, thiếu khai loại sức khỏe), `chatbot-central` (tool nhắn riêng «không cần hỏi xác nhận»), `lc-master-data-be` (3 tool ghi chưa thử CI, PUT ghi đè), `lc-inside-service` + `lc-iam-service` (có upstream PROD dù file còn ghi «DO NOT add uat/prod before…»), `ict-log-center-prod` (khóa dùng chung không hạn đổi), hai API VAC (owner/catalyst còn giữ chỗ). Catalyst KHÔNG tra được từ máy này (cần Keychain macOS) ⇒ tầng/chủ/PII trong báo cáo có nhãn «theo repo» hoặc «chưa xác minh». Chưa gửi cho team aegis.

## B. Đang chạy lúc bàn giao
- **#2573** (Monitor ngoài đội AMS ⇒ phiếu kẹt): design-v3 ĐÃ DUYỆT (`handoff/kiro-work/issue-2573-2026-11-30/design-v3.md`, review-design-v3.md). **Một worker đang code** trong `agentos/tmp/wt-2573` (nhánh `fix/2573-monitor-reassign-card`; lúc viết: 2 commit, 2 file đang sửa). Bốn phần: (1) W1-01 `s07e` thêm trường so sánh thứ 8 `rejected_monitor` (null khi không có gì bị từ chối) để yêu cầu gắn lại mở thẻ mới; (2) W1-02 khai đầu vào + ghi chú trên thẻ; (3) nền tảng: cờ `strict` mặc định tắt trên ô chọn có bảng nguồn, kiểm ở cửa duyệt (422, thẻ vẫn mở, Từ chối vẫn được; bảng không đọc được ⇒ chặn kèm câu hiển thị) — bật cho W1-02 `s05_approval` và W1-01 `s06m_chat_confirm_monitor`; luật R-30 trong `ams-w1-auto-access-monitor.html` + ADR; (4) câu lý do theo kết quả chuyển giao thật (mở thẻ / lần trước đã xong / trung tính). Phiên bản đích W1-01 1.85.0, W1-02 1.54.0 (kiểm lại trước khi bump — `ci` đổi liên tục).
  - Việc còn lại sau khi worker báo: rà code độc lập → sửa → rà phần chênh → MR `Closes #2573` → merge không squash → kiểm sau deploy → **lưu lại chính sách `wf_ams_w1_02:s05_approval` trên cả hai tenant** (nội dung thẻ đổi nên bị đánh dấu cũ) → chạy thật: phiếu có lượt gắn Monitor trống đã xong, người sửa RIÊNG trường Monitor sang tài khoản ngoài đội AMS, không comment ⇒ phải mở thẻ mới; chọn người ngoài đội trên thẻ ⇒ bị từ chối, thẻ vẫn mở.
  - FADS-52819 gỡ được ngay: thêm một comment của người trên phiếu (không cần chờ deploy).
  - Lưu ý: 16 file test trên `ci` còn ghim W1-01 1.83.1 trong khi pack đã 1.84.0 (do thay đổi của người khác) — MR #2573 dời ghim hợp lệ; các ca đỏ không phải ghim phiên bản (`test_2259_w1_02_handoff_keys`, 3 ca `KeyError: 'will_confirm'`, một phần `test_ams_2054`) để nguyên và kê riêng.

## C. Đã chốt, chưa code
- **#2577**: đo trước. Số đo 30/11 đã ghi trong issue (7 ngày: 38 lần thay thẻ, 7 lần là thẻ của chuỗi do người khởi; từ lúc deploy #2571: 0; 11 cặp «giao hai lần <60 giây», 2 cặp cần đọc kỹ). **Đo lại 07/12** rồi mới quyết định code phần hành vi. Lát nhỏ `is_person_initiator` (test liệt kê đủ nguồn tự động; lượt chạy lại không lấy `origin` làm người khởi) chưa làm.
- **#2570**: theo dõi tỉ lệ câu tóm tắt bị thay trong 24 giờ (≤2% ổn; >10% trên ≥30 lượt ⇒ lùi). Lượt thật đầu tiên đã bị thay câu.
- #2563, #2564, #2555, SR-02.3: như ở trên.

## D. Chờ chủ dự án
1. Cho phép lưu lại bốn chính sách thẻ chat bị cũ do #2569 (người chat chưa tự duyệt được thẻ).
2. Codex: workspace Team hết credit, tài khoản cá nhân chạm giới hạn — cả ba tài khoản không chạy được; đang dùng worker Claude. Khi có lại: `gpt-6.2-sol` mặc định, không fast.
3. INC-15.1: xác nhận không hoàn thay đổi từ !883.
4. Bảo mật xác nhận !888; câu trả lời cho SR-02.3; dữ liệu test (đơn đã xuất HĐĐT, mã khuyến mãi VAC có thật).
5. Có gửi báo cáo rà aegis cho team aegis không.

## E. Ghi chú thêm cho người nhận việc
- Test tài khoản SSO: chủ dự án cho phép tự đăng nhập duytt37 (long_chau) và ngannn10 (fptshop) bằng mật khẩu test do chủ dự án cung cấp — truyền qua biến môi trường, không lưu ở đâu.
- Phiếu SR-23.1 ở trạng thái «1. Confirm» không được quét lại khi thêm comment — dùng phiếu mới.
- Cập nhật sheet: Playwright → ô tên `#t-name-box` → gõ ô → kiểm ô tên → gõ giá trị → Delete → Enter; tải `…/export?format=xlsx` về so trước/sau. Chỉ sửa dòng có Pic = DatNM11.
- Phiếu [AI TEST] thêm từ sau bản trên: FADS-52835; VADS-34806 còn một thẻ chat chờ duyệt (run_433a0f0a529f4ba9).
