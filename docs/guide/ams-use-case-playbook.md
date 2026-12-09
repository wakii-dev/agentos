# Quy trình E2E hoàn thành một use case AMS

Cập nhật: 2026-11-20 · Bản sống (có comment): https://claude.ai/artifact/CjmsQsRy8mx1SHd1nj9RPh

Một use case AMS chỉ được gọi là Done khi nó chạy hết luồng chuẩn trên Jira thật, qua đủ 4 cổng kiểm và được AMS nghiệm thu; quy trình dưới đây rút ra từ đợt làm INC-08.1 (19–20/11/2026).

## Công thức một trang

Một use case xong khi đi hết 7 pha dưới đây; pha sau chỉ bắt đầu khi cổng của pha trước đạt. Chuẩn lấy từ INC-08.1 (2026-11-19 → 20).

| Pha | Đầu vào | Làm gì | Đầu ra | Cổng (đo bằng gì) |
| --- | --- | --- | --- | --- |
| 1. Recheck + tái hiện | Sheet AMS của UC, spec ams-use-case-contract, ticket `[AI TEST]` trên đúng tenant | Đối chiếu từng bước với luồng chuẩn; chạy thật qua máy quét và qua chat | Bảng lệch + mỗi lệch một issue + **thẻ nghiệp vụ UC** | Mỗi lệch có run\_id, lỗi nguyên văn, file:line gốc; **AMS đã xác nhận thẻ nghiệp vụ** |
| 2. Thiết kế | Issue + bằng chứng | Sửa ở tầng chung, liệt kê mọi cổng nền tảng chạm tới | Thiết kế ≤10 dòng / issue | Rà độc lập DUYỆT; nới luật nền tảng ⇒ chủ dự án duyệt |
| 3. Code | Thiết kế đã duyệt | Worker song song, mỗi lát một worktree; cùng file thì nối tiếp | Commit trên nhánh, chưa push | ruff, pre-commit, `check_pack_versions` rc=0, EKS 0 đỏ mới, test đỏ khi gỡ |
| 4. Rà code | Diff nhánh so với ci | Người rà không nhận kết luận của người làm; phần chênh sau rà được rà riêng | DUYỆT / KHÔNG DUYỆT + phát hiện | 0 P0/P1 |
| 5. Merge | Nhánh đã rà, rebase origin/ci | Secret scan, MR có `Closes #n`, merge ghim sha | Merge commit, issue tự đóng | sha merge = sha đã kiểm |
| 6. Sau deploy | Pipeline ci + cluster | Kiểm pipeline xanh, image = sha merge, workflow published, kết nối đủ, chính sách duyệt không cũ | Bảng trạng thái W1/UC trên 2 tenant | Mọi workflow `published`, `creds_ready=true`, 0 chính sách `stale` |
| 7. E2E + nghiệm thu | Kịch bản chuẩn (mục Kịch bản E2E) + ca nghiệm thu trong thẻ nghiệp vụ | Chạy luồng Jira tự động và luồng chat trên cả FPTShop và Long Châu | run\_id từng bước, id comment, ảnh bằng chứng; hướng dẫn test cho AMS | AMS chạy lại được, không có phiếu thừa, không chữ kỹ thuật |

## Luồng chuẩn (TO-BE)

Mọi UC dùng chung phần đầu và phần cuối; chỉ bước "chạy UC" là riêng của từng UC.

![Luồng chuẩn AMS: tự động + chạy tay, 1 ô riêng UC](assets/ams-main-flow.svg)

Hai lối vào gặp nhau ở cùng một cổng; từ đó trở đi luồng tự động và luồng chat chạy y hệt nhau. Dev làm UC mới chỉ viết ô tô màu, các ô còn lại dùng nguyên.

**Luồng 1 — Jira tự động**

1. Máy quét (180 giây) lấy ticket mới hoặc có thay đổi của requester.
2. W1-01 nhận diện UC theo tiêu đề + mô tả.
3. Cổng Monitor: ticket chưa có Monitor ⇒ W1-02 xin AMS gắn Monitor.
4. Cổng dữ liệu: thiếu thông tin bắt buộc (ảnh, mã đơn…) ⇒ tag reporter hỏi **một lần**, giữ trạng thái, chờ requester bổ sung.
5. Chạy workflow UC (đọc hệ thống bằng SSO của Monitor).
6. W1-02 ghi PL · Hạn · Assignee · Monitor · ảnh bằng chứng (phiếu kết luận, có thể tự duyệt theo chính sách).
7. W1-04 phản hồi requester, giữ trạng thái.
8. Khoá theo ticket: đã có kết luận thì sửa tay của AMS/AgentOS không chạy lại; chỉ requester bổ sung hoặc Re-Open mới chạy lại.

**Luồng 2 — chat**

1. AMS dán mã/link ticket vào chat.
2. W1-01 phân tích (không ghi Jira) và hiện thẻ trong chat: UC, còn thiếu gì, Monitor.
3. MỘT phiếu xác nhận trong chat: ticket chưa có Monitor thì phiếu có ô chọn Monitor (bắt buộc), không có ô PL (PL ghi ở bước kết luận theo cấu hình, #2569; chỉ phiếu W1-02 của máy quét còn ô PL/Epic); người hỏi tự quyết được khi có vai trò `ams.approver` ("người khởi được tự quyết" bật cho cả hai tenant), thiếu vai trò thì Portal trả 403. W1-02 tự duyệt thay đúng người đó, không hiện phiếu thứ hai (#2380).
4. Đi tiếp từ bước 3 của Luồng 1, cùng phần kết.

## Giữ 10 người đi đúng một luồng

Mỗi người chỉ sở hữu ô “Use case” của mình; mọi ô còn lại trong sơ đồ có một chủ duy nhất, và máy kiểm chứ không phải người nhớ.

| Phần | Ai sửa | Cách giữ đúng | Trạng thái |
| --- | --- | --- | --- |
| Workflow UC (ô tô màu) | Dev của UC đó | Copy khung từ INC-08.1; chạy master prompt; đi đủ 7 pha | Đang dùng |
| W1-01, W1-02, W1-04, chat, bàn giao, duyệt | Một chủ nền tảng | Thay đổi phải qua issue + chủ nền tảng duyệt; dev UC không sửa trực tiếp | Cần CODEOWNERS (đề xuất) |
| Hợp đồng UC | Máy kiểm | Một test quét mọi pack UC: đầu vào `ticket`; bước kết luận sang W1-02 có `single_card` + `business_keys`, `item_key` `${issue_key}:conclusion`, `item_version`; chiến lược token hợp lệ; chữ người dùng sạch. Đỏ thì không merge | Cần làm (đề xuất) |
| Cấu hình tenant | Chủ nền tảng | Mỗi UC mới: chính sách duyệt + kết nối đặt cho cả FPTShop và Long Châu; kiểm bằng pha 6 | Đang dùng (thủ công) |
| Bài học | Ai gặp lỗi | Ghi vào bảng “Lỗi đã gặp”; lỗi lặp lại được chuyển thành một dòng kiểm của test hợp đồng | Đang dùng |

Quy ước làm việc: mỗi dev dùng cùng master prompt; MR của UC chỉ đổi file pack của UC đó và test của nó; cần sửa phần chung thì mở issue cho chủ nền tảng thay vì tự vá trong UC.

## Các bước làm một UC

1. **Recheck với sheet AMS**: đối chiếu từng bước của UC với luồng chuẩn, ghi lệch thành bảng (bước · đang làm · nên làm · cách sửa).
2. **Tái hiện trên môi trường thật**: tạo ticket `[AI TEST] …` trên Jira, chạy qua máy quét, ghi run\_id và lỗi nguyên văn. Không sửa khi chưa tái hiện.
3. **Mở issue + nhận việc** bằng `claim.sh <n> --spec <slug>` (nhánh, worktree, milestone = spec).
4. **Thiết kế ngắn (≤20 dòng)**: gốc lỗi + bằng chứng, sửa ở tầng chung (không `if` theo UC), file được sửa, test đỏ khi gỡ. **Rà thiết kế trước khi code.**
5. **Code** (worker), chia lát không chung file để chạy song song; cùng file thì xếp nối tiếp.
6. **Nâng phiên bản** mọi workflow/skill đã đổi + mọi chỗ ghim (`check_pack_versions --base origin/ci` phải rc=0).
7. **Test trên EKS** so với baseline `ci` (0 đỏ mới) + chứng minh test đỏ khi gỡ bản sửa.
8. **Rà độc lập** code (người rà không nhận kết luận của người làm); mọi phần chênh sau đó rà riêng (trừ phần <20 dòng).
9. **Deploy nhánh lên dev EKS + E2E thật** theo kịch bản chuẩn, ghi run\_id.
10. **Merge** (ghim đúng sha đã kiểm) → issue tự đóng → bật lại chính sách tự duyệt nếu bước đổi nội dung → AMS nghiệm thu.
11. **Kiểm sau deploy** (mỗi lần merge): pipeline `deploy-eks` (job chạy TAY từ #2669 — người có quyền trên environment `dev-eks` bấm Play sau merge) xanh; image api/worker = sha merge; mọi workflow của pack `published` trên cả hai tenant; kết nối từng bước đủ (`/mcp/credentials/workflows/<id>` → `ready=true`); chính sách duyệt không `stale`. Thiếu một mục ⇒ sửa ngay trước khi báo AMS test.

## 4 cổng bắt buộc trước merge

Thiếu một cổng thì không merge.

| Cổng | Đạt khi | Đo bằng |
| --- | --- | --- |
| 1. Rà độc lập | DUYỆT, 0 P0/P1; mọi phần chênh sau rà cũng DUYỆT | Báo cáo người rà (file:line) |
| 2. Không đỏ mới | Danh sách test đỏ của nhánh ⊆ danh sách đỏ của `ci` sạch | `test-eks.sh` + baseline theo sha của `ci` |
| 3. E2E thật | Chạy đủ kịch bản trên ticket Jira thật, có run\_id, comment, ảnh | Run trên ci-agentos + ticket FADS |
| 4. An toàn merge | Secret scan sạch; merge ghim đúng sha đã kiểm; `ci` mới không đụng file của mình (đụng thì rebase + rà phần giải xung đột) | `secret-scan.sh`, `glab mr merge --sha` |

## Kịch bản E2E nghiệm thu chuẩn

Ticket test: tiêu đề bắt đầu `[AI TEST]` (máy quét CI chỉ nhận tiền tố này), mô tả có dữ liệu UC cần (ví dụ SO), ghi "AMS không xử lý". Monitor đăng nhập Portal bằng **Đăng nhập FPTShop** (SSO công ty).

| Kịch bản | Làm | Kết quả đúng |
| --- | --- | --- |
| 1. Thiếu dữ liệu | Tạo ticket thiếu ảnh | Tag reporter hỏi bổ sung **một lần**, giữ trạng thái, không hỏi lại lần hai |
| 2. Jira tự động | Đính ảnh | UC tra hệ thống bằng SSO Monitor → comment tóm tắt + kết luận, ảnh bằng chứng, PL/Hạn/Assignee/Monitor → phản hồi requester; trạng thái giữ nguyên |
| 3. Chat | Dán link ticket vào chat, bấm xác nhận | Chạy như kịch bản 2, kết quả hiện trong chat |
| 4. Khoá theo ticket | Sau khi có kết luận: sửa Assignee/PL | Không chạy lại, không phiếu trùng; requester comment thì chạy lại |
| 5. Từ chối | Từ chối phiếu trên AgentOS | Không comment lên ticket (trừ UC khai `reject_asks_reporter`); ticket chưa có Monitor thì không ghi gì lên Jira, lượt chạy không `failed` (#2955) |

Sau mỗi kịch bản ghi: run\_id từng bước, id comment, id ảnh; đọc ảnh bằng chứng và thẻ duyệt xem còn chữ kỹ thuật không.

## Lỗi đã gặp với INC-08.1 và bài học

| Lỗi | Gốc | Bài học (thành luật) |
| --- | --- | --- |
| UC tra hệ thống bằng tài khoản chủ W1-01 ⇒ bị từ chối | Thiếu chiến lược đọc bằng SSO của Monitor | Mọi UC đọc hệ thống công ty dùng SSO Monitor (khún #2065) |
| Deploy từ `ci` ghi đè chiến lược tra cứu (#2359) | Pack cũ giữ bản workflow mới nhưng vẫn ghi bảng chiến lược | Merge sớm; E2E lâu thì kiểm image trước khi kết luận lỗi |
| Người dán ticket vào chat không tự duyệt được | Luật tách quyền chung nền tảng | Chính sách "người khởi được tự quyết" theo quy trình AMS (#2364, ADR-0109) |
| Sửa tay ticket sau kết luận ⇒ phiếu trùng | Phiên bản handoff = Jira `updated` | Phiên bản = hoạt động của requester (#2345) |
| Thẻ/ảnh còn chữ kỹ thuật (run\_id, API, UTC…) | Không có luật kiểm chữ người dùng thấy | Lint `user_text` + ratchet; đọc ảnh/thẻ thật trong E2E |
| Nhãn hành động rỗng trên thẻ | Test dùng tên tham số tự đặt | Test lấy đúng tham số thật từ pack (kiểm cả hai phía) |
| Từ chối phiếu vẫn comment lên ticket | Bước comment ở đường từ chối | Từ chối: không comment (trừ UC khai `reject_asks_reporter`); chỉ gán Assignee + Monitor = người từ chối khi ticket đã có Monitor đứng tên; chưa có Monitor thì bỏ bước ghi, không để run `failed` (#2955) |
| Phải thiết kế lại 2–3 lần | Thiết kế bỏ qua luật nền tảng (SoD, version) | Thiết kế phải liệt kê mọi cổng nền tảng chạm tới trước khi code |
| Thiếu dữ liệu vẫn chuyển «1. Confirm» (#2371) | Viết biểu thức trong handoff\_inputs; ô này chỉ nhận đường dẫn | Tính cột đúng/sai trong một bước derive, handoff chỉ trỏ đường dẫn tới cột đó |
| Chat không hiện phiếu gắn Monitor (#2372) | Lượt chat dùng lại phiếu do máy quét tạo; chat chỉ hiện phiếu của chuỗi do chính người hỏi khởi | “Mượn” phiếu đang chờ khi người hỏi có quyền quyết; không lộ kết quả/lỗi/đầu vào của chuỗi khác |
| Báo “cần đăng ký PAT” dù PAT còn hạn (#2374) | Lượt con do bàn giao không có phiên đăng nhập; thẻ chờ không phân biệt hết phiên với thiếu PAT | Lượt con dùng phiên của lượt cha (cùng người, cùng tenant, còn hạn); thẻ nói đúng nguyên nhân |
| Gắn Monitor xong phải chờ máy quét \~12 phút (#2373) | Bộ máy bàn giao cấm quay lại workflow đã có trong chuỗi | allow\_reentry mở “đoạn chuỗi mới”, tối đa 1 lần/chuỗi; mọi chỗ đi hết chuỗi dùng MAX\_CHAIN\_DEPTH |
| Luồng chat 2 lần duyệt, Monitor ở phiếu thứ hai (#2380) | Ô chọn Monitor chỉ nằm ở phiếu W1-02 | Một phiếu chat có ô Monitor (PL không có ô, #2569); giá trị chỉ lấy từ phiếu đã duyệt (một nguồn); W1-02 kế thừa người duyệt cha |
| Chat trả kết luận cũ dù UC đã sửa (#2379) | Khoá ticket dùng lại kết quả của bản UC cũ | Bước W1-01→UC bật rerun\_on\_target\_upgrade: UC lên bản mới thì chạy lại |
| Chọn Monitor mới nhưng vẫn dùng phiếu W1-02 cũ (#2376) | handoff\_payload bỏ rơi single\_card/business\_keys | Một danh sách OPTION\_KEYS cho compile và payload; test mọi tham số đều tới payload |
| Deploy xong W1-02 ngừng published 6 phút (#2381) | Bước MCP mới trong pack chưa gắn kết nối ⇒ cổng publish từ chối | Pack thêm bước MCP ⇒ gắn kết nối ngay sau deploy (bước 11); sửa gốc ở #2381 |
| Pipeline deploy đỏ, api không lên (#2382) | Worker giữ khoá migrate sau khi thử lại vì deadlock | Kiểm pipeline sau mỗi merge; kẹt thì tìm pod giữ khoá (pg\_locks) và xin phép xoá pod |
| Long Châu thêm phiếu thừa (TADS-67352) | Cấu hình duyệt chỉ đặt cho FPTShop | Mọi cấu hình đặt cho cả hai tenant cùng lúc; mã ticket TADS = Long Châu |
| Kết luận UC không giao PL/đội vẫn chuyển «1. Confirm» (#2393, INC-21.1) | W1-02 coi mọi kết luận do UC bàn giao là “đã xác nhận” | Kết luận không có PL, đội, người nhận, nhãn ⇒ giữ trạng thái; sửa một lần ở W1-02 cho mọi UC, không theo mã UC |
| Câu hỏi bổ sung tự khớp mẫu của chính nó (#2394, giống #2331) | Câu hỏi «loại in bom» chứa đúng từ mà mẫu tìm | Câu hỏi bổ sung không được chứa từ khoá của mẫu; test #2333 kiểm cho mọi dòng bảng |
| Dữ liệu bắt buộc khai ở hai nơi lệch nhau (#2398) | W1 kiểm “có mã shop/loại in” bằng mẫu riêng, UC trích giá trị bằng mẫu khác và không đọc comment | Có/thiếu phải suy ra từ đúng mẫu và đúng văn bản mà UC dùng để lấy giá trị (một nguồn) |
| Đăng nhập lại xong bàn giao vẫn bị giữ “lỗi hệ thống” (#2396) | Bước đọc ghi sổ mỗi lần chạy một dòng mới; dòng lỗi trước đăng nhập vẫn bị đếm | Lỗi của một bước được xoá khi cùng bước, cùng công cụ chạy lại thành công sau đó; lỗi chưa khỏi vẫn giữ |
| Số đơn bị nhận từ nhãn không phải đơn, hoặc hai số trên một dòng (#2556, SR-23.3) | Mẫu số đơn chỉ nhìn một nhãn; «mã số giao dịch», «không phải là số đơn», «N, X», «mã đơn đúng là X» đều cho ra một số | Bằng chứng ngoài nhãn chuẩn nằm trong một bảng (`ams_line_evidence`, vai `deny` / `also`) và một bước chặn đọc nó; mọi chỗ dùng số đơn đọc đầu ra của bước đó. Thêm câu mới = thêm một dòng bảng, không thêm `if` |
| Phiếu ghi đúng mã use case nhưng quy trình đích chưa phát hành ở dự án (#2559, «SR-02.1» trên VADS) làm lượt chạy lỗi `TargetNotReady` | Tuyến chỉ tra bảng; trạng thái phát hành của quy trình đích chỉ được kiểm ở bước bàn giao cuối, sau khi 23 bước đã coi tuyến là hợp lệ | Đọc trạng thái đích ngay sau bước tra tuyến bằng thao tác chung `target_readiness` (đúng luật của cổng bàn giao, tenant lấy từ lượt chạy): đích không chạy được ⇒ dòng tuyến trống = trạng thái «AMS chọn tay» có sẵn + một câu lý do. Không thêm `if` theo mã, không chọn quy trình khác thay người |
| Mã đơn không tồn tại bị đọc thành lỗi quyền / lỗi tra (#2526) | RSA/OMS trả 403 `OMSAPI:00602`, không phải 404 hay rỗng | UC dùng `ict-order-read` phải đọc `report[0].upstream_code` ngay từ đầu (đã gặp ở W2 VAC, W3 INC-12.1, W4 INC-09.1) |

## Cách chạy nhanh mà vẫn đúng

Hai cổng không bao giờ bỏ: rà độc lập trước merge và E2E thật. Mọi thứ khác rút ngắn được:

- **Baseline `ci` chạy một lần cho mỗi sha**, lưu danh sách đỏ, mọi worker dùng chung (tiết kiệm \~50% thời gian test).
- **Trong lúc code chỉ chạy test của file mình sửa**; bộ lớn chạy một lần trước merge.
- **Phần chênh <20 dòng không rà riêng**; phần lớn gộp rà một lần.
- **Song song tối đa** theo file: việc không chung file chạy cùng lúc; cùng file thì xếp chồng nhánh đã duyệt thay vì chờ merge.
- **Gộp một lần deploy + một lượt E2E** cho cả gói, rồi **merge ngay** và bấm deploy (nút Play `deploy-eks`) để bản deploy không ghi đè.
- **E2E không chờ người**: bật chính sách tự duyệt, dùng tài khoản test có sẵn SSO; cần lượt mới thì cho requester comment.
- **Worker dùng model nhanh (Sonnet)**, điều phối dùng model mạnh nhất.

## Kết quả INC-08.1

INC-08.1 đã xong về kỹ thuật cả hai luồng; còn chờ AMS nghiệm thu.

| MR | Nội dung | Issue |
| --- | --- | --- |
| !673 | Hai luồng TO-BE: W1-02 → W1-04 phản hồi requester, thẻ/comment tối giản, tra đơn bằng SSO Monitor, dán ticket vào chat | #2334 #2335 #2349 #2201 |
| !674 | Deploy không ghi đè chiến lược tra cứu | #2359 |
| !677 | Thẻ duyệt + ảnh bằng chứng dễ hiểu; từ chối không comment; khoá theo ticket | #2361 #2345 |
| !683 | Người khởi được tự quyết theo quy trình (chat tự xác nhận) | #2364 |
| Thẻ W1-02 của lượt chat bị bộ quét thay, chat không nhận kết quả (#2571) | Lượt bộ quét gửi Monitor trống và thay thẻ có Monitor người đã chọn | Lượt gửi “nói ít hơn” thẻ đang chờ (mọi khoá khác biệt đều trống) không bao giờ huỷ thẻ do người khởi chuỗi; khác biệt có giá trị vẫn thay thẻ. Sau triển khai đếm `run.handoff.superseded` có gốc chuỗi là người |
| Chat đang chờ thẻ Monitor mà lượt quét kế tiếp tạo thêm thẻ W1-02 thứ hai cho cùng ticket (#2947) | Bộ quét không biết ticket đã có chuỗi do người khởi đang mở | Ticket có chuỗi do người khởi đang mở thì bộ quét hoãn (không tạo chuỗi thứ hai) và đọc lại khi chuỗi kết thúc; chạy tới hết hạn thẻ hoặc hết giới hạn giữ. Lý do dừng hiện trong chat không còn mã quy trình |

Cấu hình đã bật trên fptshop: tự duyệt W1-02 phiếu kết luận + W1-01 hỏi lại; "người khởi được tự quyết" cho W1-01 xác nhận chat + hỏi lại; luồng chat bật cho tenant fptshop.

Còn lại (không chặn):

- [ ] AMS nghiệm thu 3 kịch bản
- [ ] AMS cung cấp danh mục Epic, xác nhận câu phản hồi requester
- [ ] Đóng ticket test FADS-52331, 52332, 52361, 52365
- [ ] Nợ kỹ thuật: item\_key 35 bước (#2365), mỗi đơn một ảnh, Re-Open sửa tay vẫn chạy lại (OQ-9)

## Master prompt — làm một UC tới Done

Copy khối dưới, điền 3 dòng ĐẦU VÀO (mọi thứ khác là mặc định), dán vào phiên điều phối (model mạnh nhất). Mỗi pha có cổng và đầu ra; chưa qua cổng thì không sang pha sau. Mẫu ĐẦU VÀO + bảng kiểm: [ams-uc-input-template.md](ams-uc-input-template.md).

```markdown
# VAI TRÒ
Bạn là điều phối viên (model mạnh nhất). Việc nặng giao worker (Sonnet), mỗi worker một worktree, không chung file. Bạn chỉ: tái hiện, quyết kỹ thuật, rà cổng bằng lệnh, gộp, merge, kiểm sau deploy, E2E, báo cáo. Mỗi issue xong báo chủ dự án một dòng: sửa gì · MR · đã deploy chưa · AMS test thế nào.
Tuân thủ: .kiro/steering/rules.md + ~/.claude/rules/root.md (ROOT: tái hiện thật trước; một nguồn; sửa gốc một lần, test đỏ khi gỡ; rà thiết kế trước code, rà code + mọi phần chênh trước merge; lần 2 hỏng cùng chỗ ⇒ đổi cách, lần 3 ⇒ hỏi chủ dự án).

# ĐẦU VÀO (người chạy chỉ điền 3 dòng)
- UC: <mã, vd INC-08.1>
- Sheet AMS: <dán dòng Use_case + các dòng Bước của UC>
- Ticket test (không bắt buộc): <FADS-…, TADS-…>

# MẶC ĐỊNH (không cần điền; phiên tự tra ở Pha 1 và ghi lại)
- workflow + pack: tìm theo mã UC trong services/runtime/workforce_seed/packs/.
- Spec: docs/specs/ams-use-case-contract.html (luồng chuẩn TO-BE, R-1..R-12). Sheet là view AMS; kỹ thuật hợp lý hơn thì tự quyết và ghi lại.
- Hệ thống MCP + chiến lược token từng bước (user|item_actor_sso|runner_pat|skill_owner_secret): đọc từ định nghĩa bước + kết nối đang gắn.
- Tenant: luôn cả fptshop VÀ long_chau.
- Ticket test để trống ⇒ đề xuất tạo "[AI TEST] …" (FADS = fptshop, TADS = long_chau; một đủ dữ liệu + một thiếu dữ liệu + một chưa có Monitor; ảnh khi kịch bản cần), chỉ tạo sau khi người chạy đồng ý. Luôn dùng ticket MỚI mỗi lượt (ticket cũ bị khoá / dùng lại phiếu cũ).
- Monitor test = người đang chạy phiên (SSO công ty, role ams.approver, PAT Jira còn hạn); cần người duyệt thứ hai thì hỏi.
- Quyền: được merge khi đủ 4 cổng và đặt chính sách duyệt/kết nối bằng API admin; xoá pod, ghi Jira, duyệt/từ chối phiếu người khác ⇒ hỏi trước.
- Song song: trước Pha 3 kiểm MR đang mở + issue status::doing chạm cùng file pack; có ⇒ báo và chờ lượt (làm nối tiếp).

# PHA 1 — RECHECK + TÁI HIỆN
Làm: đối chiếu từng bước UC với luồng chuẩn (quét → W1-01 nhận diện → cổng Monitor → cổng dữ liệu → chạy UC → W1-02 ghi PL/Hạn/Assignee/Monitor/ảnh → W1-04 phản hồi → khoá theo ticket; chat: dán ticket → W1-01 phân tích → MỘT phiếu xác nhận có ô Monitor → cùng phần kết). Chạy thật qua máy quét VÀ qua chat, trên cả hai tenant.
Cổng: mỗi lệch có run_id + lỗi nguyên văn + file:line gốc. Không sửa khi chưa tái hiện. Người dùng báo lỗi (ảnh chụp/link run) ⇒ tra run + chuỗi cha/con bằng API admin (chỉ đọc) trước khi kết luận; tách "lỗi thật" / "đúng thiết kế" / "cấu hình".
Đầu ra: bảng lệch (bước · đang làm · nên làm · gốc · cách sửa) + mỗi lệch một issue (claim.sh <n>).
THẺ NGHIỆP VỤ UC (≤ nửa trang, viết từ sheet + hệ thống thật, chữ nghiệp vụ không chữ kỹ thuật): mục tiêu · dữ liệu bắt buộc (= điều kiện cổng dữ liệu) · hệ thống đọc/ghi + quyền · các bước nghiệp vụ · quy tắc quyết định (khi nào kết luận gì, khi nào chuyển người) · hành động ghi/cấp quyền (cần phiếu duyệt?) · mẫu comment kết luận + PL/Hạn · 3–5 ca nghiệm thu (đúng · sai · biên, mỗi ca: đầu vào → kết quả mong đợi). Gửi người chạy chuyển AMS xác nhận; CHƯA xác nhận ⇒ không sang Pha 3 (Pha 2 thiết kế được làm song song). Sheet mơ hồ/mâu thuẫn ⇒ ghi câu hỏi trong thẻ, không tự đoán nghiệp vụ.
Nghiệp vụ nằm trong pack (dữ liệu), không trong code nền tảng (không if theo UC). UC không vừa khung (không xuất phát từ ticket Jira, chạy lô theo lịch…) ⇒ dừng, hỏi chủ dự án, không ép cho vừa.

# PHA 2 — THIẾT KẾ (≤10 dòng mỗi issue)
Nêu: gốc + bằng chứng; sửa ở tầng chung (không if theo UC, không cắm cờ cho từng UC); đường chuẩn dùng lại; file được/không được sửa; version cần bump; test đỏ khi gỡ; rủi ro. BẮT BUỘC liệt kê mọi cổng nền tảng thiết kế chạm tới:
- SoD/người duyệt, initiator_may_decide, inherit_parent; chính sách tự duyệt (đổi bước ⇒ bị đánh dấu cũ/tạm dừng); editable_inputs chặn tự duyệt; phiếu chỉ HỎI dữ liệu còn thiếu (guard = «thiếu thì hỏi») khai `amend_recheck_guard: false` để sau khi người duyệt điền, guard của chính nó không kiểm lại và mở lại phiếu mãi (các bước đọc giá trị vừa sửa vẫn chạy lại; #2611).
- Chiến lược token + kết nối theo TỪNG bước (bước MCP mới cần gắn kết nối, không thì publish bị chặn); phiên đăng nhập của lượt con; bước cần SSO người dùng không chạy được trong chuỗi máy quét.
- Bàn giao: handoff_inputs là ĐƯỜNG DẪN (không biểu thức — tính trong bước derive), dedupe item_key/item_version, single_card/business_keys, HandoffLoop + độ sâu (allow_reentry), rerun_on_target_upgrade; tham số mới của bước bàn giao phải vào OPTION_KEYS.
- Chat: phiếu của chuỗi dùng lại có hiện không; một nguồn cho giá trị người dùng chọn (chỉ từ phiếu đã duyệt, không từ input tự điền).
- Pack sync, chữ người dùng thấy, cả hai tenant.
Cổng: rà độc lập DUYỆT thiết kế. Nới luật nền tảng / đổi luật đã duyệt ⇒ hỏi chủ dự án (đưa phương án + khuyến nghị) + ADR.

# PHA 3 — CODE (song song)
Chia lát không chung file; CÙNG FILE PACK thì nối tiếp (merge lát trước rồi mới giao lát sau). Brief worker có: issue, thiết kế, file được/không được sửa (nêu tên file của MR đang song song), luật tốc độ (chỉ test file liên quan; so baseline ci đã lưu), commit nhưng không push. Worker quá 15 phút với bản sửa nhỏ ⇒ tự làm.
Cổng worker: ruff, pre-commit (không --no-verify, kiểm HEAD đã đổi), check_pack_versions --base origin/ci rc=0 (không amend commit thêm phiên bản skill), test mới đỏ khi gỡ (chạy thật), EKS không đỏ mới (đỏ lạ ⇒ chạy lại đúng test đó trên origin/ci). Test dùng ĐÚNG tham số/định nghĩa thật từ pack và đi qua đúng ranh giới (vd payload thật → start_handoff).

# PHA 4 — RÀ + GỘP
Rà độc lập code (không đưa kết luận của bạn); chạm bảo mật/token/engine ⇒ yêu cầu rà rò rỉ và vòng lặp. KHÔNG DUYỆT ⇒ gửi lại đúng phát hiện cho worker, commit mới, rà riêng phần chênh. Rebase origin/ci; xung đột ⇒ giữ thay đổi của ci + ý định nhánh, bump version trên ci, chạy lại test liên quan.
Cổng: DUYỆT, 0 P0/P1.

# PHA 5 — MERGE
Secret scan sạch; MR có "Closes #n"; merge ghim đúng sha đã kiểm. `deploy-eks` chạy tay sau merge (#2669).

# PHA 6 — KIỂM SAU DEPLOY (mỗi lần merge, trước khi báo AMS)
1. Pipeline deploy-eks (chạy tay, bấm Play) xanh; image api + worker = sha merge (kubectl get deploy). Đỏ ⇒ đọc log job: máy build mất ⇒ chạy lại job; api kẹt init migrate-db ⇒ tìm pod giữ khoá migrate (log "advisory lock … held by" + IP → pod), xin phép xoá pod đó.
2. Log api: "refused by hook" ⇒ publish bị chặn; mọi workflow của pack phải published trên cả hai tenant.
3. /mcp/credentials/workflows/<id> ready=true; bước mới thiếu kết nối ⇒ gắn đúng kết nối bước gốc đang dùng, restart api để publish lại.
4. /admin/auto-approval/steps: không chính sách stale; bước duyệt mới có chính sách trên cả hai tenant.
5. Kiểm lượt chạy trong khoảng gián đoạn (nếu có) và báo ticket cần chạy lại.

# PHA 7 — E2E THẬT + NGHIỆM THU
Kịch bản (mỗi tenant): (1) thiếu dữ liệu ⇒ hỏi requester đúng một lần, gắn Monitor, giữ trạng thái; (2) Jira tự động ⇒ comment kết luận + ảnh + PL/Hạn/Assignee/Monitor + phản hồi, giữ trạng thái; (3) chưa có Monitor ⇒ duyệt phiếu gắn Monitor ⇒ chạy tiếp ngay sang UC, một lượt UC duy nhất; (4) chat ⇒ MỘT phiếu có ô Monitor (không ô PL), người hỏi có `ams.approver` tự duyệt, không phiếu thứ hai; (5) sửa tay sau kết luận ⇒ không chạy lại; requester comment hoặc UC lên bản mới ⇒ chạy lại; (6) từ chối phiếu ⇒ không comment. Thêm: (7) mọi ca nghiệm thu trong thẻ nghiệp vụ, trên ticket thật, kết quả khớp đúng "kết quả mong đợi" đã được AMS xác nhận.
Cổng: mỗi kịch bản có run_id từng bước, id comment, id ảnh; đọc ảnh + thẻ thật (qua subagent) — không chữ kỹ thuật, thẻ chờ nói đúng nguyên nhân.

# ĐẦU RA CUỐI
Bảng MR · issue · nội dung · đã deploy; bảng kịch bản E2E · run_id · kết quả (gồm từng ca nghiệp vụ trong thẻ); thẻ nghiệp vụ UC bản AMS đã xác nhận; cấu hình đã đặt (chính sách duyệt, kết nối, tenant); việc còn mở có issue; quyết định cần chủ dự án; hướng dẫn test ngắn cho AMS. Cập nhật mục "Lỗi đã gặp & bài học" của tài liệu này.

# LƯU Ý (đã trả giá)
- Không báo "đã chạy/đã xong/không ghi gì" khi chưa kiểm; sai thì đính chính ngay (vd "PAT hai kết nối tính riêng" — sai, kiểm code trước khi nói).
- Commit: kiểm HEAD đã đổi (đừng nối | tail che lỗi hook); worktree cần symlink node_modules; file test ≤800 dòng.
- Phiên SSO công ty hết ~30 phút rỗi (do SSO công ty, không phải AgentOS).
- Thao tác ngoài (duyệt/từ chối phiếu người khác, xoá pod, ghi Jira) ⇒ hỏi trước; lệnh bị chặn thì không tìm đường vòng.
- Chạy song song tối đa, baseline ci một lần mỗi sha, merge ngay khi đủ cổng, báo từng issue xong.
```
