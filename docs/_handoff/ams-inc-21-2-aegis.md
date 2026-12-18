# ams-inc-21-2-aegis — Execution Prompt

> Plan: `docs/specs/ams-inc-21-2-aegis.html` (approved 2026-12-11) · Stages: 7 · Deliverables: T-0 … T-11 · Issue #3068
> Stage 0 xong 2026-12-11: đọc `docs/_handoff/ams-inc-21-2-aegis-stage-0-done.md` trước khi mở Stage 1.
> Đọc spec TRƯỚC mỗi stage. Spec thắng prompt này khi lệch; lệch thì sửa spec + hỏi owner, không tự đi lệch.

## TASK

Làm AMS use case INC-21.2 (FADS, FPT Shop): boom giá / boom hotsale in được nhưng thiếu dòng khuyến mãi. Thêm workflow `wf_ams_inc_21_2` 1.0.0 vào pack W2 + phần định tuyến W1, đi tới MR vào `ci` có đủ bằng chứng (test, rà độc lập, E2E thật).

## WORKING DIR

- Repo `agentos/` (git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos).
- Issue #3068 đã nhận (`claim.sh`): nhánh `feat/3068-ams-inc-21-2-aegis`, worktree `tmp/wt-3068`, cắt từ `origin/ci` `9180e3e85` (11/12), fast-forward lên `bb8585342` cùng ngày (131 commit; ci đã đổi pack W1 + W2 và golden W1-01). Làm việc trong worktree, không trong checkout chính (đang ở `ci`, pull-only).
- Spec, file này và `ams-inc-21-2-aegis-stage-0-done.md` đã chép vào worktree, CHƯA commit. Commit cả ba ở ranh giới Stage 0 → 1 (`docs(ams): spec + handoff INC-21.2`, `Refs #3068`), trước dòng sửa đầu tiên của Stage 1. Bản ở checkout chính chỉ là bản nháp cũ; sau khi commit, bản trong nhánh là bản duy nhất.

## CONTEXT

- Khuôn: `wf_ams_inc_21_1` 1.13.1 (pack W2, cùng server ict-boom-read; bước đọc ticket, dữ liệu bắt buộc, phần kết + handoff W1-02 đã qua E2E). Khuôn workflow fragment riêng + phần W1: spec `ams-inc-26-1-aegis`.
- Không skill / server mới. Dùng: `mcp_jira_requester_read_jira_get_issue` 1.0.1, `ticket_agent_comments` 1.0.0, `ams_ticket_required_check` 1.2.0, `column_derive` 1.0.1, `mcp_ict_boom_read_get_boom_status` 1.0.0, `mcp_ict_boom_read_get_product_by_sku` 1.0.0, `mcp_ict_promotion_read_get_promotion_by_code` 1.0.0, `mcp_ict_promotion_read_get_promotion_rules_by_code` 1.0.0, `table_unnest`, `rule_table_decision` 1.1.0, `table_lookup`, `table_sort`, `table_evidence_image` 1.1.0, `template_columns_select`, `workflow_handoff`. Kiểm lại phiên bản trên ci lúc code.
- Số trên ci `bfbc1aad` (11/12) — chỉ để tham khảo, lấy số mới nhất lúc code: pack W2 0.7.62, `ams_w2_conclusions` 1.60.0, W1-01 1.123.0, `ams_use_case_routes` 1.23.0, `ams_use_case_keywords` 1.45.0, `ams_use_case_fields` 1.55.0, `ams_required_fields` 1.37.0.
- Bằng chứng lệch hiện tại: FADS-53212 (`[AI TEST]`, 07/12) bị W1 chuyển vào INC-21.1, nhận câu `boom_shown`, ảnh `boom-evidence-run_383dff6592624cea.png`.
- Dữ liệu thật cho T-9 (kiểm ánh xạ loại KM, AD-5) / nghiệm thu: FADS-52227 — SKU 00928156, shop 30411, KM-1126-0810 (hotsale), KM-1026-1422 (KM tháng), KM-1026-1455 (BH 1 đổi 1).

## OWNER DECISIONS (đã chốt, phải phản ánh đúng)

- **OQ-1 = B:** không có tool trả cờ «in boom» của cơ cấu KM. Không chờ aegis. Không có luật `print_flag_off`. Ca `unexplained` chuyển PL Data, ghi chú có câu «chưa kiểm được cờ in boom».
- **OQ-3 (AMS):** KM lên boom = giảm giá (giá gạch), tặng PMH, trả góp 0%. KM khác ⇒ `promo_kind_not_on_boom`, phản hồi requester đúng câu «Loại KM này không lên boom theo quy định hiện hành.» Danh sách nằm ở bảng pack mới `ams_boom_promo_outputs`, không nằm trong biểu thức.
- **OQ-5 (AMS):** KM in boom không loại trừ KM có cơ cấu trên RSA. CTKM ticket nêu có `promotionExcludes` chứa `hotSalePromotionCode` của boom ⇒ `excluded_by_hotsale` = cấu hình bất thường ⇒ chuyển PL Data (không phải câu «đúng cấu hình»). Chỉ kiểm một chiều. Priority 2 (sau `unexplained` 1, trước `need_info` 3).
- **T-0 (owner 2026-12-11, spec AD-5, AD-6):** không gọi thử tool bằng token lấy tay. Mọi lần đọc aegis đi qua `item_actor_sso` (phiên SSO của Monitor) như SR-23.2. Ánh xạ loại KM trong `ams_boom_promo_outputs` là giả thuyết theo tên trường (`verified_against` null), kiểm bằng response thật ở T-9. `boom_kind` ba trạng thái; `unknown` ⇒ `unexplained`.
- **Thứ tự (owner 2026-12-11, spec AD-8):** implement → E2E thật → MR → reviewer merge vào `ci` → AMS nghiệm thu. T-1 làm sau merge. Mô tả MR liệt kê các điểm AMS chưa xác nhận.
- **Các OQ còn lại dùng mặc định của spec** (OQ-2 so giờ cập nhật boom với `creationTime`; OQ-4 ngành / thương hiệu ⇒ `unexplained`; OQ-6 boom chưa hiện ⇒ dừng, ghi chú nhờ chạy INC-21.1, không PL; OQ-7 Epic để trống; OQ-9 không đổi loại ticket; OQ-10 mẫu `KM-\d{4}-\d{4}`, thiếu mã ⇒ hỏi requester). Đã ghi ở §Design AD-7. Không trả lời thay AMS; AMS trả lời khác ⇒ sửa dữ liệu pack.

## CONSTRAINTS

- Đọc trước: `.kiro/steering/rules.md` (G0, G1, G2, G4, G8, G9, G10, P1, P8), `docs/guide/ams-use-case-playbook.md` (luồng chuẩn, «Lỗi đã gặp», Pha 2 danh sách cổng nền tảng), `CLAUDE.md`.
- Harness: nghiệp vụ là dữ liệu pack. Cấm `if` theo mã UC trong code nền tảng, cấm file `.py` production tên inc_21 / boom / promotion. Thiếu khả năng ở tầng chung ⇒ dừng, ghi Open Question, hỏi owner.
- `fetch origin ci` trước dòng sửa đầu tiên; `rebase origin/ci` ngay trước push / MR, rồi mới chạy test EKS cuối.
- Phần W1 (routes, keywords, fields, required, golden W1-01) là file của chủ W1: làm trong cùng MR, ghi riêng trong mô tả MR, chủ W1 đồng ý trước merge. `allowed_targets` + `wf_ams_inc_21_2` chỉ thêm ở lần publish.
- Đổi luật từ khoá INC-21.1 (thêm `none_of` chữ KM) là đổi hành vi UC đã DONE: phải chấm lại bộ 143 vé mẫu của spec `ams-w1-01-keyword-fix` bằng chính engine của repo, 0 vé đang đúng bị làm sai.
- Thao tác ra ngoài phải hỏi owner trước: tạo issue / milestone, ghi Jira (ticket `[AI TEST]`: soạn nháp, đăng khi owner đồng ý), deploy nhánh lên dev EKS dùng chung, duyệt / từ chối phiếu của người khác.
- Agent chỉ TẠO MR. Không merge, không bấm Play `deploy-eks`. Tiêu đề + mô tả MR viết tiếng Việt.
- Không commit trong một stage; commit ở ranh giới stage sau khi exit gate xanh. Pre-commit thật (không `--no-verify`). Secret / PII scan trước commit.
- Không ghi `updateBy` (mã nhân viên) vào ghi chú, ảnh, thẻ.
- Không lấy, nhận hay lưu token SSO / mật khẩu của người nào. Golden + test chạy trên mock (không cần token); gọi aegis thật chỉ ở T-9 qua phiên Monitor.
- Không ghi host nội bộ (aegis, Nacos, Keycloak) vào file mới trong repo (P7); dùng tên biến `AGENTOS_MCP_AEGIS_BASE_URL`.

## STAGES (DAG)

### Stage 0 — T-0 gọi thật (chỉ đọc) + chuẩn bị

**✅ Xong 2026-12-11** — chi tiết ở `docs/_handoff/ams-inc-21-2-aegis-stage-0-done.md`.

| Deliverable | Kết quả |
|---|---|
| T-0 (phạm vi đổi, AD-5) | Đường đọc = `item_actor_sso` như SR-23.2. Hợp đồng 4 tool đọc từ mock fixture + `mcp-tool-contracts.html`, ghi ở §Design. Gọi thật dời sang T-9 |
| T-2 | Issue #3068, milestone `ams-inc-21-2-aegis`, nhánh + worktree từ `origin/ci` `9180e3e85` |

- Exit gate (đổi theo AD-5): §Design có hợp đồng + dòng khởi tạo bảng đánh dấu chưa kiểm chứng; issue tồn tại; worktree tồn tại, `git log -1` = origin/ci lúc claim. Ánh xạ thật kiểm ở Stage 5.
- T-1 không chặn Stage 1 (owner, spec AD-8): AMS nghiệm thu sau khi merge.

### Stage 1 — cấu hình (song song, không chung file)

| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| A | T-3: fragment `wf_ams_inc_21_2` 1.0.0 (bước theo §Design «Các bước», `mcp_server_strategies` ict-boom-read + ict-promotion-read = `item_actor_sso`, `actor_from` email Monitor); bảng `ams_boom_promo_outputs` 1.0.0; dòng INC-21.2 · FADS trong `ams_w2_conclusions`; `include_workflows`; sinh pack W2 | `packs/authoring/fragments/wf_ams_inc_21_2.json` (mới), `packs/authoring/ams-w2-order-payment-investigation.json`, `packs/ams-w2-order-payment-investigation.json` (sinh bằng `scripts/pack_from_template.py`, cùng cách INC-26.1) | `wf_ams_inc_21_1` (bước + handoff), `wf_ams_sr_23_2` (đọc Promotion, ngày giờ VN) |
| B | T-5: W1 routes / keywords / fields / required + golden W1-01 (ca FADS-53212-dạng ⇒ INC-21.2, ca FADS-42457-dạng ⇒ INC-21.1) + chấm lại 143 vé mẫu | `packs/authoring/ams-w1-ticket-coordination.json` + bản sinh, `services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl`, test W1 mới | phần W1 của `ams-inc-26-1-aegis`; câu hỏi lại không chứa từ khoá của mẫu (#2394) |
| C | T-6 phần mock: `fixture_by_argument` cho ca golden (dữ liệu tổng hợp, hợp đồng không đổi) | `tools/mcp_mock/fixtures/ict-promotion-read.json`, `tools/mcp_mock/fixtures/ict-boom-read.json` | fixture INC-21.1 / SR-23.2 hiện có |

- Exit gate: `python scripts/pack_lint.py` 0 finding; `python scripts/check_pack_versions.py --base origin/ci` rc 0; workflow W2 khác không đổi byte (so `git diff` pack sinh); test mock catalog / conformance hiện có xanh; bảng chấm 143 vé: 0 lost.
- Handoff: `docs/_handoff/ams-inc-21-2-aegis-stage-1-done.md` (file đổi, số phiên bản, kết quả chấm W1).

### Stage 2 — golden + test (đọc stage-1-done)

| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| D | T-4: golden `wf_ams_inc_21_2.jsonl` (một ca mỗi kết luận + biên: quá 10 SKU, quá 5 mã, không Monitor, một dòng lỗi, mọi dòng lỗi, 403 Promotion) + `_broken.jsonl`; test pack (chiến lược token theo workflow, PII / `updateBy`, chữ người dùng), test brute force tổ hợp cờ (0 khớp 0 luật, 0 khớp 2 luật); sửa số ghim phiên bản ở test cũ (grep, chỉ đổi số) | `services/tests/fixtures/workflow_golden/wf_ams_inc_21_2*.jsonl`, `services/tests/test_ams_<issue>_inc212_*.py`, test ghim phiên bản |
| E | T-6 phần catalog: `docs/specs/_tools/dwf-tool-bindings.json` (INC-21.2#n), `dwf_catalog.py`, sinh lại `docs/integrations/mcp-requirements.html` + `mcp-tool-contracts.html`; hàng INC-21.2 trong `scripts/e2e/fixtures/pack_goldens.json` | các file vừa nêu |

- Exit gate: pytest các file mới + test W2 / W1 liên quan xanh; mỗi test mới đỏ khi gỡ đúng phần sửa (chạy thật, ghi lệnh); `make contracts-check` (nếu chạm contracts/) xanh.
- Handoff: `docs/_handoff/ams-inc-21-2-aegis-stage-2-done.md`.

### Stage 3 — T-7 test toàn bộ

- Rebase origin/ci, chạy lại sinh pack nếu ci đổi pack W1 / W2 (bump số trên ci, không đè). Chạy `scripts/test-eks.sh` cho nhánh và baseline ci cùng sha: danh sách đỏ của nhánh ⊆ đỏ của ci. Đỏ lạ ⇒ chạy lại đúng test đó trên origin/ci (G4.3.7).
- Handoff: `docs/_handoff/ams-inc-21-2-aegis-stage-3-done.md` (sha đã test, số test, đỏ có sẵn).

### Stage 4 — T-8 rà độc lập (G8)

- Reviewer (model mạnh nhất) đọc spec + `git diff origin/ci...HEAD`, không nhận kết luận của người làm. Chạm token / handoff ⇒ yêu cầu rà rò rỉ và vòng lặp bàn giao. Sửa ⇒ rà riêng phần chênh. Ghi `Pass N — YYYY-MM-DD` vào §Reviewer Log (append-only).
- Exit gate: 0 finding P0–P1 (mục tiêu 0 P0–P3).

### Stage 5 — T-9 E2E thật (hỏi owner trước khi deploy lên dev EKS dùng chung)

- 7 kịch bản ở mục «PHA 7» của playbook trên ticket `[AI TEST]` FADS MỚI mỗi lượt (fptshop) + ca nghiệm thu §Verification của spec. Monitor test phải thuộc `ams_monitors`, có PAT Jira fptshop và quyền đọc Promotion ICT (INC-02.1 từng 403 `IAMAPI:00403`). Soạn nháp ticket trước, đăng khi owner đồng ý. Owner tự đăng nhập SSO.
- Kiểm ánh xạ loại KM (AD-5): một ticket mang KM-1126-0810, KM-1026-1422, KM-1026-1455 (SKU 00928156, shop 30411). Đọc output thật của s03 / s04, ghi vào spec §Design (run_id, ngày). Mỗi phần tử `outputs[]` khớp đúng một dòng `ams_boom_promo_outputs`; lệch ⇒ sửa dòng bảng, bump bảng + pack, chạy lại golden, rà riêng phần chênh (G8), điền `verified_against`.
- Exit gate: mỗi kịch bản có run_id từng bước, id comment, id ảnh; đọc ảnh + thẻ thật (qua sub-agent) không còn chữ kỹ thuật.
- Handoff: `docs/_handoff/ams-inc-21-2-aegis-stage-5-done.md`.

### Stage 6 — T-10 MR

- Secret / PII scan, rebase, push, tạo MR vào `ci` (tiếng Việt, `Closes #<issue>`, mục riêng cho phần W1, bảng bằng chứng). Đồng bộ spec §Tasks + issue trong cùng MR (G1.10). Dừng ở đây: reviewer quyết định merge.
- Sau khi reviewer merge và deploy (không phải việc của agent): kiểm sau deploy theo PHA 6 playbook (image = sha merge; workflow published; `/mcp/credentials/workflows/wf_ams_inc_21_2.fptshop` ready; chính sách duyệt không stale; log `deploy/agentos-api` không `seeding failed` / `refused by hook`), rồi một MR nhỏ thêm `allowed_targets` nếu chưa publish trong MR chính.

### Stage 7 — T-11

- Dry-run trên vé INC-21.2 đã đóng (AMS cung cấp, không ghi Jira), bảng vé · nhánh tự động · kết luận AMS (R-11). Hướng dẫn test ngắn cho AMS ở `review/ams-inc-21-2-test-guide.md` (gitignored).

## ORCHESTRATOR

Đọc lại spec mỗi stage · giao stage cho sub-agent (prompt một dòng theo G2: TASK · WORKING DIR · CONTEXT · FILES TO READ · DELIVERABLES + FILES TO WRITE · TEMPLATE + CANONICAL PATH · EXIT GATE · HANDOFF) · kiểm exit gate bằng lệnh, không tin lời kể · FAIL ⇒ quy trình G4.3 ngay trong stage, quy tắc 2 lần · viết handoff · mở stage kế. Báo owner một dòng mỗi stage xong.

## ERROR RECOVERY

Agent trả về thiếu ⇒ chạy lại đúng phần thiếu · hạ tầng hỏng ⇒ khởi động lại, không mock thay · job dài ⇒ chạy nền, poll · ci chen commit chạm pack W1 / W2 ⇒ rebase, bump số trên ci, chạy lại test liên quan · thấy MR / issue `status::doing` khác chạm cùng pack ⇒ báo owner, làm nối tiếp.

## FINAL EXIT

R-1 … R-11 và T-0 … T-10 ✅ có bằng chứng · E2E đủ 7 kịch bản + ca nghiệm thu · rà độc lập 0 P0–P1 · scan sạch · MR đã tạo, spec §Tasks + issue đồng bộ · danh sách việc còn mở có issue.
