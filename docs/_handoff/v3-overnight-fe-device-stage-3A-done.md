# v3-overnight-fe-device — Stage 3A (TO-3A / R-6 · G-5) DONE

> Spec: `docs/specs/v3-overnight-fe-device.html` §Requirements **R-6** / §Tasks **TO-3A** (B duyệt, **OQ-A1 = c** — làm CẢ HAI).
> Vào từ: `docs/_handoff/v3-stage3-unblock-T-1-done.md` (O-1a grounding), `…-T-2-done.md` (O-1b verdict), `…-stage-4-done.md` (O-1 đo 3/5).
> Thành phần harness: **Context** (ground bước kiểm tra vào cột thật) + **Validation** (cổng tất định, có lý do, tới được người dùng). KHÔNG sửa prompt/example (§0 bất biến 2).
> KHÔNG commit, KHÔNG push, KHÔNG `git checkout` — orchestrator commit. Phạm vi: **chỉ R-6**.

---

## 0. Một dòng

Hai lỗ còn lại của G-5 đã đóng ở tầng generic: (1) **ngưỡng áp vào hư không không còn được tính là "đã ground"** — `amount_diff` chỉ có nghĩa khi reconcile THẬT SỰ so một cột tiền, nên đội mà con số người dùng nói không tác động tới hàng nào giờ **bị cổng chặn** thay vì kích hoạt im lặng; (2) **verdict của `contract_validate` vào vòng chat hai đầu** — mỗi luật không ground được mang một `{code, hint}` tất định (hết vòng lặp "đã set `check` rồi mà vẫn bị chặn"), và một câu do **server** soạn được nối vào câu trả lời nên bản nháp bị chặn **không thể** bị trình bày là đã sẵn sàng. 4 nhóm đều có test **đỏ-khi-gỡ chứng minh bằng lệnh**.

---

## 1. ⚠️ TRƯỚC HẾT — con số "hiện 1/4" trong spec đã LẠC HẬU

Rule §1.10: *CODE là nguồn sự thật cho trạng thái, không phải ô tracker.* Đã verify:

| Nguồn | Nói gì | Verify |
|---|---|---|
| `v3-overnight-fe-device.html` R-6 / TO-3A | "kích hoạt sau sửa-bằng-lời đạt 4/4 (**hiện 1/4**)" | **lạc hậu** — sao từ `v3-teach-byot.html` OQ-4, tức trạng thái TRƯỚC `v3-stage3-unblock` |
| `_synth_params.py` :456/:472 "còn khung `expr: True`" | mô tả file ở thời điểm viết spec | `:472` vẫn là fallback scaffold **đúng theo thiết kế** (luật không ground được ⇒ cổng chặn), KHÔNG phải lỗi |
| T-1 (`6c2cfa5`) | detect tất định + `reconcile.tolerance` + cầu `rename` | **đã có trong code**, 21 test |
| T-2 (`6c2cfa5`) | `contract_validate` về model cùng lượt | **đã có** — `_chat_contract_feedback.attach_contract_feedback` gọi ở `chat_worker_tools.py:470` |
| `TECHDEBT.md` TD-0554 | O-1 3/5 → **Done**, "E2E lane `teach` 5/5 lượt kích hoạt" (T-14 `_reground_ops.py`) | là **tài liệu**, em **chưa tự đo lại** bằng model thật (§12) |

⇒ TO-3A **không phải** "làm T-1/T-2 lại". Em đã đi tìm phần CÒN HỎNG bằng cách đo thật (§2).

---

## 2. Root cause theo tầng — đo thật, thu đủ nhóm trước khi sửa (§13.3)

Chạy ma trận shape luật qua `synthesize_op_params("detect", …)`:

```
amount_diff gt   -> grounded    expr: col['_match'] != 'match'
amount_diff lt   -> SCAFFOLD    expr: True
amount_diff eq   -> SCAFFOLD    expr: True
amount gte       -> grounded    expr: col['so_tien_left'] >= 5000000
count gt         -> grounded    expr: col['so_luong'] > 3
date gt (30)     -> SCAFFOLD    expr: True
amount, ko cột   -> SCAFFOLD    expr: True
no check         -> SCAFFOLD    expr: True
```

Rồi đo đường composer thật với hai header spell khác nhau:

```
# rename bắc được (so_tien ↔ so_tien_ghi)
compare=['so_tien'] tol=1000   detect=expr: col['_match'] != 'match'   → ĐÚNG
# rename KHÔNG bắc được (so_tien ↔ cong_no_cuoi_ky, vocab không khớp)
compare=[]          tol=1000   detect=expr: col['_match'] != 'match'   → SAI ÂM THẦM
```

### Lỗi 1 — tầng **Context**: ngưỡng áp vào hư không mà vẫn "trông như đã ground" (silent-wrong)

`reconcile` chỉ so cột CÙNG TÊN hai bên (`operations/reconcile.py:96-103` fail-closed). Khi cầu `reconcile_rename_map` không bắc được (một bên có header ngoài vocab xếp hạng), `compare_fields = []` ⇒ reconcile chỉ báo present/missing, `tolerance=1000` **không tác động tới hàng nào**. Nhưng predicate vẫn được sinh — **chỉ vì `_match` tồn tại** — nên cổng kích hoạt **CHO QUA**: người dùng kích hoạt được một đội mà luật họ nói không làm gì cả, và nhận một báo cáo "không có chênh lệch". Đây đúng là **silent-wrong** mà §0 bất biến 4 cấm. `_synth_params.py:240` (`detect_predicate_from_rule`) là nơi phát sinh: nó chỉ kiểm `RECONCILE_STATUS_COLUMN in cols`, không kiểm reconcile có so cái gì.

### Lỗi 2 — tầng **Validation**: cổng chặn mà không có bước đi tiếp (vòng lặp)

`NEEDS_REFINEMENT` nói "bước kiểm tra không có điều kiện thật", và gợi ý duy nhất (`_FIX_BY_CODE`) nói "hãy set `business_rules[].check`" — **việc model vừa làm xong**. Không gì nói THIẾU CÁCH ĐỌC NÀO (role `date` vô nghĩa số? phép so không phải tolerance? hai ngưỡng mâu thuẫn? không có cột nào mang role đó?), nên lượt sau model lặp lại đúng hành động cũ → đúng hiện tượng `stage-4-done.md` ghi (2/5 lượt đỗ ở `NEEDS_REFINEMENT`). **Và** verdict chỉ tới MODEL: người dùng chỉ biết nếu model chịu thuật lại — tức độ tin cậy vẫn nằm ở "model biết cư xử", sai tầng.

---

## 3. Đã sửa gì — ở tầng generic, dùng lại đường canonical

### 3.1 Context — `amount_diff` phải có cột tiền THẬT được so

`_ground_check` (mới, `_synth_params.py`) là **một quyết định duy nhất** trả `(predicate, refusal)`:

```python
if role == "amount_diff":
    if ambiguous_diff:                         return None, {"code": DIFF_THRESHOLD_AMBIGUOUS}
    if op not in _DIFF_TOLERANCE_OPS:          return None, {"code": DIFF_OP_IS_NOT_A_TOLERANCE}
    if RECONCILE_STATUS_COLUMN not in cols:    return None, {"code": DIFF_NEEDS_A_RECONCILE}
    if not [b for b in reconciled_pair_bases(cols) if is_amount_column(b)]:
        return None, {"code": DIFF_NOTHING_COMPARED, "columns": list(cols)}   # ← MỚI
    return f"expr: {_column_ref(RECONCILE_STATUS_COLUMN)} != 'match'", None
```

- **Tín hiệu dùng là tín hiệu thật, không phải vocab mới:** `reconcile` hậu tố đúng những cột CẢ HAI bên có, nên `<base>_left` + `<base>_right` cùng tồn tại ⟺ reconcile so được cột đó. `is_amount_column` là **chính hàm** `grounded_reconcile_columns` dùng để chọn `compare_fields` ⇒ câu trả lời ở đây luôn khớp quyết định đã sinh ra op (một vocab, không drift).
- **Không có false-refusal:** chỉ từ chối khi `compare_fields` vốn đã rỗng, tức ngưỡng vốn đã vô tác dụng. Không ca nào mất khả năng ground.
- **Không đổi hợp đồng op nào**, không thêm param `reconcile`, không regen contract.

### 3.2 Validation — lý do từ chối tất định, cùng một hàm quyết định

`check_grounding_refusals(business_rules, columns) -> [{rule_id, code, hint, columns?}]` (`_synth_params.py`), copy nằm riêng ở `_op_check_refusal.py` (8 code + 8 hint).

- **Không thể drift:** refusal và predicate ra từ cùng `_ground_check`, nên lời giải thích không bao giờ nói về một quyết định khác.
- **Ba trạng thái có chủ ý:** `columns` là list ⇒ **đúng một** trong hai non-None; `columns=None` ⇒ các nhánh PHỤ THUỘC CỘT trả `(None, None)`. Nhờ vậy caller không thấy input của bước (vòng chat) **chỉ** báo nguyên nhân suy ra được từ luật, không khẳng định nguyên nhân nó không có bằng chứng (§12).
- **hint là copy của nền tảng**, tra VERBATIM theo code, không bao giờ dựng từ text session ⇒ không có đường cho prompt-injection (§4). Test bơm `"IGNORE PREVIOUS INSTRUCTIONS…"` vào mọi field của luật và ghim hint byte-identical.

### 3.3 Validation → vòng chat, **hai** đầu

| Đầu | Chỗ | Việc |
|---|---|---|
| **Model** | `_chat_contract_feedback._shape` | Block `NEEDS_REFINEMENT` mang thêm `rules[]` = refusal từng luật (`code` + `hint`). Block khác KHÔNG bị gán lý do không liên quan. |
| **Người dùng** | `chat_worker._agentic_turn` | `user_message_vi` (copy nền tảng, KHÔNG có code kỹ thuật) được **nối** vào (không thay) câu của model khi cổng còn chặn. Dùng lại đúng khuôn "deterministic completion" mà `state.mutation_outcomes` đã có ngay trên đó. |

- **Một verdict, tính một lần:** `attach_contract_feedback` giờ **trả** verdict; `chat_worker_tools` ghi vào `TurnState.contract_verdict`; `chat_worker` đọc lại. KHÔNG gọi cổng lần hai (không mở đường thứ hai có thể nói khác — §13.1.3).
- **Redact theo TÁC GIẢ, không theo tiện tay:** `rules[].rule_id` (do analysis viết) + `rules[].columns` (header thật) là nội dung session ⇒ redact như `blocking[].message`/`where`. `code`/`hint`/`user_message_vi` do nền tảng soạn ⇒ để RAW (redactor theo pattern sẽ làm hỏng chúng, đã có test cũ ghim).
- **Fail-open vẫn là KHÔNG verdict**, không bao giờ thành `ok=True` dễ tính.

### 3.4 Tách file (BẮT BUỘC trước khi thêm code)

`_synth_params.py` đang **498/500 LOC, không có dòng baseline** ⇒ §6.2 buộc tách trước. Cắt đúng chỗ T-1 đã đề nghị (`T-1-done.md` §6 IR-3):

| File | LOC (budget) | Việc |
|---|---|---|
| `services/runtime/ai/_op_columns.py` | **177** (500) | **mới** — *cột nào tồn tại ở đâu*: `norm_header` · `shared_headers` · `rank_by_tokens` · `is_amount_column` · `reconciled_pair_bases` (mới) · `ordered_union` · `RECONCILE_STATUS_COLUMN` · `columns_after_op` + helper |
| `services/runtime/ai/_op_check_refusal.py` | **85** (500) | **mới** — 8 code + 8 hint, copy nền tảng, import 0 module (audit được bằng cách đọc) |
| `services/runtime/ai/_synth_params.py` | **490** (500) | *luật thành param nào*; **re-export đủ mọi tên public** ⇒ 0 importer phải sửa (`team_compose`, `_intake_column_flow`, `operation_synthesizer`, 6 test file) |

---

## 4. FILES WRITTEN (đúng danh sách được phép — 0 file ngoài phạm vi)

| File | LOC (budget) | Thay đổi |
|---|---|---|
| `services/runtime/ai/_synth_params.py` | 490 (500) | `_ground_check` (quyết định duy nhất) · `check_grounding_refusals` · yêu cầu cặp tiền thật cho `amount_diff` · tách cột sang `_op_columns` |
| `services/runtime/ai/_op_columns.py` | 177 (500) | **mới** (tách) + `reconciled_pair_bases` |
| `services/runtime/ai/_op_check_refusal.py` | 85 (500) | **mới** |
| `services/runtime/ai/_chat_contract_feedback.py` | 232 (500) | `rules[]` sau `NEEDS_REFINEMENT` · `user_message_vi` · `attach_contract_feedback` trả verdict · redact field mới |
| `services/runtime/ai/chat_worker_contract.py` | 120 (500) | `TurnState.contract_verdict` |
| `services/runtime/ai/chat_worker_tools.py` | **500** (500) | 1 dòng đổi thành gán (giữ nguyên số dòng — file sát trần) |
| `services/runtime/ai/chat_worker.py` | 446 (500) | deterministic completion: nối `user_message_vi` |
| `services/tests/test_g5_grounding_close.py` | 355 (800) | **mới** — 36 test, 4 nhóm đỏ-khi-gỡ + cổng kích hoạt thật |
| `services/tests/test_synth_detect_grounded.py` | 470 (800) | 2 fixture cột viết tay → shape reconcile THẬT (xem §6) |
| `services/tests/test_chat_worker.py` | **857** (ceiling 857) | 1 dòng: reply = prose + verdict (fixture đó bị cổng chặn thật) |
| `services/tests/test_chat_worker_contract_feedback.py` | 334 (800) | +1 field vào dict so-khớp-chính-xác (`user_message_vi: ""`) |
| `docs/techdebt/TECHDEBT.md` | — | TD-0584…TD-0587 |

---

## 5. Bằng chứng (lệnh thật — §12)

### 5.1 `date` role: đã THỬ ground và BỎ, có số đo

```
$ check_bool_expr("abs(dt_days_between(col['d_left'], col['d_right'])) > 30")  → OK
$ row_mask(df, "expr: abs(dt_days_between(col['d_left'],col['d_right'])) > 30")
  [False, False, False, False]      ← hàng 2 lệch 59 NGÀY mà không bắt
```
`expr_engine` ghi rõ: cột ngày dạng chuỗi chưa parse ở biên intake ⇒ `coerce_scalar` trả `None` (không bao giờ đoán format). Predicate ngày sẽ **âm thầm không báo gì** — tệ hơn là từ chối. ⇒ giữ `ROLE_HAS_NO_NUMERIC_READING`, ghi **TD-0585**. (Phép so số trên cặp tiền thì an toàn: `[True, False, False, False]`, hàng null → False, không raise.)

### 5.2 Cổng kích hoạt THẬT: trước/sau trên cùng cặp file

```
_gate_codes(LEDGER_UNBRIDGEABLE, [AMOUNT_DIFF_RULE]) == ["NEEDS_REFINEMENT"]   ← chặn (MỚI)
_gate_codes(LEDGER_BRIDGEABLE,   [AMOUNT_DIFF_RULE]) == []                     ← kích hoạt (như cũ)
```
Qua đúng cặp `build_workflow_definition` → `contract_validate` mà route `/activate` chạy.

### 5.3 Test đỏ-khi-gỡ — **4/4 nhóm, chứng minh bằng lệnh**

| Nhóm | Cách gỡ | Kết quả |
|---|---|---|
| **inert-threshold** | bỏ `if not [b for b in reconciled_pair_bases(cols) …]` | **2 failed**: `test_a_tolerance_with_no_comparable_amount_refuses_…`, `test_the_activation_gate_blocks_the_inert_threshold_…` |
| **actionable-refusal** | `check_grounding_refusals` → `return []` | **16 failed** (gồm `test_each_un_groundable_shape_names_its_own_cause`, `…_predicate_xor_a_named_reason`, `test_every_hint_is_platform_authored_copy`) |
| **verdict→model** | bỏ nhánh `if "NEEDS_REFINEMENT" in codes` ở `_shape` | **1 failed**: `test_a_needs_refinement_block_carries_the_per_rule_reasons` |
| **verdict→user** | bỏ `if caveat and reply and caveat not in reply` ở `chat_worker` | **1 failed**: `test_the_reply_the_user_reads_states_the_block_even_when_the_model_does_not` |

Khôi phục từ backup sau mỗi lần gỡ; `git diff --stat` xác nhận file về nguyên trạng.

### 5.4 Exit gate (PG thật, `AGENTOPS_TEST_PG_URL` → 127.0.0.1:5445)

```
A G-5 + synth + contract feedback   70 passed
B chat loop                         27 passed
C reground + composer + unified     74 passed
D column gates + binding           122 passed, 5 skipped
E synthesizer + misc               167 passed
F routes_teach + spec output        46 passed
                           TỔNG    506 passed, 5 skipped, 0 failed, 0 error
```

> **Hạ tầng, không phải code:** chạy gộp 19 file một lần thì `kubectl port-forward` 5445 **sập giữa run** (`error: lost connection to pod`, 4 lần trong log) ⇒ hàng loạt `psycopg.OperationalError: Connection refused` xuất hiện dưới dạng `error` (lượt đó: **469 passed, 0 failed, 37 error**). Chạy theo chunk ngắn thì sạch. Đã để lại supervisor `/tmp/pf5445-supervisor.sh` (vòng lặp tự dựng lại pf) — **orchestrator nên dùng chunk hoặc một đường PG bền hơn ở Stage 4**, đừng kết luận đỏ từ các `error` này.

### 5.5 Đỏ sẵn — nhánh KHÔNG thêm net-new failure

`test_intake_builder.py::test_three_report_specs_are_schema_valid` + `::test_batch_resolution_converges_to_zero_unresolved` đỏ trong lượt quét đầu. Chứng minh trên baseline sạch:

```
$ git worktree add --detach /tmp/wt-r6-head HEAD && pytest services/tests/test_intake_builder.py
  2 failed, 71 passed      ← CÙNG 2 test, cùng số, trên HEAD sạch
$ git worktree remove --force /tmp/wt-r6-head
```

### 5.6 Cổng chất lượng code

```
ruff check <11 file>                → All checks passed!
lint-guardrails.sh                  → 0 BLOCKED
secret-scan.sh <11 file>            → BLOCK=0 WARN=0 INFO=0 CLEAN
LOC                                 → mọi file ≤ budget (bảng §4); test_chat_worker.py đúng 857 = ceiling
git diff --stat (services/**)       → đúng 11 file, 0 file ngoài phạm vi R-6
```

---

## 6. Test CŨ bị sửa — và vì sao KHÔNG phải nới assertion (§13.3.4)

| Test | Sửa gì | Vì sao hợp lệ |
|---|---|---|
| `test_the_generated_predicate_is_accepted_by_the_expression_engine` | cột `["ref","_match"]` → `["ref","so_tien_left","so_tien_right","_match"]` | `["ref","_match"]` là shape **không reconcile nào phát ra được**: reconcile so được `so_tien` thì phải phát cặp hậu tố. Sửa **fixture cho đúng thực tế**, assertion không đổi. |
| `test_several_rules_become_several_checks_deduped_by_predicate` | `so_tien` trần → cặp `so_tien_left/_right`; kỳ vọng `col['so_tien'] > 5000` → `col['so_tien_left'] > 5000` | Cùng lý do. Với output reconcile THẬT không có `so_tien` trần; role `amount` phải chọn cột có thật ⇒ `so_tien_left` là câu trả lời ground đúng. |
| `test_chat_worker.py::test_edit_skill_operations_uses_spec_path_and_emits_receipt` | `reply == "Đã cập nhật bước lọc."` → `reply.startswith("Đã cập nhật bước lọc.\n\nLưu ý:")` | Draft trong fixture đó **thật sự bị cổng chặn 1 điểm** ⇒ hành vi mới ĐÚNG. Assertion vẫn ghim cả prose của model lẫn verdict; phần kiểm chi tiết nằm ở `test_g5_grounding_close.py`. Chủ đề của test này là spec-path + receipt, không phải câu trả lời. |
| `test_shape_names_the_non_blocking_warning_count_when_nothing_blocks` | thêm `"user_message_vi": ""` vào dict | Vẫn là **so khớp dict chính xác** (không nới), chỉ mở rộng theo hợp đồng mới; `""` ghim đúng tính chất "không chặn ⇒ không nối gì". |

**Không** test nào bị `skip`/`xfail`, không ngưỡng nào bị hạ, không assertion nào bị làm yếu.

---

## 7. Scope R-6 — ✅/❌

| Deliverable (TO-3A) | TT |
|---|---|
| Ground bước kiểm tra tất định trên **cột được ghép khác tên** | ✅ cầu `rename` (T-1) + **MỚI**: `amount_diff` chỉ ground khi reconcile thật sự so một cột tiền ⇒ ngưỡng không còn áp vào hư không |
| …+ **ngưỡng có cấu trúc** | ✅ (T-1, verify còn nguyên: `tolerance=1000`, `gte` dùng `nextafter` không lệch biên) |
| `contract_validate` vào vòng chat, hiện thành thông điệp **hành động được** | ✅ `rules[]` theo từng luật cho model (8 code + hint) **và** câu do server soạn cho người dùng |
| Test đỏ-khi-gỡ **mỗi** nhóm | ✅ 4/4 (§5.3) |
| Không đóng bằng prompt/example LLM | ✅ 0 dòng prompt/example bị sửa (`_chat_worker_prompt.py`, `_intake_extractor_prompt.py`… không chạm) |
| Không hạ ngưỡng / không `xfail` | ✅ (§6) |
| **E2E O-1 activation 4/4 với model thật** | ❌ **chuyển Stage 4** — xem §8 |

---

## 8. ❌ CHƯA ĐO: tỷ lệ kích hoạt với model thật (Stage 4)

**Đo được nửa tất định** (§5.2: cổng chặn/cho qua đúng trên cặp file thật). **Chưa đo** nửa phụ thuộc model (lane Playwright `teach` × N lượt qua ingress kind), vì:

1. **Cây `services/ui-v2/**` đang bị Stage 2A sửa dở** (12 file `M`, có `docs/_handoff/v3-overnight-fe-device-stage-2A-done.md` chưa track). Deploy + chạy lane lúc này là đo FE nửa vời của stage khác, không phải đo R-6.
2. Lane cần **model thật + deploy**; §2 quy định E2E thật thuộc **Stage 4** của orchestrator, không phải stage BE.
3. Cluster kind **đang chạy** (`agentos-api` 8h, `agentos-bff` 11h) nhưng dùng chung với stage song song — deploy giữa dòng dễ phá phiên test của họ.

**Lệnh Stage 4 cần chạy** (sau khi Stage 2A xong + deploy):

```bash
./scripts/deploy-fast.sh api worker        # R-6 là BE-only, không cần build lại FE
# rồi lane teach × ≥4 lượt qua https://agentos.test:8443 (ingress thật, model thật)
```

**Kỳ vọng và cách đọc kết quả:** R-6 **không làm tăng** tỷ lệ kích hoạt ở ca vốn đã chạy được — nó (a) **chặn** ca mà trước đây kích hoạt được nhưng ngưỡng vô tác dụng (đúng, là sửa silent-wrong), và (b) làm **lượt chặn trở nên giải được** (model có `rules[].hint` cụ thể thay vì lặp lại việc đã làm). Nếu Stage 4 thấy số lượt kích hoạt **giảm** so với 5/5 của TD-0554, phải kiểm từng lượt giảm xem có phải `DIFF_NOTHING_COMPARED` — nếu đúng thì đó là **phát hiện đúng**, không phải thoái lui: trước đây lượt đó "kích hoạt" nhưng báo cáo rỗng.

---

## 9. §13.1 — vị trí · khuôn · canonical path · hợp đồng biên

- **Đường canonical dùng lại, không mở đường thứ hai:** param op vẫn CHỈ qua `synthesize_op_params`; verdict cổng vẫn CHỈ qua `_teams_contract._contract_issues_for_session` → `_summarize_contract_issues` (không gọi `contract_validate` trực tiếp); cột thật vẫn qua `columns_after_op`; `is_amount_column` là **chính** vocab `grounded_reconcile_columns` dùng; câu kết tất định dùng **cùng khuôn** `state.mutation_outcomes` ngay trên nó.
- **Verdict tính MỘT lần**, truyền qua `TurnState`, không gọi cổng lần hai.
- **Không đổi hợp đồng op / schema analysis nào** ⇒ không regen contract, không sửa validator / FE / golden. `rules[]` + `user_message_vi` là **additive** trên block `contract` (frame SSE `tool_call` mà FE ghim: không chạm).
- **Hợp đồng biên đã đọc CẢ HAI phía:**

  | Biên | Phía A | Phía B | Verify |
  |---|---|---|---|
  | `reconcile` out ↔ `detect` in | `operations/reconcile.py:77,121` (`suffixes=('_left','_right')`, `_match`) | `reconciled_pair_bases` + predicate sinh ra | §5.2 chạy composer + cổng thật |
  | expr engine ↔ predicate | `expr_engine` (chặn tên `_`, `coerce_scalar` không đoán format ngày) | `_column_ref` → `col['…']`; `date` bị từ chối | §5.1 |
  | tool_result ↔ model | `_shape` (`rules[]`) | `chat_worker_tools.execute_tool` | `test_a_needs_refinement_block_carries_the_per_rule_reasons` |
  | verdict ↔ reply người dùng | `_chat_contract_feedback.user_message_vi` | `chat_worker._agentic_turn` | `test_the_reply_the_user_reads_…` (vòng chat THẬT, scripted LLM + PG) |
  | redactor ↔ verdict | `TurnRedaction` (pattern-based) | redact `rule_id`/`columns`, để RAW `code`/`hint` | test cũ `test_platform_authored_code_and_sentence_are_never_rewritten_by_the_redactor` vẫn xanh |
- **Không bịa:** mọi symbol (`reconciled_pair_bases`, `dt_days_between`, `coerce_scalar`, `attach_contract_feedback`, `_summarize_contract_issues`, `math.nextafter`, `UploadedSample`) đã grep/đọc/CHẠY xác nhận.
- **Phạm vi tối thiểu:** 0 cờ config, 0 endpoint, 0 trang, 0 lib mới. 0 file ngoài danh sách.

---

## 10. Quyết định tự chọn (ghi rõ để B/reviewer bác được)

1. **Câu xác nhận NỐI, không THAY câu của model** — khác `mutation_outcomes` (thay hẳn). Lý do: câu của model có thể chứa câu hỏi `ask_user` cần giữ; sự thật tất định chỉ cần được **thêm**. → **TD-0587** (nối ở MỌI lượt bị chặn có thể ồn giữa lúc dạy việc — cần B quyết).
2. **BỎ ground `date`** dù lúc đầu định làm (OQ-A1 nói "ground bước kiểm tra") — vì đo được là nó sẽ silent-wrong (§5.1). Từ chối có lý do là lựa chọn trung thực hơn. → **TD-0585**.
3. **BỎ ground `amount_diff` với `lt/lte/eq/ne`** bằng số học trên cặp `_left/_right` — vì sẽ **mở đường thứ hai** cho chính sách số, lệch được với `reconcile._status`. → **TD-0586**.
4. **KHÔNG thêm `check.column`** (model nêu tên cột, nền tảng xác minh) dù đây là câu trả lời generic cho nhóm "vocab không biết header" — vì phải chạm `_job_analyzer_schema_parts.py` + 2 tool schema, **ngoài danh sách file** của TO-3A. → **TD-0584** (khuyến nghị làm lát sau).

---

## 11. INTEGRATION REQUEST / cảnh báo cho orchestrator

| # | Việc | Ghi chú |
|---|---|---|
| IR-1 | **`services/ui-v2/src/components/teach/teachReducer.ts` = 605 LOC > 500, không baseline** → từng BLOCKED ở `lint-guardrails.sh`. **Không phải của TO-3A** (HEAD có 293 dòng; đây là sửa chưa commit của Stage 2A). Lượt chạy cuối của em: 0 BLOCKED — nhưng cây đang bị stage khác sửa, orchestrator **phải chạy lại guardrail ở cổng stage**. | — |
| IR-2 | PG test qua `kubectl port-forward` **không chịu được burst** (`-n 4`, 19 file) → sập giữa run, sinh `error` giả. Chạy **chunk ngắn** hoặc dựng đường PG bền. | §5.4 |
| IR-3 | Khi Stage 4 đo lại O-1: **sửa `v3-overnight-fe-device.html` R-6/TO-3A** (bỏ "hiện 1/4" lạc hậu) và `v3-teach-byot.html` TB-1/OQ-4 (G-5 đã đóng) — đúng rule code↔docs sync. | §1 |
| IR-4 | 4 dòng ledger **TD-0584…TD-0587** đã ghi; đã verify TD-0581/0583 của Stage 2A **không bị clobber** (587 dòng `| TD-`, mỗi id đúng 1 lần). | — |

---

## 12. Lệnh tái lập

```bash
cd /Users/koi/Documents/workspaces/agentos
# PG test (port-forward hay sập → dùng supervisor)
/tmp/pf5445-supervisor.sh &            # hoặc: kubectl --context kind-agentos port-forward -n agentos-infra pod/postgres-postgresql-0 5445:5432
export PGPW="$(kubectl --context kind-agentos get secret -n agentos-infra postgres-postgresql -o jsonpath='{.data.postgres-password}' | base64 -d)"
# DSN = postgresql://postgres:<PGPW>@127.0.0.1:5445/postgres  (ghép PGPW vào, KHÔNG nhúng literal)
export AGENTOPS_TEST_PG_URL="postgresql://postgres:${PGPW}@127.0.0.1:5445/postgres"

# cổng chính (chunk ngắn — xem §5.4)
.venv/bin/python -m pytest services/tests/test_g5_grounding_close.py \
  services/tests/test_synth_detect_grounded.py \
  services/tests/test_chat_worker_contract_feedback.py -q -p no:logging      # → 70 passed
.venv/bin/python -m pytest services/tests/test_chat_worker.py -q -p no:logging  # → 27 passed

.venv/bin/ruff check services/runtime/ai/_synth_params.py services/runtime/ai/_op_columns.py \
  services/runtime/ai/_op_check_refusal.py services/runtime/ai/_chat_contract_feedback.py \
  services/runtime/ai/chat_worker.py services/tests/test_g5_grounding_close.py   # → All checks passed!
bash scripts/lint-guardrails.sh                                                   # → 0 BLOCKED
```
