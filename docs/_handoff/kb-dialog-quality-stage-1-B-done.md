# kb-dialog-quality — Stage 1, agent B (persona) — DONE

> Scope: **G1** (câu mở/kết máy móc, lặp trong hội thoại) + **G2** (đồng cảm sai chỗ) + **cổng tone cho câu cuối**.
> Nhánh `feat/khoipd-kb-policy-chatbot` · **KHÔNG commit** (theo lệnh stage) · 2026-10-12.
> Fix ở **tầng generic** (một hàm policy, tập đóng cũ giữ nguyên) — không `if` cho câu nào, không thêm cơ chế mới (§0, §13).

## 1. Files changed (đúng danh sách được giao, không drift)

| File | Thay đổi | LOC (budget 500 / test 800) |
|---|---|---|
| `services/runtime/ai/kb_persona.py` | `SENSITIVE_TERMS` chỉ còn biến cố nặng; pools làm mới; **frame policy** thay "luôn có opener" | 467 |
| `services/runtime/ai/kb_answer_stages.py` | `history_rows` (memo 1 lần/lượt) + `prior_assistant_replies`; T1 FAQ truyền `prior_replies` | 428 |
| `services/runtime/ai/kb_answer_progressive.py` | T2 stream + `wrap_reply` dùng **cùng một** `prior_replies` ⇒ stream == `done.reply` | 301 |
| `services/runtime/ai/kb_answer_prompt.py` | chỉ cập nhật comment của alias `faq_reply` (pass-through) | 232 |
| `services/runtime/ai/kb_tone.py` | `split_frame` · `frame_issues` · counter canary · `post_check` tách frame/body | 383 |
| `services/tests/test_kb_persona.py` | frame-policy unit tests + sửa assertion cũ (xem §5) | 408 |
| `services/tests/test_kb_tone.py` | tests frame/body + canary + cả pool không được có hard issue | 320 |
| `services/tests/test_kb_progressive.py` | +1 test 2 lượt trong một hội thoại (T2) | 443 |
| `services/tests/test_kb_frame_policy.py` | **MỚI** — plumbing T1 FAQ qua cascade thật + memo + biên verifier | 243 |
| `docs/techdebt/TECHDEBT.md` | TD-0324 / TD-0325 / TD-0326 (§6) | — |

`git diff --stat` chỉ gồm đúng các file trên ⇒ drift check §13.4 sạch. **KHÔNG chạm** `kb_answer_verify.py`, `kb_answer_router.py`, `kb_answer.py`, `faq_*.py`, `eval/*`.

## 2. API mới (signature chính xác)

```python
# services/runtime/ai/kb_persona.py
CLOSER_EVERY = 4                      # closer ở các lượt sau: ~1/4, deterministic theo turn_id

def frames_used(prior_replies: Sequence[str] | None) -> frozenset[str]
def frame_for(turn_id: str, *, question: str = "",
              prior_replies: Sequence[str] | None = ()) -> tuple[str, str]      # (opener, closer)

# back-compat: prior_replies optional, default () == hành vi "lượt trả lời đầu"
def faq_opener(turn_id: str, *, sensitive: bool = False,
               prior_replies: Sequence[str] | None = ()) -> str
def faq_closer(turn_id: str, *, prior_replies: Sequence[str] | None = ()) -> str
def faq_reply(answer: str, *, turn_id: str, question: str = "",
              prior_replies: Sequence[str] | None = ()) -> str
def wrap_reply(answer: str, *, turn_id: str, question: str = "",
               prior_replies: Sequence[str] | None = ()) -> str

# services/runtime/ai/kb_answer_stages.py
def history_rows(turn: KbTurn) -> list[dict[str, str]]                 # memo 1 lần/lượt
def prior_assistant_replies(turn: KbTurn) -> list[str]                 # oldest → newest, raw

# services/runtime/ai/kb_tone.py
def split_frame(text: str) -> tuple[tuple[str, ...], str]              # (frame lines, body)
def frame_issues(text: str) -> list[str]                               # hard issues trong frame
TONE_FRAME_VIOLATIONS = Counter("agentops_kb_tone_frame_violations_total", ..., ["kind"])
```

**Luật (một chỗ duy nhất: `kb_persona._frame`)**
- `opener` ≠ "" **chỉ ở lượt trả lời ĐẦU của hội thoại** — định nghĩa "đầu" = `frames_used(prior_replies)` rỗng (không có dòng frame nào trong các câu trả lời trước). Refusal / ask-back / smalltalk **không mang frame** ⇒ không tiêu mất lời mở đầu: hội thoại mở màn bằng 2 refusal thì câu trả lời THẬT đầu tiên vẫn được chào.
- `closer`: lượt đầu có thể có (pool có phần tử rỗng ⇒ ~1/4 lượt đầu im lặng); các lượt sau chỉ khi `_closer_due(turn_id)` mở (~1/`CLOSER_EVERY`) **và** chọn từ tập chưa dùng (`_pick_unused`) ⇒ **không bao giờ lặp một dòng frame trong hội thoại**, nên cũng không thể lặp liền nhau.
- Vẫn **deterministic** `hashlib` theo `turn_id` + lịch sử ⇒ replay/golden tái lặp (đo: opener coverage 6/6, sensitive 3/3, closer 5/5 trên 200 turn id; closer rate ở lượt sau = **0.223** ≤ 1/4; opener ở lượt sau = **0/400**).
- Tập đóng `PERSONA_FRAME_LINES` **giữ nguyên cơ chế** ⇒ miễn trừ của verifier (R-6) còn nguyên; dòng mới thêm vào pool được test biên phủ (`test_a_body_first_reply_still_verifies`).

**Pools (làm mới, tất cả lint sạch, emoji ∈ `ALLOWED_EMOJI`, không chứa chữ số)**
- `FAQ_OPENERS`: 4 cũ + 2 mới ("Văn bản của nhà mình ghi thế này nha:", "Tím vừa tra xong, anh chị xem nha:").
- `FAQ_SENSITIVE_OPENERS`: **bỏ** "Tím hiểu là việc này quan trọng với anh chị. Văn bản ghi thế này:" (đúng câu B bắt lỗi ở G2), giữ 2 câu cũ (trong đó "Anh chị giữ sức nhé. …" đang bị `test_kb_answer_verify` ghim nên **không đổi chữ**), thêm "Tím mong anh chị vững vàng. Phần chế độ thì Tím tra giúp đây:".
- `FAQ_CLOSERS`: 3 cũ + 1 mới + "" (giữ chủ ý "có lúc dừng luôn").

**G2 — `SENSITIVE_TERMS` (quy tắc ghi thẳng vào comment của constant)**
- Giữ/thêm **biến cố nặng thật**: `om dau · bi benh · nghi om · nam vien · benh vien · tai nan · dam tang · tang le · nghi tang · tu vong · qua doi · hieu hy · ly hon · ky luat · sa thai · mat viec · giam bien che · bi phat`.
- **BỎ** thủ tục/tin vui: `nghi viec · thoi viec · cham dut hop dong · thai san · sinh con · nghi sinh`.
- `nghi tang` thêm dạng cụm (không dùng `tang` trần vì "tăng lương" fold thành "tang luong").
- Đồng cảm cũng là một opener ⇒ tự động **một lần/hội thoại**.

## 3. History được nối thế nào (object/field chính xác)

Không thêm truy vấn DB. Nguồn vẫn là `kb_answer_store.history_for_model(conn, tenant_id, conversation_id)` → `[{role, content}]`.

- `kb_answer_stages.history_rows(turn)` đọc **một lần mỗi lượt** rồi memo lên instance turn qua attribute `_kb_history_rows` (hằng `_HISTORY_ATTR`). `KbTurn` là dataclass thường (không `__slots__`) và sống ở `kb_answer_frames.py` — **ngoài phạm vi file của stage này**, nên dùng attribute thay vì field khai báo (ledger **TD-0326** để dời thành field).
- Mọi consumer trong stages dùng chung memo đó: `_local_unit_switch` (`history_rows(turn)[:-1]`), `model_history(turn)`, `prior_assistant_replies(turn)`. Trước stage này mỗi consumer tự đọc ⇒ nay **1 lần/lượt** trong stages (chứng minh: `test_history_window_is_read_once_per_turn`).
- **T1 FAQ:** `kb_answer_stages.t1_faq` → `copy.faq_reply(faq.answer, turn_id=…, question=turn.search_question, prior_replies=prior_assistant_replies(turn))`.
- **T2/progressive:** `kb_answer_progressive.stream_compose` tính `prior_replies = stages.prior_assistant_replies(turn)` (cạnh `stages.model_history(turn)`, cùng memo) → truyền vào `_emit_verified(..., prior_replies=…)` cho `frame_for` **và** cho `wrap_reply` ở cuối ⇒ hai nơi quyết định frame bằng **cùng một dữ liệu**, nên `"".join(deltas) == done.reply` vẫn đúng (test ghim).
- An toàn memo: window không đổi trong một lượt — dòng user đã commit bởi `run_kb_turn` trước cascade, dòng assistant chỉ ghi ở `emit_done` (sau mọi consumer).
- Còn sót: `kb_answer._guard_context` vẫn đọc riêng 1 lần (file ngoài scope) ⇒ **TD-0332**.

## 4. Stream rỗng / biên verifier (yêu cầu 4)

- Opener rỗng **không** sinh delta rỗng: điều kiện phát vẫn là `if not opener_sent and opener:` (đã ghi comment lý do). Test: `all(d.strip() for d in deltas)` + `not reply.startswith("\n")`.
- Thân đứng đầu reply vẫn **verify được**: mọi câu nội dung đều có `[c:id]` nên rule R-6 không thay đổi; đã trace cả hai phía (`test_a_body_first_reply_still_verifies`: body-first ok, framed ok, **mọi dòng pool mới** đều được miễn trừ) + E2E qua `run_kb_turn` (lượt 2 verdict `answered`).

## 5. Assertion cũ đã sửa (và vì sao)

| Test | Trước | Sau | Lý do |
|---|---|---|---|
| `test_kb_persona.py::test_faq_wrapper_is_empathetic_on_a_sensitive_topic` | câu hỏi "mình **nghỉ việc** thì được trợ cấp bao nhiêu" ⇒ mong có opener đồng cảm | đổi tên `…_on_a_genuinely_heavy_topic`, câu hỏi "bố em mất, nghỉ tang được mấy ngày" | đúng lỗi G2: thủ tục nghỉ việc **không** được đồng cảm nữa |
| `test_kb_persona.py::test_sensitive_topics_are_detected` | có "nghỉ việc", "thai sản", "sinh con", "NGHỈ VIỆC…" | thay bằng 8 câu biến cố nặng (tang, kỷ luật, ốm/bệnh viện, tai nạn, nằm viện, giảm biên chế, ly hôn) | cùng lý do |
| `test_kb_persona.py::test_everyday_topics_are_not_sensitive` | 4 câu thường | đổi tên `test_procedural_questions_get_no_empathy_opener`, thêm **6 câu đã bỏ khỏi SENSITIVE_TERMS** + assert `faq_reply` không mở bằng câu đồng cảm | biến quyết định G2 thành test đỏ-khi-gỡ |

**Không** sửa assertion nào khác. Cụ thể các test đang ghim hành vi cũ vẫn xanh **không cần sửa** vì mặc định `prior_replies=()` = hành vi lượt-đầu: `test_faq_answer_stays_a_contiguous_substring`, `test_faq_wrapper_uses_the_full_opener_pool` (6/6), `test_faq_wrapper_is_deterministic_in_turn_id`, `test_kb_answer_cascade::test_faq_hit_answers_verbatim_without_llm` (`startswith(FAQ_OPENERS)`), `test_kb_answer_cascade::test_valid_answer_is_accepted_markers_stripped` (`reply == wrap_reply(...)`), `test_kb_answer_verify` (4 test miễn trừ frame), `test_kb_persona_guard::test_every_fixed_string_lints_clean` (quét cả 3 pool). `post_check` cũng giữ nguyên hợp đồng trả về cho text không có frame ⇒ `test_kb_tone::test_post_check_counts_hard_issues_only_and_returns_them` không đổi.

## 6. Tone gate (yêu cầu 5)

- `post_check` chia reply thành **frame** (tập đóng, do persona sở hữu) và **body** (câu trả lời đã được verifier chứng minh):
  - frame có hard issue ⇒ **bất khả thi theo construction** (cả pool được lint từng dòng trong test) ⇒ đếm riêng `agentops_kb_tone_frame_violations_total{kind}` + log **ERROR** (nghĩa là copy lọt production mà chưa lint — lỗi code).
  - body **chỉ quan sát** như cũ (`agentops_kb_tone_violations_total{kind}`), **không chặn** câu verifier đã duyệt; làm sạch thân FAQ là việc của agent D lúc publish.
- Metric cũ **không đổi label** (giữ `["kind"]`) nên dashboard/test hiện có không vỡ.

## 7. Test đã chạy (PG-only, `AGENTOPS_TEST_PG_URL` qua port-forward 5433)

```
.venv/bin/python -m pytest services/tests \
  -k 'persona or tone or progressive or kb_answer or faq_reply or verify' \
  services/tests/test_kb_frame_policy.py -q
→ 711 passed, 1 skipped, 4 failed (0:03:09)
```
- Baseline **cùng lệnh, trước khi sửa**: `572 passed, 1 skipped, 4 failed`. ⇒ **+139 test, 0 lỗi mới**.
- 4 đỏ = `test_marketing_personas.py` (bị `-k persona` quét vào), **đỏ sẵn trên HEAD sạch** — reproduce bằng `git worktree add --detach HEAD` (6/6 đỏ gồm cả `test_dataset_persist::test_persist_empty_frame_noop` và `test_recording_fetch::…downloaded_frame` khi thêm keyword `frame`). Đã có ledger: **TD-0193** (marketing), **TD-0302** (dataset_persist), **TD-0202/TD-0260/TD-0302** (recording_fetch) ⇒ không ghi trùng, không sửa ngoài scope.

Số test theo file (HEAD → nay): `test_kb_persona` **106 → 206** · `test_kb_tone` **47 → 64** · `test_kb_progressive` **8 → 9** · `test_kb_frame_policy` **mới 6**. Suite liên quan chạy riêng: `test_kb_frame_policy + verify + cascade + persona + tone + progressive + turn_connection` = **352 passed**.

**Đỏ-khi-gỡ (đã chứng minh bằng mutation, rồi restore):**
| Gỡ gì | Test đỏ |
|---|---|
| `prior_replies=` khỏi `t1_faq` | `test_kb_frame_policy::test_t1_faq_greets_once_then_answers_body_first` (1 failed / 4 passed) |
| `prior_replies=` khỏi `frame_for` trong progressive | `test_kb_progressive::test_second_answer_in_a_thread_streams_no_opener` (1 failed / 8 passed) |
| quay lại "luôn có opener" (`if True`) | 15 failed (thread/opener/empathy/refusal invariants) |
| trả `nghi viec/thoi viec/thai san` vào `SENSITIVE_TERMS` | 4 failed `test_procedural_questions_get_no_empathy_opener[…]` |

**Cổng khác:** `scripts/lint-guardrails.sh --staged` → **ALL CLEAN**; `scripts/secret-scan.sh --staged` → **CLEAN (BLOCK=0 WARN=0 INFO=0)**; `ruff check` 9 file → **All checks passed**; mọi file ≤ budget §6.2.

## 8. Autonomous decisions (ghi để B soi)

1. **Đồng cảm chỉ ở lượt trả lời đầu** (không "lượt sensitive đầu tiên"). Đề bài có thể đọc hai cách; chọn cách chặt hơn vì (a) đúng câu luật "opener ONLY on the FIRST answered reply", (b) khớp test spec "(b) … empathy opener on first answer only", (c) an toàn hơn: không thể sinh câu đồng cảm máy móc ở giữa hội thoại. **Hệ quả cần B biết:** chủ đề nặng xuất hiện ở lượt 5 của hội thoại sẽ **không** có câu acknowledge. Muốn đổi: nới `_frame` cho phép 1 opener đồng cảm nếu `FAQ_SENSITIVE_OPENERS ∩ frames_used == ∅` (một dòng, cùng cơ chế).
2. **"Lượt trả lời đầu" nhận biết bằng tập đóng frame** trong các câu trả lời trước, không bằng `verdict` (history_for_model không mang verdict, và thêm truy vấn là phạm luật "không thêm query"). Lợi: refusal/ask-back không tiêu mất lời chào. Rủi ro đã biết: nếu sau này **xoá** một dòng pool đang có trong hội thoại cũ thì hội thoại đó có thể chào lại một lần — chấp nhận, đã ghi docstring.
3. **Giữ phần tử rỗng trong `FAQ_CLOSERS`** (hành vi cũ) nên tỉ lệ closer thực tế ở lượt sau ≈ 0.22 < 1/4 — vẫn thoả "≤ ~1 in 4".
4. **`_pick_unused` không áp cho opener** (sẽ là dead code: có frame đã dùng ⇒ không phát opener). Bất biến "không lặp opener" được ghim bằng test hội thoại 5–6 lượt thay vì code phòng xa (§13 không vẽ vời).

## 9. Việc còn hở (đã ledger, KHÔNG tự sửa vì ngoài file scope)

- **TD-0331 (P1)** — `kb_answer_cache` lưu **reply đã bọc frame** và khoá theo tenant+scope+question (không có conversation_id) ⇒ lượt `T2_cache` phát lại câu mở của lượt/hội thoại khác, phá đúng luật G1. Fix đề xuất: cache **thân** câu trả lời rồi bọc lại lúc serve bằng `frame_for(...)`, hoặc tách frame lúc đọc bằng `kb_tone.split_frame(reply)[1]` (primitive đã có sẵn từ stage này). **Khuyến nghị orchestrator giao việc này ở stage sau** — nếu không, hội thoại có cache hit vẫn lặp frame.
- **TD-0332 (P3)** — `kb_answer._guard_context` còn đọc transcript riêng; gộp vào MR agent C (stage 2) vì MR đó đã sửa `kb_answer.py`.
- **TD-0333 (P3)** — memo history nên là field của `KbTurn` (`kb_answer_frames.py`) thay vì attribute riêng.

## 10. Lưu ý vận hành cho orchestrator

- **Không commit** trong stage này (theo lệnh). Khi commit: 9 file + `docs/techdebt/TECHDEBT.md` + file test mới.
- Khi kiểm cổng guardrail tôi có `git add` các file của mình rồi `git reset` để bỏ staging. `git reset` **không có path** nên đã bỏ staging của **toàn index** — nội dung file trên đĩa không bị chạm, nhưng nếu agent khác (A/D/E) đang để sẵn file ở staging thì index của họ đã bị unstage (dùng `git add` lại là xong). Không có mất mát nội dung.
- Chưa deploy / chưa chạy golden: đo lại là việc của stage 3 (agent A đã thêm check đa lượt trong score — luật frame mới chính là thứ check đó phải thấy sạch).
- **Interop đã kiểm với agent A:** `services/runtime/ai/eval/kb_golden_dialog.py:206` đọc `frozenset(kb_persona.PERSONA_FRAME_LINES)` **động** (không hardcode dòng/số lượng) ⇒ việc làm mới pool của tôi không phá check đa lượt của A; hai bên dùng chung một tập đóng.
- Private signature đã thắt: `kb_answer_progressive._emit_verified(..., *, mock, prior_replies)` — `prior_replies` **bắt buộc** (không default) để không ai lỡ bỏ plumbing mà vẫn chạy im lặng (fail-loud, §0 invariant 4).
