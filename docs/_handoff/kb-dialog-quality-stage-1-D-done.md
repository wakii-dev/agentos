# kb-dialog-quality — Stage 1 agent D done (G3: làm sạch FAQ lúc PUBLISH)

> Nhánh `feat/khoipd-kb-policy-chatbot` · **KHÔNG commit** (theo yêu cầu stage) · 2026-10-12
> Quyết định áp dụng: Autonomous decision G3 trong `docs/_handoff/kb-dialog-quality.md` —
> *làm sạch lúc publish, KHÔNG viết lại fact, thân fact vẫn là substring liền của nguồn (giữ R-24/R-32).*

---

## 1. Lớp rác + số đếm thật (§13.3 bước 2 — đã gom ALL, nhóm, đếm)

Nguồn: DB kind (`kb_faq`, port-forward 5433), **2.445 FAQ `status='published'`** (fptshop 877 · long_chau 1.568).

| # | Lớp rác | Trước | Sau | Ghi chú |
|---|---|---|---|---|
| C1 | **Nhãn đáp án ở đầu** — `- TRẢ LỜI: `, `- TRẢ LỜI (cập nhật 30/09/2026): ` | **281** | **0** | fptshop 180 · long_chau 101 |
| C2 | **Câu dẫn mở đầu không chứa fact** (`Tím xin trả lời… ạ:`) | **0** | 0 | **KHÔNG có trong DB** — xem §2 |
| C3 | **Câu kết sáo** ở cuối (`Trân trọng`, `Cảm ơn anh chị…`) | **2** | **0** | long_chau |
| C4 | **Đại từ sai còn trong thân fact** (`bạn`/`tôi`) | **93** | 93 (giữ nguyên chữ, **gỡ khỏi T1**) | `bạn` 81 · `tôi` 12; 78 row vừa bị cắt nhãn vừa bị demote |

Bằng chứng trước/sau (cùng một truy vấn):

```
TRƯỚC: published_total=2445  answer LIKE '%TRẢ LỜI%' = 281   needs_review(tone)=0
SAU  : published_total=2445  answer LIKE '%TRẢ LỜI%' =   0   needs_review(tone)=93
       nhãn ở ĐẦU (regex chặt, có parenthetical) = 0
       còn servable ở T1 (NOT needs_review)     = 2352  (= 2445 − 93)
```

Mẫu thật sau khi làm sạch (`id 2321` / `2333` / `2379`):

```
2321 → "Bạn thực hiện trên máy tính, vào https://dichvucong.baohiemxahoi.gov.vn -> đăng nhập…"   (demoted)
2333 → "Bạn có thể theo dõi quá trình đóng BHXH trên app VssID, tại mục \"Quá trình tham gia\"."  (demoted)
2379 → "Chào Anh/Chị! Nếu Anh/Chị có nguyện vọng luân chuyển Shop/ Khu vực/ Vùng làm việc, hãy…"  (servable)
```

### Gốc của C1 (root cause theo tầng)

`faq_gen.qa_row_proposal` chỉ nhận ra Q&A **đã curate** (section có CẢ `- Câu hỏi:` LẪN `- Trả lời:`) và tự cắt nhãn.
Section chỉ có **một dòng đáp án** không khớp ⇒ rơi xuống proposer LLM/mock ⇒ span là **cả dòng markdown**, kèm nhãn.
Publish gate chứng nhận "verbatim" là **đúng** (nó đúng là nguyên văn) ⇒ nhãn ra tới người đọc.
Vì sao golden không bắt: tone lint chỉ `post_check` **quan sát** trên câu T2, không áp vào thân FAQ T1.

### C2 — phát hiện phải báo rõ (đã kiểm, KHÔNG suy diễn)

Câu `"Tím xin trả lời anh chị về thời gian nhận lương ạ:"` **không nằm trong `kb_faq`**:

- `answer ILIKE '%tím xin%'` = 0 · `answer LIKE '%Tím xin%'` = 0 (`Tím` chỉ xuất hiện trong 4 row, đều là **nội dung HR** kiểu *"vui lòng cho Tím biết Anh/Chị làm việc tại Vùng nào"*).
- `grep -r "xin trả lời"` toàn repo ⇒ chỉ khớp chính file handoff + `test_kb_tone.py`, **không có** template persona nào sinh ra câu này.
- Chỉ có **1** row (`id 1046`) có dòng đầu kết thúc bằng `:` và không chứa số: *"Tất cả điện thoại di động do công ty đang kinh doanh, bao gồm:"* — đây là **fact dẫn danh sách, PHẢI giữ** (đã thành test case "không được cắt").

⇒ Câu dẫn đó là **văn do model/persona sinh lúc serve (T2)**, không phải rác publish-time. **Ngoài phạm vi G3.**
Luật C2 vẫn được implement (generic, có test) vì sheet HR viết bằng giọng Tím là có thật, nhưng **nó không đóng được lượt lỗi B gặp** — việc đó thuộc agent B (G1 frame) / agent C stage 2. **Không claim đã sửa.**

---

## 2. Hợp đồng hàm (`services/runtime/knowledge/faq_clean.py`, 500 LOC)

```python
clean_faq_answer(text: str) -> CleanResult            # .text, .removed: tuple[str,...], .kinds()
clean_answer_spans(spans: Sequence[Any]) -> tuple[list[str], list[str]]
clean_proposal(proposal) -> proposal                  # FaqProposal, spans đã sạch
needs_t1_demotion(text: str) -> bool                  # còn đại từ bị cấm?
pronoun_issues(text: str) -> list[str]                # ['wrong_pronoun:bạn', …]
fold_label(text: str) -> str                          # fold bỏ dấu — canonical
removed_kind(item: str) -> str                        # 'label:- TRẢ LỜI: ' → 'label'
clean_published_faqs(conn, tenant_id, *, apply=False, status='published') -> FaqCleanReport
```

`removed` dùng format `"<class>:<text>"` theo đúng kiểu `kb_tone.lint` (`kind:detail`) — chỉ `removed_kind` được dùng làm key báo cáo/label.
Lớp: `CLASS_LABEL='label'` · `CLASS_LEADIN='leadin'` · `CLASS_SIGNOFF='signoff'`.

**Chỉ cắt PREFIX hoặc SUFFIX** ⇒ kết quả **mặc nhiên** là substring liền của input.
`clean_faq_answer` **assert** điều đó (`body not in original` ⇒ `raise ValueError`, fail-loud §0) chứ không tin.

Quy tắc (generic, không per-case):

1. **Nhãn**: cho phép bullet đầu dòng, **toàn bộ** chữ trước `:` (sau khi bỏ `(...)` ở cuối) phải fold **đúng bằng** một phần tử `ANSWER_LABELS = ("tra loi","cau tra loi","dap an","tl","a")`. Khớp **nguyên cụm**, không phải prefix ⇒ `ASM: …` (fold `asm`) và `Anh/Chị: …` (fold `anh/chi`) **được giữ** (đã xác nhận trên row 650 / 2201).
2. **Câu dẫn**: dòng đầu kết thúc `:` **và** không có chữ số **và** có marker lịch sự (`LEADIN_MARKERS`) hoặc bắt đầu bằng self-ref (`LEADIN_SELF_REFS`). Đòi marker là thứ giữ an toàn cho `"… bao gồm:"`; đòi "không có số" giữ an toàn cho `"Mức phụ cấp gồm 3 loại sau:"`.
3. **Câu kết**: dòng/câu cuối bắt đầu bằng `SIGNOFF_MARKERS`, ≤ `MAX_SIGNOFF_WORDS=12` từ, không có số.
4. Lặp tối đa `MAX_PASSES=4` (rác xếp lớp). **Không bao giờ làm rỗng** câu trả lời: span chỉ bị bỏ khi còn span khác (`allow_empty`).

Span list: luật đầu áp cho span **đầu**, luật cuối áp cho span **cuối** (vì `_answer_text` join bằng `\n`) ⇒ dòng giữa trông giống câu kết **không** bị cắt. `answer` luôn được tính lại `= "\n".join(spans sạch)` nên **answer và spans không thể lệch nhau**.

---

## 3. Cờ "không trả ở T1" — DÙNG LẠI cột có sẵn, KHÔNG migration, KHÔNG sửa router

**Dùng `kb_faq.needs_review = TRUE` + `needs_review_reason = 'tone_pronoun'`, giữ `status='published'`.**

Đã kiểm (không suy diễn):

- Cột **đã tồn tại**: `migrations/knowledge_policy_kb_derived.py` → `needs_review BOOLEAN NOT NULL DEFAULT FALSE`, `needs_review_reason TEXT`, index `(tenant_id, status, needs_review)`.
- Router **đã lọc sẵn**: `kb_answer_router._FAQ_SQL` dòng 92–93 → `AND f.status = 'published'` / `AND NOT f.needs_review`. Docstring router nói đúng ý cần: *"A flagged row is still answerable at T2 from the document itself, so the capability degrades rather than disappearing."*
- `intent_seed.py:167` cũng đã lọc `status='published' AND NOT needs_review`.

⇒ **Không cần** đổi `status` sang `draft`/`needs_review`, **không cần** migration, **không chạm** `kb_answer_router.py` (file của agent stage sau). Row vẫn `published` nên giữ nguyên audit trail + vẫn hiện trên màn admin FAQ như "đã xuất bản nhưng cần xem lại" — đúng semantic ADR-0055 §6b đang có.
Có test hợp đồng (`test_the_demotion_flag_is_the_one_the_router_filters_on`) **assert thẳng vào `_FAQ_SQL`** để cờ này không âm thầm mất hiệu lực nếu ai đổi predicate T1.

Chỉ demote theo lớp **`wrong_pronoun`**, **không** demote vì `banned_phrase` (officialese) — văn bản chính sách đọc như công văn là bình thường, demote hết sẽ làm trống T1.
`needs_review_reason` sẵn có khác (vd `source_changed`) **không bị xoá** — backfill chỉ sửa cờ khi cờ đang tắt hoặc lý do đúng là `tone_pronoun` (có test riêng).

---

## 4. Wiring (một choke point, không mở đường thứ hai)

| File | Thay đổi |
|---|---|
| `knowledge/faq_clean.py` | **MỚI** — cleaner thuần + policy demote + backfill + CLI |
| `knowledge/faq_publish.py` | `_gate_one_faq`: `proposal = faq_clean.clean_proposal(proposal)` **trước mọi điều kiện** · `_publish_faq`: demote qua `needs_review` + ghi lý do vào `kb_gate_log` · `_clean_norm` cho so sánh **rival** |
| `knowledge/faq_store.py` | `insert_faq(..., needs_review=False, needs_review_reason=None)` để publish **đã** demote ngay lúc insert |
| `knowledge/faq_promote.py` | làm sạch span trước `verify_spans` (đường ghi thứ 2, R-7 cache-promote) |
| `knowledge/faq_gen.py` | `_fold_label` **delegate** sang `faq_clean.fold_label` (DRY §6.4 — một định nghĩa "nhãn là gì") |

**Vì sao làm sạch ở `_gate_one_faq` chứ không ở chỗ ghi:** nếu chỉ sạch lúc ghi thì `verify_spans`, dedupe, conflict và row đã ghi nhìn **khác nhau** ⇒ dedupe so bản chưa sạch với row đã sạch ⇒ **republish mỗi lần chạy**. Làm sạch một lần ở đầu giữ cả 4 nhất quán. Có test `test_rerunning_the_publish_gate_is_still_idempotent`.

**Bẫy đã xử (regression tự gây ra):** rival conflict (điều kiện 4 / R-25) so `answer` thô ⇒ row legacy còn `- TRẢ LỜI: ` sẽ trông như **giá trị khác** với proposal đã sạch ⇒ ghi `kb_conflict` và **retract CẢ HAI** vì lý do thuần định dạng. Nên rival so bằng `_clean_norm` (đã làm sạch hai phía). **Dedupe vẫn so thô** — cố ý, để row legacy bị coi là "đã đổi" và được ghi lại bản sạch (tự chữa). Test: `second.conflict_ids == []`.

---

## 5. CLI backfill

```bash
python -m services.runtime.knowledge.faq_clean --dry-run [--tenant <t>] [--status published] [--dsn <dsn>]
python -m services.runtime.knowledge.faq_clean --apply   [--tenant <t>]
```

Theo đúng khuôn `fact_normalize.py`: `--dry-run` mặc định (mutually-exclusive với `--apply`), JSON ra stdout, `commit` khi apply / `rollback` khi dry-run, DSN qua `services.api.config.get_db_url` (không đọc env rải rác §6.3). Mỗi row sửa đều `faq_store.add_revision(note="faq_clean backfill")` + `bump_revision` ⇒ **giữ history**, không ghi đè. Không chạm `embedding` (embedding là của **câu hỏi**, không phải đáp án).

### Kết quả thật trên DB kind

```
--dry-run  (ghi 0 byte, rollback)
{'tenant': 'fptshop',   'scanned': 877,  'cleaned': 180, 'demoted': 86, 'undemoted': 0, 'by_class': {'label': 180}}
{'tenant': 'long_chau', 'scanned': 1568, 'cleaned': 102, 'demoted':  7, 'undemoted': 0, 'by_class': {'label': 101, 'signoff': 2}}

--apply
{'tenant': 'fptshop',   'scanned': 877,  'cleaned': 180, 'demoted': 86, 'undemoted': 0, 'by_class': {'label': 180}}
{'tenant': 'long_chau', 'scanned': 1568, 'cleaned': 102, 'demoted':  7, 'undemoted': 0, 'by_class': {'label': 101, 'signoff': 2}}

--apply LẦN 2  (idempotent)
{'tenant': 'fptshop',   'scanned': 877,  'cleaned': 0, 'demoted': 0, 'undemoted': 0, 'by_class': {}}
{'tenant': 'long_chau', 'scanned': 1568, 'cleaned': 0, 'demoted': 0, 'undemoted': 0, 'by_class': {}}
```

Tổng: **cleaned 282** (label 281 + signoff 2, 1 row trùng 2 lớp) · **demoted 93** · scanned 2445 = đúng tổng published.

---

## 6. Test (đỏ-khi-gỡ, đã chứng minh)

`services/tests/test_faq_clean.py` — **39 test, 39 passed** (PG thật, `pg_conn`).

Phủ đúng yêu cầu: cắt nhãn (8 biến thể) · cắt câu dẫn · **assert liền mạch** (+ test `monkeypatch` làm hỏng invariant ⇒ `ValueError`) · **dòng fact kết thúc `:` có số KHÔNG bị cắt** (6 case, gồm row thật 1046) · `Bạn` trong fact **không bị viết lại** nhưng FAQ **bị demote khỏi T1** · **lần 2 = 0 thay đổi** · span đầu/cuối · không bao giờ làm rỗng · không xoá cờ `source_changed`.

**Chứng minh đỏ-khi-gỡ** (gỡ wiring rồi chạy lại):

```
### G3 reverted (clean_proposal → no-op, demote → False, assert → off):
FAILED test_contiguity_breach_raises
FAILED test_publish_strips_the_sheet_label_from_answer_and_spans
FAILED test_a_pronoun_answer_publishes_demoted_out_of_t1
FAILED test_the_demotion_flag_is_the_one_the_router_filters_on
4 failed, 35 passed
### restored: 39 passed
```

Suite liên quan: `pytest services/tests -k faq -q` → **206 passed, 1 skipped**.
Nhóm FAQ + sheet đầy đủ (6 module) → **134 passed**.
Lint: `ruff check` 6 file đã đổi → **All checks passed**. Secret scan file mới → **CLEAN (BLOCK=0 WARN=0)**.
LOC (budget 500): `faq_clean 500` · `faq_publish 491` · `faq_store 380` · `faq_gen 422` · `faq_promote 109` — **đều trong budget**.

---

## 7. Test đỏ SẴN CÓ (không phải do nhánh này)

Chạy suite rộng `-k "kb or knowledge or sheet or tone or persona"` ⇒ **8 failed, 1691 passed, 2 skipped**.
Đã lập baseline bằng **`git worktree add --detach tmp/wt-head HEAD`** (cây HEAD sạch, xác nhận **không có** `faq_clean.py`) → **reproduce nguyên vẹn 8 failed / 16 passed**:

- `test_marketing_personas.py` (4) — schema `format: 'json'` không thuộc enum → **đã có ở TD-0193**.
- `test_intake_sheet_pick_route.py` (4) — `OBJECT_STORE_UNAVAILABLE` (MinIO không tới được từ harness local) → **đã ghi TD-0327**.

⇒ Nhánh G3 **không thêm net-new failure**.
*Lưu ý:* **KHÔNG dùng `git stash`** để lập baseline, vì cây làm việc đang có thay đổi chưa commit của agent A/B/E chạy song song — stash sẽ phá việc của họ. Worktree là cách an toàn (read-only với cây dùng chung).

---

## 8. Drift check (§13.4) + lưu ý cho orchestrator

`git diff --stat` đúng bằng danh sách file đã khai:

```
services/runtime/knowledge/faq_gen.py     |  8 ++++--
services/runtime/knowledge/faq_promote.py |  7 ++++-
services/runtime/knowledge/faq_publish.py | 44 ++++++++++++++++++++++++++++---
services/runtime/knowledge/faq_store.py   | 19 +++++++++----
+ MỚI services/runtime/knowledge/faq_clean.py, services/tests/test_faq_clean.py
+ docs/techdebt/TECHDEBT.md (1 dòng TD-0327)
```

- Một lần `ruff --fix` chạy cả thư mục đã vô tình xoá 1 import không dùng trong `fact_normalize.py` (**ngoài phạm vi file**) ⇒ đã **`git checkout --` revert**, xác nhận diff sạch và module vẫn import được.
- **Không** thêm cờ/tham số/endpoint/migration nào ngoài spec. Không chạm `kb_persona` / `kb_answer_*` / `eval`.
- Quan sát (chưa ledger, để orchestrator quyết): `fact_normalize.py` có 1 import không dùng (`from services.runtime.ai.kb_scope import fold`) — ruff phát hiện được, đã trả lại nguyên trạng.

### Thứ tự triển khai (quan trọng)

Deploy code **và** chạy `--apply` **cùng nhau**. Code mới làm sạch proposal; nếu còn row cũ chưa backfill, `_clean_norm` đã chặn false-conflict nên **không gãy**, nhưng T1 sẽ vẫn trả nhãn cũ cho tới khi backfill xong. Backfill đã chạy trên DB kind rồi (reversible bằng re-ingest).

### Việc G3 KHÔNG đóng (bàn lại cho stage sau)

1. Câu dẫn `"Tím xin trả lời anh chị… ạ:"` là **văn sinh lúc serve**, không phải rác publish → agent B (G1 frame) / agent C stage 2.
2. **93 câu hỏi giờ rơi xuống T2** composer. Cần Stage 3 kiểm: T2 trả lời được 93 câu đó trong giọng Tím từ cùng nguồn (nếu T2 fail ⇒ người dùng mất câu trả lời thay vì đọc "Bạn…"). Đây là **đánh đổi do quyết định an toàn**, cần đo ở golden Stage 3 — tôi **chưa** đo được vì cần model thật qua ingress (ngoài phạm vi file của stage này).
