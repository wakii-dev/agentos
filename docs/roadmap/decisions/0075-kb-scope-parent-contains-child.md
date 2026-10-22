# ADR-0075 — Bổ sung ADR-0054: **phạm vi cha BAO phạm vi con** (`kb_scope.parent_id` là dữ liệu) — ứng viên nằm trên một nhánh tổ tiên ⇒ trả lời **tại phạm vi cha** + cắt bể chứng cứ về đúng phạm vi đó; **anh em** vẫn hỏi lại; phòng ban ánh xạ lồng nhau ⇒ lấy **đơn vị sâu nhất** của người hỏi

> **Ported from v2 ADR-0068 (`frt-aix-bo` @ `a51e47ba`)** — spec `docs/specs/kb-v2-port.html` (T-5, R-32), B duyệt 2026-10-21. Port: KhoiPD@fpt.com (B) · M = agent (Claude Code).

## v3 port notes

- **Nguồn:** bản v2 nguyên văn ở dưới (đã đánh số lại tham chiếu ADR theo bảng §Design-9 của `docs/specs/kb-v2-port.html` + OQ-5: v2 0067→0074 · 0068→0075 · 0070→0076 · 0071→0077 · 0072→0078 · 0073→0079 · 0074→0080 · 0075→0081; v2 ADR-0069 *không* port — số **ADR-0069 trong v3 là ADR ETL**, mọi chỗ ghi "v2 ADR-0069" ở dưới là ADR nghỉ phép của v2). ADR ≤ 0057 trùng số giữa v2 và v3.
- **Đổi tên máy móc** theo `contracts/naming-map.json` (ADR-0069 §6): `AGENTOPS_*`→`AGENTOS_*`, `agentops_*`→`agentos_*` (env + metric), ns `ho-agentops*`→`agentos*`, host `agentops.test`→`agentos.test:8443`, `services/runtime/agents/`→`services/runtime/workers/`, `agent_types`→`skill_types`.
- **`file:dòng`, commit, TD-xxxx và số đo trong thân bài là của v2 @ `a51e47ba`** (lịch sử quyết định). Vị trí tương ứng trong v3 do task port của spec `kb-v2-port` xác nhận lại trên code v3 — không coi thân bài là mô tả code v3. Nợ v2 TD-0518…0588 được nạp lại vào ledger v3 ở T-26 (R-32).
- **Status trong v3:** Proposed — port, chờ A ký Responsible AI Checklist cùng MR `kb-v2-port` (mức delegation giữ như v2). Dòng *Status* của v2 bên dưới mô tả trạng thái **ở v2**.
- **Khác biệt v3 (§Design-9):** Port nguyên quyết định (gồm Amendment A). Cây phạm vi `kb_scope.parent_id` là dữ liệu được ETL mang sang (T-9/T-20); câu hỏi lại về phạm vi chạy trong nhánh `kb:*` của Intent Gateway v3 (ADR-0064), không đứng trước nó (R-14).

---


**Status:** Accepted (implemented, merged golden-90 `adbfef2b`) — Proposed — hướng đã được B chốt qua chat 2026-10-17 (spec `docs/specs/kb-golden-90.html`, OQ-1: *"R-4 đổi luật ADR-0054 (cha bao con) — B duyệt hướng 17/10, ghi ADR amendment"*); ADR này codify hình dạng kỹ thuật
**Date:** 2026-10-17
**Decider:** KhoiPD (B)
**Author (M):** agent (Kiro) · mọi số liệu dưới đây đo **read-only** trên cluster CI (`agentos`, pod `agentops-api`) + PG thật, 2026-10-17
**Approver (A):** ⬜ chờ — **L3 ⇒ phải có A duyệt + Responsible AI Checklist trước merge** (rules §11)
**BMAD Delegation Level:** **L3** — sửa *giao thức xác định phạm vi áp dụng* của nội dung quy định; sai ở đây là trả quy định của một đơn vị cho người ngoài đơn vị đó
**Affected pillars / streams:** Pillar 04 — Harness components **Governance** (giao thức hỏi lại), **Context** (bể chứng cứ), **Validation** (nhãn "Áp dụng cho" phải đúng với văn bản được trích)
**Related plan(s):** `docs/specs/kb-golden-90.html` (R-4, R-5, T-4) · chẩn đoán `docs/_handoff/kb-golden-90-diagnosis.md` §3.3 · handoff `docs/_handoff/kb-golden-90-stage-1-L4-done.md`
**Reuse strategy:** **ADOPT** `kb_scope.parent_id` đã có (migration `migrations/kb_entity_layer.py::_scope_alter_ddl`, backfill TD-0263) + `kb_applicability` + `scope_options` — **không** thêm bảng, **không** thêm verdict, **không** thêm cột · **EXTEND** `ai/kb_scope.py::resolve_from_candidates` thêm đúng một nhánh và `account_scope` thêm đúng một nhánh · **BUILD** đúng một module thuần `ai/kb_scope_tree.py` (vị từ cây + đọc nhãn của ứng viên) · **AVOID** mọi quy tắc "cụ thể hơn thắng" giữa phạm vi **anh em**, AVOID suy ra quan hệ cha–con từ `label`/`business_unit` trong code

---

## Context

ADR-0054 §2 cố tình coi **mọi nhãn phạm vi là ngang hàng**: "MUST NOT có quy tắc ưu tiên ngầm (cụ thể hơn thắng…)". Lý do vẫn đúng với hai **đơn vị anh em** — chọn hộ người dùng giữa ICT và Điện máy là *đoán*. Nhưng luật đó đang được áp cả cho cặp **lồng nhau**, và chỗ đó nó sai về mặt ngữ nghĩa: văn bản áp dụng cho **toàn tenant** thì áp dụng cho **mọi đơn vị bên trong** tenant đó, nên nhãn cha là một phát biểu **đúng cho cả con**, không phải một ứng viên cạnh tranh.

Hậu quả đo được trên golden CI (`20261017-ci-hardening-s200t`, 200 hội thoại / 273 lượt, strict 0.6813): **43 lượt** dừng ở `S_scope` với `scope_options = (5 Long Châu · Toàn công ty, 6 Long Châu · Tiêm chủng (TTTC))`; 16 lượt trong đó chỉ cần **1 trong 5** hit thuộc phạm vi con là đủ veto cả lượt (chẩn đoán §3.3).

Tái hiện **read-only trong pod** `agentops-api` cho 11 lượt `needs_scope` còn lại sau khi B mở lại tài liệu (`tmp/kb-golden-90-failures-ci-restore.json`), bằng chính engine đang chạy (`kb_scope.resolve_requested_scope` + `knowledge_search(top_n=5)` + `resolve_from_candidates`):

- **11/11** ra `needs_scope([5, 6])` (8 lượt golden kỳ vọng `answered`, 3 lượt kỳ vọng `abstained`);
- **11/11** pool có **cả** tài liệu phạm vi 5 **và** phạm vi 6 (từ `5:1 6:2` tới `5:4 6:1`) — tức trộn phạm vi là **trạng thái thường trực** của tenant này, không phải ca biên;
- mô phỏng luật bao hàm trên đúng dữ liệu đó: **11/11** → `resolved(5)`.

Dữ liệu catalogue trên CI (đọc trực tiếp `kb_scope`): `parent_id` **đã có sẵn và đúng** — `6 → 5`, `2 → 1`, `3 → 1`; hai dòng toàn công ty (1, 5) là gốc (`parent_id IS NULL`). Cột này do `migrations/kb_entity_layer.py::_scope_alter_ddl` tạo + backfill 2 tầng (TD-0263), và B 2026-10-11 từng chốt **option B**: "chỉ để lookup/display, KHÔNG nới retrieval theo tổ tiên". ADR này **mở rộng** phạm vi dùng của cột đó sang *giao thức xác định phạm vi câu hỏi* (vẫn **không** nới đường retrieval — xem §Decision mục 4).

Hai gap **dữ liệu** liên quan (không phải code, đã kiểm read-only): cả 5 dòng `kb_scope` trên CI có `source_department_codes = []`, và `kb_message.department_codes` NULL trên toàn bộ 273 lượt ⇒ căn cứ `account` (ADR-0054 §2b / R-26) chết về cấu trúc trong eval. Đường code claim → `Principal.departments` → `KbTurn.department_codes` → `AskerScope` → `account_scope` **đã nối đủ** (`services/api/auth.py::principal_from_claims` → `routes_kb_chat.py:186` → `kb_answer.run_kb_turn`).

## Decision

1. **Bao hàm là DỮ LIỆU (`kb_scope.parent_id`), không bao giờ suy diễn.** Phạm vi A **bao** phạm vi B khi và chỉ khi tồn tại chuỗi `parent_id` đi từ B lên A **mà mọi mắt trong chuỗi đều nằm trong tập phạm vi người hỏi được xem**. `parent_id IS NULL`, hoặc trỏ tới dòng người hỏi không thấy, hoặc dữ liệu có chu trình ⇒ **không có bao hàm** (coi như ngang hàng). MUST NOT suy ra quan hệ cha–con từ `label`, `business_unit`, hay bất kỳ heuristic chữ nghĩa nào.

2. **Nhóm ứng viên (phase 2):** khi ứng viên trả lời được thuộc **> 1 phạm vi** mà **một trong các phạm vi ứng viên đó bao tất cả các phạm vi còn lại**, lượt trả lời **tại phạm vi bao** (`basis = containing_scope`), KHÔNG hỏi lại; `done.data.scope` là nhãn cha, `scope_options` chỉ chứa nhãn đó (FE chỉ render `scope_options` như một **lựa chọn** khi `verdict = needs_scope`, nên không được đưa nhãn con vào đây như một lựa chọn giả). Phạm vi cha **phải tự là một ứng viên** — tức phải có tài liệu của chính nó trong bể chứng cứ: ADR-0054 §2 (c) "ứng viên trả lời được" vẫn là điều kiện, luật này chỉ bỏ bước hỏi lại.

3. **Cắt bể chứng cứ về đúng phạm vi bao (BẮT BUỘC đi kèm mục 2).** Chỉ tài liệu **của chính phạm vi cha** mang được bảo đảm "đúng cho cả cây con", nên ứng viên **chỉ** mang nhãn con MUST bị loại khỏi bể **trước** khi composer / citation / cache nhìn thấy: `kb_scope.restrict_to_containing_scope(hits, resolution)`. Thiếu bước này là **silent-wrong ở biên áp dụng** (một quy định riêng của TTTC được trả lời dưới nhãn "Toàn công ty") — đúng loại lỗi §0 invariant 4 cấm. Hàm là no-op cho mọi outcome khác.

4. **KHÔNG nới đường retrieval theo tổ tiên trong ADR này.** Khi phạm vi đã **biết** (`explicit`/`chosen`/`kept`/`account`), retrieval vẫn lọc đúng một `scope_id` (`kb_answer_stages.retrieve`: `scope_ids=[requested.scope.id]`). Option B của B (2026-10-11) giữ nguyên. Hệ quả đã biết: người hỏi thuộc **phạm vi con** chỉ thấy tài liệu của đơn vị mình, không thấy văn bản toàn công ty — đây là nợ có sẵn (ghi ledger, xem §Implementation Tasks), **không** do ADR này tạo ra, và vì vậy mã phòng ban mới gắn cho tài khoản SHOULD ánh xạ tới phạm vi **toàn công ty** cho nhân viên không thuộc đơn vị chuyên biệt.

5. **Căn cứ `account` với ánh xạ lồng nhau ⇒ đơn vị sâu nhất.** Mã phòng ban của người hỏi ánh xạ tới **nhiều** phạm vi mà chúng nằm trên **một chuỗi** ⇒ lấy phạm vi **sâu nhất** (đơn vị của chính họ) làm căn cứ `account`. Đây là dữ kiện danh tính, không phải suy đoán: người đó thuộc cả hai, và bản sâu nhất là phát biểu đúng-và-cụ-thể-nhất về họ. Ánh xạ tới **nhiều phạm vi anh em** ⇒ vẫn **không** có căn cứ (hỏi lại) — y như R-26.

6. **Những gì KHÔNG đổi.** (a) **Anh em không lồng nhau, tài liệu khác nhau ⇒ `needs_scope`** với danh sách đóng — luật lõi của ADR-0054 còn nguyên; (b) nhánh "> 1 phạm vi, **cùng** tập tài liệu" vẫn trả `scope = None` + **mọi** nhãn (`co_applicable`) và được xét **trước** luật bao hàm; (c) ứng viên mang phạm vi người hỏi không thấy vẫn bị bỏ (không tiết lộ); (d) không có phạm vi thấy được ⇒ `no_evidence`; (e) thứ tự căn cứ R-30 (`explicit > chosen > kept > account`) không đổi — phạm vi của **người hỏi** (kể cả phạm vi con) luôn thắng luật bao hàm, vì luật bao hàm chỉ chạy khi phạm vi câu hỏi còn **mở**.

## Consequences

### Positive
- Một chunk lạc của đơn vị con **không còn veto** được câu trả lời cấp toàn công ty: 11/11 lượt `needs_scope` đo được trên CI chuyển sang `resolved(5)` (8 lượt golden kỳ vọng `answered` hết bị chặn vì phạm vi; 3 lượt `out_of_scope` đi tiếp tới cổng chứng cứ, nơi chúng vốn phải bị từ chối).
- Nhãn "Áp dụng cho" **mạnh hơn trước**: nhờ mục 3, nhãn cha chỉ đứng cùng tài liệu cấp cha — trước đây một pool trộn phạm vi hoặc bị hỏi lại, hoặc (nếu ai đó chỉ làm mục 2) sẽ trả lời bằng tài liệu con dưới nhãn cha.
- Bao hàm là dữ liệu: đổi cây = `UPDATE kb_scope SET parent_id`, không deploy.

### Negative
- Người hỏi thuộc đơn vị con mà **chưa** có căn cứ `account` (chưa seed `source_department_codes`) sẽ nhận câu trả lời cấp toàn công ty thay vì được hỏi lại. Nếu đơn vị đó **có** bản riêng, bản riêng bị cắt khỏi bể (mục 3) ⇒ họ có thể nhận quy định chung dù lẽ ra phải theo quy định riêng. Giảm thiểu: seed mã phòng ban (R-5) để họ có căn cứ `account`, và nhãn trả lời luôn nói rõ "Toàn công ty".
- Bể chứng cứ hẹp hơn ở các lượt bao hàm ⇒ một số lượt có thể chuyển từ `needs_scope` sang `abstained` (cổng chứng cứ) thay vì `answered`. Đây là đánh đổi có chủ đích: thà từ chối còn hơn trả lời bằng tài liệu sai phạm vi.
- Thêm một `basis` (`containing_scope`) cần hiểu khi đọc log/metric.

### Neutral
- Hành vi **không đổi** ở mọi tenant có catalogue phẳng (`parent_id IS NULL`) — gồm phần lớn test có sẵn: đó là lý do `test_kb_scope_resolver.py::test_no_precedence_general_scope_does_not_lose_to_specific` vẫn xanh và vẫn đúng (hai dòng không có cạnh cha ⇒ quan hệ *không biết* ⇒ hỏi lại).
- `kb_message.scope_id` của lượt bao hàm ghi id phạm vi cha — thống kê "hỏi lại phạm vi" sẽ giảm, cần đọc kèm `basis`.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | "Phạm vi cụ thể hơn thắng" (bản nháp ADR-0054) | B bác 2026-10-07 và vẫn bị bác: giữa **anh em** đó là đoán. ADR này KHÔNG phục hồi A1 — chỉ xử lý cặp **lồng nhau**, nơi nhãn cha đúng cho cả con |
| A2 | Mặc định mọi lượt phạm vi-mở về phạm vi gốc của tenant (lọc retrieval theo gốc) | Xoá luôn `needs_scope` cho nhánh phạm vi-mở: câu mà **chỉ** đơn vị con có đáp án sẽ thành `no_evidence` thay vì được hỏi lại — mất khả năng đưa lựa chọn thật (R-7) |
| A3 | Không sửa code, chỉ seed `source_department_codes` (R-5) | Không đủ: người hỏi **không** thuộc đơn vị chuyên biệt (hoặc chưa có mã) vẫn bị một chunk lạc của đơn vị con veto; và basis `account` không áp được cho người hỏi hộ |
| A4 | Nới `scope_ids` của retrieval sang **cả chuỗi tổ tiên** khi phạm vi đã biết | Đúng hướng về lâu dài nhưng **khác blast radius** (chạm `kb_answer_stages.retrieve`, `t1_faq`, khoá answer-cache) và chưa đo; tách thành nợ riêng, xem §Implementation Tasks |
| A5 | Để LLM quyết "câu này cấp công ty hay cấp đơn vị" | Non-deterministic; đúng điều ADR-0054 A3 đã bác và rules §0 cấm (độ tin cậy phải đến từ harness) |
| A6 | Làm mục 2 mà **không** làm mục 3 (không cắt bể) | 11/11 lượt CI có tài liệu phạm vi con trong pool ⇒ sẽ sinh ra silent-wrong "trả lời TTTC dưới nhãn Toàn công ty". Vì vậy mục 3 là **điều kiện** của mục 2, không phải tuỳ chọn |

## Implementation Tasks

### Backend (`services/runtime/ai/`)
- `services/runtime/ai/kb_scope_tree.py` (mới, 120 dòng) — `ancestor_chain` (dừng ở dòng không thấy được, chống chu trình), `containing_scope_id` / `deepest_nested_scope_id` (đúng **một** ứng viên thoả, nhiều ⇒ `None` vì dữ liệu không phải cây), `hit_scope_ids` / `scope_documents` (đọc nhãn ứng viên — dùng chung cho nhóm ứng viên và bước cắt bể). ✅ đã làm
- `services/runtime/ai/kb_scope.py` — `ScopeRow.parent_id` (field **cuối**, mặc định `None`, giữ mọi điểm khởi tạo theo vị trí); `_VISIBLE_SQL` + `_row_to_scope` đọc `parent_id`; nhánh bao hàm trong `resolve_from_candidates` (sau nhánh `co_applicable`, thay nhánh `needs_scope`) + log; `BASIS_CONTAINING_SCOPE`; `restrict_to_containing_scope`; `account_scope` thêm nhánh lồng nhau. ✅ đã làm
- **⬜ CÒN THIẾU (bắt buộc, chủ sở hữu file khác trong cùng wave):** gọi `scope_mod.restrict_to_containing_scope` tại điểm sau khi có `resolution` trong `services/runtime/ai/kb_answer.py::_turn_body` — chèn ngay **trước** `top_score = float(hits[0]["score"])`:
  `hits = scope_mod.restrict_to_containing_scope(hits, resolution)`.
  Không có dòng này, mục 3 của §Decision **không** được thi hành (xem A6). Cùng chủ đề: `kb_answer_stages.t1_faq` gọi `resolve_from_candidates` với **một** pseudo-ứng viên nên bước cắt là no-op ở đó.
- **⬜ Nợ (tách khỏi ADR này):** A4 — khi phạm vi đã biết, `scope_ids` của retrieval chỉ gồm chính nó; người hỏi thuộc phạm vi con không thấy văn bản toàn công ty. Ghi `docs/techdebt/TECHDEBT.md` (P1, area `api`), đề xuất: `scope_ids = ancestor_chain(requested.scope.id, visible)` tại `kb_answer_stages.retrieve` + `t1_faq`, kèm xét lại khoá answer-cache (`kb_answer_cache.cache_scope_id`).

### Dữ liệu (quản trị KB, KHÔNG phải code — môi trường CI/prod)
- `kb_scope.source_department_codes`: seed mã phòng ban SSO cho **phạm vi toàn công ty** của mỗi tenant (1 `fptshop`, 5 `long_chau`) trước, để nhân viên thường có căn cứ `account` mà không bị hẹp bể chứng cứ (xem §Decision mục 4); mã của đơn vị chuyên biệt (6 `tiem_chung`) chỉ seed **sau** khi nợ A4 được xử.
- Realm Keycloak: mapper đưa thuộc tính phòng ban vào claim `departments` cho user nghiệp vụ (hiện user eval `admin.platform` / `finance.lead` không có thuộc tính này).

### Tests
- `services/tests/test_kb_scope_containment.py` (mới) — 20 test trên cây CI thật (`long_chau` 5→6, `fptshop` 1→{2,3}): cha+con ⇒ `containing_scope`; cắt bể giữ đúng tài liệu của cha; no-op cho basis khác; anh em ⇒ `needs_scope`; `parent_id` NULL ⇒ ngang hàng; cha không phải ứng viên ⇒ hỏi lại; `co_applicable` vẫn ưu tiên; phạm vi không thấy được vẫn bị bỏ; account lồng nhau ⇒ con, account anh em ⇒ không căn cứ; chuỗi dừng ở dòng không thấy; chu trình ⇒ hỏi lại; **PG thật**: `_VISIBLE_SQL` mang `parent_id` + ánh xạ `departments` → phạm vi mặc định. ✅ đã làm
- Hồi quy đã chạy (PG thật, baseline `0a340b91` + đúng 2 file của thay đổi này): `test_kb_scope_resolver.py`, `test_kb_frt_parent.py`, `test_kb_answer_cascade.py`, `test_kb_routes.py`, `test_kb_answer_cache_wiring.py`, `test_kb_conversation.py`, `test_kb_entity_layer.py`, `test_kb_message_dims.py`, `test_kb_rewrite_switch.py`, `test_kb_rewrite_gate.py` — **xanh**.

### Documentation
- `docs/roadmap/decisions/0054-kb-scope-model-no-guess.md` — khi A duyệt: thêm một dòng trỏ "§2 được bổ sung bởi ADR-0075 (cặp lồng nhau)".
- `docs/specs/kb-golden-90.html` §Design — ghi quyết định tự chọn + trỏ ADR này (T-4).

## Responsible AI Checklist

L3 — hoàn tất `docs/governance/responsible-ai-checklist.md` (AIMS-RAI-001) trước khi merge. Rủi ro cần nêu trong checklist: người hỏi thuộc đơn vị con **chưa có** căn cứ `account` nhận quy định cấp toàn công ty (xem §Consequences/Negative) — giảm thiểu bằng nhãn "Áp dụng cho" + seed mã phòng ban + bước cắt bể chứng cứ.

## References

- ADR được bổ sung: `docs/roadmap/decisions/0054-kb-scope-model-no-guess.md` (§2 giao thức không-đoán, §2b căn cứ tài khoản)
- ADR liên quan: ADR-0047 (quyền xem), ADR-0050 (verifier/abstain), ADR-0055 (phạm vi trích được), ADR-0074 (tenant cha — tập phạm vi thấy được)
- Spec: `docs/specs/kb-golden-90.html` (R-4, R-5, T-4) · `docs/specs/kb-policy-chatbot.html` (T-14, T-19)
- Chẩn đoán + số đo: `docs/_handoff/kb-golden-90-diagnosis.md` §3.3 · handoff `docs/_handoff/kb-golden-90-stage-1-L4-done.md` (probe read-only 11/11, cây `parent_id` trên CI)
- Code: `services/runtime/ai/kb_scope.py`, `services/runtime/ai/kb_scope_tree.py`, `services/runtime/migrations/kb_entity_layer.py::_scope_alter_ddl` (cột + backfill TD-0263), `services/api/auth.py::principal_from_claims` (claim `departments`)

---

## Amendment A (2026-10-20) — mục A4: retrieval theo chuỗi tổ tiên

**Status của ADR gốc KHÔNG đổi:** vẫn **Proposed**, **A chưa ký** (header: `Approver (A): ⬜ chờ`). Amendment này **không** tự chuyển status, **không** sửa một chữ nào ở trên; nó chỉ chuyển mục **A4** từ *"⬜ Nợ (tách khỏi ADR này)"* (§Implementation Tasks) thành **quyết định đã codify + đã land**. Vẫn **L3** ⇒ vẫn phải có A duyệt + Responsible AI Checklist trước merge.
**Author (M):** agent (Kiro) · mọi số dưới đây là output lệnh chạy 2026-10-19/2026-10-20 trên **PG thật** (`127.0.0.1:5433`) và kind `kind-agentos`
**Đề bài:** `docs/specs/kb-harness-wave-3.html` §"ADR bắt buộc" ô *ADR-0075 amendment* (dòng 1536-1540) · **R-3** (dòng 454) · §Design mục "1.3 Topic closure + chuỗi tổ tiên" · §"Hợp đồng ở biên" hàng **6** và **16**

### Vì sao bổ sung bây giờ

§Alternatives A4 ghi *"đúng hướng về lâu dài nhưng **khác blast radius** … và chưa đo; tách thành nợ riêng"*. Hai lý do của việc tách nay đã hết hiệu lực:

1. **Nợ A4 chặn chính việc của ADR này.** §Implementation Tasks (Dữ liệu) buộc mã phòng ban của đơn vị chuyên biệt (`6 tiem_chung`) *"chỉ seed **sau** khi nợ A4 được xử"* ⇒ A4 là điều kiện tiên quyết của R-5. Độ lớn đã đo trước đó trên dữ liệu thật và ghi ở ledger **TD-0263**: **103/126** văn bản ready là phạm vi toàn tenant, chỉ **23** theo BU — người hỏi bị ghim phạm vi con mất gần như toàn bộ corpus (trace qua ingress: `finance.approver` hỏi "thai sản"/"nghỉ phép năm" ⇒ `abstained`; gỡ ánh xạ ⇒ cả hai `answered`).
2. **Blast radius nay có chủ, có hợp đồng, có test.** Spec wave-3 đưa A4 thành requirement **R-3** (Must, L3) nêu tên đủ cả ba seam, và thêm **hai ràng buộc mà ADR gốc chưa viết**: luật **khoá cache** và **nhãn phạm vi theo từng trích dẫn**. Ledger: **TD-0476** (gốc của A4).

### Quyết định bổ sung

**A4.1 — Nới bể theo chuỗi tổ tiên.** Khi phạm vi đã **biết** (`explicit`/`chosen`/`kept`/`account`), retrieval MUST nhận `scope_ids` = **cả chuỗi tổ tiên** của phạm vi người hỏi, thay cho `[requested.scope.id]` mà §Decision mục 4 chốt. Chuỗi MUST lấy qua **canonical path** `services/runtime/ai/kb_scope_tree.py::ancestor_chain` (dòng 60) — §"Canonical path tái dùng" của spec khai đúng một cửa cho "Cây phạm vi" — và MUST NOT dựng lại từ `parent_id` ở bất kỳ chỗ nào khác. Luật dừng của §Decision mục 1 áp **y nguyên**: chuỗi **dừng tại mắt người hỏi không thấy**, và dữ liệu có chu trình vẫn cho chuỗi hữu hạn (không treo).

**A4.2 — Chỉ nới BỂ, không đổi thứ hạng, không nới cổng nào.** Mọi cổng downstream (`kb_evidence_admit`, evidence gate, `resolve_from_candidates`, verifier) MUST đọc nguyên luật cũ. Phạm vi **anh em** MUST NOT bao giờ vào bể — chuỗi là một đường đi lên, không phải một tập con cháu.

**A4.3 — Luật khoá cache: GIỮ `requested.scope.id` (phạm vi CON).** MUST NOT dùng id **tổ tiên** làm khoá. Hai người ở hai đơn vị **anh em** có cùng tổ tiên nên bể của họ **giao nhau nhưng không bằng nhau** (mỗi bên còn thấy văn bản riêng của đơn vị mình) ⇒ khoá theo id tổ tiên sẽ phục vụ câu trả lời của đơn vị này cho đơn vị kia: **silent-wrong ở biên áp dụng**, đúng loại §0 invariant 4 cấm và đúng loại mà §Decision mục 3 của ADR này tồn tại để đóng. Nếu sau này muốn **chia sẻ** cache giữa các scope cùng tổ tiên thì khoá MUST là **hash của CẢ CHUỖI** `ancestor_chain`, **không** một id (spec §Design 1.3; §Hợp đồng ở biên hàng 6: *"Chuỗi tổ tiên **không** được làm khoá"*).

**A4.4 — Nhãn phạm vi theo TỪNG trích dẫn.** Nhãn mức lượt ("Áp dụng cho") giữ **R-30**: phạm vi của **người hỏi**, không đổi. Nhưng vì bể nay **trộn cấp**, mỗi citation MUST mang nhãn phạm vi của **chính văn bản đó**; một nhãn-cho-cả-câu là **silent-wrong** (người đọc tưởng mọi dẫn chứng đều ở cấp đơn vị mình). Hôm nay vế này **⬜ chưa có** — xem §Bằng chứng.

**A4.5 — MUST ĐO, không suy luận.** Hai hệ quả dưới đây MUST được đo trên golden qua ingress sau deploy, không được kết luận bằng lập luận: (a) `needs_scope` tăng/giảm; (b) văn bản của đơn vị bị **chen chỗ** khỏi `top_n` vì bể rộng hơn.

### Hệ quả

**Positive.** Người hỏi thuộc phạm vi con **thấy được văn bản toàn công ty** — đo trên PG thật: người hỏi scope 6 tìm được văn bản **chỉ có ở** scope 5, và cùng query với `[6]` thì **không** thấy (test đỏ-khi-gỡ). Mở đường seed `source_department_codes` cho scope con (R-5), vốn bị TD-0263/TD-0476 chặn. Thứ tự bắt buộc: **nới retrieval trước, seed sau** (spec §Design 1.3).
**Negative.** Bể rộng hơn **có thể chen chỗ** trong `top_n` và đẩy văn bản của chính đơn vị ra — cơ chế đã có test tái hiện **tất định** (`test_a_wider_pool_can_displace_a_unit_document_inside_top_n`), **độ lớn thì chưa đo** (TD-0545). Bể trộn cấp cũng làm tăng chi phí prompt: trần đã phải tính lại (`kb_answer_prompt.py::MAX_CONTEXT_CHUNKS = 14`, `MAX_CONTEXT_CHARS = MAX_CHUNK_CHARS × 14 = 22 400`, với `MAX_CHUNK_CHARS = 1600` tại `kb_answer_prompt.py:68`); vượt trần thì **log WARNING, không cắt** (cắt = ẩn chứng cứ verifier đang cần).
**Neutral.** Catalogue phẳng (`parent_id IS NULL`) ⇒ chuỗi một phần tử ⇒ hành vi **không đổi**, y như §Consequences/Neutral của ADR gốc. Không có catalogue ⇒ lùi về **đúng một** scope, **không bao giờ** lùi sang "không filter" (hướng lỗi an toàn).

### Rủi ro còn lại (residual risk)

- **`needs_scope` có thể TĂNG.** Chunk của phạm vi tổ tiên/anh em-cấp-trên mang `scope_ids` khác ⇒ nhánh phạm vi-mở của `resolve_from_candidates` có thêm ứng viên để cân (spec §Hợp đồng ở biên hàng **16**, nền production: `needs_scope` **107** lượt /3 ngày, spec dòng 234). Delta sau R-3 **⬜ chưa đo** — `needs_scope_rate` chưa phải KPI trong scorer (grep `services/runtime/ai/eval/*.py`: **0 khớp**), và `kb_golden_report --compare` của riêng R-2/R-3 chưa chạy được trước deploy (**TD-0545**, Open).
- **Vế sibling gần như không mua thêm coverage.** Probe Stage 0: **90,4%** section chỉ có **1** chunk và **86,7%** lượt citing-chunk có **0** sibling ⇒ sibling-section completion chỉ **+0,004** coverage cho tới khi sectionisation (R-1) đổi (`docs/_handoff/kb-harness-wave-3-stage-0-baseline.md:80,116`, nhắc lại ở `…-stage-2-done.md:27`; ledger **TD-0542**, Open — hằng số `MAX_SIBLING_CHUNKS = 3` / `MAX_PINNED_FAQ = 2` **chưa hiệu chỉnh trên corpus thật**).
- **Nhãn phạm vi theo từng trích dẫn chưa ship ⇒ rủi ro đọc sai vẫn mở.** `kb_answer_frames.py::citation_from_hit` (dòng 160) hôm nay mang `doc_code`/`section_label`/`snippet`, **không có field phạm vi** (`grep scope_label` trong `services/runtime/ai/`: chỉ ra nhãn mức **lượt** ở `kb_answer_progressive.py:135` và `kb_answer_prompt.py:289`, không phải của citation). Chủ sở hữu bị chặn bởi size budget (`kb_answer_frames.py` 500/500) + biên FE ⇒ **TD-0544**, Open. Cố ý **không** ship nửa BE không có consumer.
- **Cache:** luật A4.3 là luật **phòng vệ**, không có bất biến runtime nào ép ai tuân thủ ngoài test + cảnh báo tại chỗ; một lần "tối ưu hit-rate" sau này là đủ để mở lại lỗ silent-wrong.

### Bằng chứng / Implementation

- **Cửa chuỗi:** `services/runtime/ai/kb_topic_closure.py::retrieval_scope_ids` (dòng 118) → `scope_tree.ancestor_chain(...)` tại **`services/runtime/ai/kb_topic_closure.py:152`**. Module closure **không có `SELECT`/`cur.execute`** (có test khoá).
- **Ba seam gọi nó:** `services/runtime/ai/kb_answer_stages.py:218` (`t1_faq`) · `services/runtime/ai/kb_answer_stages.py:293` (`retrieve`) · `services/runtime/ai/kb_formulations.py:212` (`_search`, formulation thứ hai).
- **Luật khoá cache ghi tại chỗ:** `services/runtime/ai/kb_answer_cache.py::cache_scope_id` (dòng 128-142) — cảnh báo nguyên văn "⚠ R-3 (do not optimise this)" + điều kiện hash cả chuỗi.
- **Test:** `services/tests/test_kb_scope_ancestor_retrieval.py` (530 dòng, **21** test) + `services/tests/test_kb_topic_closure.py` (623 dòng, **31** test) ⇒ **52 passed**; hồi quy bắt buộc `test_kb_scope_resolver` · `test_kb_scope_containment` · `test_kb_answer_cascade` · `test_kb_answer_cache_wiring` · `test_kb_frt_parent` ⇒ **161 passed** (PG thật). Log lệnh: `docs/_handoff/kb-harness-wave-3-stage-3-t13-done.md` §Exit gate — **chạy lại cần port-forward PG** `127.0.0.1:5433` (harness là PG-only, `services/tests/conftest.py` raise nếu thiếu `AGENTOS_TEST_PG_URL`). Khoá đúng các luật trên: sibling không bao giờ vào filter (cả hai chiều); parent không thấy được ⇒ **dừng chuỗi**; self-ref/loop không treo; hai đơn vị anh em cùng câu hỏi ⇒ **khoá cache khác nhau** (`test_two_sibling_units_asking_the_same_words_key_different_entries`), và *đo thật trên PG* vì sao buộc phải khác; nhãn mức lượt vẫn là đơn vị người hỏi (R-30) vì `restrict_to_containing_scope` là **no-op** khi phạm vi đã biết.
- **Số đo end-to-end gần nhất (R-3 đang BẬT, golden 2 seed qua kind, `docs/_handoff/kb-harness-wave-3-stage-5-fix-round2.md` §5):** `overall.verdict_accuracy` strict **0,9493** (seed 11) / **0,9662** (seed 23), ngưỡng ≥ 0,92 · `leaks` **0** · `citation_present_on_answered` **1,0** · `citation_missing_on_answer` **0** · `key_fact_recall_answered` 0,9728 / 0,9259 · `errors` **0**. **Lưu ý đọc số:** đây là trạng thái *có* R-3, **không phải** phép so trước/sau của riêng R-3 — phép so đó là TD-0545.
- **⬜ Chưa có:** nhãn phạm vi theo từng trích dẫn (TD-0544) · `needs_scope_rate` và `topic_completeness` như KPI trong scorer · `--compare` trước/sau cho riêng R-2/R-3 (TD-0545) · hiệu chỉnh `MAX_SIBLING_CHUNKS`/`MAX_PINNED_FAQ` trên corpus thật (TD-0542).

### Phần nào của ADR gốc KHÔNG đổi

- **§Decision mục 1** (bao hàm là **dữ liệu** `kb_scope.parent_id`, không bao giờ suy diễn từ `label`/`business_unit`) — còn nguyên, và A4.1 **dùng lại đúng** vị từ cây đó.
- **§Decision mục 2 + mục 3** (nhóm ứng viên ⇒ `basis = containing_scope`; **cắt bể** `restrict_to_containing_scope` là điều kiện của mục 2) — còn nguyên. Khi phạm vi đã **biết**, `resolve_from_candidates` short-circuit nên bước cắt là **no-op**: A4 không mở lại A6.
- **§Decision mục 5** (ánh xạ lồng nhau ⇒ **đơn vị sâu nhất**; anh em ⇒ không căn cứ) và **§Decision mục 6 (a)-(e)** (anh em khác tài liệu ⇒ `needs_scope`; `co_applicable` xét trước; phạm vi không thấy bị bỏ; `no_evidence`; thứ tự căn cứ **R-30**) — còn nguyên **từng chữ**.
- **§Decision mục 4** là **phần duy nhất bị thay thế**, và chỉ ở **vế retrieval** của nó: câu *"KHÔNG nới đường retrieval theo tổ tiên trong ADR này"* + option B của B (2026-10-11, "`parent_id` chỉ để lookup/display") nay được thay bởi A4.1-A4.2. Vế **SHOULD** còn lại của mục 4 (mã phòng ban mới của nhân viên không thuộc đơn vị chuyên biệt ánh xạ tới phạm vi toàn công ty) vẫn là lời khuyên đúng, chỉ **không còn là biện pháp giảm thiểu bắt buộc**.
- **§Alternatives A1, A2, A3, A5, A6** vẫn bị bác với **đúng lý do cũ** — đặc biệt **A1** ("cụ thể hơn thắng" giữa hai đơn vị **anh em**) và **A5** (để LLM quyết cấp áp dụng): A4 không phục hồi cái nào, nó chỉ **nới bể chứng cứ** trên một chuỗi lồng nhau đã được dữ liệu khai.
- **§Responsible AI Checklist**, **§References**, mọi số đo của §Context (200 hội thoại/273 lượt, 11/11 probe read-only, cây `parent_id` trên CI) — không chạm.
