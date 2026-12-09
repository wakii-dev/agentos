# ADR-0080 — Nối `kb_table_planner.plan()` vào **cascade trả lời** qua một **detector tất định** (lần đầu lane KB gọi tool trong lượt thật): điều kiện gọi (có `kb_table` trong scope **và** câu hỏi có ý tra/tính, **không** bộ từ khoá nghiệp vụ mới), chèn sau `admit` trong `kb_answer._turn_body:197`, ghi `setattr(turn, TURN_ATTR, plan)` **trước** composer verify; **hợp nhất** hai nơi khai field-mang-số (TD-0552); hình dạng **hai phần** của câu trả lời (OQ-7/TD-0562); đóng **TD-0553**

> **Ported from v2 ADR-0074 (`frt-aix-bo` @ `a51e47ba`)** — spec `docs/specs/kb-v2-port.html` (T-5, R-32), B duyệt 2026-10-21. Port: KhoiPD@fpt.com (B) · M = agent (Claude Code).

## v3 port notes

- **Nguồn:** bản v2 nguyên văn ở dưới (đã đánh số lại tham chiếu ADR theo bảng §Design-9 của `docs/specs/kb-v2-port.html` + OQ-5: v2 0067→0074 · 0068→0075 · 0070→0076 · 0071→0077 · 0072→0078 · 0073→0079 · 0074→0080 · 0075→0081; v2 ADR-0069 *không* port — số **ADR-0069 trong v3 là ADR ETL**, mọi chỗ ghi "v2 ADR-0069" ở dưới là ADR nghỉ phép của v2). ADR ≤ 0057 trùng số giữa v2 và v3.
- **Đổi tên máy móc** theo `contracts/naming-map.json` (ADR-0069 §6): `AGENTOPS_*`→`AGENTOS_*`, `agentops_*`→`agentos_*` (env + metric), ns `ho-agentops*`→`agentos*`, host `agentops.test`→`agentos.test:8443`, `services/runtime/agents/`→`services/runtime/workers/`, `agent_types`→`skill_types`.
- **`file:dòng`, commit, TD-xxxx và số đo trong thân bài là của v2 @ `a51e47ba`** (lịch sử quyết định). Vị trí tương ứng trong v3 do task port của spec `kb-v2-port` xác nhận lại trên code v3 — không coi thân bài là mô tả code v3. Nợ v2 TD-0518…0588 được nạp lại vào ledger v3 ở T-26 (R-32).
- **Status trong v3:** Proposed — port, chờ A ký Responsible AI Checklist cùng MR `kb-v2-port` (mức delegation giữ như v2). Dòng *Status* của v2 bên dưới mô tả trạng thái **ở v2**.
- **Khác biệt v3 (§Design-9):** Port nguyên quyết định; `kb_answer` của v3 có Intent Gateway ở trước (ADR-0064), điểm chèn sau `admit` được T-11 xác nhận lại trên code v3.

---


**Status:** Accepted (implemented, merged wave-4 `aedb8d03`) — Proposed — R-31 của `docs/specs/kb-harness-wave-4.html` (B duyệt **2026-10-19 23:07 +07**; nợ wave-3 nạp scope B duyệt **2026-10-20**); đóng **TD-0553** (P1), hấp thu **TD-0552**, **TD-0551**, **TD-0562**
**PM revisit deadline:** 2026-11-19
**Date:** 2026-10-20
**Decider:** KhoiPD (B)
**Author (M):** agent (Kiro) · mọi path/symbol/số dòng **grep-verify trên work tree** `feat/khoipd-kb-harness-wave-4` (uncommitted), 2026-10-20; ADR viết **trước code** (§13.1.7)
**Approver (A):** ⬜ chờ — **L3 ⇒ cần A duyệt + Responsible AI Checklist trước merge** (rules §11; OQ-2: B kiêm A)
**BMAD Delegation Level:** **L3** — **lần đầu lane KB gọi tool trong lượt trả lời end-user**; hệ trả **số tiền** cho người dùng, sai ở đây là một con số định mức sai mà vẫn có trích dẫn
**Affected pillars / streams:** Pillar 04 — Harness components **Tool** (gọi planner trong lượt), **Orchestration** (chèn detector + planner vào cascade), **Validation** (number grounding, hình dạng hai phần)
**Related plan(s):** `docs/specs/kb-harness-wave-4.html` (R-31, T-12; §Design "R-31 ADR" + "R-31 detector + nối planner"; §Changelog 2026-10-20; OQ-6/OQ-7) · ADR-0076 §Decision 6-7 + §Rủi ro còn lại RR-1/TD-0553, RR-4/TD-0551, RR-5/TD-0562, RR-8/TD-0552
**Reuse strategy:** **ADOPT** `kb_table_planner.plan()` (`services/runtime/ai/kb_table_planner.py:252`, trả `TablePlan:103`) + trần `MAX_TOOL_CALLS=4` (`:58`) / `MAX_RETRIES=1` (`:60`) + đường đọc `kb_number_grounding.from_turn` (`:291`) qua `TURN_ATTR` (`:96`) — **đã dựng ở wave-3, chưa nối** · **EXTEND** cascade `kb_answer._turn_body` (`services/runtime/ai/kb_answer.py:197`) + `TablePlan.numbers()` (`:121`) để hợp nhất với `TOOL_VALUE_FIELDS` (`kb_number_grounding.py:68`) · **BUILD** `services/runtime/ai/kb_table_detect.py` (detector tất định) · **AVOID** gọi planner **mọi** lượt (tốn token), whitelist tên bảng / `if "công tác phí" in question` (bộ từ khoá nghiệp vụ mới), nối `setattr` **không** có điều kiện gọi (planner chạy mù), nới verifier (`kb_answer_verify.py` ngoài file-set)

---

## Context

Wave-3 (ADR-0076) đã dựng đủ lớp bảng: `kb_table`/`kb_table_row`, 4 tool generic, và `kb_table_planner.plan()` — **nhưng chưa nối vào đường chat**. ADR-0076 §Rủi ro còn lại RR-1 và `kb_number_grounding.py:92` ghi rõ: *"planner has no production call site"*. grep tự xác nhận lại **2026-10-20**:

```
grep -rn 'kb_table_planner' --include=*.py services/ | grep -v tests
  services/runtime/ai/kb_table_planner.py:226  logger.info("kb_table_planner recovered …")
  services/runtime/ai/kb_table_planner.py:228  logger.warning("kb_table_planner could not map …")
  services/runtime/ai/kb_table_planner.py:352  logger.warning("kb_table_planner abstains …")
  services/runtime/ai/kb_number_grounding.py:92  # … planner has no production call site
  services/runtime/ai/eval/kb_tool_calc.py:23   It does NOT go through the chat cascade, because plan() has …
```

⇒ **4 hit đều là docstring / log của chính nó**, 0 call site production. `kb_number_grounding.from_turn` (`:291`) đọc `getattr(turn, TURN_ATTR, None)` ⇒ hôm nay luôn `None` ⇒ mọi lượt thật `tool_numbers=()` ⇒ ADR-0076 §Decision 7 ("mọi số truy về `value_text`") **chưa được thi hành trên đường chat**. Lane `tool_calc` (`eval/kb_tool_calc.py`) gọi tool **trực tiếp**, không qua cascade, nên hợp đồng được đo nhưng **đường thật chưa chạy**. Đây là **TD-0553 (P1)**.

Vế thứ hai (TD-0552, P3): có **hai nơi** khai "field nào của tool mang số" — `kb_number_grounding.TOOL_VALUE_FIELDS` (`:68` = `("value_num","total","days")`) và `kb_table_planner.TablePlan.numbers()` (`:121`). Hai bản có thể trôi lệch; `test_from_plan_matches_tableplan_numbers` ghim parity. Vì R-31 là slice **đụng `kb_table_planner.py`**, nó hấp thu TD-0552.

Vế thứ ba (OQ-7/TD-0562, B chốt 2026-10-20 §Changelog): **hình dạng câu trả lời** khi có phép tính. Nối planner mà không định ranh giới ⇒ model có thể trộn số tính vào văn bản trích dẫn và verifier chấm nhầm.

Vì sao ADR riêng: đây là **lần đầu lane KB gọi tool trong lượt trả lời end-user** (spec §Design "R-31 ADR"), và detector + điều kiện gọi + đường ghi `TURN_ATTR` là hợp đồng mới ở biên cascade ↔ planner ↔ number-grounding.

## Decision

1. **Nối planner bằng một DETECTOR TẤT ĐỊNH, không gọi mọi lượt.** `services/runtime/ai/kb_table_detect.py` (mới) quyết "lượt này có cần planner không" bằng **hai vế đều từ dữ liệu/cấu trúc**: (a) scope có `kb_table` khả dụng (bảng `published` trong tenant/scope của lượt), **và** (b) câu hỏi có **ý tra/tính**. Chỉ khi **cả hai** đúng mới gọi `plan()`. MUST NOT gọi planner mọi lượt (tốn token + độ trễ, ADR-0076 A3-class); MUST NOT nối `setattr` mà bỏ điều kiện (planner chạy mù trên lượt không có bảng).

2. **CẤM bộ từ khoá nghiệp vụ mới cho vế (b).** Vế "câu hỏi có ý tra/tính" MUST NOT là `if "công tác phí" in question` hay whitelist tên bảng (§6 constraints cấm hardcode chủ đề/tên bảng). OQ-6 còn 2 hướng — (a) tái dùng tín hiệu intent/route **đã có** trong cascade; (b) để planner tự quyết (gọi `tbl_describe` trước, dừng sớm nếu không khớp — tốn 1 lượt tool). **Phải đọc code intent/route ở Stage 2 trước khi viết dòng đầu** (spec OQ-6); nếu B chưa chốt, lấy đề xuất (a) ghi §Design Autonomous Decisions. Dù (a) hay (b), tín hiệu MUST từ cấu trúc, không từ danh sách từ nghiệp vụ.

3. **Chèn vào cascade sau `admit`, ghi `TURN_ATTR` TRƯỚC composer verify.** Điểm chèn là `services/runtime/ai/kb_answer._turn_body` (`:197`) sau bước admit. Sau khi `plan()` chạy, MUST `setattr(turn, kb_number_grounding.TURN_ATTR, plan)` (`TURN_ATTR` = `"_kb_table_plan"`, `:96`) **trước** khi composer verify, để `from_turn` (`:291`) đọc được `TablePlan` thật thay vì `None`. Đây là "một dòng" như TD-0553 ghi — nhưng phải đứng **đúng thứ tự** (trước verify).

4. **Trần 4 lượt tool + ask-back khi ambiguous GIỮ NGUYÊN.** `MAX_TOOL_CALLS=4` (`:58`), `MAX_RETRIES=1` (`:60`), `MAX_TURNS` (`:64`) không đổi. `ambiguous=true` ⇒ **ask-back**, MUST NOT đoán hộ trục còn thiếu (degrade-to-resolvable, ADR-0076 §6). Model **MUST NOT trả số**: prose model bị bỏ, sản phẩm là `TablePlan.results`.

5. **HỢP NHẤT field-mang-số (TD-0552).** `TablePlan.numbers()` (`:121`) và `TOOL_VALUE_FIELDS` (`kb_number_grounding.py:68`) MUST là **một** nguồn: cho `numbers()` trả thêm `arguments` rồi `from_plan`/`from_turn` đọc qua `TOOL_VALUE_FIELDS`, giữ `test_from_plan_matches_tableplan_numbers` **xanh** sau hợp nhất. MUST NOT để hai bản khai khác nhau.

6. **GATE QUAN TRỌNG — hình dạng HAI PHẦN của câu trả lời (OQ-7/TD-0562, B chốt 2026-10-20).** Câu trả lời có phép tính MUST gồm: **(1)** nội dung văn bản **nguyên văn + trích dẫn** — verifier/R-8 **KHÔNG nới** (`kb_answer_verify.py` ngoài file-set, §3 constraints); rồi **(2)** phần tính toán **ghi nhãn do CODE sinh** (từ `TablePlan`, không phải prose model). **Ranh giới hai phần là CẤU TRÚC do code sinh**, MUST NOT là một đoạn văn model tự phân. `fabricated_number` chấm **phần (1)**; phần (2) chấm bằng **công thức + nguồn từng đầu vào**. Không dựng được nhãn phần (2) ⇒ **degrade về (1)**, MUST NOT trộn (B-5).

7. **TD-0551 — đối số NGÀY của calculator phải đối chiếu câu hỏi.** Truyền câu hỏi (hoặc `turn.formulations`) vào lớp claim và đòi **mọi đối số số** của một `total` phải neo được — gồm đối số **ngày** (`tbl_date_span`), không chỉ đơn giá. Số không neo được (kể cả ngày model bịa) ⇒ **MUST NOT phát biểu** (đóng fail-open-cho-vế-ngày của ADR-0076 RR-4).

8. **Mọi số trong câu trả lời vẫn truy về `kb_table_row.value_text` hoặc `formula.total` (ADR-0076 §7 — KHÔNG đổi, nay THI HÀNH).** Sau khi nối, ADR-0076 mục 7 lần đầu có hiệu lực trên đường chat: `from_turn` đọc `TablePlan` thật, lớp claim neo số, số không neo ⇒ không nói.

9. **Những gì KHÔNG đổi.** (a) 4 tool generic + `risk_level=low`/`L0` (ADR-0076 §5) không đổi; `tbl_rate_total` vẫn **không tự tra rate**. (b) Verifier/abstain (ADR-0050) và cascade System-1/System-2 (ADR-0048) không đổi — tool là nguồn **số**, không phải nguồn **câu**. (c) Trần/retry của planner không đổi. (d) `kb_answer_verify.py` MUST NOT bị sửa (cấm §3).

## Consequences

### Positive
- ADR-0076 §7 **lần đầu thi hành trên đường chat**: một câu "cấp 4 đi 35 ngày Nhóm 3 tổng bao nhiêu" đi qua planner, số neo về `value_text` + `formula.total`, số không neo không được nói. `tool_grounded` trong golden `tool_calc` đổi (R-31 đã nối) — đo được, không suy luận.
- TD-0552 đóng: một nguồn khai field-mang-số ⇒ parity không còn cách trôi lệch âm thầm.
- Hình dạng hai phần cho verifier một bề mặt sạch: phần trích dẫn chấm bằng R-8 cũ (không nới), phần tính chấm bằng công thức + nguồn ⇒ `fabricated_number` không bị phần tính làm nhiễu.

### Negative
- Thêm một nhánh cascade có thể gọi tới 4 lượt tool trên lượt khớp detector ⇒ token + độ trễ cho đúng lớp câu đó. Giảm thiểu: detector tất định 2 vế nên lượt không có bảng **không** trả giá (0 token).
- Detector sai chiều (a): bỏ sót câu cần tính (false-negative) ⇒ không tệ hơn hôm nay (hôm nay 0% gọi); sai chiều (b): gọi planner cho câu không cần ⇒ tốn 1 lượt `tbl_describe` rồi dừng sớm. Hai chiều đều **degrade-to-resolvable**, không sai số.

### Neutral
- Hành vi **không đổi** với lượt không có `kb_table` trong scope: detector vế (a) false ⇒ planner không chạy.
- `recover_tool_input` giữ nguyên trạng làm lưới lượt rỗng (ADR-0076), không đổi.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | `setattr(turn, TURN_ATTR, plan)` **không** điều kiện gọi (nối "một dòng" trần trụi) | Planner chạy **mù** trên mọi lượt kể cả không có bảng ⇒ tốn token + có thể dựng số cho câu không hỏi số |
| A2 | Gọi planner **mọi** lượt rồi để nó tự dừng | Chi phí token/độ trễ trên 100% lượt để phục vụ một phần nhỏ; detector tất định rẻ hơn nhiều |
| A3 | Vế "có ý tra/tính" = whitelist tên bảng / `if "công tác phí"` | §6 constraints cấm hardcode chủ đề; sai trên biến thể; tên use case lọt vào code production |
| A4 | Để **model** tự phân ranh giới hai phần của câu trả lời | OQ-7: ranh giới MUST là **cấu trúc do code sinh**; model tự phân ⇒ verifier chấm nhầm, trộn số bịa vào phần trích dẫn |
| A5 | Giữ hai nơi khai field-mang-số, chỉ thêm test parity | Parity test bắt lệch **sau khi** đã lệch; hợp nhất một nguồn khử nguyên lớp (TD-0552 đóng, không chỉ canh) |
| A6 | Fail-open cho đối số **ngày** (giữ như ADR-0076 RR-4) | B-5/TD-0551: ngày model bịa cũng là số không nguồn; đòi neo mọi đối số, kể cả ngày |
| A7 | Nới verifier để phần tính "qua cửa" dễ hơn | Cấm §3: `kb_answer_verify.py` ngoài file-set; nới verifier = sửa phép đo cho khớp hành vi |

## Implementation Tasks

### Backend (`services/runtime/ai/`)
- `services/runtime/ai/kb_table_detect.py` *(mới)* — detector tất định 2 vế (scope có `kb_table` **và** câu có ý tra/tính); tín hiệu (b) từ intent/route đã có (OQ-6 (a)) hoặc planner-tự-quyết (b), **không** bộ từ khoá mới.
- `services/runtime/ai/kb_answer.py:197` (`_turn_body`) — chèn detector sau `admit`; `plan()` chạy ⇒ `setattr(turn, TURN_ATTR, plan)` **trước** composer verify.
- `services/runtime/ai/kb_table_planner.py:121` (`numbers()`) — trả thêm `arguments`, hợp nhất với `TOOL_VALUE_FIELDS` (`kb_number_grounding.py:68`); giữ `test_from_plan_matches_tableplan_numbers`.
- `services/runtime/ai/kb_number_grounding.py` — lớp claim nhận câu hỏi/`formulations`, đòi neo **mọi** đối số (gồm ngày — TD-0551); hình dạng hai phần (phần (2) nhãn do code sinh).

### Tests
- `services/tests/test_kb_table_detect.py` *(mới)* — detector: có bảng + ý tính ⇒ gọi; không bảng ⇒ không gọi (0 token); tín hiệu từ cấu trúc, không từ từ khoá.
- `services/tests/test_kb_number_grounding.py` — đối số ngày không neo ⇒ không phát biểu tổng; hai phần tách đúng; `test_from_plan_matches_tableplan_numbers` xanh sau hợp nhất.
- `services/tests/test_kb_answer_cascade.py` — câu cần tra+tính trong scope có bảng ⇒ `tool_numbers ≠ ()`, số neo về `value_text`; exit gate: `grep -rn 'kb_table_planner' … | grep -v tests` > 0 call site thật.

### Documentation
- `docs/roadmap/decisions/0070-kb-table-knowledge-layer.md` — khi A duyệt: ghi "§Decision 7 được thi hành trên đường chat bởi ADR-0080; RR-1/TD-0553, RR-4/TD-0551, RR-8/TD-0552 đóng".
- `docs/specs/kb-harness-wave-4.html` §Design "R-31" — trỏ ADR này ở bảng "4 ADR".

## Rủi ro còn lại (Residual risk)

| # | Rủi ro tồn dư | Giảm thiểu đang có | Chủ sở hữu | Ledger |
|---|---|---|---|---|
| RR-1 | **Detector vế (b) chọn sai** chiều (a/b chưa chốt — OQ-6) ⇒ bỏ sót hoặc gọi thừa | Cả hai chiều degrade-to-resolvable (bỏ sót = như hôm nay; gọi thừa = 1 lượt `tbl_describe` dừng sớm); đọc intent/route ở Stage 2 trước khi viết | B + chủ `kb_table_detect.py` | OQ-6 / R-31 |
| RR-2 | **Nhãn `unit` sai tầng** (ADR-0076 RR-2/TD-0538): hàng tháng nhận `unit` ngày | Giá trị luôn `value_text` nguyên văn + trích dẫn `section_path`; phần (2) nhãn do code sinh từ `TablePlan` | chủ `table_header.py` | **TD-0538** (P2) |
| RR-3 | **Câu "12 ca đêm tổng bao nhiêu"** — số lượng do người hỏi nêu vẫn khó neo | B chốt OQ-7: phần (2) ghi nhãn do code sinh; không neo được ⇒ degrade về (1), không trộn | B + chủ `kb_number_grounding.py` | **TD-0562** (P2) |
| RR-4 | **Bảng >500 hàng** `served_rows` không có vị từ khoá (ADR-0076 RR-3) | `truncated=true`+`ambiguous=true` ⇒ ask-back (không im lặng) | chủ `table_verify.py` | **TD-0537** (P2) |
| RR-5 | **R-31 là mục L3** lần đầu lane KB gọi tool trả **số tiền**, không người soát độc lập | RAI checklist wave-4 nêu; golden `tool_calc` đo `calc_accuracy`/`fabricated_number` mỗi CI | OQ-2 — B/A = KhoiPD | RAI |

## Responsible AI Checklist

L3 ⇒ **phải hoàn tất trước merge** (rules §11). Checklist ở `docs/governance/rai/kb-harness-wave-4.md` (tạo song song), khuôn `docs/governance/responsible-ai-checklist.md`. Ba rủi ro **bắt buộc** nêu: (1) **lần đầu lane KB gọi tool trong lượt end-user** trả **số tiền** — reliability từ harness (planner bounded + number-grounding + verifier không nới), không từ "model tính đúng"; (2) **số không neo MUST NOT được phát biểu** (gồm đối số ngày — TD-0551), phần tính toán nhãn do **code** sinh (OQ-7); (3) **verifier/R-8 không nới** — phần trích dẫn chấm bằng cổng cũ, `kb_answer_verify.py` ngoài file-set.

## Bổ sung #2835 (2026-12-08) — tính toán khi số liệu nằm trong văn xuôi

> Thiết kế chủ dự án duyệt 2026-12-08 (GitLab #2835, quyết định Q1–Q3). Bằng chứng tái hiện: 9 câu một lượt qua ingress CI — câu cần tính bị `verify_failed` / `composer_no_answer` / trả lời thiếu tổng mà vẫn `answered`; planner **không chạy lần nào** vì vế (a) chỉ nhận `kb_table` đã publish, trong khi ingest chỉ đọc bảng từ PDF (mọi tài liệu MD/DOCX ⇒ 0 bảng).

1. **Vế (a) mở rộng (sửa §Decision 1).** Vế (a) = *có bảng đang phục vụ* **HOẶC** *một đoạn đã admit của lượt có ≥1 claim số*. Không có bảng ⇒ `should_plan` trả `""` (planner chạy không gợi ý bảng). Vế (b) giữ nguyên; thứ tự giữ (vế (b) trước, miễn phí). Câu không có ý số ⇒ 0 lời gọi model (có test).
2. **Tool thứ năm `kb_calc` (bổ sung §Decision 9a).** Một tool tính tổng quát, thuần, không `conn` (`DB_FREE_TOOLS`), đăng ký cùng đường `register_table_tools`: cây biểu thức giới hạn (`+ − × ÷ %` "phần trăm của", `floor`; ≤8 phép; chia 0 / phép lạ / toán hạng thiếu nguồn ⇒ `invalid_input`). `tbl_rate_total` giữ nguyên.
3. **Model chỉ CHỌN toán hạng.** Code trích danh sách toán hạng (`kb_table_detect.operand_menu`: số trong câu hỏi `q<n>`, trong đoạn đã admit `p<n>`, kể cả số chữ "một ngày"; bỏ số thứ tự dòng và "Điều N") kèm `span`; model thấy bản **đã redact theo map của lượt**, số bị redact không được đưa. Lá biểu thức chỉ là `{"ref": op_id}`; planner thay `operands` model viết bằng mục trong danh sách; `op_id` lạ ⇒ sửa 1 lần rồi `abstain_schema`. Kết quả `tbl_lookup` có trích dẫn vào danh sách thành `t<n>`.
4. **Lớp claim kiểm nguồn từng toán hạng (bổ sung §Decision 8).** Tổng của `kb_calc` chỉ được nêu khi **cả hai**: mọi toán hạng có `span` nằm thật trong chunk đã admit / câu hỏi / dòng tra trước đó và `span` đọc ra đúng `value`; **và** tổng tính lại bằng cùng bộ đánh giá khớp tổng đã ghi (`kb_number_operands.calc_verdict`). `TablePlan` mang thêm `evidence` (chunk đã admit) + `asked` (câu hỏi chưa redact) cho việc kiểm lại này.
5. **Hai phần được NỐI vào câu trả lời (thi hành §Decision 6).** Sau khi phần (1) qua verifier: `calculation_block` (code dựng, công thức + nhãn nguồn theo `source` đã kiểm) qua `check_output` rồi mới gửi. "Có ý định tính" được xác định **chắc chắn**, không đoán theo chữ: planner **đã gọi `kb_calc`** trong lượt (`TablePlan.calc_attempted`) mà không run nào được nhận, hoặc khối tính bị `check_output` giữ ⇒ dòng thiếu R-10 (`kb_persona.partial_gap_line(CALC_GAP_ABOUT)`), verdict vẫn `answered`, `outcome_reason=calc_not_computed`, metric `agentos_kb_calc_not_computed_total{stage=no_total|block_guarded}` (Q2: không verdict mới). Câu chỉ **trông giống** câu cần tính theo cấu trúc ("bao nhiêu/mấy" + số hoặc "hơn/tổng/cộng/chênh/lần" — cũng đúng với câu tra thường như "làm 4 năm được bao nhiêu ngày") mà planner không thử tính ⇒ **không** thêm dòng nào cho người dùng, chỉ đếm `stage=intent_only` (rà G8 Pass 6: cổng chỉ nói khi chắc). **#2871 — chủ dự án 2026-12-09: tạm TẮT hiện tổng do `kb_calc` tính** (`AGENTOS_KB_CALC_DISPLAY`, mặc định OFF, đọc ở một cửa `kb_number_operands.display_verdict`): lượt có `kb_calc` luôn là quy định + nguồn + dòng thiếu như trên; lớp kiểm vẫn chạy ngầm, mỗi run không hiện được đếm ở `agentos_kb_calc_withheld_total{reason}`; tổng đã qua mọi kiểm mà bị giữ vì công tắc ⇒ `outcome_reason=calc_display_off`. Bật lại khi thiết kế mới (#2882) có spec. `tbl_rate_total` / `tbl_date_span` không đổi. **#2867 / #2871:** công thức còn chỗ không kiểm được (đơn vị hoặc cấu trúc) ⇒ tổng KHÔNG được hiện dù công tắc bật, người hỏi thấy dòng thiếu như trên; `outcome_reason=calc_unit_doubt:<kinds>` (`unreadable_unit` · `unit_product` · `rate_beside_amount` · `fractional_count` · `sign_against_wording`) + metric `agentos_kb_calc_unit_doubt_total{kind}`; verdict vẫn `answered`. Vì vậy `outcome_reason` khác NULL trên lượt `answered` nghĩa là "phần tính có ghi chú", không phải lượt hỏng — lọc lượt hỏng theo `outcome`.
6. **Q1 — composer từ chối khi đã có tổng kiểm được.** (b) prompt composer mang dòng ngữ cảnh `kb_answer_prompt.CALC_CONTEXT_NOTE` (KHÔNG đổi `BASE_RULES`); (a) vẫn từ chối ⇒ code dựng phần (1) bằng `span` của toán hạng kèm `[c:id]`, qua **cùng** verifier, rồi khối tính, toàn bộ qua `check_output`.
7. **Q3 — "đúng số, sai đối tượng/bậc"** không chặn bằng code: hiển thị công thức + nguồn từng toán hạng, condition audit giữ trong luồng, đo ở golden.

**Ngoài phạm vi (MR riêng):** strip số thứ tự dòng phía nguồn của verifier (RC L4); ingest bảng MD/DOCX (spec T-4); câu hỏi nêu số trong văn xuôi bị coi là chưa neo (over-block, RC §7).

## References

- Spec: `docs/specs/kb-harness-wave-4.html` (R-31, T-12; §Design "R-31 ADR" + "R-31 detector + nối planner"; §Changelog 2026-10-20 — hình dạng hai phần; §Verification R-31; OQ-6, OQ-7)
- ADR được thi hành/bổ sung: `docs/roadmap/decisions/0070-kb-table-knowledge-layer.md` (§Decision 6-7; RR-1/TD-0553, RR-4/TD-0551, RR-5/TD-0562, RR-8/TD-0552)
- ADR liên quan: `docs/roadmap/decisions/0048-answer-cascade-system1-system2.md` · `docs/roadmap/decisions/0050-grounded-answer-validation-abstain.md` · `docs/roadmap/decisions/0001-adr-template.md` (khuôn)
- Code (grep-verify 2026-10-20): `services/runtime/ai/kb_table_planner.py:58,60,64,103,121,252` · `services/runtime/ai/kb_number_grounding.py:68,96,255,291` · `services/runtime/ai/kb_answer.py:197,469` · `services/runtime/ai/eval/kb_tool_calc.py:23` · call site production = **0** (4 hit đều docstring/log)
- Ledger: `docs/techdebt/TECHDEBT.md` — **TD-0553** (P1), **TD-0552** (P3), **TD-0551** (P2), **TD-0562** (P2), TD-0537/TD-0538
