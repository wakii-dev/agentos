# ADR-0079 — Lần đầu lane KB dùng **LLM để phân loại danh mục** văn bản (R-30): đi qua **đúng một đường** `LLMService().complete()` + `extract_json_object` (khuôn `kb_condition_audit.py:390,405`), **fail-closed** theo mẫu `kb_synonym_mining.py:242-256`, **cấm `response_format`** (TD-0310), **0 auto-apply** (HITL, người sửa trước khi áp); đề xuất là *dữ liệu*, không phải quyết định; **không hardcode** tên danh mục

> **Ported from v2 ADR-0073 (`frt-aix-bo` @ `a51e47ba`)** — spec `docs/specs/kb-v2-port.html` (T-5, R-32), B duyệt 2026-10-21. Port: KhoiPD@fpt.com (B) · M = agent (Claude Code).

## v3 port notes

- **Nguồn:** bản v2 nguyên văn ở dưới (đã đánh số lại tham chiếu ADR theo bảng §Design-9 của `docs/specs/kb-v2-port.html` + OQ-5: v2 0067→0074 · 0068→0075 · 0070→0076 · 0071→0077 · 0072→0078 · 0073→0079 · 0074→0080 · 0075→0081; v2 ADR-0069 *không* port — số **ADR-0069 trong v3 là ADR ETL**, mọi chỗ ghi "v2 ADR-0069" ở dưới là ADR nghỉ phép của v2). ADR ≤ 0057 trùng số giữa v2 và v3.
- **Đổi tên máy móc** theo `contracts/naming-map.json` (ADR-0069 §6): `AGENTOPS_*`→`AGENTOS_*`, `agentops_*`→`agentos_*` (env + metric), ns `ho-agentops*`→`agentos*`, host `agentops.test`→`agentos.test:8443`, `services/runtime/agents/`→`services/runtime/workers/`, `agent_types`→`skill_types`.
- **`file:dòng`, commit, TD-xxxx và số đo trong thân bài là của v2 @ `a51e47ba`** (lịch sử quyết định). Vị trí tương ứng trong v3 do task port của spec `kb-v2-port` xác nhận lại trên code v3 — không coi thân bài là mô tả code v3. Nợ v2 TD-0518…0588 được nạp lại vào ledger v3 ở T-26 (R-32).
- **Status trong v3:** Proposed — port, chờ A ký Responsible AI Checklist cùng MR `kb-v2-port` (mức delegation giữ như v2). Dòng *Status* của v2 bên dưới mô tả trạng thái **ở v2**.
- **Khác biệt v3 (§Design-9):** Port; LLM phân loại chạy **tier tự host trên H100** (card #1, `openai_compat`) qua gateway v3 — không Anthropic, không FPT Cloud, không auto-failover (rules §4.1, B 2026-10-21). Vẫn 0 auto-apply (HITL).

---


**Status:** Accepted (implemented, merged wave-4 `aedb8d03`) — Proposed — R-30 của `docs/specs/kb-harness-wave-4.html` (B duyệt **2026-10-19 23:07 +07**; nợ wave-3 nạp scope B duyệt **2026-10-20**); đóng **TD-0560** (lỗ bề mặt nhập `owner_contact`)
**PM revisit deadline:** 2026-11-19
**Date:** 2026-10-20
**Decider:** KhoiPD (B)
**Author (M):** agent (Kiro) · mọi path/symbol/số dòng **grep-verify trên work tree** `feat/khoipd-kb-harness-wave-4` (uncommitted), 2026-10-20; ADR viết **trước code** (§13.1.7)
**Approver (A):** ⬜ chờ — **L3 ⇒ cần A duyệt + Responsible AI Checklist trước merge** (rules §11; OQ-2: B kiêm A)
**BMAD Delegation Level:** **L3** — **lần đầu tiên** một thuộc tính do **LLM quyết định** lái một bề mặt quản trị (danh mục lái chuỗi duyệt per-category của ADR-0077 **và** đầu mối bàn giao của R-14); sai nhãn ⇒ gọi **sai phòng ban** / vào **sai chuỗi duyệt**
**Affected pillars / streams:** Pillar 04 — Harness components **Context** (phân loại), **Security** (redact trước model, fail-closed), **Governance** (HITL, đề xuất không tự ghi) · Pillar 03 (FE — form upload + tab Danh mục)
**Related plan(s):** `docs/specs/kb-harness-wave-4.html` (R-30, T-11, T-17; §Design "R-30 ADR"; §0 invariant 2) · amendment của ADR-0077 (nhánh basis `category` của `kb_contact` rỗng ⇒ RR-1/TD-0560)
**Reuse strategy:** **ADOPT** `LLMService().complete()` + `extract_json_object` (khuôn `services/runtime/ai/kb_condition_audit.py:390,405`) + mẫu fail-closed của `kb_synonym_mining.py:242-256` + cột `owner_contact`/`owner_department_slug` trên `kb_category` (ADR-0077, DB **đã nhận** ⇒ 0 hàm DB mới) · **BUILD** `services/runtime/ai/kb_category_classify.py` (module LLM-classify **đầu tiên** của repo) + route field `owner_contact` trên `routes_kb_categories.py` + migration `kb_category_wave4.py` · **AVOID** `response_format`/JSON-schema mode (TD-0310 — ollama HTTP 501), auto-apply, một client LLM riêng, bảng danh mục thứ hai, tên danh mục hardcode trong code

---

## Context

R-30 đóng **TD-0560**: ADR-0077 §"Còn nợ" đã grep-xác nhận nhánh đầu mối theo **danh mục** của `kb_contact` **rỗng** — `grep -c owner_contact services/api/routes_kb_categories.py` → **0**, không có field nào cho `kb_category` trong `services/ui-v2/src/components/kb/CategoriesTab.tsx` — nên mọi câu rơi `tenant_default` ("đầu mối chung") và case `refusal_contact_comes_from_the_consulted_scope` của lane feedback **đỏ đúng lý do này** (`feedback_regression.case_pass_rate` = 0,875 < gate 0,90). Cột DB `owner_contact`/`owner_department_slug` trên `kb_category` **đã tồn tại** (ADR-0077 mục 6) — thiếu là **đường ghi qua HTTP/UI** và một cách **điền** nó mà không bắt admin gõ tay từng danh mục.

Vế thứ hai: danh mục lái chuỗi duyệt **per-category** (ADR-0077 mục 1: `kb_approval_stage.category_id`). Một văn bản gán sai danh mục ⇒ vào **sai chuỗi duyệt** và trả **sai đầu mối**. Hôm nay danh mục của văn bản hoặc do người chọn tay lúc upload, hoặc để trống. BU muốn hệ **đề xuất** danh mục lúc nạp để giảm gánh người nhập — đó là một bài **phân loại**.

Vì sao cần ADR riêng (spec §Design "R-30 ADR", §0 invariant 2): **mọi `classify*` trong repo hôm nay đều tất định** (grep `def classify` trong `services/runtime/ai/` chỉ ra `eval/kb_release_check.py` — một hàm phân loại verdict tất định, không LLM). R-30 là **lần đầu lane KB dùng LLM để quyết một thuộc tính**. §0 invariant 2 bắt buộc: reliability đến từ **harness** (redact + fail-closed + HITL), **không** từ "LLM đúng hơn". Đóng khung đó là việc của ADR này, viết **trước** dòng code đầu tiên.

## Decision

1. **Phân loại danh mục đi qua ĐÚNG MỘT đường: `LLMService().complete()` + `extract_json_object`.** `services/runtime/ai/kb_category_classify.py` (mới) MUST gọi `LLMService().complete(...)` và parse bằng `extract_json_object`, theo **đúng khuôn** `services/runtime/ai/kb_condition_audit.py:390` (complete) + `:405` (extract). MUST NOT mint một client LLM riêng; MUST đi qua `LLMService` để được audit, cost-meter, breaker-guard và chọn tier (`kb_condition_audit.py:227`).

2. **CẤM `response_format` / JSON-schema mode (TD-0310).** Endpoint self-host (ollama) trả **HTTP 501** cho `response_format` (`kb_condition_audit.py:381`). `kb_category_classify` MUST NOT gửi `response_format`; parse bằng **một** parser lenient dùng chung (`extract_json_object`) + retry bounded ở tầng gateway, MUST NOT route sang provider ngoài để lách.

3. **FAIL-CLOSED theo mẫu `kb_synonym_mining.py:242-256`.** Redact PII **trước** khi text tới model (defended prompt); output **không parse được** ⇒ **không đề xuất** (`return` rỗng, không raise mù), ghi `logger.warning` kèm model + độ dài; `LLMUnavailableError`/`BreakerOpenError` ⇒ **không đề xuất**, không chặn luồng nạp. Một đề xuất không chắc là **không có đề xuất**, MUST NOT đoán bừa một danh mục.

4. **GATE QUAN TRỌNG — 0 AUTO-APPLY. Đề xuất là DỮ LIỆU, người quyết.** Nhãn do LLM sinh MUST vào trạng thái **đề xuất** hiển thị ở HITL (form upload R-30/T-17 + tab Danh mục); người thật **xem, sửa lại, rồi mới áp**. MUST NOT tự ghi `kb_document.category_id` hay `kb_category.owner_contact` từ đề xuất. Counter `{accepted, edited, rejected}` (§Verification R-30) đo HITL có thật hữu ích — nếu `edited+rejected` cao, đề xuất đang hại, không giúp.

5. **DB đã nhận ⇒ 0 hàm DB mới cho owner fields.** `kb_category.owner_contact`/`owner_department_slug` + cửa DB ghi chúng **đã có** (ADR-0077 `services/api/_kb_categories_db.py:44,57-76`). R-30 MUST chỉ **mở route/field** (`routes_kb_categories.py` nhận `owner_contact`) và migration `kb_category_wave4.py` cho phần còn thiếu của phân loại; MUST NOT thêm hàm DB trùng.

6. **CẤM hardcode tên danh mục / tên bảng nghiệp vụ.** Tập danh mục ứng viên đưa cho model MUST đọc từ **dữ liệu** (`kb_category` của tenant), MUST NOT là literal trong code (`if "công tác phí" …`). Khác biệt giữa các tenant/danh mục ra từ **dữ liệu**, không từ nhánh code.

7. **CẤM hạ gate `case_pass_rate` 0,90.** Case `refusal_contact_comes_from_the_consulted_scope` phải **PASS** vì bề mặt nhập `owner_contact` đã có (mục 5) ⇒ `case_pass_rate` ≥ 0,90 **đạt bằng cách sửa đúng lỗ**, MUST NOT bằng cách hạ ngưỡng (B-3).

8. **OQ-5 — chạy ở đâu trong luồng nạp (orchestrator tự chốt nếu B chưa trả lời).** Đề xuất của spec: **async** sau nạp, cùng khuôn agent-đề-xuất của R-27 (giống FAQ sau duyệt OCR ở wave-3), để không chặn upload. Nếu B chọn **sync lúc upload** (người thấy ngay) thì ghi vào §Design Autonomous Decisions. Dù (a) hay (b), mục 3 (fail-closed) và mục 4 (0 auto-apply) **không đổi**.

9. **Những gì KHÔNG đổi.** (a) ADR-0077 — danh mục vẫn lái chuỗi duyệt per-category; R-30 chỉ **đề xuất** danh mục, không đổi cách chuỗi phân giải. (b) Verifier/abstain (ADR-0050) không liên quan — đây là phân loại metadata, không phải sinh câu trả lời. (c) `kb_contact` (ADR-0077 mục 6) không đổi logic; R-30 chỉ **điền dữ liệu** để nhánh basis `category` thôi rỗng.

## Consequences

### Positive
- Lỗ hợp đồng TD-0560 đóng: route nhận `owner_contact` ⇒ nhánh basis `category` của `kb_contact` có dữ liệu ⇒ case feedback đỏ chuyển xanh **bằng cách sửa đúng lỗ**, không hạ gate.
- Giảm gánh nhập: đề xuất danh mục lúc nạp, người chỉ **xác nhận/sửa** thay vì chọn từ đầu — nhưng quyết định cuối vẫn là của người (mục 4).
- Mẫu LLM-classify **đầu tiên** của repo được đóng khung đúng harness (một đường `LLMService`, fail-closed, cấm `response_format`) ⇒ mọi classify-LLM sau tái dùng khuôn này, không mở path thứ hai.

### Negative
- Thêm một lượt LLM vào luồng nạp (chi phí token + độ trễ, nhất là nếu chọn sync — OQ-5). Giảm thiểu: async là mặc định đề xuất; breaker-guard + fail-closed nên lỗi model không chặn nạp.
- Nhãn LLM **sai lặng** là rủi ro thật (sai chuỗi duyệt / sai phòng ban). Giảm thiểu: 0 auto-apply (người là cổng cuối) + counter `{accepted,edited,rejected}` phơi độ hữu ích.

### Neutral
- Khi tenant chưa có danh mục nào ⇒ tập ứng viên rỗng ⇒ 0 đề xuất (đúng, không bịa).
- Hành vi **không đổi** với văn bản admin chọn danh mục tay: đề xuất chỉ là gợi ý, bỏ qua được.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Phân loại danh mục bằng **luật tất định / keyword** (như mọi `classify*` hiện có) | Danh mục nghiệp vụ không có ranh giới từ khoá ổn định; sẽ thành một bộ từ khoá hardcode (cấm §4/§6) và vẫn sai trên biến thể |
| A2 | Gửi `response_format`/JSON-schema cho chắc output | TD-0310: ollama trả **HTTP 501**; đã có một parser lenient dùng chung ⇒ không cần, và route sang provider ngoài để lách là cấm (§4 LLM policy) |
| A3 | **Auto-apply** nhãn LLM lên `category_id` để khỏi phiền người | Lần đầu LLM lái chuỗi duyệt + đầu mối: nhãn sai tự áp ⇒ nội dung vào sai chuỗi, gọi sai phòng ban — đúng lớp rủi ro §0 invariant 2 cấm |
| A4 | Hạ gate `case_pass_rate` xuống 0,875 cho "đạt" | B-3 cấm tường minh: case đỏ vì **thiếu bề mặt nhập**, không vì gate quá cao; sửa lỗ, không sửa phép đo |
| A5 | Thêm hàm DB mới cho owner fields | Cột + cửa DB đã có (ADR-0077 `_kb_categories_db.py:44,57-76`); thêm hàm trùng là path thứ hai cho cùng dữ liệu |
| A6 | Một client LLM riêng cho classify (không qua `LLMService`) | Mất audit/cost-meter/breaker/tier; cấm canonical path §4 (mọi call qua một gateway) |

## Implementation Tasks

### Backend (`services/runtime/ai/`, `services/api/`, `services/runtime/migrations/`)
- `services/runtime/ai/kb_category_classify.py` *(mới)* — `LLMService().complete()` (khuôn `kb_condition_audit.py:390`) + `extract_json_object` (`:405`); **cấm** `response_format` (`:381` TD-0310); fail-closed theo `kb_synonym_mining.py:242-256`; tập ứng viên đọc từ `kb_category` (không hardcode).
- `services/api/routes_kb_categories.py` — nhận `owner_contact`/`owner_department_slug` (CategoryBody/CategoryPatch); đề xuất AI hiển thị, **0 auto-apply**.
- `services/runtime/migrations/kb_category_wave4.py` *(mới)* — phần schema còn thiếu cho phân loại (không trùng cột ADR-0077); idempotent, apply 2 lần sạch.

### Frontend (`services/ui-v2/src/`)
- `services/ui-v2/src/components/kb/CategoriesTab.tsx` + `DocumentUploadForm.tsx` + `lib/kbApi.ts` (T-17) — HITL: hiện đề xuất AI, cho **sửa lại** trước khi áp; đề xuất **không** tự ghi.

### Tests
- `services/tests/test_kb_category_classify.py` *(mới)* — output rác ⇒ 0 đề xuất (fail-closed); `response_format` **không** được gửi; tập ứng viên từ dữ liệu (đổi danh mục tenant ⇒ đổi ứng viên, không sửa code); 0 auto-apply.
- `services/tests/test_kb_categories.py` — route nhận `owner_contact`; case feedback `refusal_contact_comes_from_the_consulted_scope` PASS sau khi mở bề mặt nhập.

### Documentation
- `docs/roadmap/decisions/0071-kb-approval-chain-per-category.md` — khi A duyệt: ghi "RR-1/TD-0560 được đóng bởi ADR-0079 (bề mặt nhập `owner_contact` + đề xuất AI)".
- `docs/specs/kb-harness-wave-4.html` §Design "R-30" — trỏ ADR này ở bảng "4 ADR".

## Rủi ro còn lại (Residual risk)

| # | Rủi ro tồn dư | Giảm thiểu đang có | Chủ sở hữu | Ledger |
|---|---|---|---|---|
| RR-1 | **Nhãn LLM sai lặng** ⇒ văn bản vào sai chuỗi duyệt hoặc trả sai đầu mối | 0 auto-apply (người là cổng cuối) + counter `{accepted,edited,rejected}`; nhãn chỉ là đề xuất | B + BU (HITL) | wave-4 R-30 / T-11 |
| RR-2 | **Chi phí/độ trễ** lượt LLM thêm vào luồng nạp, nặng hơn nếu chọn sync (OQ-5) | Async là mặc định đề xuất; breaker-guard + fail-closed nên model lỗi không chặn nạp | chủ `kb_category_classify.py` | OQ-5 |
| RR-3 | **Người soát "bấm chấp nhận" máy móc** ⇒ HITL thành con dấu | Counter `edited/rejected` phơi độ hữu ích; nếu accepted≈100% mù thì xem lại UI | B | §Verification R-30 |
| RR-4 | **R-30 là mục L3** lần đầu LLM quyết thuộc tính, không người soát độc lập (B kiêm A) | RAI checklist wave-4 nêu tường minh; B review + ký RAI | OQ-2 — B/A = KhoiPD | RAI |

## Responsible AI Checklist

L3 ⇒ **phải hoàn tất trước merge** (rules §11). Checklist ở `docs/governance/rai/kb-harness-wave-4.md` (tạo song song), khuôn `docs/governance/responsible-ai-checklist.md`. Ba rủi ro **bắt buộc** nêu: (1) **lần đầu LLM quyết một thuộc tính** lái chuỗi duyệt + đầu mối — reliability phải từ harness (redact + fail-closed + HITL), không từ "model đúng hơn" (§0 invariant 2); (2) **sai nhãn = gọi sai phòng ban / sai chuỗi duyệt** — giảm thiểu bằng 0 auto-apply + counter HITL; (3) **PII tới model** — redact **trước** `complete()` (fail-closed nếu redaction lỗi), không gửi `response_format`.

## References

- Spec: `docs/specs/kb-harness-wave-4.html` (R-30, T-11, T-17; §Design "R-30 ADR"; §0 invariant 2; §Verification R-30 counter HITL; §Open Questions OQ-5)
- ADR được bổ sung: `docs/roadmap/decisions/0071-kb-approval-chain-per-category.md` (danh mục lái chuỗi duyệt + `kb_contact` basis `category`; RR-1/TD-0560)
- ADR liên quan: `docs/roadmap/decisions/0051-llm-provider-routing-data-policy.md` · `docs/roadmap/decisions/0057-kb-self-hosted-open-weight-model.md` (tool/structured output) · `docs/roadmap/decisions/0001-adr-template.md` (khuôn)
- Code (grep-verify 2026-10-20): `services/runtime/ai/kb_condition_audit.py:381,390,405` · `services/runtime/ai/kb_synonym_mining.py:242-256` · `services/api/_kb_categories_db.py:44,57-76` (ADR-0077) · `services/api/routes_kb_categories.py` (`owner_contact` = 0 hit hôm nay)
- Ledger: `docs/techdebt/TECHDEBT.md` — **TD-0560** (P1, đóng bởi R-30), TD-0310 (structured output 501)
