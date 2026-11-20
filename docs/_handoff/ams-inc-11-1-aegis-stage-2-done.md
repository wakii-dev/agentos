# ams-inc-11-1-aegis — Stage 2 done (T-3 + T-6)

> Spec: `docs/specs/ams-inc-11-1-aegis.html` (bản nháp 5) · Issue #2091 · nhánh `feat/ams-inc-11-1-aegis`
> Không commit, không push, không deploy. Không sửa: engine (`services/runtime` ngoài packs), golden, `lc-payment-read.json`, `infra/`, spec.
> Đọc trước khi làm Stage 3: mục "Lệch so với spec / brief" (có một lệch tên bước).

## Files changed (Stage 2)

| File | Việc |
|---|---|
| `docs/specs/_tools/dwf-tool-bindings.json` | `INC-11.1#0` mới (jira-requester-read.jira_get_issue, `after` column_derive `ticket_facts`); `#1` đổi sang vac-order-read.getVaccineOrderByTicket (+ `after` `order_facts`); `#2` đổi sang lc-payment-read.getPaymentHistory (+ `after` `payment_facts`); `#3` thêm `after definition:rule_table_decision → table_lookup conclusion`. Chữ `skill` của #1/#2/#3 giữ nguyên (khớp workbook). |
| `services/runtime/workforce_seed/packs/drafts/ams-w2-order-payment-investigation.json` | Hai bước `s01/s02_get_order` (rsa-by-project) thay bằng 9 bước do **chính bộ sinh dựng** từ binding (xem "Cách dựng draft"); `definition.mcp_server_strategies` của INC-11.1; server `vac-order-read` trong `mcp_servers`. 14 workflow khác + các khoá cấp pack khác: không đổi. |
| `…/packs/authoring/ams-w2-order-payment-investigation.json` | Overlay `wf_ams_inc_11_1` viết lại (version **2.0.0**); `pack.mcp_servers.vac-order-read` (transport aegis, token_strategy user, base_url mock trong cụm); 1 dòng `pack._comment`. |
| `…/packs/ams-w2-order-payment-investigation.json` | Thành phẩm sinh lại qua `pack_from_template.finished()` (không sửa tay). |
| `…/packs/ams-w1-ticket-coordination.json` | **Sửa trực tiếp thành phẩm** (bộ sinh không tái tạo được W1, xem dưới): dòng `ams_use_case_fields` `{TADS, INC-11.1, pl "", epic "", assignee "", monitor_only true}`, bảng 1.5.0 → **1.6.0**, `wf_ams_w1_01` 1.32.0 → **1.32.1** (cổng #2066). `s07c_action` không đụng (AD-13). |
| `services/tests/test_s3_w2_pack.py` | INC-11.1 vào danh sách "own files" của `test_pl_is_the_template_s_or_the_ams_input…` (nó có dạng PL + bàn giao riêng như INC-03/21/SR-22.3). |
| `services/tests/test_s1_w1_pack.py` | dòng INC-11.1 trong `ams_use_case_fields`, version bảng 1.6.0. |
| `services/tests/test_ams_2054_inc031_followups.py` | version `wf_ams_w1_01` 1.32.1. |
| `services/tests/test_s3_w2_inc031_pack.py` | INC-11.1 được phép ghi đè `jira-requester-read` (cùng INC-03.1/03.2, AD-8). |
| `docs/_handoff/ams-inc-11-1-aegis-stage-2-done.md` | file này. |

Stage 1 giữ nguyên (catalog, fixture, pod, library-vac-sales, manifest, 3 test mcp, `test_vac_sales_library_defs.py`).

## Cách dựng draft (không workbook)

Như `ams-inc-08-1-require-media-done.md`: gọi `_pack_from_template_build._steps` cho bốn hàng mẫu `INC-11.1 #0..#3` (loại `fetch`/`fetch`/`fetch`/`detect`, hệ thống Jira / RSA VAC / RSA VAC / —) trên thư viện hiện tại, dán kết quả vào draft. Cùng cách dựng trên `INC-08.1 #0..#3` ra **giống hệt** 27 bước của draft INC-08.1 đã commit (trừ hai version skill mới hơn: `table_evidence_image` 1.1.0, `workflow_handoff` 1.1.0), nên cách dựng đáng tin. `workflow_handoff` của INC-11.1 dùng 1.1.0 (bản mới nhất, như INC-21.1 / SR-22.3).
`mcp_server_strategies` nằm trong draft (như INC-03.1/INC-15.1: bộ sinh không có khoá này, ba draft trước đó cũng ghi tay vào draft).
Server `vac-order-read` trong draft sinh theo quy tắc của `_servers` (display_name từ catalog, token_strategy `skill_owner_secret`, L0, tool theo skill); overlay đặt danh tính/đường nối (`user` + `aegis` + base_url mock).

## Bước cuối cùng của wf_ams_inc_11_1 2.0.0 (đọc từ thành phẩm)

| Id | Skill | Guard | Ghi chú |
|---|---|---|---|
| `s00a_jira_get_issue` | `mcp_jira_requester_read_jira_get_issue@1.0.1` | — | `issue_key=${issue_key}`; server `jira-requester-read` ghi đè `skill_owner_secret` (AD-8) |
| `s00b_ticket_facts` | `column_derive@1.0.1` | — | `has_media` (đúng chuỗi biểu thức của INC-08.1), `monitor_email`, `has_monitor`, `ticket_code` (chỉ đầu vào, OQ-11), `has_ticket_code`, `go`, `stop_reason` (ảnh/clip → Monitor → mã phiếu khám), `lookup` |
| `s01a_get_vaccine_order_by_ticket` | `mcp_vac_order_read_get_vaccine_order_by_ticket@1.0.0` | — (for_each trên `lookup`) | `as lookup`, `max_items 1`, `actor_from ${lookup.monitor_email}`; `order_code`, `ticket_code` từ `lookup` |
| `s01b_order_facts` | `column_derive` | `s00b….go == 1 and s01a….items.0.orderCode` | `degrade_when_skipped.cases`: (1) `go != 1` ⇒ `${s00b….stop_reason}`; (2) `go == 1 and not …orderCode` ⇒ "Không tìm thấy đơn … với phiếu khám …". Chọn mã: `payment_code` đầu vào, else đúng 1 mã VÀ mã đó chưa "đã trả" (`paymentStatus` ≠ `'2'`, cột `paid_status`, OQ-2), else `pick = 0` + `pick_reason` (liệt kê mã). Ra `pay_items`, `amount_rsa` (= `payment`, OQ-1), `remaining_rsa`, các cột `*_text` ("chưa có" khi vắng) |
| `s02a_get_payment_history` | `mcp_lc_payment_read_get_payment_history@1.1.0` | `s01b….pick == 1` | for_each trên `pay_items`, `as pay`, `max_items 1`, `actor_from ${pay.monitor_email}`; title ghi đè (không còn "RSA VAC") |
| `s02b_payment_facts` | `column_derive` | `s01b….pick == 1` | `remaining_payment` (remainingAmount), `remaining_payment_calc` (= total − totalRealAmount), `over` yes/no/unknown (`amount_rsa > remaining_payment`), `over_by`, `rem_match` yes/no/unknown, `remaining_gap`, `missing_text`, `money_text`, `ready`. `degrade_when_skipped`: case `pick == 0` ⇒ `${s01b….pick_reason}`; `unless` = s01b đã bị bỏ qua |
| `s03a_detect` | `rule_table_decision@1.1.0` | `s02b….ready == 1` | 5 luật loại trừ, chỉ so cột với hằng: `amount_unknown` (over unknown) · `exceeds_remaining` (over yes) · `remaining_unknown` (over no, rem_match unknown) · `remaining_mismatch` (over no, rem_match no) · `within_remaining` (over no, rem_match yes). Lý do cố định, mỗi câu có "tại thời điểm chạy lượt"; số tiền nằm ở cột `money_text` |
| `s03b_conclusion` | `table_lookup@1.0.0` | `s02b….ready == 1` | `ams_w2_conclusions` (use_case, project, check_id ↔ conclusion). **Chưa có dòng INC-11.1** (OQ-10): PL = đầu vào `pl` của AMS |
| `s03c_handoff` | `workflow_handoff@1.1.0` → `wf_ams_w1_02` | `check_id and check_id != 'amount_unknown' and (pl or conclusion.pl)` | `handoff_inputs`: issue_key, issue_type, project_key, `pl ${pl || conclusion.pl}`, assignee_team, labels, `monitor ${s00a….monitor_name?}`, `ticket_note` (số tiền + kết luận). `degrade_when_skipped`: `amount_unknown` ⇒ "Chưa đủ số … thiếu ${missing_text}"; có kết luận mà chưa có PL ⇒ "Chưa có PL cho kết luận …"; `unless` = chưa có kết luận |

Đầu vào mới: `ticket_code` (type string, `required:false`, `x-agentos-chat-required:true`, pattern tạm = dạng mã đơn 6–64 ký tự có ≥1 chữ số, `x-agentos-pattern-reason`, chưa có `x-agentos-derive` — OQ-11), `payment_code` (advanced, tuỳ chọn). `order_code` giữ `required:true`.
`mcp_server_strategies`: `jira-requester-read = skill_owner_secret`, `vac-order-read = lc-payment-read = item_actor_sso`. Mức pack giữ `user` (+ `runner_pat` cho jira-requester-read).
`data_classes`: `order, payment, health_data (AD-9), ticket_attachment`; `data_purpose` chỉ đọc. `result_steps` (R-6): `s03a_detect` (đầu, `headline reason`, `key_columns [order_code, check_id]`, cột `money_text`) · `s01b_order_facts` (dòng đơn + dòng đợt) · `s02b_payment_facts` (dòng Payment: phải thu, đã thu, còn lại theo `remainingAmount`, còn lại theo phải thu − đã thu, isPayment); số vắng hiện "chưa có".

## Lệch so với spec / brief (đọc kỹ)

1. **Tên bước.** Spec/brief đặt `s03a` = bước tính số, `s03b` = rule table, `s03c` = table_lookup, `s03d` = handoff. Bộ sinh chỉ chèn bước `column_derive` **sau** bước tool của hàng đứng trước (`after`), không chèn trước `rule_table_decision` của hàng #3, nên bước tính số là **`s02b_payment_facts`**, rule table là `s03a_detect`, lookup `s03b_conclusion`, handoff `s03c_handoff`. Giữ id do bộ sinh sinh ra (ROOT: một nguồn — viết tay id khác thì lần sinh lại từ workbook làm overlay vỡ `FinishError`). Spec §Design cần sửa tên khi rà (Stage 4); Stage 3 dùng id trong bảng trên.
2. **W1 không sinh lại bằng bộ sinh.** Draft + overlay W1 không chứa bảng `ams_use_case_fields` (nhiều bảng của W1 chỉ có ở thành phẩm); sinh lại W1 từ draft+overlay ra file lệch thành phẩm hiện tại ~94 nghìn ký tự (đo trên `origin/ci` sạch, trước khi đụng W1): bảng, mcp_servers, `mcp_server_strategies`, bước và đầu vào của cả 4 workflow đều do tay. Theo tiền lệ `f8c3fab2` (INC-15.1), sửa trực tiếp thành phẩm W1: một dòng + version bảng + version `wf_ams_w1_01`. Authoring/draft W1: không đổi.
3. **Trôi `shop_value` bỏ như INC-08.1.** Sinh lại W2 thêm `shop_value` handoff-only vào 11 workflow (07.1, 08.1, 10.1, **11.1**, 14.1, 15.1, 15.2, 20.1, SR-02.1, SR-03.1, SR-13.1) mà thành phẩm commit không có; đã bỏ đúng các mục đó (script kiểm: mọi workflow ngoài 11.1 bằng `origin/ci` sau khi bỏ). Đây là lý do `test_the_finished_pack_is_the_draft_plus_the_overlay` vẫn đỏ như trên `origin/ci`.
4. **`pack_lint` W1 = 1 finding, có sẵn.** `[handoff] s07c_action: hand-off to 'wf_ams_sr_05_1' does not pass its required input(s) ['shop_value']` — y hệt trên `origin/ci` sạch (đã chạy bằng `git archive`). Không phải do thay đổi này; sửa nó cần đụng `s07c_action` (cấm, AD-13) hoặc sửa nhóm trôi `shop_value` (việc riêng). W2: 0 finding.
5. **`amount_unknown` làm lượt `degraded` bằng cách bỏ qua `s03c_handoff` có lý do** (R-5 liệt kê "thiếu một trong hai số để so" là degrade; luật rule table không tự làm lượt degraded). Với `amount_unknown` không chuyển W1-02 dù có `pl`.
6. **Chưa có dòng INC-11.1 trong `ams_w2_conclusions`** (OQ-10, không bịa PL). Không có `pl` ⇒ mọi lượt có kết luận kết thúc `degraded` "Chưa có PL cho kết luận X" (như `no_pl_degrades` của 1.1.5). Có `pl` ⇒ chuyển W1-02.
7. **Lý do của rule table cố định** (`rule_table_decision` không thế `${}`), nên "X đ / Y đ / vượt Z đ" ở cột `money_text` (facts, đi qua `decisions`), không ở `reason`. `ticket_note` ghép số tiền + lý do.
8. **`paymentStatus == 2` = "đã trả"** là quy ước của mock (OQ-2), đặt ở một chỗ: cột `paid_status` của `s01b_order_facts`. Nghĩa thật chưa biết.
9. `payment_code` do AMS nhập không được kiểm là mã của đơn (spec không đòi).
10. `description` của workflow (sinh từ workbook, là một ví dụ intent) vẫn là câu cũ "isPayment…"; sửa cần workbook.
11. `test_ams_2065…::test_every_aegis_lookup_runs_as_the_monitor_and_only_in_inc_15_1` đỏ sẵn trên `origin/ci` (03.2, SR-22.3); nay liệt kê thêm INC-11.1 trong "Left contains" — cùng test đỏ, không thêm test đỏ mới.

## Kết quả cổng

```
python scripts/pack_lint.py <W2> <W1>
OK   …/ams-w2-order-payment-investigation.json (0 finding(s))
FAIL …/ams-w1-ticket-coordination.json (1 finding(s))   ← có sẵn trên origin/ci (mục 4)
python scripts/check_pack_versions.py --base origin/ci <W2> <W1>     → rc 0
```

Canonical JSON so với `origin/ci` (`python /tmp/…/canon_check.py`, script ở cuối file):

```
ams-w2-order-payment-investigation.json workflows 15 | equal to origin/ci: 14 | differ: ['wf_ams_inc_11_1']
   top-level keys that differ: ['_comment', 'mcp_servers']
ams-w1-ticket-coordination.json workflows 4 | equal to origin/ci: 3 | differ: ['wf_ams_w1_01']
   top-level keys that differ: ['tables']
OK
```

Sinh lại byte-ổn định: ghi lại hai lần, SHA-256 không đổi.

Test (`python -m pytest --noconftest -q -p no:cacheprovider -o addopts='' services/tests/test_s3_w2_pack.py services/tests/test_ams_2065_inc151_monitor_sso.py`):

| | failed | errors |
|---|---|---|
| `origin/ci` sạch (git archive) | `test_s3_w2_pack::test_the_finished_pack_is_the_draft_plus_the_overlay`, `test_ams_2065…::test_every_aegis_lookup_runs_as_the_monitor_and_only_in_inc_15_1` | `test_installs_per_workflow_tenant_and_publishes_only_once_bound`, `test_w2_w3_w4_install_side_by_side_in_the_same_tenants` (cần PG) |
| nhánh này | **cùng 2 tên** | **cùng 2 tên** |

Bộ rộng hơn (≈50 file W1/W2/pack/generator/lint/handoff, cùng lệnh, cùng danh sách so với `origin/ci` sạch): lần chạy đầu thấy 5 test đỏ mới; 4 sửa bằng cập nhật test như trong bảng file (đều là test ghim version/bảng/danh sách ghi đè) — xanh lại; còn **`test_s3_w2_golden::test_the_golden_passes_every_r8_gate[wf_ams_inc_11_1-long_chau]`** đỏ vì golden cũ viết cho hai bước `mcp_rsa_get_order` — **đúng kế hoạch, Stage 3 viết lại golden** (`_broken` cũng). Thêm: `test_mcp_tool_contracts_doc::test_build_is_deterministic…` đỏ do Stage 1 (catalog) + binding mới; sinh lại ở Stage 4. Chạy lại bộ rộng sau khi sửa test (cùng ≈50 file): `origin/ci` sạch 26 failed + 96 errors; nhánh này 27 failed + 96 errors; so danh sách tên: **chỉ thêm một tên**, `test_s3_w2_golden…[wf_ams_inc_11_1-long_chau]` (golden cũ, Stage 3 thay); không tên nào khỏi danh sách đỏ. 96 errors là test cần PG (không có `--noconftest`), 3 failed trong `test_s1_w1_pack` (rai checklist, generator structure, golden w1_03) đỏ sẵn.

## Bằng chứng hành vi (offline, cùng bộ chạy golden, KHÔNG phải golden commit)

Chạy 14 ca tạm (không ghi vào repo) qua `run_golden` + `GoldenEngine` trên thành phẩm thật: jira-requester-read mock có `monitor_email` + tệp đính kèm; `vac-order-read` dùng fixture Stage 1; `lc-payment-read` cần thêm câu trả lời cho `PC-MOCK-11xx` (**Stage 3 phải thêm vào `lc-payment-read.json`** — tôi chỉ vá trong tiến trình khi thử):

| Ca (đơn · phiếu · thanh toán) | Trạng thái | Kết luận / lý do duy nhất | Lời gọi vac / payment |
|---|---|---|---|
| 1101 · TK-1101 (mã tự chọn PC-1101; Payment còn 500000) | degraded (chưa PL) | `within_remaining` (biên: 500000 = 500000, không phải lỗi) | 1 / 1 |
| 1103 · TK-1103 · `payment_code` PC-1132 (Payment total 1.000.000, đã thu 200.000, còn 800.000) | degraded (chưa PL) | `exceeds_remaining`, vượt 200.000 đ (số tiền đợt 1.000.000, còn lại RSA 1.000.000, lệch +200.000) | 1 / 1 |
| 1101 · `payment_code` PC-1199 (Payment còn 700000) | degraded | `remaining_mismatch`, gap −200.000 đ | 1 / 1 |
| 1106 (RSA không có `remainingAmount`) | degraded | `remaining_unknown` | 1 / 1 |
| 1101 · `payment_code` PC-1198 (Payment không có `remainingAmount`) | degraded | `amount_unknown` ("thiếu số còn lại phía cổng thanh toán"), handoff bỏ qua | 1 / 1 |
| ticket chỉ pdf + xlsx | degraded | "Ticket chưa có ảnh/clip …" | 0 / 0 |
| ticket không Monitor | degraded | "Ticket chưa có Monitor …" | 0 / 0 |
| không nhập `ticket_code` | degraded | "Chưa có mã phiếu khám …" | 0 / 0 |
| 1105 (đơn không có) | degraded | "Không tìm thấy đơn … với phiếu khám …" | 1 / 0 |
| 1103 không `payment_code` (2 mã) | degraded | "có 2 mã thanh toán (PC-MOCK-1131, PC-MOCK-1132) …" | 1 / 0 |
| 1104 (không `orderPayments`) | degraded | "chưa có mã thanh toán nào …" | 1 / 0 |
| 1102 (1 mã đã trả) | degraded | "chỉ có mã … đã thanh toán xong …" | 1 / 0 |
| 1103 · PC-1132 · `pl=PL1.1` | **succeeded** | `exceeds_remaining`, `s03c_handoff` succeeded (→ wf_ams_w1_02) | 1 / 1 |
| 1101 · PC-1198 · `pl=PL1.1` | degraded | `amount_unknown`, không chuyển | 1 / 1 |

Mỗi ca `degraded` có đúng **một** lý do (`run.error`), các bước bị bỏ qua không thêm lý do thứ hai. `ticket_note` đã ghép: "Ticket TADS-…: đối soát đợt thanh toán của đơn … (phiếu khám …, mã thanh toán …) tại thời điểm chạy lượt.\nSố tiền của đợt (RSA): 1.000.000 đ; số còn lại phía cổng thanh toán: 800.000 đ; số còn lại phía RSA: 1.000.000 đ; vượt 200.000 đ; chênh lệch số còn lại (RSA − cổng thanh toán): 200.000 đ.\nKết luận: …".

Gợi ý khoá golden (Stage 3): `outputs.s00b_ticket_facts.rows_derived.0.{go,stop_reason,lookup}`, `outputs.s01b_order_facts.rows_derived.0.{pick,payment_code,pay_items,pick_reason}`, `outputs.s02b_payment_facts.rows_derived.0.{over,over_by,rem_match,remaining_gap,remaining_payment_calc,money_text}`, `outputs.s03a_detect.decisions.0.check_id`, `outputs.s03c_handoff.target_workflow`, `steps.<id>.status`, `run.status`, `run.error`, `calls.vac-order-read.getVaccineOrderByTicket`, `calls.lc-payment-read.getPaymentHistory`. Ba lần đỏ-khi-gỡ cần: guard `go` (s01b), `actor_from` (s01a/s02a), đổi `>` thành `>=` trong `over` (ca biên 1101 PC-1101: sẽ thành `exceeds_remaining`).

## Còn mở / việc cho các stage sau

- **Stage 3:** golden + `_broken` trên shape mới (id bước ở trên); thêm `PC-MOCK-11xx` vào `lc-payment-read.json`; test dùng chung ảnh/clip + test chiến lược (R-13) + test cổng ADR-0103 (hai tool read L0); `test_s3_w2_golden` đang đỏ ở INC-11.1.
- **Stage 4:** sinh lại `docs/integrations/mcp-requirements.{html,xlsx}`, `mcp-tool-contracts.html`, hướng dẫn test; sửa tên bước trong spec §Design; `pack_goldens.json`.
- **T-5:** credential Jira của chủ worker cho `wf_ams_inc_11_1/s00a` (usage `skill_owner_secret`), thiếu ⇒ `PublishRefused('mcp_credential')`.
- OQ mở ảnh hưởng dữ liệu: OQ-1 (amount_rsa = `payment`), OQ-2 (`paymentStatus`), OQ-3 (chọn mã), OQ-4 (`remainingAmount` vs `total − totalRealAmount`), OQ-10 (PL), OQ-11 (biểu thức mã phiếu khám), OQ-13 (workbook cần dòng `INC-11.1 TT 0` "Đọc ticket Jira: tệp đính kèm"), OQ-16 (TADS provisional), OQ-18, OQ-19.
- Không kiểm: aegis/Jira/RSA VAC thật, pytest PG (`test-eks.sh`), Temporal thật, rà G8 độc lập.

## Lệnh chạy lại

```
python scripts/pack_lint.py services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json
python scripts/check_pack_versions.py --base origin/ci services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json
python -m pytest --noconftest -q -p no:cacheprovider -o addopts='' services/tests/test_s3_w2_pack.py services/tests/test_ams_2065_inc151_monitor_sso.py services/tests/test_s1_w1_pack.py services/tests/test_ams_2054_inc031_followups.py services/tests/test_s3_w2_inc031_pack.py
```

Sinh lại W2 (không workbook): nạp mọi `drafts/*.json`, `pack_from_template.finished(drafts, load_library(packs_dir))`, lấy pack W2; với mỗi workflow mà thành phẩm commit **không** có input `shop_value` thì bỏ `shop_value` khỏi bản sinh; `dump()` (khoá sắp xếp, indent 2, LF) ghi đè thành phẩm. Kiểm: mọi workflow ngoài `wf_ams_inc_11_1` bằng bản commit.

Script so canonical JSON:

```python
import json, subprocess
PK = "services/runtime/workforce_seed/packs/"
canon = lambda x: json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
for name, changed in (("ams-w2-order-payment-investigation.json", {"wf_ams_inc_11_1"}),
                      ("ams-w1-ticket-coordination.json", {"wf_ams_w1_01"})):
    base = json.loads(subprocess.check_output(["git", "show", f"origin/ci:{PK}{name}"], encoding="utf-8"))
    cur = json.load(open(PK + name, encoding="utf-8"))
    b = {w["id"]: w for w in base["workflows"]}; c = {w["id"]: w for w in cur["workflows"]}
    assert set(b) == set(c)
    diff = {i for i in c if canon(b[i]) != canon(c[i])}
    assert diff == changed, diff
print("OK")
```
