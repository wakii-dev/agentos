# KB v3: nguyên nhân gốc 3 phản hồi người dùng nghiệp vụ (2026-10-22) và danh sách hành vi v2 cần khôi phục

> **Owner:** KhoiPD@fpt.com · **Ngày:** 2026-10-22 · **Chế độ:** chỉ đọc. Không sửa code, DB hay Keycloak; không commit.
> **Phạm vi bằng chứng:** v3 CI `https://ci-agentos.frt.vn` (ns `agentos`; lúc điều tra api/worker `ci-37185/37186`, sau đó `ci-37210`; ui-v2 `ci-37058`) · v2 code `frt-aix-bo@a51e47ba` (và `6cf1bc79` cho thời kỳ Sonnet) · DB v2 CI và v3 CI (SELECT trong phiên read-only) · Keycloak realm `ain-dev` (chỉ GET) · log BFF.
> **Nguyên tắc port (B, 2026-10-21):** *port hành vi như v2 làm, dựng theo cách v3; v2 thắng trừ khi rule kiến trúc v3 cấm; ghi lại các trường hợp đó.*
> **Ưu tiên (B, 2026-10-22):** chất lượng FAQ và các màn kb_chat / KB admin. §5–§7 là phần để chuyển thẳng thành spec.
> File:line là của `origin/ci` (`77d9319`) khi nhánh `ci` local còn chậm hơn.

Phản hồi gốc của tester: *"em mới test lại bản trên v3, vẫn dùng acc hr cũ vì các acc khác em đăng nhập vào ko có quyền cả ở phần hỏi đáp và quản trị, ver mới sinh ra FAQ không chất lượng bằng bản cũ, phần quản trị văn bản khó hiểu hơn"*.

---

## 0. Trả lời ngắn: mình đã sai ở đâu?

1. **Port tương đương về code, không chứng minh tương đương về hành vi.** Ta đo bằng diff code và golden chat, không đo sinh FAQ, luồng quản trị, dữ liệu sau ETL, và không có người dùng thật nghiệm thu.
2. **Hai hành vi lệch v2 mà không rule v3 nào bắt buộc, cũng không có B duyệt, đang làm hỏng màn quản trị:**
   - quy tắc "4 mắt" khi duyệt FAQ (AD-S5-1);
   - ETL map trạng thái `ocr_review → processing`, trong khi v3 đã có `ocr_review`.
3. **FAQ kém hơn là thật, nhưng không do port.** Code sinh FAQ của v3 giống từng byte với v2 `a51e47ba`. Chất lượng giảm từ ngày v2 đổi model sinh FAQ từ Sonnet 4.6 sang Gemma (2026-10-14, ADR-0057) mà không đo. Thứ HR nhớ là lô FAQ Sonnet ngày 10-09.
4. **Giao CI cho người dùng thử khi cổng phát hành chưa đạt.** T-21 golden 0.913 so với sàn 0.95; T-24/T-25 chờ B; KB đang "parked". Không có cổng "sẵn sàng UAT".

---

## 1. Phàn nàn 1: quyền. Chỉ ghi phần mới về ánh xạ role KB admin v2→v3

Đã được giải thích ở chỗ khác. Nút SSO dùng lại phiên Keycloak sẵn có của `hr.manager`, agent khác đang sửa. Sự cố `kb.read` 16:05–17:06 do lệch image worker, đã sửa; MR !17 chuyển converge sang chỉ thêm. Log BFF xác nhận: mọi 403 trên `/kb/chat|conversations|scopes/mine` nằm trong 16:16:45–17:00:01, ngoài khoảng đó là 0.

**Phần mới: ánh xạ role KB admin v2→v3.** Keycloak `ain-dev` (GET), DB hai bên:

| | v2 (DB CI v2) | v3 (DB CI v3) |
|---|---|---|
| Nguồn role | chỉ client role `agentops-api` | client role `agentos-api` + `tenant.member` (server suy ra) |
| `kb.admin` / `kb.faq.edit` | authoring group + `hr.lead` (dòng sửa tay 14/10) | authoring group + `hr.lead/hr.operator/hr.approver` (AD-S0-1, B duyệt; `permissions.py:65,275,280`). **Rộng hơn v2.** |
| Quyền theo phòng ban / chủ danh mục | không có (`owner_department_slug` chỉ là metadata, `user_domain_assignments` = 0) | không có |
| Role ở từng bước duyệt (`kb_approval_stage`) | `hr.operator` → `hr.lead` → `hr.approver`, `sod_mode='off'` | giống hệt (ETL sang) |

- Gán role trực tiếp: v2 có 128, v3 có 127. Chỉ lệch `tools.admin` của một người, không liên quan KB. Không có composite, default-role hay group nào mang role của app.
- Người có `kb.admin` ở v2: 40, ở v3 cũng đúng 40 người đó. Người có quyền chat KB ở v2: 47, ở v3 cũng đủ 47.
- **Kết luận: 0 người dùng thật bị mất quyền KB admin.**
- **Điểm mới duy nhất ảnh hưởng quản trị:** người có đủ role vẫn bị **403 khi duyệt** vì quy tắc "4 mắt" (§3.1-B). Tester có thể đã gộp lỗi này vào câu "không có quyền quản trị".
- Ngoài lề: BFF không cắt khoảng trắng ở username. `"hr.manager.lc "` → Keycloak trả `user_not_found` lúc 16:24 (`services/bff/src/authRoutes.ts:150`).

---

## 2. Phàn nàn 2: chất lượng sinh FAQ

### 2.1 Pipeline v2 và v3, so từng bước

Diff file v2 với v3 sau khi đổi tên agentops→agentos:

| Bước | File | v2 `6cf1bc79` (Sonnet, lô 10-09) | v2 `a51e47ba` | v3 `ci` |
|---|---|---|---|---|
| Kích hoạt | `activities/kb_derive.py`, `kb_derive_workflow.py` | `split_sections`, lọc theo hash | giống | **giống hệt v2** |
| Tách mục | `knowledge/structure.py` | `split_sections` (lá) | giống | giống hệt |
| Payload gửi LLM | `faq_gen.py` (`:296-298` cũ / `:370-372` v3) | `{section_path, section_text[:6000]}` | giống | giống hệt |
| Prompt | `faq_gen._SYSTEM_PROMPT` | 4 luật: span nguyên văn, câu hỏi là khoá tìm, fact có bằng chứng, "ít mà chắc" | **+ luật 2b** (3–5 paraphrase, có câu không dấu), **+ luật 5** (danh sách khía cạnh `faq_aspects`, phủ theo thứ tự) | giống từng byte với `a51e47ba` |
| Giới hạn | `MAX_FAQ_PER_SECTION` | hằng số 5 | `config_tunables` = 5 | settings store `kb.faq.max_per_section` = 5 (`faq_gen.py:316,321`) |
| Nới span ra cả câu | `expand_to_sentence` | có | có (`MAX_WIDENED_CHARS`) | giống hệt |
| Clean, paraphrase, grounding, gate | `faq_clean`, `kb_faq_paraphrase`, `kb_faq_grounding`, `faq_gate`, `kb_faq_gate` | gate v1 | đầy đủ | giống hệt (chỉ thêm lọc `status='active'`) |
| Trùng gần | `faq_derived`, τ 0.9 | chưa có | chỉ gắn cờ `needs_dup_review` | giống hệt |
| Tier / model | `llm_feature_tier.py:34` `kb_derive → light` | **`claude-sonnet-4-6`** | **`gemma-4-26B-A4B-it`** (từ 10-14) | **`google/gemma-4-26B-A4B-it`** trên H100, `reasoning_effort=none` |
| `max_tokens` / temperature | `llm_service.py:257` | 4096 / không đặt | 4096 / không đặt | 4096 / không đặt |
| Duyệt | chuỗi 3 bước theo dữ liệu | chưa có chuỗi | 3 bước, `sod_mode=off` | 3 bước **+ "4 mắt"** (chỉ v3) |

`ai_invocations` (`kb_derive`):
- v2: Sonnet từ 07-09 đến 10-13 (568 lần gọi); Gemma từ 10-14 (576 lần gọi, 7 lần chạm 4096 token đầu ra).
- v3: 10 lần gọi ngày 10-22, trung bình 203 token đầu ra, không lần nào chạm giới hạn.
- Lô 10-09 (2.594 FAQ publish) không để lại dòng audit. Việc lô này chạy trên Sonnet là suy luận mạnh, dựa trên TD-0279 và lịch sử model, chưa phải sự kiện đã kiểm toán.

### 2.2 So sánh cạnh nhau trên cùng nội dung: "Chính sách FPT Care"

**v2 doc 13** (docx, Sonnet, 10-09):

| # | Câu hỏi | Đáp án (rút gọn) |
|---|---|---|
| 1 | Quyết định này có hiệu lực từ ngày nào? | …hiệu lực kể từ ngày 01/06/2023. |
| 2 | Ai chịu trách nhiệm thi hành quyết định? | câu đầy đủ, nguyên văn |
| … | (5 FAQ, đều trích nguyên văn, câu hỏi tự đủ nghĩa) | điểm yếu: không có FAQ cho Điều 1 |

v2 doc 59 (bản Long Châu, Sonnet): "Nhân viên **level 2** có thâm niên bao nhiêu năm được hưởng…" → "…từ 5 năm trở lên…". Câu hỏi luôn giữ điều kiện level.

**v3 doc 308** (PDF, Gemma, 10-22):

| id | Câu hỏi | Đáp án | Lỗi |
|---|---|---|---|
| 3998 | Chế độ này áp dụng cho đối tượng nào? | "Đối với CBNV level 2:" | đáp án chỉ là tiêu đề; câu hỏi thiếu chủ ngữ |
| 4003 | Đối tượng nào được hưởng chế độ FPT Care? | "Đối với CBNV level 4 trở lên:" | đáp án chỉ là tiêu đề |
| 3999 | Điều kiện để được hưởng chế độ FPT Care là gì? | "…từ 5 năm…" | mất "level 2", nên người level 3/4 nhận sai quy định |
| 3999–4003 | (5 câu) | | trùng gần 0,92–0,975 nhưng vẫn publish lúc 09:23:59 với `needs_dup_review=true` |

**Chấm theo rubric:**

| | Có căn cứ | Phủ đủ | Tiếng Việt, tự đủ nghĩa | Trùng |
|---|---|---|---|---|
| v2 doc 13 (Sonnet) | 5/5 | 2/4 mục | tốt | 0 |
| v3 doc 308 (Gemma) | 9/9 nguyên văn | 5/7 mục | 2 đáp án là tiêu đề, 3 câu hỏi thiếu chủ ngữ | 7/9 trùng gần |

**Các cặp khác cùng nội dung** (cả hai đều trong v2, khác thời kỳ model):
- Thâm niên, doc 92 và 158: tương đương (5 và 5 FAQ).
- Khám sức khoẻ, doc 84 và 157: bản PDF có chữ vỡ dấu cách ("Th ủ Đức") nhưng `broken_space_ratio=0.0`. Đây là lỗi ingest.
- Đi công tác, doc 12 và 193: 60 và 39 FAQ.

**Số liệu tổng theo thời kỳ:**

| Thời kỳ | FAQ | FAQ/văn bản | FAQ/mục | Độ phủ mục | Đáp án chỉ là tiêu đề | Cờ trùng gần |
|---|---|---|---|---|---|---|
| A. Sonnet, v2, 10-09…13 | 2.804 | 24,6 | 1,99 | 87,4% | 1,5% | (chưa có cờ) |
| B. Gemma, v2, 10-15…19 | 1.153 | 11,3 | 1,26 | 77,0% | 1,4% | 12,8% |
| C. Gemma, v3, doc 308 | 14 | 7,0 | 1,14 | 71% | 14,3% | 64,3% |

Thời kỳ C mới có 1 văn bản nên không đủ để so riêng. Từ A sang B: FAQ/mục giảm 37%, độ phủ giảm 10 điểm, dù cùng giới hạn 5.

### 2.3 Nguyên nhân gốc theo tầng

| Tầng | Vị trí | Vì sao thiết kế cho phép lỗi |
|---|---|---|
| **Model (config), có từ v2** | ADR-0057; `docs/roadmap/decisions/0057-platform-measurement.md:49` ghi `kb_derive` là "OK" | Đổi model được duyệt dựa trên golden **chat** (91,4% so với 91,5%), chạy trên kho FAQ do Sonnet sinh. Việc sinh FAQ chưa bao giờ được đo. |
| **Context** | `faq_gen.py:370-372` | Payload thiếu tên văn bản, chuỗi tiêu đề cha và câu dẫn. Với PDF, dòng "1. Đối với CBNV level 2:" thành một mục riêng, nên model sinh câu hỏi thiếu chủ ngữ và đáp án chỉ là tiêu đề. Sonnet bù được thiếu hụt này, Gemma 26B-A4B thì không. |
| **Validation** | `faq_gate.py:64-77` | Không kiểm "đáp án có thông tin" và "câu hỏi tự đủ nghĩa". Trùng gần chỉ gắn cờ, bước duyệt theo văn bản vẫn publish cả lô. |
| **Ingest** | `doc_quality` | Doc 307 nạp từ URL chỉ có "You must enable javascript…" (45 ký tự) nhưng được lưu `ready`, `hollow: False`. |

### 2.4 Vì sao không bắt được

- Cả v2 và v3 đều không có lane đo sinh FAQ. `thresholds.yaml:261-276` chỉ có ghi chú về giọng văn.
- `kb_release_check` và T-18/T-21 chỉ đo chat.
- Báo cáo diff (§c.6) chỉ kiểm tương đương code. Nhận định đó đúng, nhưng không nói gì về đầu ra.

---

## 3. Phàn nàn 3: quản trị văn bản (và màn kb_chat)

### 3.1 Bằng chứng

**Giao diện đã port nguyên văn, nên vấn đề nằm ở hành vi và dữ liệu.**
- HR dùng v2 `services/ui-v2`; v2 `services/ui` không có màn KB.
- So từng file v2 `a51e47ba` với v3: `KbAdmin.tsx`, `DocumentsTable`, `DocumentFilters`, `DocumentDetailPanel`, `DocumentUploadForm`, `DocumentRetireDialog`, `OcrReviewActions`, `FaqFilters`, `FaqRowActions`, `FaqApprovalActions` đều **giống hệt**. Đủ 11 tab, cùng thứ tự, cùng nhãn.
- UI lúc tester thử là `ci-36897` (21/10 23:59Z) rồi `ci-37058` (22/10 07:35Z). Cả hai đều sau khi port.
- Kho CI không trống: 308 văn bản, 4.007 FAQ, 11 danh mục, 3 bước duyệt, 87 viết tắt. `kb-v2-v3-diff-data.md:18` ("CI trống") đã lỗi thời, là một doc bug.

**A. 14 văn bản OCR treo ở "Đang xử lý" mãi (silent-wrong ở ETL).**
- DB v3: 14 văn bản `status='processing'`, `provenance='ocr'`, kẹt từ 17/10. Đó là các văn bản "(ảnh)": quỹ, cà thẻ, bán nợ…
- Ở v2 chúng là `ocr_review` ("Chờ duyệt OCR") và có nút duyệt OCR.
- Gốc lỗi:
  - `services/runtime/etl_v2/plan_knowledge.py:45-47` có `value_maps={"status": {"ocr_review": "processing"}}`, chú thích "has no v3 state";
  - `contracts/naming-map.json:156` có cùng map.
- Nhưng port đã đưa `ocr_review` vào v3:
  - `migrations/knowledge_policy_kb.py:46` có trong `DOC_STATUSES`;
  - `DocumentFilters.tsx:32` có bộ lọc "Chờ duyệt OCR";
  - `OcrReviewActions` chỉ hiện cho `ocr_review`.
- Hệ quả: bộ lọc OCR rỗng, 14 văn bản không có thao tác nào để đưa ra khỏi "Đang xử lý".
- Lỗi này đã được biết. `kb-v2-port-s1-t9.md:40` ghi "drop … once T-7 serves OCR review (P2)", nhưng không ai làm và **không vào ledger**.

**B. "4 mắt" chặn đúng luồng HR đã dựng.** Theo `kb_gate_log` và log BFF:

| Giờ (+07) | `hr.manager.lc` | Kết quả |
|---|---|---|
| 16:12:49–16:13:30 | sửa FAQ 4006 ở bước 1 "Người tải lên soát & gửi duyệt" (`can_edit=true`, `hr.operator`) | OK |
| 16:13:34, 16:13:48 | duyệt 4006 | **403** |
| 16:23:48 | sửa FAQ 4004 ở bước 2 "Trưởng phòng HR duyệt từng câu" (`can_edit=true`) | OK |
| 16:23:51–16:28:45 | duyệt 4004, 4 lần | **403** |
| 16:28:51 → 17:01 | từ chối 4004, rồi "Khôi phục" 3 lần | **409** (FAQ 3999 đang publish trùng câu hỏi; v2 cũng chặn như vậy) |

- Gốc lỗi: `knowledge/approval_chain.py:414-431` (`assert_four_eyes`, áp cho mọi vai, không tắt được bằng dữ liệu), được gọi ở `faq_approval.py:294,333`.
- v2 không có: `git grep "four_eyes\|SELF_APPROVAL" a51e47ba` không ra kết quả.
- Mâu thuẫn trực tiếp với chuỗi duyệt mà HR đã cấu hình: bước 1 nghĩa là "người tải lên **soát, sửa rồi gửi**".
- Quy tắc do người review tự thêm ở T-22 pass 2 (spec §Design-12 AD-S5-1). Không có rule v3 nào bắt buộc, vì v3 đã có `sod_mode` là dữ liệu theo từng bước. B chưa duyệt.

**C. Menu.**
- v2 có 11 mục; "Quản trị kho văn bản" ở vị trí 8, ngay sau các mục dùng hằng ngày.
- v3 có 19 mục (`services/ui-v2/src/lib/nav.ts:22-43`); KB admin ở vị trí 14, sau "Ca làm", "Phiếu duyệt", "Việc chờ tôi", "Nhân viên số", "Thiết bị", "Mẫu quy trình", "Giá trị & điểm nghẽn", "Nhật ký".
- "Phiếu duyệt" (`/approvals`) **không** chứa duyệt FAQ, nên người duyệt dễ tìm nhầm chỗ.

**D. Màn kb_chat** (`pages/KbChat.tsx`, v2 so với v3):
- Nhãn: "trợ lý" → "Tím" / "hỏi đáp quy định". Đổi theo `contracts/naming-map.json:506-509` (có ghi lại).
- Bỏ `next_step` và thẻ nghỉ phép. B đã loại khỏi scope (`kb-v2-port-s3-t17.md:10`).
- Thêm `IntentCards` cho Intent Gateway. Đây là kiến trúc v3 (ADR-0064), lệch hợp lệ.
- Đường trả lời: cổng bằng chứng `decision` từng bật theo `LLM_DECISION_ENABLED=true` và làm T-21 trượt (TD-0716). Đã kiểm trên CI (`ci-37210`): `kb.answer.evidence_gate_decision = False`, đúng như v2. **Golden chưa được đo lại sau công tắc này.**

**E. Không đổi so với v2, nhưng vẫn khó:** `#id` hiển thị, ô cấu hình nguồn bằng JSON, chuỗi duyệt 3 bước. Đây là nợ UX kế thừa.

### 3.2 Nguyên nhân gốc theo tầng

| Tầng | Vị trí | Vì sao thiết kế cho phép lỗi |
|---|---|---|
| Context / ETL | `etl_v2/plan_knowledge.py:45-47`, `naming-map.json:156` | `value_maps` tĩnh, không được kiểm với `DOC_STATUSES` của v3. Verify ETL chỉ đếm dòng, không so phân bố trạng thái. |
| Governance | `approval_chain.py:414-431` | "Quyết định tự động" bị dùng để thêm hành vi mới. Không có cổng buộc điểm lệch v2 phải qua B. |
| FE IA | `nav.ts:22-43` | Menu tăng dần qua nhiều spec, không ai rà lại toàn bộ. |
| Quy trình | spec `kb-v2-port.html` §Verification | "Xong" = 11 tab + vitest + lane kind. Không có nghiệm thu nghiệp vụ. `docs/guides/kb-uat-pack.html` của v2 (65 mục) không được port. |

### 3.3 Vì sao không bắt được

- Lane `kb-admin` chỉ chạy trên kind với dữ liệu do lane tự nạp. Chưa từng chạy qua ingress CI, không dùng dữ liệu sau ETL.
- Không có kịch bản "người ở bước 1 sửa rồi gửi". Test "4 mắt" chỉ kiểm rằng nó chặn, không kiểm chuỗi HR vẫn đi hết được.
- Verify ETL không so phân bố `status`.

---

## 4. Sai lầm quy trình (thẳng thắn)

1. **Đo tương đương bằng code, không bằng hành vi.** Lỗi nặng nhất nằm ở dữ liệu (map ETL) và ở phần v3 tự thêm ("4 mắt").
2. **Chỉ đo golden chat.** Không đo sinh FAQ, luồng quản trị, chuỗi duyệt.
3. **Đổi model sinh FAQ mà không đo** (v2, 10-14; ADR-0057 suy từ golden chat).
4. **Dùng "quyết định tự động" để thêm hành vi lệch v2** (AD-S5-1), trái nguyên tắc port.
5. **Việc đã biết nhưng bị rơi.** Dọn map `ocr_review` nằm trong handoff T-9, không vào ledger.
6. **Giao CI cho người dùng khi cổng chưa đạt** (T-21 trượt, TD-0716 chưa đo lại, T-24/T-25 chờ B).
7. **Không có nghiệm thu nghiệp vụ.** Bộ UAT v2 không được port, phản hồi không ghi vào tracker.
8. **Tài liệu trạng thái lệch thực tế.** "CI trống" trong khi CI có 308 văn bản; không ghi lại ai chạy ETL lên CI, lúc nào, verify ra sao.
9. **Converge RBAC kiểu ghi đè + migrate chạy ở mọi pod.** Đã xử lý bằng MR !17; giữ lại test "chạy N-1 sau N" làm bài học.

---

## 5. Danh sách hành vi v2 cần khôi phục (đầu vào cho spec)

Mỗi dòng ghi rõ: khôi phục, giữ lệch (kèm rule v3 bắt buộc), hay B quyết.

### 5.1 Sinh FAQ

| # | Hành vi v2 | Hiện trạng v3 | Hành động |
|---|---|---|---|
| F-1 | Pipeline `kb_derive` → `faq_gen` → gate → near-dup → duyệt (`a51e47ba`) | giống từng byte | **Giữ.** Không cần port lại. |
| F-2 | Prompt `faq_gen._SYSTEM_PROMPT` (`a51e47ba`: luật 1–4 + 2b + 5) | giống từng byte | **Giữ** làm biến thể A. Lấy prompt Sonnet-era `6cf1bc79` (luật 1–4, không có luật 5) làm **biến thể B** để đo trên golden §6. Không đoán bên nào tốt hơn. |
| F-3 | Payload `{section_path, section_text[:6000]}` | giống | **Mở rộng (harness, generic):** thêm tên văn bản và chuỗi tiêu đề cha cùng câu dẫn. Hoặc sinh trên đơn vị `chunk_pack` (R-8 của v2 cho retrieval). Đây là cách lấy lại chất lượng thời Sonnet mà không đổi sang model ngoài. |
| F-4 | Model: thời Sonnet `claude-sonnet-4-6` → từ 10-14 `gemma-4-26B-A4B-it`, tier `light` | Gemma 26B-A4B, `reasoning_effort=none` | **Không khôi phục được Sonnet:** B đã chốt mọi tier trên H100, không Anthropic (ADR-0057, rules §4.1). Đây là điểm lệch hợp lệ, ghi lại. Thử bằng config, đo trên §6: `kb_derive` chạy **riêng** với thinking bật (`LLM_EXTRA_BODY` theo feature, vì sinh FAQ là batch, không nhạy độ trễ), hoặc tier `standard`/`heavy` nếu DevOps có model lớn hơn. Chọn theo số đo. |
| F-5 | `max_per_section=5`, `max_tokens=4096`, `MAX_SECTION_CHARS=6000`, 3–5 paraphrase, `near_dup_tau=0.9` | giống | **Giữ.** Thêm metric "chạm `max_tokens`" (v2 có 7 lần). |
| F-6 | Gate v2 (`faq_gate.py:64-77`) | giống | **Bổ sung** (v2 cũng thiếu): `answer_heading_only`, `question_missing_qualifier`; gộp trùng gần trong cùng văn bản khi publish. Đưa về `REVISABLE_REASONS`. |
| F-7 | Duyệt FAQ: 3 bước dữ liệu, `sod_mode=off`, người ở bước `can_edit` được sửa rồi gửi | thêm "4 mắt" | **Khôi phục v2:** bỏ `assert_four_eyes`. Muốn tách người thì dùng `sod_mode` theo bước. Cần B ký. |
| F-8 | Ingest URL | stub JS được lưu `ready` | **Sửa** (v2 cũng lỗi): `doc_quality` coi trang stub là rỗng → thất bại to tiếng. |

### 5.2 Màn quản trị KB và kb_chat

| # | Hành vi v2 | Hiện trạng v3 | Hành động |
|---|---|---|---|
| U-1 | 11 tab, nhãn, cột, bộ lọc, bảng chi tiết, gỡ, liên kết QMS, duyệt OCR | giống hệt | **Giữ.** Thêm cổng so tương đương (§7-5) để giữ nguyên như vậy. |
| U-2 | Văn bản OCR ở "Chờ duyệt OCR" có nút duyệt | 14 văn bản kẹt "Đang xử lý" | **Khôi phục:** bỏ map ở `plan_knowledge.py:45-47` và `naming-map.json:156`; đưa 14 văn bản về `ocr_review` (sửa dữ liệu CI, B duyệt); verify ETL so phân bố trạng thái. |
| U-3 | Người ở bước có `can_edit` sửa rồi gửi được | 403 `FORBIDDEN_SELF_APPROVAL` | **Khôi phục** (giống F-7). |
| U-4 | Menu: "Hỏi đáp quy định" vị trí 2, "Quản trị kho văn bản" vị trí 8, sau các mục dùng hằng ngày | KB admin vị trí 14/19 | **Khôi phục vị trí tương đối:** gom "Hỏi đáp quy định" + "Quản trị kho văn bản" vào một nhóm lên đầu. Ghi IA ở §Design. Nếu giữ "Phiếu duyệt", thêm lối tắt hoặc ghi chú dẫn tới "Chuỗi duyệt" của KB. |
| U-5 | Nhãn "trợ lý" | "Tím" / "nhân viên số" | **Giữ lệch.** Rule đặt tên v3 (`naming-map.json:506-509`). Đã ghi lại. |
| U-6 | kb_chat: thẻ nghỉ phép, `next_step` | đã bỏ | **Giữ lệch.** B loại khỏi scope; nghỉ phép đi qua Intent Gateway / Cowork. |
| U-7 | kb_chat: cổng bằng chứng theo đường degrade (decision tắt) | CI đang `False` = v2 | **Giữ v2.** Bắt buộc đo lại golden chat qua ingress CI (TD-0716) trước khi giao người dùng. |
| U-8 | Bộ UAT `docs/guides/kb-uat-pack.html` (65 mục) | không có | **Port**, kèm các tác vụ quản trị: nạp, xem FAQ của văn bản, duyệt, gỡ, QMS, OCR. |
| U-9 | Đăng nhập | không cắt khoảng trắng ở username | **Sửa** `services/bff/src/authRoutes.ts:150`. Chưa kiểm v2 có cắt hay không. |

---

## 6. Golden sinh FAQ, so với v2 trên cùng văn bản (cổng phát hành)

**Mục đích:** chặn mọi thay đổi model, prompt, tier, payload hay gate làm sinh FAQ kém hơn v2. Đây là thành phần Validation (§0) và chạy như một cổng, runner thoát khác 0 khi trượt (rules §7).

**Bộ dữ liệu** (fixture tổng hợp/đã sạch PII, commit sau khi repo được xác nhận private; theo OQ-4):
- **20 văn bản**, đủ docx, PDF (gồm 2 PDF có cấu trúc "Đối với CBNV level N:"), sheet và một trang URL stub làm ca âm.
- Bắt buộc có các cặp cùng nội dung đã thấy: FPT Care (v2 doc 13/59 ↔ v3 doc 308), thâm niên (92/158), khám sức khoẻ (84/157), công tác (12/193).
- **Tham chiếu v2** cho từng văn bản: tập FAQ do Sonnet sinh ngày 10-09 (có sẵn trong DB v3 nhờ ETL), cộng tập Gemma v2 nếu có.
- **Khía cạnh mong đợi theo từng mục**, do một sub-agent độc lập viết, không thấy prompt (held-out).

**Cách chạy:**
- Chạy pipeline thật (`kb_derive` qua worker, model thật qua cấu hình CI) trên tenant cô lập hoặc ở chế độ không publish.
- Mỗi biến thể (§5.1 F-2, F-3, F-4) chạy riêng một lần; lưu `results.jsonl` để có thể chạy tiếp từ chỗ dừng.

**Chấm deterministic** (tái lặp được, không tốn phí):

| Chỉ số | Định nghĩa | Ngưỡng cổng |
|---|---|---|
| Độ phủ khía cạnh so với v2 | Tỉ lệ FAQ tham chiếu v2 có FAQ v3 tương ứng (cosine câu hỏi ≥ 0,85 **và** span đáp án chồng lên span v2) | ≥ 0,90 |
| Độ phủ khía cạnh held-out | Tỉ lệ khía cạnh mong đợi được hỏi | ≥ giá trị v2-Sonnet − 2 điểm |
| Độ phủ mục | Tỉ lệ mục có ít nhất 1 FAQ | ≥ v2-Sonnet − 2 điểm (baseline 87,4%) |
| FAQ/mục | | ≥ 0,9 × v2-Sonnet |
| Đáp án chỉ là tiêu đề | Kết thúc bằng ":" / dưới N từ / không có vị ngữ | ≤ 2% |
| Câu hỏi tự đủ nghĩa | Giữ được bổ ngữ (level, đối tượng) có trong chuỗi tiêu đề | ≥ 95% |
| Trùng gần trong văn bản | Sau khi publish | ≤ 5% |
| Có căn cứ | Span nguyên văn | = 100% |
| Chạm `max_tokens` | | = 0 |
| Ca âm (stub URL) | Văn bản bị từ chối, 0 FAQ | bắt buộc |

**Báo cáo:**
- Từng chỉ số theo từng văn bản và tổng.
- `--compare` với lần chạy trước và với baseline v2-Sonnet.
- Đặt cạnh nhau 5 FAQ/văn bản cho A (người duyệt) đọc mẫu.

**Khi nào chạy:** mỗi lần đổi model, tier, prompt, `extra_body`, payload hoặc gate của `kb_derive`, và trong `kb_release_check` trước mỗi lần giao CI cho người dùng.

---

## 7. Kế hoạch sửa theo thứ tự ưu tiên

Cần spec và `approve spec <slug>` trước khi code. Mỗi mục kèm test đỏ khi gỡ bản sửa.

| # | Ưu tiên | Việc | File / tầng | Test hoặc phép đo |
|---|---|---|---|---|
| 1 | **P0 (B ký)** | Bỏ "4 mắt" (F-7/U-3). Trước mắt báo HR: sửa xong thì nhờ người khác duyệt. | `approval_chain.py:414-431`, `faq_approval.py:294,333` | Chuỗi seed HR: bước `can_edit`, cùng một người sửa rồi gửi → 200 |
| 2 | **P0** | Khôi phục `ocr_review` (U-2): bỏ map, kiểm `value_maps` khi ETL khởi động, verify so phân bố trạng thái, sửa 14 văn bản CI (B duyệt). | `etl_v2/plan_knowledge.py:45-47`, `naming-map.json:156` | ETL `ocr_review` → `ocr_review`; số đếm theo trạng thái nguồn = đích |
| 3 | **P0** | Golden sinh FAQ (§6) + baseline v2-Sonnet và Gemma hiện tại; đưa vào `kb_release_check`. | `services/runtime/ai/eval/`, `thresholds.yaml` | Runner thoát khác 0 khi trượt ngưỡng |
| 4 | **P1** | Context cho sinh FAQ (F-3) + đo biến thể prompt (F-2) và model/thinking (F-4) trên golden; chọn theo số đo. | `faq_gen.py:370-372`, `activities/kb_derive.py`, config `kb_derive` | Golden §6 trước và sau |
| 5 | **P1** | Gate mới (F-6) + ingest URL (F-8). | `faq_gate.py`, `faq_derived.py`, `doc_quality.py` | Unit test cho mỗi lý do + golden §6 |
| 6 | **P1** | Đo lại golden chat qua ingress CI sau công tắc TD-0716 (U-7). | lane golden | strict ≥ 0,95 / `excl_qa` ≥ 0,9656 |
| 7 | **P1** | Cổng "sẵn sàng UAT": image ≥ commit merge; dữ liệu và phân bố trạng thái khớp v2; lane `kb-admin` chỉ đọc qua ingress CI. Port bộ UAT (U-8). HR nghiệm thu. | `scripts/`, `docs/guides/` | Script thoát khác 0 |
| 8 | **P2** | Cổng "điểm lệch v2": bảng điểm lệch dạng dữ liệu, có B ký; script so nhãn/component FE và mã lỗi API giữa v2 và v3. | spec template + `scripts/` | Lệch chưa khai ⇒ đỏ |
| 9 | **P2** | Menu (U-4). | `services/ui-v2/src/lib/nav.ts` | Đếm số thao tác cho 6 tác vụ, so với v2 |
| 10 | **P2** | BFF cắt khoảng trắng ở username (U-9). | `authRoutes.ts:150` | Unit test |
| 11 | **P3** | Đồng bộ tài liệu: diff-data "CI trống"; ghi lại lần ETL lên CI; ghi mọi mục trên vào `TECHDEBT.md`. | `docs/` | — |

**Cần hỏi lại tester:** ngoài các tài khoản HR đã dùng tài khoản nào, lúc mấy giờ. Trong phần quản trị, chỗ nào khó: văn bản "Đang xử lý", nút duyệt báo 403, hay menu?

## Phụ lục: nguồn bằng chứng

- File tạm (không commit), trong `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/`:
  - `bff_join.tsv` (log BFF ghép reqId–status);
  - `kc/roles.json` (map role Keycloak);
  - `faq_gen_old.py` (`6cf1bc79`), `faq_gen_new.py` (`a51e47ba`).
- Truy vấn read-only: `kb_gate_log` FAQ 4004/4006; `kb_approval_stage`; `kb_document` theo trạng thái và provenance; `ai_invocations` của `kb_derive` (v2 và v3); `rbac_permissions_history`; setting `kb.answer.evidence_gate_decision` qua `kb_settings_store.effective`.
- Handoff: `tmp/wt-kb/docs/_handoff/kb-v2-port-s1-t9.md:36-40`, `-s3-t17.md:10-15`, `-stage-4-done.md` (T-21), `-stage-5-done.md` (AD-S5-1, T-24/T-25).
