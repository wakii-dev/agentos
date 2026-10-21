# ADR-0076 — Bổ sung ADR-0055: lớp tri thức **thứ ba** `kb_table`/`kb_table_row` (bảng ≥2 chiều) cạnh `kb_fact` (attribute→value **1 chiều**) và `kb_entity`; cổng verify **tất định** lúc ingest — không qua ⇒ `quarantined`, **không serve**; 4 tool **generic** read-only đọc nó và mọi số trong câu trả lời **truy về `kb_table_row.value_text`**

> **Ported from v2 ADR-0070 (`frt-aix-bo` @ `a51e47ba`)** — spec `docs/specs/kb-v2-port.html` (T-5, R-32), B duyệt 2026-10-21. Port: KhoiPD@fpt.com (B) · M = agent (Claude Code).

## v3 port notes

- **Nguồn:** bản v2 nguyên văn ở dưới (đã đánh số lại tham chiếu ADR theo bảng §Design-9 của `docs/specs/kb-v2-port.html` + OQ-5: v2 0067→0074 · 0068→0075 · 0070→0076 · 0071→0077 · 0072→0078 · 0073→0079 · 0074→0080 · 0075→0081; v2 ADR-0069 *không* port — số **ADR-0069 trong v3 là ADR ETL**, mọi chỗ ghi "v2 ADR-0069" ở dưới là ADR nghỉ phép của v2). ADR ≤ 0057 trùng số giữa v2 và v3.
- **Đổi tên máy móc** theo `contracts/naming-map.json` (ADR-0069 §6): `AGENTOPS_*`→`AGENTOS_*`, `agentops_*`→`agentos_*` (env + metric), ns `ho-agentops*`→`agentos*`, host `agentops.test`→`agentos.test:8443`, `services/runtime/agents/`→`services/runtime/workers/`, `agent_types`→`skill_types`.
- **`file:dòng`, commit, TD-xxxx và số đo trong thân bài là của v2 @ `a51e47ba`** (lịch sử quyết định). Vị trí tương ứng trong v3 do task port của spec `kb-v2-port` xác nhận lại trên code v3 — không coi thân bài là mô tả code v3. Nợ v2 TD-0518…0588 được nạp lại vào ledger v3 ở T-26 (R-32).
- **Status trong v3:** Proposed — port, chờ A ký Responsible AI Checklist cùng MR `kb-v2-port` (mức delegation giữ như v2). Dòng *Status* của v2 bên dưới mô tả trạng thái **ở v2**.
- **Khác biệt v3 (§Design-9):** Port + **4 tool bảng đăng ký vào tool registry v3** (`services/runtime/tools/registry.py`) thay vì gọi cạnh registry (R-3, T-7) — đây là canonical path (rules §13.1.3), nên không cần ngoại lệ ADR. Cổng `kb_tool_calc`: `calc_accuracy` 1.0, `fabricated_number` 0.

---


**Status:** Accepted (implemented, merged wave-4 `aedb8d03`) — Proposed
**Date:** 2026-10-20
**Decider:** KhoiPD (B)
**Author (M):** agent (Kiro) · mọi số liệu dưới đây lấy từ handoff đã verify bằng lệnh trên corpus CI + PG thật (`docs/_handoff/kb-harness-wave-3-stage-1-t5-done.md`, `…-stage-2-t10-done.md`, `…-stage-3-t14-done.md`, `…-stage-5-t18-done.md`)
**Approver (A):** ⬜ chờ — **L3 ⇒ cần A duyệt + Responsible AI Checklist trước merge**
**BMAD Delegation Level:** **L3** — thêm một *hình dạng tri thức mới* tự xuất bản tới người dùng **và** lần đầu lane KB gọi tool; sai ở đây là trả một con số định mức sai mà vẫn có trích dẫn
**Affected pillars / streams:** Pillar 04 — Harness components **Context** (lớp bảng), **Validation** (cổng verify + number grounding), **Tool** (4 descriptor), **Orchestration** (planner bounded)
**Related plan(s):** `docs/specs/kb-harness-wave-3.html` (R-1, R-6, T-5, T-10, T-14) · §Design mục 1–2 · bảng "Hợp đồng ở biên" hàng 7–8 · bảng "Canonical path tái dùng"
**Reuse strategy:** **ADOPT** `kb_applicability` + `tenant_scope.visible_tenants` (vị từ copy nguyên `fact_store.served_facts`, `services/runtime/knowledge/fact_store.py:153`) · `tools/registry.ToolDescriptor` (`services/runtime/tools/registry.py:28`) · `LLMService` · `llm_structured_fallback.recover_tool_input` · `faq_gate._numeric` · `pdf_text` furniture · **EXTEND** `knowledge/pdf_text.py`, `knowledge/structure.py`, `knowledge/doc_quality.py`, `knowledge/ingest.py`, `knowledge/doc_ingest.py` · **BUILD** `services/runtime/knowledge/table_grid.py` · `table_header.py` · `table_explode.py` · `table_verify.py` · `table_ingest.py` + `services/runtime/migrations/kb_table.py` + `services/runtime/tools/kb_table_tools.py` + `services/runtime/ai/kb_table_planner.py` · **AVOID** bảng `kb_fact` biến dạng để nhét 2 chiều, SQL thứ hai cho tenant/scope, client LLM riêng, tool tự tra rate rồi tự nhân, tên use case trong tên production

---

## Context

ADR-0055 chỉ biết **hai** hình dạng tri thức sinh từ văn bản: FAQ (trích nguyên văn) và `kb_fact{attribute, value, unit, value_type, section_id, evidence_span}`. Nó thừa nhận bảng đúng **một dòng**, ở §Consequences/Neutral: *"Bảng biểu trong văn bản giữ dạng bảng Markdown; dữ kiện từ bảng vẫn phải qua `verify_span`"*. Dòng đó là chỗ lệch: một ô định mức được định danh bởi **≥2 toạ độ** (cấp cán bộ × thời gian × nhóm địa bàn), không phải bởi một `attribute`. Nhồi nó vào `kb_fact` buộc phải mã hoá toạ độ vào chuỗi `attribute` — tức dựng một lược đồ bằng quy ước đặt tên, không ai kiểm được.

Hậu quả đo được, không suy luận. Đường đọc PDF cũ lấy dữ liệu bảng qua `Table.to_markdown()`, mà `fill_empty` **mặc định True** ("cell content None is replaced by values above/left" — Context7 PyMuPDF 1.28.2, §Technology verification của spec): ô gộp bị copy ngang nên **cấp cán bộ tràn sang cột đơn giá**. Trên doc 227 (`Quy định_Đi công tác trong nước v1.2`) hàng *cấp 4 × ≥31 ngày × Nhóm 3* đọc ra `value_num = 4` thay vì `150.000`. Cổng verify chạy trên corpus CI thật (124 tài liệu có bảng): lane `fill_empty` **846/1 112 bảng (76,1 %)** trượt, lane grid thô **275/1 112 (24,7 %)**, và sau khi lọc mảnh mộc chéo + luật glyph midpoint còn **80/1 107 (7,2 %)**. `duplicate_run` 301 → 4/5 khớp chính xác giữa ba phép đo độc lập (T-1, T-5, T-10). Tức tri thức bảng hôm nay **vừa thiếu lược đồ vừa sai giá trị**, trong khi `doc_quality` vẫn báo `broken_ratio = 0.0`.

Vế thứ hai: lane KB chưa từng gọi tool (G4 của spec), nên một câu "cấp 4 đi 35 ngày Nhóm 3 thì tổng bao nhiêu" chỉ có thể do model tự nhân — đúng lớp lỗi ADR-0050 cấm. Gate 0 đã chạy thật trên endpoint CI (`gemma-4-26B-A4B-it`, `docs/_handoff/kb-harness-wave-3-stage-3-toolcall-smoke.md`): endpoint trả `tool_calls` **native**, `tool_choice="auto"` chọn đúng tool trên 4 descriptor, **nhưng mỗi lượt assistant chỉ mang ĐÚNG 1 `tool_calls` (9/9 lượt)** ⇒ "≤4 tool-call" là **vòng lặp ≤4 lượt**, và chuỗi hội tụ `tbl_describe → tbl_lookup → tbl_rate_total(rate lấy từ lookup)` được chứng minh trên endpoint thật, không chỉ trong test.

## Decision

1. **Hình dạng dữ liệu quyết định nơi lưu — không phải chủ đề, không phải nguồn.** Tri thức có **≥2 toạ độ** độc lập MUST về `kb_table` + `kb_table_row`; tri thức **1 chiều** (attribute → value) MUST ở `kb_fact`; thực thể danh mục MUST ở `kb_entity`. `kb_fact` **giữ nguyên** lược đồ ADR-0055 §3.2 — MUST NOT mã hoá toạ độ vào `attribute` để lách. Toạ độ là **dữ liệu** (`kb_table.axes` + `kb_table_row.keys`/`keys_folded`), MUST NOT là cột hay enum trong code.

2. **Cổng verify là TẤT ĐỊNH và chạy lúc ingest, không lúc trả lời.** `knowledge/table_verify.verify_grid` (`services/runtime/knowledge/table_verify.py:280`) áp 4 luật — mỗi ô là **substring của text nguồn** sau `fold()` (`:172`, cùng luật quote của `kb_condition_audit.accepted_quotes`), `duplicate_run` (`DUPLICATE_RUN_MIN = 3`, `:119`), `measure_not_numeric`, `noise_token`. Trượt bất kỳ luật ⇒ `kb_table.status = 'quarantined'` + `quarantine_reason` (`QUARANTINE_REASONS`, `:97`) + `agentos_kb_table_quarantined_total{reason}` (`:152`), và bảng đó **MUST NOT được serve**: `served_rows` (`:461`) chỉ trả hàng của bảng `published`. Chunk text của bảng bị giữ **vẫn serve** ⇒ xấu nhất **bằng hành vi hôm nay**, không mất độ phủ. MUST NOT có đường thứ hai kiểm bảng lúc trả lời: cổng đứng ở ingest, nơi có text nguồn.

3. **Auto-publish khi verify pass; HITL chỉ cho hàng `quarantined` (OQ-5).** Verdict sạch ⇒ `published` ngay, không hàng chờ duyệt — giữ nguyên posture ADR-0055 §3.4 ("hệ thống tự làm, không có ai duyệt"). Bảng `quarantined` MUST giữ lại `kb_table_row` đã parse để người thật xem được parser đã sinh ra gì; MUST NOT phục vụ bất kỳ hàng nào từ trạng thái khác `published`.

4. **Quarantine chỉ với tới được từ provenance `raw_grid` — ràng buộc thứ tự là CƠ CHẾ, không phải lời nhắc.** `verify_grid` MUST nhận `grid_source` tường minh (`GRID_SOURCES`, `table_verify.py:104-106`) và **raise `ValueError`** nếu thiếu; `grid_source='fill_empty'` ⇒ **report-only**, trạng thái đứng ở `candidate` (`:352`). Lý do: arm cổng trước khi flip nguồn grid sẽ quarantine giả **76,1 %** corpus. Call site duy nhất khai `GRID_SOURCE_RAW` là `knowledge/table_explode.py:230,256` ⇒ "flip trước, arm sau" là một dòng code, không phải một quy ước.

5. **4 tool generic, read-only, `risk_level="low"` / `delegation_level="L0"`, không HITL**, đăng ký qua **đúng một** đường `tools/registry.py` + built-in (`tools/builtin_tools.py:128`): `tbl_describe` · `tbl_lookup` · `tbl_date_span` · `tbl_rate_total` (`services/runtime/tools/kb_table_tools.py:418,427,434,442`). **`tbl_rate_total` MUST NOT tự tra rate** — nó nằm trong `DB_FREE_TOOLS` (`:61`) nên trong code **không tồn tại đường** từ tool này tới một đơn giá; `rate` là input `required`. Tách **lookup ⟂ arithmetic** là tính chất của call graph, kiểm được bằng `inspect.signature`, nên không có đường bịa số. Mọi `arguments` MUST validate jsonschema qua registry **trước** khi chạy handler (`:462`), và kết quả cũng validate chiều ra (`:473`).

6. **Planner CHỌN, code TÍNH.** Vòng lặp `ai/kb_table_planner.plan()` (`services/runtime/ai/kb_table_planner.py:252`) bounded: `MAX_TOOL_CALLS = 4` (`:58`), `MAX_RETRIES = 1` (`:60`). Sai schema ⇒ sửa **đúng một lần** qua kênh `role:"tool"` rồi `abstain_schema`. `ambiguous=true` + `candidates` ⇒ **ask-back**, MUST NOT đoán hộ (degrade-to-resolvable). Model **MUST NOT trả số**: prose của model bị **bỏ**, sản phẩm là `TablePlan.results` (`:103`) và mọi thất bại là một `reason` (`:67-72`), MUST NOT là exception.

7. **Mọi số trong câu trả lời MUST truy về `kb_table_row.value_text` (nguyên văn) hoặc `formula.total` của calculator.** `value_text` là chuỗi tài liệu viết; `value_num` chỉ để tính. Lớp claim đọc `TablePlan.numbers()` (`:121`) qua `ai/kb_number_grounding.py` (`tool_claims:294`, `ungrounded_numbers:337`) và một `total` chỉ neo được khi **mọi đối số số** của nó đã neo. Số không neo được ⇒ MUST NOT phát biểu.

8. **Tên production là GENERIC; `table_key` là DỮ LIỆU.** `kb_table*` / `tbl_*` MUST NOT mang tên use case; `table_key` MUST thoả `^[a-z0-9]+([._-][a-z0-9]+)*$` (CHECK trong `services/runtime/migrations/kb_table.py`). Tên kiểu `cong_tac_phi`, `ctp` chỉ được xuất hiện trong **test/fixture**. Bảng định mức mới ⇒ **một hàng dữ liệu**, MUST NOT là code mới.

9. **Scope/tenant đi đúng một đường, y như `kb_fact`.** Đọc MUST qua `tenant_id = ANY(visible_tenants)` trong **SQL** (`table_verify.py:476`) + `kb_applicability(subject_kind='table')` (`:449` ghi, `:484` đọc) — MUST NOT lọc bằng Python (fail-open khi có bug, ADR-0047 D-6), MUST NOT mint SQL thứ hai cho tool: `tbl_describe`/`tbl_lookup` đọc **qua `served_rows`**. Hệ quả có chủ ý: `tbl_describe` khai `axes` **dẫn xuất từ hàng được phục vụ**, nên bảng bị gate giữ ⇒ `axes=[]`, không quảng cáo toạ độ người đọc không được thấy.

10. **Những gì KHÔNG đổi.** (a) Pipeline một cửa của ADR-0055 §1 và lineage nguồn→văn bản→mục→chunk còn nguyên: `kb_table.section_id` FK tới `kb_section`, **đúng khuôn `kb_fact`**; (b) luật `verify_span` của FAQ/fact không nới; (c) ADR-0050 (abstain) và ADR-0048 (cascade) không đổi — tool là nguồn **số**, không phải nguồn **câu**; (d) mọi tool đi qua `LLMService`, MUST NOT client riêng.

## Consequences

### Positive
- Một ô định mức có **địa chỉ kiểm được**: doc 227 ingest qua đường production ra **5 bảng `published` / 581 `kb_table_row`** (trước T-14: 0/0), hàng *Nhóm 1 × ≥31 ngày × cấp 4* = `value_text='7.000.000'` với `evidence_span`, `section_path='Phụ lục 02'` ⇒ trích dẫn nói được số này nằm ở đâu.
- Giá trị sai bị **chặn ở ingest** chứ không bị phát hiện bởi người hỏi: 80 bảng (7,2 % corpus) sẽ vào `quarantined` khi arm, kèm `quarantine_reason` ⇒ worklist thật thay vì `broken_ratio = 0.0`.
- Tách lookup ⟂ arithmetic cho một bảo đảm **cấu trúc**: lane `tool_calc` đo `calc_accuracy = 1,0` và `fabricated_number = 0` trên 25 case (`services/runtime/ai/eval/thresholds.yaml:176-180` pin `calc_accuracy_min: 1.0` / `fabricated_number_max: 0`).
- Bảng định mức mới = một hàng dữ liệu. 4 descriptor phủ mọi bảng, không có gì riêng cho một use case.

### Negative
- Cổng tất định **từ chối nhiều hơn** trước: 80 bảng không serve được qua lớp bảng cho tới khi có người xử. Giảm thiểu: chunk text vẫn serve (xấu nhất bằng hôm nay) + `quarantine_reason` chỉ đúng luật trượt.
- `ambiguous ⇒ ask-back` làm tăng số lượt hỏi lại khi người dùng nêu thiếu một trục. Đây là đánh đổi có chủ đích: thà hỏi còn hơn chọn hộ giữa Nhóm 1 và Nhóm 3.
- Thêm một họ bảng + một họ tool vào bề mặt phải vận hành (2 Counter `agentos_kb_table_*`, 2 Counter `agentos_kb_tool_*`), và 4 dòng mới trong `tool_catalog` sau deploy.
- `source_bytes` phải đi thêm một chặng từ activity vào ingestor (`services/runtime/activities/kb_ingest.py:457`) — caller không có bytes (golden pack) **không đổi hành vi** nhưng cũng **không có bảng** (TD-0540).

### Neutral
- Hành vi **không đổi** với tài liệu không có bảng và với lane `.md`/`.docx`: lane chọn theo magic bytes `PDF_MAGIC` (`services/runtime/knowledge/table_ingest.py:47`), không theo tên tệp.
- `render_markdown` giữ **byte-shape** của `Table.to_markdown()` nên không chunk nào bị xê dịch — chỉ **giá trị** đổi, và chỉ ở nơi `fill_empty` từng bịa.
- Trần bảo vệ là hằng có tài liệu ở module sở hữu: `MAX_TABLES_PER_DOC = 200` (`table_ingest.py:41`), `MAX_ROWS_PER_TABLE = 2000` (`table_explode.py:64`) — cắt **loud**, không im lặng.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Nhét bảng vào `kb_fact` bằng `attribute` ghép toạ độ (`"cap4_tu31ngay_nhom3"`) | Dựng lược đồ bằng quy ước đặt tên: không kiểm được, không `describe` được, không ask-back được khi thiếu trục; và `kb_fact` 1 chiều là hợp đồng ADR-0055 đang có consumer |
| A2 | Giữ bảng ở dạng Markdown trong chunk, để LLM đọc ô (nguyên trạng ADR-0055 §Neutral) | Đúng cái đang sai: `fill_empty` đã bịa giá trị trước khi LLM nhìn thấy (846/1 112 bảng trượt cổng), và không có cách neo số nào |
| A3 | Để LLM tự nhân đơn giá × số ngày | Non-deterministic ở đúng chỗ đắt nhất. `fabricated_number` chỉ bằng 0 vì calculator **không thể** tự tra rate |
| A4 | Một tool `travel_allowance` biết sẵn bảng công tác phí | Mỗi bảng mới = một tool mới + một lần deploy; vi phạm §3.2 (tên production không mang tên use case) |
| A5 | Verify bảng lúc trả lời thay vì lúc ingest | Lúc trả lời **không còn text nguồn** để so substring; và mỗi lượt phải trả giá cho lỗi parser của một lần nạp |
| A6 | Arm cổng quarantine ngay, flip `fill_empty` sau | Đo được: quarantine giả **76,1 %** corpus. Vì vậy mục 4 encode thứ tự thành provenance — thứ tự sai **không còn biểu diễn được** |
| A7 | Cho tool mint SQL riêng để lọc theo khoá (nhanh hơn `served_rows`) | Nhân đôi vị từ tenant/scope/`published`. Chấp nhận quét ≤500 hàng trong Python + `truncated=true` ⇒ TD-0537 |
| A8 | Hàng chờ người duyệt cho mọi bảng trước khi serve | B đã chốt không có người duyệt (ADR-0055 §3.6). HITL chỉ nhận phần cổng **đã** từ chối |

## Implementation Tasks

### Lớp bảng — ingest (`services/runtime/knowledge/`)
- `table_verify.py` (mới, 500 LOC) — cổng 4 luật + `fold()` + `upsert_table` + `served_rows` + 2 Counter. ✅ đã làm
- `services/runtime/migrations/kb_table.py` (mới, 310 LOC) — `kb_table`/`kb_table_row` + RLS + widen `kb_applicability` sang `subject_kind='table'`; unique index **null-safe** `(tenant_id, table_key, COALESCE(section_id, 0))` (`:171-172`, lệch DDL spec có chủ ý); đăng ký ở `services/runtime/migrations/__init__.py:118,455`; áp 3 lần `schema_complete=True` sau lần 1. ✅ đã làm
- `table_grid.py` · `table_header.py` · `table_explode.py` (mới) — grid thô + lọc mảnh mộc chéo (tái dùng `pdf_text` furniture, không mint luật thứ hai) + header đa tầng → `axes` + nổ ô-list + kế thừa khoá qua page-break. ✅ đã làm
- `pdf_text.py` · `structure.py` (`RANK_PHU_LUC = 9`, `:69`) · `doc_quality.py` (`TABLES_FLAG:111`, `record_table_flags:354`, **không** đổi `status`) · `sheet_markdown.py`. ✅ đã làm
- `table_ingest.py` (mới) + `ingest.py:215,354-371` + `doc_ingest.py:472-475` + `activities/kb_ingest.py:457` — writer trên đường production: parse (CPU) **ngoài** transaction, `persist_tables` + `record_table_flags` **trong cùng** transaction với `write_sections`; `clear_document_tables` xoá `kb_table` **trước** `kb_section` (bug FK thật). ✅ đã làm

### Tool + planner (`services/runtime/tools/`, `services/runtime/ai/`)
- `tools/kb_table_tools.py` (mới, 496 LOC) — 4 descriptor + handler + `validate_arguments`/`validate_result` + `agentos_kb_tool_{calls,planner}_total`. ✅ đã làm
- `tools/builtin_tools.py:128` — đăng ký qua đúng một đường built-in. ✅ đã làm
- `ai/kb_table_planner.py` (mới, 372 LOC) — vòng lặp ≤4 call / ≤1 retry trên `LLMService.complete` + `tool_calls` native; `recover_tool_input` giữ **nguyên trạng** làm lưới lượt rỗng. ✅ đã làm
- `ai/kb_number_grounding.py` — `TURN_ATTR:96`, `tool_claims:294`, `ungrounded_numbers:337`. ✅ đã làm (vế đọc)
- **⬜ CÒN THIẾU — `kb_table_planner.plan()` không có call site production** (grep tự xác nhận 2026-10-20: `grep -rn "kb_table_planner" --include=*.py services/` trừ tests chỉ ra log của chính nó). Mọi lượt thật đọc `tool_numbers=()` ⇒ §Decision mục 7 **chưa được thi hành trên đường chat**. Nối: sau khi `plan()` chạy, `setattr(turn, kb_number_grounding.TURN_ATTR, plan)` **trước** khi composer verify. **TD-0553** (P1).
- **⬜ CÒN THIẾU — gauge `agentos_kb_table_quarantined_current{tenant}`** (grep: 0 hit toàn repo). Cố ý hoãn hai lần vì population thật chỉ có sau khi writer được nối; nay writer đã có ⇒ thêm được, chưa thêm.
- **⬜ CÒN THIẾU — bề mặt HITL cho bảng `quarantined`**: không route trong `services/api/` và không màn trong `services/ui-v2/src` nào đọc `kb_table` (grep 0 hit). §Decision mục 3 hôm nay chỉ có vế "không serve", chưa có vế "người thật xử".

### Tests (đã chạy, số thật từ handoff)
- `services/tests/test_kb_table_verify.py` (39) + `test_kb_table_schema.py` (31) = **70 passed**. ✅
- `services/tests/test_kb_table_grid.py` (38) + `test_kb_structure_annex.py` (22) = **60 passed**; acceptance doc 227 ⇒ **0 quarantine**, `value_num=150000 ≠ 4`, `section_path='Phụ lục 02'`. ✅
- `services/tests/test_kb_table_tools.py` (62) + `test_kb_table_planner.py` (27) = **89 passed**; + **216 passed** hồi quy đường ingest; trace E2E ingest → `kb_table` → `served_rows` → `tbl_lookup` **PASS**. ✅
- `services/tests/fixtures/kb_tool_calc/cases.yaml` + `services/runtime/ai/eval/kb_tool_calc.py` — 25 case, `calc_accuracy = 1,0`, `fabricated_number = 0` (29 → 7 → 0 sau khi sửa case, không sửa phép đo). ✅

### Documentation
- `docs/roadmap/decisions/0055-kb-multisource-ingest-derived-knowledge.md` — khi A duyệt: thêm một dòng trỏ "§Consequences/Neutral (bảng) được bổ sung bởi ADR-0076".
- `docs/specs/kb-harness-wave-3.html` §Design — đã có mục 1–2 + kết quả Gate 0; trỏ ADR này ở bảng "ADR bắt buộc".

## Rủi ro còn lại (Residual risk)

| # | Rủi ro tồn dư | Giảm thiểu đang có | Chủ sở hữu | Ledger |
|---|---|---|---|---|
| 1 | **Mục 7 chưa thi hành trên đường chat**: planner không có call site ⇒ số trong câu trả lời thật vẫn chỉ được neo bằng luật trích dẫn cũ | Đường đọc + test đã sẵn; lane `tool_calc` gọi tool trực tiếp nên hợp đồng vẫn được đo mỗi lần CI | slice nối planner (wave-4, R-6 serving) | **TD-0553** (P1) |
| 2 | **Nhãn `unit` sai tầng**: `unit` là thuộc tính của bảng nên hàng `(VNĐ/tháng)` nhận `unit='VNĐ/ngày'` — giá trị và `evidence_span` vẫn đúng, chỉ nhãn sai ⇒ composer có thể viết "mỗi ngày" cho một mức tháng | Giá trị luôn là `value_text` nguyên văn + trích dẫn tới `section_path`; chưa có lượt production nào đọc tool (rủi ro 1) | chủ `knowledge/table_header.py` | **TD-0538** (P2) |
| 3 | **Bảng >500 hàng có thể không thấy hàng cần**: `served_rows` không có vị từ theo khoá, `limit` chặn 500, `tbl_lookup` so khoá trong Python | Degrade-to-resolvable, **không im lặng**: chạm trần mà không khớp ⇒ `truncated=true` + `ambiguous=true` ⇒ ask-back | chủ `knowledge/table_verify.py` | **TD-0537** (P2) |
| 4 | **Đối số NGÀY của calculator không được đối chiếu câu hỏi**: `tbl_date_span` không có đối số số nào nên `days` tự neo; hai mốc ngày không kiểm được là thật hay model bịa | Fail-open **chỉ cho vế ngày**, không cho đơn giá (đơn giá luôn phải neo bằng `evidence_span`) | slice nối planner vào composer | **TD-0551** (P2) |
| 5 | **Câu dạng "12 ca đêm tổng bao nhiêu" không phát biểu được tổng**: số lượng do người hỏi nêu không có nguồn neo | B đã chốt OQ-24 ⇒ hoãn sang wave-4 R-31 (tách phần trích dẫn khỏi phần tính toán ghi nhãn); wave-3 không nới phép đo | B + wave-4 R-31 | **TD-0562** (P2, Deferred) |
| 6 | **Lane `.xlsx` không sinh hàng**: `sheet_grids()` trả grid thô, không phải `GridTable` ⇒ workbook định mức vẫn không có tri thức bảng | Gate theo magic bytes `%PDF-` nên không có lane nào ghi dữ liệu nửa vời; lỗi parse bị hấp thụ **loud**, không làm chết tài liệu | chủ `knowledge/sheet_markdown.py` | **TD-0539** (P3) |
| 7 | **`kb_table` rỗng trong golden pack** (`ingest_document` không `source_bytes`) ⇒ hai case bảng vẫn `blocked_on_corpus`; cổng golden chưa chặn được hồi quy lớp bảng | Lane `tool_calc` seed hàng **qua đúng cổng `verify_grid` thật** (`ai/eval/kb_tool_calc.py:128`) nên hợp đồng vẫn gated | chủ `ai/eval/kb_golden_synth_pack.py` | **TD-0540** (P3), **TD-0575** (P2) |
| 8 | **Hai nơi khai "field nào của tool mang số"** (`numbers()` và `from_plan()`) có thể trôi lệch | Test parity ghim hai bản (`test_from_plan_matches_tableplan_numbers`) nên lệch là đỏ, không âm thầm | slice đụng `ai/kb_table_planner.py` lần tới | **TD-0552** (P3) |
| 9 | **80 bảng (7,2 %) sẽ `quarantined` khi arm**, nguyên nhân chính là granularity luật substring theo-ô (ô nhiều dòng phải khớp nguyên khối) | Chunk text vẫn serve ⇒ xấu nhất bằng hôm nay; `quarantine_reason` + 2 Counter cho đếm theo luật | chủ `knowledge/table_verify.py` | ledger T-10 §6.5 (P2) |

## Responsible AI Checklist

L3 — hoàn tất `docs/governance/rai/kb-harness-wave-3.md` (⬜ **chưa tồn tại lúc viết ADR này**; đang được tạo song song trong cùng wave) **trước khi merge**, theo khuôn `docs/governance/responsible-ai-checklist.md`. Rủi ro phải nêu trong checklist: (a) nội dung tự xuất bản không có người duyệt từng bảng — độ tin cậy đến từ cổng tất định, nên tỉ lệ `quarantined` theo lý do là metric phải theo dõi; (b) bảng bị giữ ⇒ câu hỏi về nó rơi về chunk text, người hỏi **không được biết** là có một bảng đang bị giữ — cần cân với bề mặt HITL còn thiếu; (c) số do calculator sinh phải luôn đi kèm nguồn từng đầu vào, và lớp số **chưa neo được** (TD-0551, TD-0562) MUST NOT được phát biểu.

## References

- ADR được bổ sung: `docs/roadmap/decisions/0055-kb-multisource-ingest-derived-knowledge.md` (§3 tri thức có cấu trúc + cổng tự xuất bản; §Consequences/Neutral về bảng)
- ADR liên quan: ADR-0047 (quyền xem — vị từ `visible_tenants` trong SQL) · ADR-0048 (cascade) · ADR-0050 (verifier/abstain) · ADR-0054 + ADR-0075 (phạm vi) · ADR-0057 (self-host, tool-calling) · ADR-0074 (tenant cha)
- Spec: `docs/specs/kb-harness-wave-3.html` (R-1, R-6; §Design mục 1–2; "Hợp đồng ở biên" hàng 7–8; "Canonical path tái dùng"; §Technology verification) · `docs/specs/kb-harness-wave-4.html` (R-31 — phần tính toán ghi nhãn)
- Số đo: `docs/_handoff/kb-harness-wave-3-stage-1-t5-done.md` (cổng + 846/1 112) · `docs/_handoff/kb-harness-wave-3-stage-2-t10-done.md` (80/1 107, doc 227 ⇒ 0) · `docs/_handoff/kb-harness-wave-3-stage-3-toolcall-smoke.md` (Gate 0 YES, 1 call/lượt) · `docs/_handoff/kb-harness-wave-3-stage-3-t14-done.md` (trace E2E 5 bảng / 581 hàng) · `docs/_handoff/kb-harness-wave-3-stage-5-t18-done.md` (`tool_calc` 1,0 / 0) · `docs/_handoff/kb-harness-wave-3-stage-4-done.md` (2 DAG HOLE)
- Code: `services/runtime/knowledge/table_verify.py` · `services/runtime/knowledge/table_grid.py` · `services/runtime/knowledge/table_header.py` · `services/runtime/knowledge/table_explode.py` · `services/runtime/knowledge/table_ingest.py` · `services/runtime/migrations/kb_table.py` · `services/runtime/tools/kb_table_tools.py` · `services/runtime/ai/kb_table_planner.py` · `services/runtime/ai/kb_number_grounding.py` · `services/runtime/ai/eval/kb_tool_calc.py`
- Ledger: `docs/techdebt/TECHDEBT.md` (TD-0537, TD-0538, TD-0539, TD-0540, TD-0551, TD-0552, TD-0553, TD-0562, TD-0575)
