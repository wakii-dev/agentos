# kb-alpha-release — Stage 1 agent R (follow-up answer quality) — DONE

> Nhánh `feat/khoipd-kb-policy-chatbot` · **KHÔNG commit** (file để unstaged) · 2026-10-13
> Nguồn số liệu: `data/knowledge-base/golden/runs/20261012-dialog-mt150c` vs `tmp/base-mt150`,
> đo lại trên slice bị ảnh hưởng ở `tmp/followup-after`.
> Đọc trước: `kb-alpha-release.md`, `-dialog-quality-stage-2-C-done.md` (cổng FAQ Jaccard), `-stage-4-H-done.md`.

---

## 0. Kết quả một dòng

Cổng FAQ **KHÔNG bị nới** (ba hằng số + mọi hàm gate byte-identical, chứng minh ở §6).
Sửa ở **tầng khác**: cách diễn đạt câu hỏi đưa vào cổng. 6/6 lượt nối tiếp bị tụt đã về **1.00**,
4 lượt mà rewrite đang thắng **giữ nguyên**, slice recall **9.57** so với baseline 6.00 và post-fix 4.57.

| | baseline (chưa rewrite) | post-fix mt150c | **sau fix này** |
|---|---|---|---|
| key-fact recall trên 13 lượt judgeable của slice | 6.00 | 4.57 | **9.57** |
| so với mt150c trên slice | — | — | **gained 8 · lost 0** |
| so với baseline trên slice | — | — | **gained 4 · lost 0** |

---

## 1. Nhóm + số đếm (§13.3 bước 2 — gom ALL rồi nhóm theo nguyên nhân)

`scores.json` keyed `(conversation_id, turn_index)`, chỉ lượt có `key_facts`: **lost 8 · gained 6**
(`tmp/followup/diff_runs.py`). Phân nhóm:

| Nhóm | n | Lượt | Hiện tượng |
|---|---|---|---|
| **a** follow-up T1→T2 | **4** | `000434#1` `000537#1` `000132#1` `000126#1` | T1_faq/answered/1.00 → T2 abstained/answered-sai 0.00 |
| **b** chọn SAI FAQ | **2** | `000088#1` `000223#1` | T1_faq 1.00 → T1_faq **0.50** (FAQ của lượt TRƯỚC) |
| **c** guard busy (infra) | **2** | `000331#0` `000666#0` | `G_input` "Em đang bận xíu" — bỏ qua theo đề bài |
| "gained 6" | 6 | — | **cả 6 đều `verdict=error` ở baseline** ⇒ không phải lợi ích thật của rewrite |

> Đề bài ghi "5 follow-ups"; đo thực tế là **4 + 2 + 2 = 8** (hai lượt nhóm b cũng là follow-up, nhưng
> hỏng theo cơ chế khác nên tách nhóm).

**Phát hiện quyết định:** baseline `tmp/base-mt150` có **0/398 lượt** được rewrite, mt150c có
**232/496** (`rewrite` là field có trong CẢ HAI schema `results.jsonl` ⇒ không phải do scorer thiếu cột).
Tức nhóm a+b không phải do cổng FAQ đổi, mà do **stage rewrite bắt đầu chạy**.

---

## 2. Root cause theo tầng (đo trong pod api, model + `_FAQ_SQL` + `knowledge_search` THẬT)

`tmp/followup/probe1.py` replay **rewrite thật mà model đã sinh ra trong run mt150c** (lấy từ
`results.jsonl`, không gọi lại LLM) qua embedder thật + cổng thật. Trích kết quả:

| Lượt | RAW (chữ của người hỏi) | STANDALONE (rewrite) |
|---|---|---|
| `000434#1` | **SERVED 2485** sim .943 jac .857 ✓fact | **margin 0.004 ⇒ chặn**; #0 = 2499 (FAQ lượt trước) |
| `000537#1` | **SERVED 2742** sim .887 jac .500 ✓fact | **margin 0.016 ⇒ chặn**; #0 = 2740 (máy tính xách tay) |
| `000132#1` | **SERVED 2747** sim .952 jac .500 ✓fact | **margin 0.005 ⇒ chặn** |
| `000126#1` | **SERVED 2565** sim .955 jac .667 ✓fact | **margin 0.006 ⇒ chặn** |
| `000088#1` | **SERVED 2535** sim .935 jac .667 ✓fact | **SERVED 2534 SAI** sim .940 |
| `000223#1` | **SERVED 2535** sim .913 jac .667 ✓fact | **SERVED 2534 SAI** sim .939 |

**Gốc (file:line).** `kb_answer_stages.py:131-139` (`rewrite_phase`) **ghi đè** `turn.search_question`
bằng rewrite, và `t1_faq` (cùng file) chỉ bao giờ nhìn `turn.search_question` ⇒ chữ gốc của người hỏi
bị **mất hẳn** với mọi stage sau. `kb_rewrite.py::validate_rewrite:~300` chỉ bác **số** và **alias BU**
bịa ra, nên một rewrite **nhập thêm tiền đề của lượt trước** là hợp lệ.

**Vì sao lần trước không bắt được:** golden multiturn nối các FAQ **không liên quan** bằng lời dẫn
anaphoric ("Vậy còn … thì sao?"); lời dẫn là **trang trí**, chủ đề nằm trong chính câu nối tiếp. Prompt
rewrite ("Resolve references ONLY from the conversation") lại bảo model đi lấy tiền đề — đúng chỉ dẫn,
sai việc. Đó là chỗ §0 invariant 2: độ tin cậy không đến từ "prompt đúng hơn".

**Đã thử và LOẠI (ghi lại để khỏi thử lại):** luật từ vựng bác rewrite "thêm quá nhiều từ từ history".
`000132#1` chỉ thêm ~3 từ nội dung mà vẫn hỏng (nó làm câu **kém phân biệt hơn**, margin 0.031→0.005)
⇒ **không có đặc trưng từ vựng nào tách được tốt/xấu**. Kết luận: thứ duy nhất phân biệt đáng tin là
**chính kết quả của cổng deterministic** ⇒ thử cả hai cách diễn đạt, để cổng quyết.

---

## 3. Fix (một lần, một tầng, không hằng số mới)

**Nguyên lý:** *rewrite là GIẢ THUYẾT của model, không phải sự thật; nó là một cách diễn đạt THÊM, không
phải cách diễn đạt THAY THẾ. Chữ của người hỏi đi trước, cổng deterministic quyết.*

| File | Thay đổi | LOC / budget |
|---|---|---|
| `services/runtime/ai/kb_answer_router.py` | **+`find_faq_for_turn`** — thử lần lượt các cách diễn đạt, cái ĐẦU TIÊN qua cổng `find_faq` (nguyên vẹn) thì thắng; `+FaqHit.matched_question` | **500** / 500 |
| `services/runtime/ai/kb_answer_stages.py` | `t1_faq` gọi cửa mới với `((normalize_query(clean_question), None), (search_question, query_vector))`, dedupe theo `fold` | **466** / 500 |
| `services/tests/test_kb_intent_routing.py` | +21 test (fixture = 6 lượt thật + hàng FAQ **đo trong pod**) | **719** / 800 |
| `docs/techdebt/TECHDEBT.md` | TD-0329/TD-0330 cập nhật root cause đã đo; +TD-0341, +TD-0342 | — |

Chi tiết quan trọng:

* **Cổng không đổi**: `find_faq_for_turn` **gọi lại `find_faq`**, không copy luật. Không có ngưỡng mới.
* **Không tốn thêm gì khi không có rewrite**: hai cách diễn đạt `fold()` về cùng một câu ⇒ dedupe ⇒ **đúng
  một** query với **vector sẵn có của caller** (test `..._runs_exactly_one_query` ghim cả hai điều này).
* Chỉ lượt ĐÃ rewrite trả thêm **1 embedding local** (sentence-transformers in-process, không phải ollama).
* `matched_question` ghi lại cách diễn đạt nào thắng → log `"T1 answered from the employee's own wording"`.

---

## 4. Đo lại (STEP 3) — slice bị ảnh hưởng, qua ingress, concurrency 1

```bash
./scripts/deploy-fast.sh api worker                 # 119s, pod verified: find_faq_for_turn có mặt
.venv/bin/python -m services.runtime.ai.eval.kb_golden_run \
  --golden tmp/followup/golden.affected.jsonl --out tmp/followup-after \
  --concurrency 1 --max-cost-usd 2.0                # 13 hội thoại / 40 lượt / 270s
.venv/bin/python -m services.runtime.ai.eval.kb_golden_score \
  --golden tmp/followup/golden.affected.jsonl --run tmp/followup-after --no-similarity
```

| lượt | baseline (chưa rewrite) | post-fix mt150c | **sau fix này** |
|---|---|---|---|
| **a** `000434#1` | T1_faq/answered/**1.00** | T2/abstained/0.00 | **T1_faq/answered/1.00** |
| **a** `000537#1` | T1_faq/answered/**1.00** | T2/abstained/0.00 | **T1_faq/answered/1.00** |
| **a** `000132#1` | T1_faq/answered/**1.00** | T2/abstained/0.00 | **T1_faq/answered/1.00** |
| **a** `000126#1` | T1_faq/answered/**1.00** | T2/answered/0.00 | **T1_faq/answered/1.00** |
| **b** `000088#1` | T1_faq/answered/**1.00** | T1_faq/answered/0.50 | **T1_faq/answered/1.00** |
| **b** `000223#1` | T1_faq/answered/**1.00** | T1_faq/answered/0.50 | **T1_faq/answered/1.00** |
| gain `000350#1` | -/error/0.00 | T1_faq/answered/0.57 | T1_faq/answered/**0.57** (giữ) |
| gain `000404#1` | -/error/0.00 | T1_faq/answered/1.00 | T1_faq/answered/**1.00** (giữ) |
| gain `000429#1` | -/error/0.00 | T1_faq/answered/1.00 | T1_faq/answered/**1.00** (giữ) |
| gain `000608#1` | -/error/0.00 | T1_faq/answered/1.00 | T1_faq/answered/**1.00** (giữ) |
| h2h `000070#1` | T1_faq/answered/0.00 | T2/answered/0.00 | T1_faq/answered/0.00 |
| h2h `000718#1` | T1_faq/answered/0.00 | T2/abstained/0.00 | T1_faq/answered/0.00 |
| h2h `000623#1` | T1_faq/answered/0.00 | T1_faq/answered/0.00 | T1_faq/answered/0.00 |

`gained=8 lost=0` so với mt150c; `gained=4 lost=0` so với baseline. **Dialog gate của slice: `pass: true`,
`failures: []`** (khớp kỳ vọng §8 của stage-4-H sau backfill salutation).

**Ba lượt "h2h" nói rõ chi phí:** đây là 2 lượt mà sweep §5 đánh dấu `raw_only_wrong` + 1 lượt
`both_diff`. Chúng **đã sai ở CẢ baseline VÀ mt150c (recall 0.00)** — câu golden bị cắt cụt
("Còn đăng ký giảm trừ gia cảnh cho thì có khác không?") và key fact thuộc FAQ khác. Fix đưa chúng về
đúng hành vi baseline, **không tạo mất mát mới**.

---

## 5. Sweep an toàn trên TOÀN BỘ 232 lượt có rewrite (`tmp/followup/probe3.py`)

Chạy cả hai cách diễn đạt qua cổng nguyên vẹn, phán xử bằng `key_facts` của chính golden:

| bucket | n | nghĩa |
|---|---|---|
| `same` | **153** | thứ tự không đổi gì |
| `std_only` | **41** | raw bị chặn ⇒ **fallback sang rewrite** ⇒ giữ nguyên lợi ích |
| `raw_only` | **28** | raw trả lời được chỗ rewrite bị chặn ⇒ **+28 câu trả lời T1** |
| `both_diff` | **10** | cả hai served, FAQ khác nhau ⇒ thứ tự quyết định |

Phán xử (58/232 lượt có `key_facts`): `raw_only` **right 8 / wrong 2** (2 wrong = đã sai từ baseline, §4);
`both_diff` **raw right 2 · std right 0 · both right 2 · không phán được 6**.
⇒ employee-first **thắng 12–2**, đối đầu trực tiếp **2–0**, **0 lượt** mà rewrite đúng và raw sai.

---

## 6. Chứng minh cổng T1 KHÔNG đổi (hai lớp độc lập)

**(a) Nguồn — diff với đúng file trước khi sửa** (lấy từ image đã deploy, md5 `d332722f…`):
thay đổi duy nhất là `+replace` import, `+matched_question`, `+find_faq_for_turn`, `+__all__`.
`find_faq`, `faq_hit_is_unambiguous`, `faq_overlap`, `_content_words`, `_answer_text`, `_FAQ_SQL`,
`TAU_FAQ`, `FAQ_MARGIN`, `FAQ_MIN_OVERLAP` **không bị chạm một ký tự**. Pod verified:
`gate constants: 0.88 0.35 0.02`.

**(b) Số đo — self-recall + paraphrase trên TẤT CẢ FAQ servable, qua CẢ HAI cửa** (`tmp/followup/gate_proof.py`):

| cửa | self total | hit | blocked | wrong | para total | hit | blocked | wrong |
|---|---|---|---|---|---|---|---|---|
| **A** `find_faq` (cửa cũ) | 2356 | 2214 (**94.0 %**) | 131 | **11** | 606 | 275 (**45.4 %**) | 286 | **45** |
| **B** `find_faq_for_turn` (cửa mới, 1 formulation) | 2356 | 2214 (**94.0 %**) | 131 | **11** | 606 | 275 (**45.4 %**) | 286 | **45** |
| **A vs B lệch nhau** | | | | **0** | | | | **0** |

So với bảng của agent C (§3 stage-2-C): self 2212/129/**11** trên **2352** FAQ, para 275/286/**45**.
Nhánh paraphrase **giống từng ô**; nhánh self lệch đúng **+2 hit / +2 blocked** vì corpus đã **+4 row**
servable (795+1561=**2356** vs 791+1561=2352 — hệ quả backfill salutation của stage-4-H, không phải cổng).
Tỉ lệ **94.0 %** và `wrong = 11` không đổi.

---

## 7. Test

```bash
export AGENTOPS_TEST_PG_URL=postgresql://agentops:agentops@127.0.0.1:5433/agentops
.venv/bin/python -m pytest services/tests/test_kb_intent_routing.py -q          # 75 passed (was 54)
.venv/bin/python -m pytest services/tests -k 'rewrite or retrieval or hybrid or search or kb_answer
  or router or evidence or faq' -q                                              # 585 passed, 6 skipped, 3 failed
```

**3 red là CÓ SẴN** — chứng minh trên worktree sạch tại HEAD (`git worktree add --detach /tmp/wt-base HEAD`):
`test_diagnosis_goals_api.py::test_evidence_endpoint`,
`test_recording_fetch.py::test_resolve_raises_when_evidence_has_no_download`,
`test_recording_fetch.py::test_resolve_reads_downloads_from_evidence_not_toplevel` đều đỏ ở HEAD
(HEAD còn đỏ nhiều hơn: 7). ⇒ **nhánh không thêm failure mới**. Worktree đã xoá.

### 7.1 Đỏ-khi-gỡ (gỡ thật rồi phục hồi, md5 khớp)

| # | Gỡ gì | Kết quả |
|---|---|---|
| 1 | đảo thứ tự (rewrite thử trước) | **5 failed**, 70 passed |
| 2 | chỉ một formulation (hành vi hôm nay) | **7 failed**, 68 passed |
| — | phục hồi (`md5sum -c` OK) | **75 passed** |

Hai biến thể tách đúng hai nửa của luật: **thứ tự** và **tính nhiều-cách-diễn-đạt**.

### 7.2 Hai bug trong chính test của tôi, đã sửa (không phải sửa test cho xanh)

1. `_faq_row` ban đầu cho mọi hàng cùng `answer="…"` ⇒ cổng **bỏ qua** check margin (luật "runner-up nói
   cùng một điều") ⇒ nửa luật không được test. Nay mỗi FAQ có answer riêng.
2. Hai test thiếu fixture `text_as_vector` ⇒ `_FaqConn` không trả hàng nào ⇒ assertion "bị chặn" **xanh
   vì lý do sai**. Nay fixture dùng chung; `test_every_formulation_faces_the_same_unchanged_gate` thật sự
   chạy qua cổng.

---

## 8. TD-0329 / TD-0330 — đã ĐO, KHÔNG ship (có lý do)

Cả hai nằm trong "Plus" của đề bài, không thuộc 8 lượt tụt. Đã đo đến root cause và ghi vào ledger:

* **TD-0329** (`log nghỉ phép ở đâu em ?`): FAQ leg #0 id=11 **0.859**, #1 id=**2558** **0.851** (cả hai <
  `TAU_FAQ` ⇒ T1 **đúng** khi không bắn), nhưng **đoạn nguồn của FAQ 2558 không tới được bằng retrieval**:
  chunk **1531** (chứa đúng link) **không có trong top-20**. Khoảng trống generic: *FAQ near-miss biết
  chính xác đoạn nào trả lời, hệ thống bỏ hẳn thông tin đó.* Fix đúng tầng: khi T2 **abstain**, retry
  retrieval bằng **câu hỏi canonical của FAQ near-miss** (chunk Q&A chứa nguyên văn câu hỏi đó ⇒ self-recall
  đưa nó lên ~#1), composer+verifier vẫn gác. **Không làm ở stage này:** chỗ đặt là orchestrator
  `kb_answer.py` (**ngoài FILES TO WRITE của R**, agent S đang giữ) và cần **full golden** để đo ảnh hưởng
  tới scope-resolution + evidence gate.
* **TD-0330** (ngày trả lương): **giả thuyết "lớp diện đối tượng" trong ledger là SAI.** Đoạn ĐÚNG
  (chunk 1578, "chi trả lương vào ngày 15 hàng tháng") là **vector-rank #1** nhưng **không khớp FTS** ⇒
  RRF 1/(60+1) = **0.0164** ⇒ **#7**, ngoài `RETRIEVAL_TOP_N = 5`. Các đoạn "thôi việc" khớp **cả hai** leg
  ở rank trung bình ⇒ #1/#2. Đây là **rank-dilution của RRF**, generic. (T1 vẫn đúng: FAQ "sinh thường"
  bị chặn jac 0.300 — TD-0323 hoạt động.) Fix đề xuất: `hybrid._fuse` **đảm bảo rank-1 của mỗi leg có mặt
  trong top_n** (thêm ≤2 ứng viên, không đảo thứ tự hiện có). **Không ship ở stage này:** đổi thứ hạng của
  MỌI lượt T2 ⇒ phải đo full golden, ngoài ngân sách đo của stage (đề bài chỉ cho đo slice).

Nợ mới: **TD-0341** (P2 — rewrite vẫn over-specify ở T2 khi cả hai cách diễn đạt bị chặn; fix = đưa
multi-formulation xuống `retrieve()` + fuse, cần full golden) · **TD-0342** (P3 — FE vẫn hiện
"Mình hiểu câu hỏi là: <rewrite>" dù chữ gốc mới là thứ trả lời; `matched_question` đã có sẵn dữ liệu).

---

## 9. Gate §6 / §9 + lưu ý cho orchestrator

```
ruff check <3 file đã đổi>                → All checks passed
LOC vs §6.2                               → router 500/500 · stages 466/500 · test 719/800
scripts/secret-scan.sh --staged           → (chạy ở stage commit; index để trống theo yêu cầu)
```

1. **FILES TO WRITE — lệch 0.** Chỉ `kb_answer_router.py` (không chạm hằng số cổng),
   `kb_answer_stages.py`, test, TECHDEBT.md. **Không** chạm `kb_persona.py`, `kb_answer.py`, `guard/*`,
   `eval/*`, `ui-v2/*`, `hybrid.py`, `search_tool.py`, `kb_rewrite*.py`.
   `t1_faq` nằm ngoài "retrieve() only": sửa **4 dòng** ở call-site + docstring — nêu rõ ở đây để
   orchestrator duyệt; `retrieve()` **không** đổi (các fix cần nó đã chuyển thành TD-0341).
2. ⚠️ **Sự cố tôi gây ra và đã khắc phục:** tôi chạy `git checkout -- services/runtime/ai/kb_answer_router.py`
   để bỏ bản nháp của mình, việc này **xoá luôn phần chưa commit của agent C** (nhánh có 84 file chưa
   commit). Đã phục hồi **byte-identical** từ image đang chạy trong pod
   (`kubectl exec … cat /app/…` → md5 `d332722fb0de2ca2c33c913eccc2e87f`, 459 LOC, ruff sạch,
   `git diff --stat` lại cho 151+/15-). Rút ra: **trên nhánh này không dùng `git checkout --`/`restore`**;
   muốn bỏ nháp thì backup ra `/tmp` trước (tôi đã dùng cách đó cho bước đỏ-khi-gỡ).
3. Golden đầy đủ (không chỉ slice) vẫn là cổng trước merge — khi chạy, lưu ý `AGENTOPS_QUOTA_ENABLED`
   không cần tắt: slice 40 lượt chạy sạch, **không gặp 429**.
4. Script đo (trong `tmp/`, gitignored): `probe1.py` (reproduce raw vs standalone), `probe2.py`
   (TD-0329/0330 chunk-level), `probe3.py` (sweep 232 lượt), `gate_proof.py` (cổng A vs B),
   `diff_runs.py` / `compare3.py` (bảng before/after).
5. ⚠️ **Index đang CHIA SẺ giữa các agent stage-1 — orchestrator đọc trước khi commit.** Khi tôi xong,
   `git diff --cached` có **20 file** (bộ của agent S: `kb_persona*.py`, `kb_golden_report*.py`,
   `test_kb_closing_turn.py`, `ui-v2/e2e/*`, runbook, …). `git add` của S **cũng chụp luôn**
   `services/tests/test_kb_intent_routing.py` của tôi (index == worktree, 7/7 tham chiếu
   `find_faq_for_turn` — **không mất gì**), và `docs/techdebt/TECHDEBT.md` bị staged ở bản **CŨ**
   (thiếu TD-0341/0342, phần của tôi còn unstaged — 8 dòng). Hai file nguồn của tôi
   (`kb_answer_router.py`, `kb_answer_stages.py`) **chưa staged**. Tôi **KHÔNG reset index** để không phá
   lượt chạy gate `--staged` của S ⇒ orchestrator hãy `git add` có chủ đích ở stage commit.
6. Code đã đo chính là code đang ship: md5 worktree == md5 trong pod
   (`kb_answer_router.py` `80a6cd53…`, `kb_answer_stages.py` `defecdf3…`) ⇒ mọi số ở §4/§6b sinh ra từ
   đúng bản này. Test cuối trên bản này: `test_kb_intent_routing + test_kb_answer_cascade +
   test_kb_golden_synth` = **125 passed**.
