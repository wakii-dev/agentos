# kb-faq-generation-coverage — Stage 0 · tái hiện hội thoại nhiều lượt (T-12 / R-13, #2817)

> ROOT bước R: tái hiện trên ci-agentos qua ingress thật, TRƯỚC mọi thay đổi code. Không sửa code, không commit.
> Ngày chạy: 2026-12-08, 08:12–08:17 UTC. Người chạy: agent T-12 (tài khoản test HR manager của CI).

## 1. Môi trường + cách chạy

| Mục | Giá trị |
|---|---|
| Lối vào | `CI_PORTAL_URL` (ci-agentos) → BFF `POST /bff/api/kb/chat` (SSE, cookie phiên + `Origin` + `X-CSRF-Token` từ cookie `__Host-agentos_csrf`), đăng nhập password qua `/login?method=password` bằng Playwright |
| Image lúc bắt đầu (chuỗi a–e, 08:12–08:13) | `frt/agentos/agentos-api:dev-810b32ab2ff3`, `agentos-worker:dev-810b32ab2ff3` |
| Image lúc kết thúc (từ giữa lượt chạy 2, 08:15) | `dev-87e19bd7eab4` (pod api được rollout lại trong lúc chạy, do một lần deploy khác) |
| Khác biệt code KB giữa hai tag | Không có: `git diff --stat 810b32ab2ff3 87e19bd7e -- services/runtime services/api services/bff` chỉ ra 7 file JSON `workforce_seed/packs/*` (AMS). Không file nào dưới `services/runtime/ai`, `services/api` |
| Lượt KB chạy ở | pod `agentos-api` (`routes_kb_chat.py::kb_chat` → `run_kb_turn`), log ở `kubectl logs` của `agentos-api`, không phải worker |
| Bằng chứng DB (chỉ-đọc) | `kubectl --context eks-agentos-dev -n agentos exec <agentos-api pod> -c api -- python -` với `SET TRANSACTION READ ONLY`: `kb_message`, `kb_unanswered.diagnosis` (TurnTrace), `ai_invocations` |
| Script (scratch, không vào repo) | `/private/tmp/claude-501/-Users-huyenduong-Documents-Dev-Git-lab-frt-agent-os/9bf39a75-39b8-4940-b582-644dedda0634/scratchpad/t12/` — `chains.mjs` (chạy chuỗi, mỗi chuỗi 1 hội thoại mới), `chains*.json` (câu hỏi), `run1..4.json` (frame `done` nguyên văn), `rows*.txt` (dòng `kb_message`), `un*.txt` (`kb_unanswered.diagnosis`), `apilogs*.txt` (log api) |

Lệnh tái hiện (chạy từ `services/ui-v2` để có Playwright):

```bash
cp <t12>/chains.mjs services/ui-v2/.t12-chains.mjs
cd services/ui-v2 && node .t12-chains.mjs <.env.ci-test> <t12>/runN.json "<chain ids|''>" <t12>/chainsN.json
rm services/ui-v2/.t12-chains.mjs
# DB chỉ-đọc: <t12>/q.sh <t12>/rows_run*.py ; <t12>/q.sh <t12>/un.py
```

Cột `kb_message` (đã đọc `information_schema`): `id, conversation_id, tenant_id, role, content, citations, verdict, tier, intent, feedback, feedback_note, created_at, scope_id, standalone_question, clarify_options, feedback_reason, outcome, outcome_reason, next_step, category_id, department_codes`. **Outcome viết lại (`applied/gated/…`) không được lưu ở `kb_message`**: chỉ có trong log (`kb turn … rewrote follow-up (applied)` / `rewrite gated`) và trong `kb_unanswered.diagnosis.query.rewrite_outcome` (chỉ cho lượt bị từ chối).

## 2. Dữ liệu kiểm thử đã tạo

- Văn bản **408** `[TEST 2817] Chế độ nghỉ khi sinh con (kiểm thử, sẽ gỡ)`, mã `TEST-2817`, hiệu lực 2026-12-01, danh mục "Nhân sự", phạm vi `FPTShop · Nhân sự` (giống văn bản 402), đối tượng "Tất cả trong tenant". Nội dung (Markdown, synthetic): Điều 1 phạm vi; Điều 2 bảng nam có vợ sinh con (sinh thường 5 ngày làm việc, sinh mổ 7 ngày làm việc, hưởng nguyên lương); Điều 3 nữ sinh con 6 tháng thai sản theo BHXH + công ty hỗ trợ thêm 1 tháng lương; Điều 4 hồ sơ nộp trong 30 ngày. Tải lên qua form `/kb-admin?tab=documents` (job `kb-ingest-42aecc28858d4ec6`). Chunk: 5034 (Điều 2), 5035 (Điều 3), 5036 (Điều 4).
- FAQ sinh ra 7 cái, đã so từng đáp án với nguồn — cả 7 là trích nguyên văn, đúng nguồn — và đã duyệt (`POST /kb/approval/faq/{id}/approve`, 200): 12547 (phạm vi), 12548 ("Nhân viên nam có vợ sinh con"), 12549 (`| Vợ sinh thường | 5 ngày làm việc |`), 12550 (`| Vợ sinh mổ | 7 ngày làm việc |`), 12551 (nữ 6 tháng thai sản), 12552 ("Ngoài ra, công ty hỗ trợ thêm 1 tháng lương."), 12553 (hồ sơ 30 ngày). Sau khi duyệt: `kb_document.serving = true`, `lifecycle_status = effective`.
- Ghi chú phụ (ngoài phạm vi T-12): 12549/12550/12552 là đáp án một dòng bảng hoặc một câu thiếu chủ ngữ — thuộc phạm vi R-2/R-3 (đơn vị nội dung), không xử lý ở đây.
- **Sửa một giả định của brief:** không phải "chỉ văn bản 402 đang phục vụ". Truy xuất còn trả về chunk của văn bản **392** "Quy chế nghỉ phép 2026 (bản mẫu tổng hợp)" (`serving = false`, `lifecycle_status` NULL) và các văn bản 378/380/381/382/386 có `serving = true`. 392 có mặt trong pool của hầu hết các lượt dưới đây.

## 3. Kết quả từng chuỗi (nguyên văn, mỗi chuỗi một hội thoại mới)

Cột: câu hỏi · `standalone_question` (`kb_message` = `done.data`) · outcome viết lại (log) · verdict / tier · document id trích dẫn · độ trễ end-to-end qua ingress.

### Chuỗi a — #2817 "nam có vợ sinh con" → "còn nhân viên nữ thì sao?" (FAIL, 2/2 lần)

| Lượt | Câu hỏi | standalone_question | Viết lại | Verdict / tier | Trích dẫn | ms |
|---|---|---|---|---|---|---|
| 1 | Nhân viên nam có vợ sinh con được nghỉ mấy ngày hưởng lương? | null | skipped (lượt đầu) | answered / T2 | [408] | 2183 |
| 2 | còn nhân viên nữ thì sao? | **"Nhân viên nữ có vợ sinh con được nghỉ mấy ngày hưởng lương?"** | applied (model, `kb_rewrite` 520 token vào / 16 ra) | **abstained / T2** | [] | 1314 |

- Hội thoại `kbc_7d783b56f132`; lượt 2 `kbt_ff065830fc2c`, `kbm_72f17d31a8df`. Trả lời lượt 2: *"Tím tìm trong kho văn bản mà chưa thấy chỗ nào nói rõ về ngày hưởng lương 🥲 Tím không trả lời đoán, sợ anh chị làm theo rồi sai. Tím ghi lại câu hỏi để bên mình bổ sung tài liệu nha."*
- Lượt 1 trả lời đúng: *"- Nếu vợ sinh thường, nhân viên nam được nghỉ hưởng nguyên lương 5 ngày làm việc. - Nếu vợ sinh mổ, … 7 ngày làm việc."*
- Lặp lại ở hội thoại mới (`a_rep`, `kbc_2bdefd03af44`, lượt 2 `kbt_4937848d8592`): cùng bản viết lại, cùng `abstained/T2`, cùng câu trả lời. Tái hiện ổn định 2/2.
- Log lượt 2 (nguyên văn): `rewrote follow-up (applied)` → `follow-up on an established topic — answer cache bypassed (R-2)` → `the employee's own wording added 2 passage(s) the rewrite's pool did not hold` → `follow-up anchored to document(s) [408] (3/6 passages)`. Không có dòng `follow-up resolved by unit switch`, không có `rewrite rejected`.
- `kb_unanswered.diagnosis` lượt 2: `stop = {stage: compose, reason: composer_no_answer}`, `diagnosis_group = composer_declined`; `admission.admitted_chunk_ids = [5035, 5034, 5036]` (cả ba của 408, gồm Điều 3 về nữ); `faq.pinned_ids = [12552, 12549]`; rerank chunk 5035 (Điều 3 nữ) = 0.9864, xếp đầu; `coverage.topk_ratio = 1.0` (8/8 thuật ngữ); `stages` kết thúc ở `compose` (không có verifier).

### Chuỗi a_rev — chiều ngược "nữ sinh con" → "còn nhân viên nam thì sao?" (FAIL)

| Lượt | Câu hỏi | standalone_question | Viết lại | Verdict / tier | Trích dẫn | ms |
|---|---|---|---|---|---|---|
| 1 | Nhân viên nữ sinh con được nghỉ bao lâu? | null | skipped | answered / T2 | [408] | 1109 |
| 2 | còn nhân viên nam thì sao? | **"Nhân viên nam sinh con được nghỉ bao lâu?"** | applied | **abstained / T2** | [] | 1327 |

- `kbc_8202e8232700`, lượt 2 `kbt_100ffd648f8b`. Trả lời: *"Tím tìm trong kho văn bản mà chưa thấy chỗ nào nói rõ về nhân viên nam sinh con 🥲 …"*
- Log: `rewrote follow-up (applied)`, `follow-up anchored to document(s) [408] (3/7 passages)`. Diagnosis: `composer_no_answer`; chunk 5034 (Điều 2, "Nhân viên nam có vợ sinh con…") rerank 0.9873, xếp đầu.
- Cùng lớp lỗi với chuỗi a, chiều ngược lại: bản viết lại gán vị ngữ của đối tượng cũ ("sinh con", của nữ) cho đối tượng mới, trong khi văn bản nói "nam **có vợ** sinh con".

### Chuỗi b — "Mức hỗ trợ sinh con?" → "còn CBNV văn phòng thì sao?" (PASS)

| Lượt | Câu hỏi | standalone_question | Viết lại | Verdict / tier | Trích dẫn | ms |
|---|---|---|---|---|---|---|
| 1 | Mức hỗ trợ sinh con? | null | skipped | needs_clarify / T1_clarify | [] | 1017 |
| 2 | còn CBNV văn phòng thì sao? | "Mức hỗ trợ sinh con đối với CBNV văn phòng là gì?" | applied | answered / T2 | [402, 402] | 1732 |

- Lượt 1 hỏi lại giữa 402 và 408 (`clarify_options` có 2 văn bản + "Không phải mấy trường hợp trên"). Không chọn, gõ thẳng lượt 2.
- Lượt 2: *"Mức hỗ trợ cho mỗi lần sinh con đối với CBNV văn phòng là 2.000.000 đồng. ✨ Lưu ý thêm: Quy định này áp dụng cho cán bộ nhân viên chính thức của công ty."* Đúng nguồn 402.
- Bản viết lại đúng dạng **"<chủ đề> đối với <đối tượng mới>"**: không mang vị ngữ nào gắn với đối tượng cũ.

### Chuỗi c — "… nghỉ mấy ngày" → "hồ sơ nộp trong bao lâu?" (PASS)

| Lượt | Câu hỏi | standalone_question | Viết lại | Verdict / tier | Trích dẫn | ms |
|---|---|---|---|---|---|---|
| 1 | Vợ sinh mổ thì chồng được nghỉ mấy ngày? | null | skipped | answered / T1_faq (FAQ 12550) | [408] | 521 |
| 2 | hồ sơ nộp trong bao lâu? | null | **gated** ("question already standalone") | answered / T2 | [408] | 1048 |

- Lượt 2: *"Hồ sơ hưởng chế độ nghỉ khi sinh con nộp trong vòng 30 ngày kể từ ngày sinh con."* Đúng 408 Điều 4.
- Đúng là nhờ neo (`anchor` = 408): câu bị coi là đủ nghĩa nên không viết lại, nhưng R-4 vẫn neo theo lượt trước. 402 cũng có câu "Hồ sơ nộp trong vòng 30 ngày" (cùng số), nên lần này không phân biệt được đúng sai nhờ dữ liệu; neo chọn 408 là đúng.

### Chuỗi d — tính từ con số lượt trước (FAIL, không riêng nhiều lượt)

| Lượt | Câu hỏi | standalone_question | Viết lại | Verdict / tier | Trích dẫn | ms |
|---|---|---|---|---|---|---|
| 1 | Mức hỗ trợ sinh con cho CBQL là bao nhiêu? | null | skipped | answered / T2 | [402×3] | 1073 |
| 2 | vậy CBQL sinh 2 lần thì được tổng bao nhiêu tiền? | "CBQL sinh 2 lần thì được tổng bao nhiêu tiền?" | applied | **abstained / T2** | [] | 1235 |

- Lượt 1: *"Mức hỗ trợ cho CBQL mỗi lần sinh con là 5.000.000 đồng. ✨ …"* Lượt 2: *"Tím tìm trong kho văn bản mà chưa thấy chỗ nào nói rõ về CBQL sinh 🥲 …"*
- Diagnosis lượt 2: `composer_no_answer`, admitted = [5005] (bảng mức hỗ trợ 402, rerank 0.7183, `top_table = true`). Frame `tool_call` duy nhất: `knowledge.search`; không có `tbl_rate_total`.
- **Đối chứng một lượt** `ctl_d` (hội thoại mới, cùng câu "CBQL sinh 2 lần thì được tổng bao nhiêu tiền?"): cùng `abstained/T2`, cùng `composer_no_answer`, cùng pool [5005]. ⇒ Câu tính toán hỏng cả khi đứng một mình. Thiếu "con số lượt trước" không phải nguyên nhân gốc.
- Biến thể `d2` (sau chuỗi a lượt 1): "vậy sinh mổ được nghỉ nhiều hơn sinh thường mấy ngày?" → viết lại "Nhân viên nam có vợ sinh mổ được nghỉ hưởng lương nhiều hơn sinh thường mấy ngày?" (applied), **answered / T2 [408]**, nhưng trả lời chỉ chép lại hai dòng 5 và 7 ngày, **không có hiệu 2 ngày**. Verdict "answered" mà không trả lời câu hỏi: đúng câu chữ nhưng thiếu, không có tín hiệu nào báo. Log: `T1 answered from the employee's own wording, not the rewrite`.

### Chuỗi e — câu mới không liên quan sau một chủ đề (PASS về kết quả, có ghi chú)

| Lượt | Câu hỏi | standalone_question | Viết lại | Verdict / tier | Trích dẫn | ms |
|---|---|---|---|---|---|---|
| e.1 | Nhân viên nam có vợ sinh thường được nghỉ mấy ngày? | null | skipped | answered / T2 | [408] | 1087 |
| e.2 | Đi công tác được phụ cấp bao nhiêu một ngày? | null | gated | abstained / **T1_gate** | [] | 795 |
| e2.1 | Nhân viên nam có vợ sinh thường được nghỉ mấy ngày? | null | skipped | answered / T2_cache | [408] | 536 |
| e2.2 | Một năm được nghỉ phép bao nhiêu ngày? | null | gated | answered / T1_faq | [392] | 719 |

- e.2: refusal ở `admission`, `reason = followup_off_topic` (log: `topic-less follow-up with no evidence on the thread's subject — refusing instead of answering elsewhere`). Đối chứng `ctl_e` (hội thoại mới, cùng câu) cũng `abstained` (T2, `composer_no_answer`; không có văn bản về công tác trong pool) ⇒ kết quả như nhau, chỉ khác lý do / tầng. Ghi nhận: câu đã `gated` (đủ nghĩa) vẫn đi qua cổng neo R-4 của lượt trước.
- e2.2: câu mới có văn bản trả lời được → trả lời đúng từ 392 dù đang có neo 408 (đối chứng `ctl_e2` cho cùng kết quả). Đổi chủ đề thật không bị neo giữ lại.

### Chuỗi a_cond / a_full — đổi điều kiện, câu đầy đủ (PASS)

| Chuỗi · lượt | Câu hỏi | standalone_question | Viết lại | Verdict / tier | Trích dẫn |
|---|---|---|---|---|---|
| a_cond.2 (sau "nam có vợ sinh thường … mấy ngày?") | còn sinh mổ thì sao? | "Nhân viên nam có vợ sinh mổ được nghỉ mấy ngày?" | applied | answered / T2 | [408, 408] — *"… 7 ngày làm việc"* |
| a_full.2 (sau chuỗi a lượt 1) | Nhân viên nữ sinh con thì được nghỉ bao lâu? | null | gated | answered / T2 | [408] — *"… 6 tháng … thêm 1 tháng lương"* |

### Đối chứng một lượt + thử dạng câu (để kiểm thiết kế, không phải sửa)

| Id | Câu (hội thoại mới trừ khi ghi khác) | Verdict / tier | Trích dẫn | Ý nghĩa |
|---|---|---|---|---|
| ctl_a_wrong | Nhân viên nữ có vợ sinh con được nghỉ mấy ngày hưởng lương? | abstained / T2 (`composer_no_answer`) | [] | Chính bản viết lại sai, đứng một mình, cũng hỏng (cùng `sha12 = 82d3ef29570b` với lượt a.2) |
| ctl_a_right | Nhân viên nữ sinh con được nghỉ mấy ngày hưởng lương? | answered / T2 | [408] | Câu đúng trả lời đúng |
| f_dropcond | Nhân viên nữ được nghỉ mấy ngày hưởng lương? | answered / T2 | [408] | Đầu ra của D-10 bước 2 ("bỏ điều kiện") trả lời đúng |
| f_doivoi_nu | Số ngày nghỉ hưởng lương khi sinh con đối với nhân viên nữ là bao nhiêu? | answered / T2 | [408] | Dạng "chủ đề + đối với <đối tượng mới>" trả lời đúng |
| f_doivoi_nam | Chế độ nghỉ khi sinh con đối với nhân viên nam là gì? | needs_clarify / T1_clarify | [] | Dạng câu đó không tự đủ khi hỏi chung một văn bản nhiều mục |
| f_nam_sinhcon | Nhân viên nam sinh con được nghỉ bao lâu? | abstained / T2 | [] | Bản viết lại a_rev, đứng một mình, cũng hỏng |
| g_rev_drop.2 (sau "Nhân viên nữ sinh con được nghỉ bao lâu?") | Nhân viên nam được nghỉ bao lâu? | answered / T2 (gated, neo [408] 2/5) | [408] | Bỏ vị ngữ cũ + giữ neo tài liệu → đúng: *"Nhân viên nam có vợ sinh con được nghỉ hưởng nguyên lương … 5 … 7 ngày làm việc."* |
| g_fresh_nam | Nhân viên nam được nghỉ bao lâu? | needs_clarify / T1_clarify | [] | Không có neo thì cùng câu đó phải hỏi lại (408 vs 392) ⇒ ở g_rev_drop chính neo đã giữ chủ đề |

## 4. Nhóm nguyên nhân + đếm

Tổng: 12 chuỗi nhiều lượt (a, a_rep, a_rev, a_cond, a_full, b, c, d, d2, e, e2, g_rev_drop) + 10 câu đối chứng một lượt.

| Nhóm | Lượt hỏng | Tầng gốc (file) | Bằng chứng |
|---|---|---|---|
| **G1 · Đổi đối tượng, bản viết lại gắn vị ngữ / điều kiện của đối tượng cũ vào đối tượng mới** | 3 (a.2, a_rep.2, a_rev.2) | Context/Validation: `kb_rewrite.rewrite_question` (model) → `validate_rewrite` chấp nhận (`applied`) | standalone nguyên văn ở trên; đối chứng ctl_a_wrong / f_nam_sinhcon hỏng y hệt, ctl_a_right / f_dropcond / g_rev_drop đúng |
| **G2 · Câu tính toán (tổng, hiệu) từ số trong bằng chứng** | 2 (d.2 abstained; d2.2 answered nhưng không tính) | Compose / Tool: không gọi công cụ tính (`tool_call` chỉ có `knowledge.search`); composer từ chối hoặc chép lại | ctl_d hỏng y hệt trong hội thoại mới ⇒ **không do mất ngữ cảnh** |
| G3 · Câu mới đủ nghĩa vẫn qua cổng neo R-4 | 0 lượt hỏng (e.2 trả cùng kết quả như hội thoại mới; e2.2 đúng) | `kb_evidence_admit.candidates` → `followup.on_topic` | Ghi chú: refusal đổi tầng (`T1_gate followup_off_topic` thay vì `T2 composer_no_answer`) |
| Đạt | a_cond, a_full, b, c, e2, g_rev_drop (6 chuỗi) | — | — |

## 5. Kết luận giả thuyết

- **H7 — XÁC NHẬN.** Lượt a.2 / a_rep.2: model viết lại thành "Nhân viên nữ có vợ sinh con được nghỉ mấy ngày hưởng lương?", outcome `applied` (log `rewrote follow-up (applied)`, `ai_invocations` có `kb_rewrite` lúc 08:12:46.132, 520/16 token), không có `rewrite rejected` ⇒ `validate_rewrite` chấp nhận. a_rev.2 cho thấy lớp lỗi có cả chiều ngược ("Nhân viên nam sinh con…").
- **H8 — XÁC NHẬN (gián tiếp).** "còn nhân viên nữ thì sao?" có 5 từ (≤ `SWITCH_MAX_WORDS` = 7). Không có log `follow-up resolved by unit switch` (cả `_local_unit_switch` lẫn `_unit_switch`), sau đó có lời gọi model `kb_rewrite` ⇒ đường tất định trả `None` cho slot đối tượng và rơi xuống model. Giá trị `None` không được log riêng; kết luận suy từ hai dấu vết trên.
- **H9 — BÁC BỎ về cơ chế, đúng về hệ quả.** Truy xuất và neo KHÔNG hỏng: lượt a.2 nhận 3 chunk đều của 408 (gồm 5035 "Nhân viên nữ sinh con…", rerank 0.9864, xếp đầu), FAQ 12552 được ghim, `binds` đúng (`anchored to document(s) [408]`), coverage 8/8. Câu bị từ chối ở **composer** (`stop.stage = compose`, `composer_no_answer`, nhóm `composer_declined`); verifier **không chạy** (`stages` kết thúc ở `compose`). Câu hỏi mang tiền đề sai ("nữ có vợ") nên composer (đúng ra) không trả lời.

## 6. Thiết kế cần sửa (D-8..D-12) trước Stage M1

1. **D-10 bước 1 (kiểm đồng xuất hiện trên chunk) sẽ quyết SAI cho a_rev.** Chunk 5034 chứa cả "nhân viên nam" và "sinh con" ("Nhân viên nam có vợ sinh con"), nên bước 1 "giữ điều kiện" ⇒ ra đúng câu đã hỏng (f_nam_sinhcon abstained). Cùng một chunk chứa cả hai không chứng minh được vị ngữ hợp với đối tượng. Đề xuất: bỏ bước 1 hoặc làm chặt lại thành **span liền nhau trong nguồn** (cụm "<đối tượng mới> <điều kiện>" sau `fold` phải xuất hiện nguyên văn). Với a và a_rev, cả hai cụm đều không có ⇒ rơi xuống bước 2. *Chưa thấy* một ca thật cần bước 1 "giữ".
2. **D-10 bước 2 (bỏ điều kiện, giữ chủ đề + tài liệu) có bằng chứng đúng cho cả hai chiều:** f_dropcond (đứng một mình, đúng) và g_rev_drop.2 (trong hội thoại, gated + neo [408], đúng). g_fresh_nam cho thấy phải có neo tài liệu: không neo thì hỏi lại. ⇒ D-9/D-10 phải coi **slot tài liệu (neo) là thứ mang chủ đề**, đúng như D-8 viết.
3. **D-8/D-9 rút slot: "có vợ sinh con" là điều kiện (quan hệ "có vợ") ghép với chủ đề ("sinh con").** Bỏ cả mệnh đề sẽ mất chủ đề trong câu chữ. Chỉ còn neo là chưa đủ khi lượt sau hỏi chung chung: f_doivoi_nam hỏi lại khi không có neo. Hàm rút slot phải tách quan hệ khỏi sự kiện. Nếu không tách được, dạng an toàn đã đo là **"<chủ đề> đối với <đối tượng mới>"** (chuỗi b, f_doivoi_nu đúng). Cách dựng câu D-9 nên lấy dạng này làm mặc định khi đổi đối tượng, thay cho việc thay span tại chỗ.
4. **D-11 / R-17 (con số lượt trước) — gốc lỗi không phải ngữ cảnh.** ctl_d hỏng y hệt khi đứng một mình. d2.2 "answered" mà không có phép tính. Công cụ `tbl_rate_total` không được gọi kể cả khi bằng chứng là bảng (`top_table = true`). Phải tìm gốc ở tầng chọn công cụ tính (`kb_table_planner` / `kb_number_grounding.CALCULATOR_TOOLS`) trước khi thêm `state.figures`; *chưa thấy* gốc cụ thể (T-12 không đọc sâu tầng này). Thêm một kiểm: lượt "answered" cho câu có ý định tính mà trả lời không có kết quả phép tính ⇒ không được im lặng (G0 inv. 4).
5. **D-12 (hỏi lại):** trong 12 chuỗi *chưa thấy* ca nào cần hỏi lại vì đổi slot. Các ca hỏng đều quyết được bằng bỏ vị ngữ cũ + neo. Ngưỡng `ask_back_rate` của R-15 nên lấy 0 trên các chuỗi này làm ca phải KHÔNG hỏi lại.
6. **D-9 gạch 3 ("câu đủ nghĩa ⇒ giữ hành vi `gated` hiện có") — mô tả lại cho đúng:** câu `gated` hôm nay vẫn bị neo R-4 (c.2, a_full.2, g_rev_drop.2 được lợi; e.2 bị chặn ở `followup_off_topic`). Thiết kế phải giữ hành vi này có chủ ý (nó cứu c.2 và g_rev_drop.2), không coi như "không mang slot".
7. **Quan sát (R-13 / T-17):** outcome viết lại không lưu ở `kb_message`; với lượt `answered` chỉ còn trong log. Golden nhiều lượt (T-13) cần outcome theo lượt ⇒ khi ghi `turn_state` (D-8) nên kèm `rewrite_outcome` + nguồn của câu đã giải (unit_switch / slot / model / gated). Cũng nên ghi `standalone_question` cho lượt `gated` được neo: hiện là NULL nên không biết lượt đó hiểu theo chủ đề nào.

## 7. Chưa làm / chưa thấy

- 19 câu role-play HR 08/12: chưa chạy (brief giao ≥ 5 chuỗi; danh sách 19 câu nguyên văn không có trong tay T-12). Việc còn lại của T-12 / T-17.
- Không chọn lựa chọn hỏi lại ở chuỗi b lượt 1 (gõ thẳng lượt 2, như người test 08/12 mô tả).
- Cache viết lại Redis: *chưa thấy* lượt nào `rewrite served from cache` (lịch sử của mỗi hội thoại khác nhau vì câu trả lời đổi chữ, nên khoá khác).
- Dọn dữ liệu: văn bản 408 + 7 FAQ vẫn đang phục vụ, để dùng cho T-13 / T-17; gỡ khi xong (tiêu đề có "[TEST 2817] … sẽ gỡ").

## Rà thiết kế trước khi code (ROOT bước T, 2026-12-08)

1. **Gốc lỗi:** model viết lại mang điều kiện của đối tượng cũ sang đối tượng mới ("nữ **có vợ**") và `validate_rewrite` chấp nhận (H7, H8 xác nhận); chiều ngược lại làm rơi điều kiện. Không phải lỗi truy xuất (H9 bác: neo tìm đúng đoạn, model trả lời từ chối).
2. **Bằng chứng:** chuỗi (a) hỏng 2/2 lần, (a_rev) hỏng; (b), (c), (e) đạt — mục "### Chuỗi" ở trên.
3. **Sửa (một đường):** trạng thái hội thoại có cấu trúc `ConversationState` (D-8) là nguồn duy nhất; thay slot tất định "<chủ đề> đối với <đối tượng mới>" (D-9, gộp `switch_unit_question`); `validate_rewrite` nhận state, lý do mới `rewrite_slot_conflict` (D-10).
4. **D-10 sửa theo T-12:** điều kiện cũ chỉ được giữ khi cụm **liền nhau** "<đối tượng mới> … <điều kiện>" có trong đoạn đã trích; không có ⇒ bỏ điều kiện, giữ tài liệu neo; chỉ hỏi lại khi dữ liệu không quyết được.
5. **Quan sát:** ghi outcome viết lại + slot mỗi lượt vào `kb_message.turn_state` (migration idempotent).
6. **Ngoài phạm vi MR này:** tính toán từ số lượt trước (chuỗi d) — gốc ở chọn công cụ tính, không phải ngữ cảnh ⇒ issue riêng, không vá trong rewrite.
7. **Test:** chuỗi #2817 synthetic đỏ khi gỡ bản sửa; 15 ca viết lại đúng của !1187 phải KHÔNG hỏi lại; golden 34 chuỗi so baseline ↔ mới.
