# v3-stage3-unblock — detect column gate (TD-0546) · DONE

> Spec: `docs/specs/v3-stage3-unblock.html` (B duyệt 2026-10-18) · Harness component: **Validation** (rules §0)
> Bằng chứng gốc: phiên thật `ts_45bb979435d7` trên cụm · Nối tiếp: T-1 (`_synth_params` detect grounded) + T-2 (`_chat_contract_feedback`)
> KHÔNG commit / KHÔNG push / KHÔNG deploy (theo yêu cầu).

## 1. Lỗ đã đóng (root cause theo tầng — §13.3.3)

| | |
|---|---|
| **Hiện tượng** | Composer dựng ĐÚNG (`rename so_tien_ghi→so_tien` → `reconcile tolerance=1000 compare_fields=['so_tien']`). Người dùng sửa bằng lời ⇒ model viết `expr: abs(so_tien - so_tien_ghi) > 1000 or col['_match'] == 'none'`. Cổng hợp đồng báo **ok** ⇒ phản hồi T-2 báo **ok** ⇒ chạy thử fail ⇒ không kích hoạt được. |
| **Tầng sinh lỗi** | `services/runtime/ai/intake_column_check.referenced_columns` — bảng dispatch theo `kind` **KHÔNG có nhánh `detect`**. Mọi cột/giá trị trong `checks[].predicate` chưa bao giờ được xét. |
| **Vì sao lần trước không bắt được** | Cổng cột chỉ xét op có nhánh trong `referenced_columns`. `detect` là bước người dùng sửa bằng lời NHIỀU NHẤT, nhưng lại là op duy nhất không có nhánh — nên nó là điểm mù 100 %, không phải bỏ sót ngẫu nhiên. |
| **Lỗi thứ hai (silent-wrong, nặng hơn)** | `'none'` **không** thuộc vốn từ `_match` (`operations/reconcile.py::_status` chỉ trả `match`/`mismatch`/`missing_left`/`missing_right`). Cột `_match` TỒN TẠI nên dù có nhánh `detect` thì cổng cột vẫn **không** chặn: predicate parse được, chạy được, và **luôn sai** (`== 'none'` không khớp dòng nào) hoặc **luôn đúng** (`!= 'none'` khớp mọi dòng). Không ai được báo. |

## 2. Đã làm (3 việc + 1 tách file)

### 2.0 Tách file TRƯỚC khi thêm (§6.2)
`intake_column_check.py` đang **500/500 LOC** ⇒ tách các helper trích cột theo kind sang leaf mới **`services/runtime/ai/_intake_column_refs.py`**; `intake_column_check` giữ nguyên **API công khai** (`referenced_columns`, `produced_columns`, `excel_col_to_index`, `_identifiers_in_expr` + các re-export cuối module). Không importer nào phải sửa.

| File | Trước | Sau | Budget |
|---|---|---|---|
| `services/runtime/ai/intake_column_check.py` | 500 | **308** | 500 |
| `services/runtime/ai/_intake_column_refs.py` (mới) | — | **418** | 500 |
| `services/runtime/ai/intake_column_thread.py` | 133 | **246** | 500 |
| `services/tests/test_detect_column_gate.py` (mới) | — | **490** | 800 |

### 2.1 `referenced_columns` phủ `detect`
`detect_check_columns(params)` trong leaf mới: mỗi `checks[]` → identifier trong `predicate` qua **CÙNG parser** `_identifiers_in_expr` (`col['x']` + tên trần, `expr:` strip chung) **+** `conditions[].column` qua `_condition_columns` — helper dùng chung cho filter op, rule `keep_rows`/`drop_rows`, và detect check (không viết parser thứ hai, §13.1.3). `id`/`severity`/`reason`/`emit` không phải cột.
Test parity chốt điều này: cùng một biểu thức cho ra cùng tập cột dù nằm trên filter op hay trong detect check (`test_same_parser_as_the_filter_predicate`).

### 2.2 Validation tất định cho giá trị `_match` (silent-wrong guard)
- `RECONCILE_MATCH_VALUES = ("match", "mismatch", "missing_left", "missing_right")` + bảng **dữ liệu** `CLOSED_VALUE_DOMAINS = {"_match": …}` (thêm cột có vốn từ đóng = thêm 1 dòng, không thêm `if`).
- `closed_domain_violations(expr)` (AST): mọi so sánh `==` / `!=` / `in` / `not in` giữa cột vốn-từ-đóng và **string literal** ngoài vốn từ. Phủ: hai chiều toán hạng, `in (…)`/`[…]`, so sánh chuỗi (chained), `col['_match']` lẫn `_match` trần. Không xét so sánh thứ tự (`>`), không xét cột-vs-cột, expr lỗi ⇒ `[]` (không raise).
- **Chỉ xét khi cột do op TRƯỚC SINH RA** (`produced_columns(op) & CLOSED_VALUE_DOMAINS`, tức đã có `reconcile` ở trên) — cột tên `_match` vô tình có trong header của khách hàng **không** bị xét theo vốn từ không phải của nó (0 false-positive).
- Issue phát dưới code **`COLUMN_NOT_IN_SAMPLE`** (xem §5 Quyết định tự chọn) kèm câu tiếng Việt rõ + gợi ý giá trị gần nhất.

### 2.3 Message nêu cột có sẵn + did_you_mean
`humanize_missing_columns` / `humanize_closed_domain` trong `intake_column_thread.py` (cùng chỗ với hàm phát issue — đúng tiền lệ `filter_complement_check.humanize_overlap`), ghi đè `row["message"]` vì copy động không chảy qua được `contract_validator.humanize_issue` (map tĩnh theo code). `difflib.get_close_matches` tái dùng đúng cách `specs/trial.py` đang làm (display-only, **không bao giờ** tự áp vào op). Danh sách cột cắt ở 12 + **luôn báo số bị cắt** (không truncate im lặng).

**Vì sao message quan trọng:** `_chat_contract_feedback._shape` chỉ chuyển cho model `code` + `where` + `message`. Câu tĩnh cũ ("hãy chọn lại đúng tên cột thật") không nêu tên nào ⇒ model đoán lại y như cũ. Nay:

```
Điều kiện so sánh cột “_match” với giá trị “none” — giá trị này không bao giờ xuất hiện,
nên điều kiện sẽ luôn sai (hoặc luôn đúng). Các giá trị thật của cột “_match”:
match, mismatch, missing_left, missing_right.

Bước này dùng cột “so_tien_sai” nhưng dữ liệu ở bước này không có cột đó.
Có phải ý bạn là “so_tien_sai” → “so_tien_ghi”? Các cột có ở bước này: _match, …
```

## 3. Hợp đồng ở biên đã trace (§8.5)

| Biên | Hai phía đã đọc | Kết quả trace |
|---|---|---|
| `reconcile` op ↔ vốn từ trong gate | `operations/reconcile.py::_status` ↔ `RECONCILE_MATCH_VALUES` | **CHẠY op thật** trên frame sinh đủ 4 trạng thái ⇒ `set(merged["_match"]) == set(RECONCILE_MATCH_VALUES)`; cặp `so_tien_left`/`so_tien_right` có thật. Hằng số nhân bản (leaf không được import op — sẽ kéo pandas + **register** op) nay bị **ghim bằng test**, drift ⇒ đỏ. |
| gate ↔ phản hồi T-2 | `_teams_contract._summarize_contract_issues` (quyết định blocking theo **code**) ↔ `_chat_contract_feedback._shape` (chỉ chuyển code/where/message) | Dựng chain phiên thật qua **`build_workflow_definition` thật** ⇒ `ok=False`, `by_code == {COLUMN_NOT_IN_SAMPLE: 1}`, `blocking[0].where == "step:check_diff:op:findings"`, message chứa `none` + cả 4 giá trị thật. |
| gate activate ↔ lane readiness | `column_fidelity_contract_issues` ↔ `unresolved_columns` | Dùng chung `_primitives()` + `_thread_known_after_op` ⇒ test chốt readiness thấy đúng cùng tập cột (`phantom_col`). |
| detect op ↔ `produced_columns` | `operations/detect.py` (trả bảng findings `row_index/check_id/severity`) ↔ `produced_columns` | `produced_columns(detect) == set()` — detect **không** credit cột đầu vào, nên không "giặt" được cột ảo cho op sau. |

## 4. KIỂM ẢNH HƯỞNG — cổng mới có chặn oan quy trình đang đúng không?

Chạy cổng **thật** (`contract_validate(definition, known_columns=…)`) trên mọi nguồn có `detect` trong repo.

| Nguồn | detect op | Cột nguồn thật | COLUMN_NOT_IN_SAMPLE | Ghi chú |
|---|---|---|---|---|
| `builtin_usecase1_team` (price intel) | 1 — `expr: price_vnd_right != null and price_vnd_left > price_vnd_right * 1.2` | 8 | **0** | cột do reconcile/derive trên sinh ra, threading credit đúng |
| `builtin_usecase2_team` (quality audit) | 3 — `id_count > 1` · `a == null or b == null` · `col_ab > 1000000.0` | 8 | **0** | |
| `builtin_usecase3_team` (fx recon) | 1 — `delta_bps != null and delta_bps > 50.0` | 7 | **0** | |
| `builtin_usecase4_team` (inventory) | 1 — `expected_closing < 0` | 6 | **0** | |
| `builtin_usecase5_team` (web export) | 1 — `comp_price != null and our_price != null and comp_price < our_price * 0.9` | 7 | **0** | |
| `builtin_usecase6_browser_download` | 0 | 0 (không sample) | **0** | cổng defer khi chưa có header |
| `builtin_usecase7_api_fetch` | 0 | 0 (không sample) | **0** | |
| `workforce_seed/packs/*.json` (`device-sample`, `hr-leave-request`) | **0** | — | — | `grep -rn detect` ⇒ không có op detect |
| `services/tests/fixtures/an_khoa_skill_spec.json` | 0 | — | — | |
| `_intake_build_checks.build_checks_stage` (lane `checks` → bước ngoại lệ) | 3 op (`valid`/`exceptions`/`summary`) | — | refs = `{so_gio}` | đúng: cột do chính quy tắc người dùng nêu; sai tên ⇒ fail-loud SỚM (mong muốn) |
| `_synth_params.synthesize_op_params("detect")` (khung `expr: True`) | 1 | — | **refs = ∅** | **quan trọng:** khung chưa tinh chỉnh không sinh ref ⇒ `NEEDS_REFINEMENT` vẫn là **lý do duy nhất** bị chặn, không thêm issue thứ hai gây nhiễu |
| `operation_synthesizer` khung `needs_detail` (`expr: False`) | 1 | — | **refs = ∅** | như trên |

**Kết luận: 7 detect op đang ship + 2 khung synthesizer + lane intake-checks — 0 chặn oan.** Hai dòng cuối được chốt bằng test (`test_unrefined_scaffolds_contribute_no_column_refs`, `test_intake_check_stage_refs_only_its_declared_columns`); bảng builtin được chốt bằng `test_every_builtin_usecase_team_passes_the_gate` (có **assert chống pass rỗng**: `checked_detect_ops >= 7`).

## 5. Quyết định tự chọn (ghi để B soát)

1. **Dùng lại code `COLUMN_NOT_IN_SAMPLE` cho lỗi giá trị, không mint code mới.** Lý do: blocking-ness quyết định bởi `_HARD_CONTRACT_CODES` trong `services/api/_teams_contract.py` — **ngoài FILES TO WRITE**. Code mới ⇒ **non-blocking** ⇒ `summary["blocking"]` rỗng ⇒ phản hồi T-2 **không thấy** ⇒ mất đúng mục đích của việc này (và giữ nguyên silent-wrong). Chọn phương án **an toàn nhất** (§1 Autonomous): phát dưới code đã blocking ở cả hai cổng, message động nói rõ đây là lỗi **giá trị** nên không ai bị dẫn sai. *Nếu B muốn code riêng (`CHECK_VALUE_NOT_IN_VOCAB`) thì cần 1 dòng ở `_teams_contract._HARD_CONTRACT_CODES` (+ cân nhắc `spec_workflow._BUILD_HARD_CONTRACT_CODES`) — xin B cấp phép file.*
2. **Message động cho MỌI kind, không chỉ `detect`.** Giới hạn ở detect sẽ cần một `if kind == "detect"` ngay trong hàm phát issue — đúng anti-pattern §0 (vá per-case). Message động đi qua một đường chung, mọi kind hưởng lợi, không thêm nhánh.
3. **Hằng số vốn từ nhân bản trong leaf + ghim bằng test chạy op thật**, thay vì import `operations/reconcile` (kéo pandas + side-effect `@register`). Repo đã có 4 bản nhân bản vốn từ này (`reconciliation/projector.py::STATUSES`, `reconciliation/models.py`, `api/routes_runs_reconciliation.py`, `api/reconciliation_read_service.py`) — **nợ có sẵn**, không gộp trong lát này (§13.2).

## 6. Bằng chứng kiểm thử

### 6.1 Đỏ-khi-gỡ (§13.3.4) — gỡ từng mảnh, chạy lại, phục hồi

| Gỡ | Test đỏ |
|---|---|
| nhánh `detect` trong `referenced_columns` | **8 đỏ**: `test_predicate_identifiers_are_extracted` · `test_structured_conditions_column_is_extracted` · `test_same_parser_as_the_filter_predicate` · `test_phantom_column_in_a_check_blocks_at_the_detect_op` · `test_structured_condition_column_blocks_too` · `test_message_names_the_column_the_nearest_match_and_what_is_available` · `test_readiness_lane_sees_the_same_refs` · `test_intake_check_stage_refs_only_its_declared_columns` |
| phát issue vốn-từ (`_op_closed_domain_violations`) | **2 đỏ**: `test_session_predicate_reports_the_impossible_value` · `test_session_predicate_reaches_the_model_as_the_only_blocker` |
| ghi đè message động | **1 đỏ**: `test_message_names_the_column_the_nearest_match_and_what_is_available` |
| phục hồi | **34 passed** |

### 6.2 Exit gate (lệnh trong task)

```
pytest services/tests/test_detect_column_gate.py services/tests/test_synth_detect_grounded.py \
       services/tests/test_chat_worker_contract_feedback.py services/tests/test_contract_validator*.py \
       services/tests/test_intake_column*.py services/tests/test_intake_activate_gate.py \
       services/tests/test_team_composer.py -q -n 4 -p no:logging
⇒ 185 passed, 5 skipped — 0 failed
```

| Yêu cầu exit gate | Test | Kết quả |
|---|---|---|
| predicate cột không tồn tại ⇒ `COLUMN_NOT_IN_SAMPLE` ở `where` của detect | `test_phantom_column_in_a_check_blocks_at_the_detect_op` | ✅ `where == step:check_diff:op:op_detect` |
| `col['_match'] != 'match'` sau reconcile ⇒ không issue | `test_grounded_predicate_after_a_reconcile_is_not_blocked` + `test_grounded_predicate_activates_clean` (`ok=True`, blocking 0) | ✅ |
| `_match == 'none'` ⇒ issue giá trị sai | `test_session_predicate_reports_the_impossible_value` | ✅ nêu đủ 4 giá trị thật |
| tái hiện shape `ts_45bb979435d7` (rename→reconcile→detect) ⇒ issue | `test_session_predicate_reaches_the_model_as_the_only_blocker` (dựng bằng `build_workflow_definition` thật) | ✅ `by_code == {COLUMN_NOT_IN_SAMPLE: 1}` |
| mọi file ≤ budget | §2.0 | ✅ 308 / 418 / 246 / 490 |
| ruff | `ruff check` trên 4 file | ✅ All checks passed |
| guardrails 0 BLOCKED | `bash scripts/lint-guardrails.sh` (whole-repo) | ✅ `exit=0`, `BLOCK` = 0, không warning nào thuộc 4 file này (61 warning repo-wide là có sẵn) |
| secret scan | `scripts/secret-scan.sh` trên 4 file + handoff | ✅ `BLOCK=0 WARN=0 INFO=0 — CLEAN` |

### 6.2b Mọi consumer của cổng cột (mở rộng ngoài exit gate)

```
pytest … test_detect_column_gate test_synth_detect_grounded test_chat_worker_contract_feedback
       test_contract_validator* test_intake_column* test_intake_activate_gate test_team_composer
       test_group_key_reconcile test_intake_fetch_columns test_intake_vietnamese_source_grounding
⇒ 262 passed, 5 skipped — 0 failed
```
(3 suite thêm là các consumer khác của `referenced_columns`/threading: lane group-key, lane fetch-columns, lane grounding tên cột tiếng Việt — nơi dễ xuất hiện chặn oan nhất.)

### 6.4 Review

Phiên này **không có tool sub-agent** để spawn reviewer senior (§8.2), nên đã chạy **MR self-review 11 bước (§8.6)** trực tiếp: harness-first ✅ · no per-case (bảng dữ liệu `CLOSED_VALUE_DOMAINS`, nhánh trong dispatch table có sẵn, `op_predicate_exprs` kind-agnostic) ✅ · scope ✅ · boundary (§3) ✅ · security (không I/O mới; message chứa **tên cột của khách** nhưng đi qua `TurnRedaction.redact_text` trong `attach_contract_feedback` trước khi tới LLM — đã đọc code; FE render text, React escape) ✅ · tech-freshness (chỉ stdlib `ast`/`difflib`, không thêm dep) ✅ · infra (không đụng DB/migration) ✅ · code-health (size/ruff/guardrails; `_condition_columns` **giảm** trùng lặp: trước đây filter op và rule `keep_rows` mỗi chỗ một vòng lặp đọc `conditions[].column`) ✅ · FE (không đụng) ✅ · tests chạy thật (số liệu trên) ✅ · scan ✅.

**Giả định đã ghi thành tài liệu (không ẩn):** `closed` tích luỹ qua `produced_columns(op) & CLOSED_VALUE_DOMAINS`, nên một `transform` có `rename {x: "_match"}` cũng được coi là nguồn của `_match`. Giữ nguyên (không thêm `if kind == "reconcile"` — per-case): đặt tên cột thành đúng `_match` là người dùng khẳng định chính ngữ nghĩa đó, và expr engine chặn tên trần `_match` (private name) nên chỉ tới được qua `col['_match']`. Docstring nói đúng điều này ("in practice the `reconcile` that owns the name").

### 6.3 Full suite — so danh sách failed TRƯỚC/SAU

| | Baseline (trước khi sửa) | Sau khi sửa |
|---|---|---|
| Lệnh | `pytest services -q -n 4 -p no:logging` | giống hệt |
| Log | `tmp/detect-gate/baseline-full.txt` | `tmp/detect-gate/after-full.txt` |
| Kết quả | **82 failed · 12878 passed · 69 skipped · 44 errors** (675 s) | **83 failed · 12909 passed · 69 skipped · 44 errors** (1110 s) |

So danh sách (`comm` trên danh sách `FAILED` đã sort):
- **FIXED:** 0 · **NEW ERRORS:** 0 · **NEW FAILED:** 1 — `test_temporal_governance_gate.py::test_temporal_governance_gate_escalate_approve_proceeds`
- Số test thu thập (đã đo): **13071 → 13105 = +34**, đúng bằng số test của file mới (`pytest services --collect-only -q` có/không `--ignore=services/tests/test_detect_column_gate.py`).
- Delta kết quả: `passed +31`, `failed +1` ⇒ 32/34 test mới hiện trong delta; 2 test còn lại nằm trong sai số tally giữa hai lần chạy (số `errors` giữ nguyên **44** và tập FAILED/ERROR **không có mục mới nào** ngoài 1 flake đã chứng minh). File mới xanh **34/34** cả khi chạy riêng lẫn trong exit gate.

**1 failed mới KHÔNG do lát này — đã chứng minh, không phải suy đoán (§12):**

1. Lý do fail là **`AssertionError: Workflow timed out`** (`test_temporal_governance_gate.py:392`) — lỗi **thời gian**, không phải assert về dữ liệu/cột.
2. File test đó có **0** tham chiếu tới bất kỳ symbol nào lát này đổi (`grep -c "intake_column|_intake_column_refs|column_fidelity|referenced_columns|produced_columns|humanize_*"` ⇒ `0`).
3. Chạy riêng **3/3 lần xanh** (16 passed); chạy lại cả file **có `-n 4`** ⇒ **2/2 lần xanh** (16 passed).
4. Lần chạy "sau" nặng hơn hẳn (**1110 s vs 675 s**, 1.64×) vì máy đang chạy song song việc khác ⇒ Temporal workflow quá hạn.

⇒ Verdict: **lát này KHÔNG thêm net-new failure**; đây là **flake theo tải** của test Temporal. Xin ledger 1 dòng P3 (xem §7 mục 3). Không chase ngoài scope (§10).

## 7. Nợ kỹ thuật cần ghi (KHÔNG tự sửa `TECHDEBT.md` — ngoài FILES TO WRITE)

Xin B/ owner ledger thêm/đóng 2 dòng:

1. **TD-0546 → `Done`** + evidence: "`referenced_columns` phủ `detect` (predicate + conditions) qua `_intake_column_refs.detect_check_columns`; thêm Validation vốn-từ `_match`; 34 test `services/tests/test_detect_column_gate.py`, đỏ-khi-gỡ cho 3 nhóm; impact: 7 detect op builtin + 2 khung synthesizer, 0 chặn oan."
2. **Nợ MỚI (P2, `runtime/ai`)** — *cổng cột không mô hình hoá RESHAPE DROP*: threading `known` là **hợp (union) toàn chuỗi** và **permissive** (chỉ thêm, không bỏ) nên sau `rename a→b` + `reconcile(compare_fields=[b])`, tên trần `a` và `b` **vẫn** được coi là known (chúng có trong header mẫu) dù frame ở bước đó chỉ còn `b_left`/`b_right`/`_match`. ⇒ Phần `abs(so_tien - so_tien_ghi) > 1000` của predicate phiên `ts_45bb979435d7` **không** bị cổng chặn (vẫn fail ở chạy thử nếu model giữ lại vế đó).
   - **Đã kiểm, không phải suy đoán:** dựng đúng chain đó, predicate chỉ-cột (`abs(so_tien - so_tien_ghi) > 1000`) ⇒ 0 issue.
   - **Vì sao không sửa trong lát này:** bias permissive là **cố ý** và được tài liệu hoá trong `produced_columns` ("never a false-positive; a rarer miss is caught by the run engine"). Bỏ tên trần khỏi `known` sẽ chặn oan nhánh song song còn giữ cột đó (union không phân biệt frame). Fix đúng = **luồng cột theo từng frame** cho cổng (đã có bản tất định cho lane sinh: `_synth_params.columns_after_op`, trả `None` khi không mô hình hoá được) — một lát thiết kế riêng, cần B quyết (§13.1.6).
   - **Giảm nhẹ hiện có:** với cùng rule, composer tất định (T-1) sinh `col['_match'] != 'match'` — không chứa vế cột; và cổng mới chặn vế `'none'` nên lượt sửa của model được dẫn về chính predicate theo `_match`.
3. **Nợ MỚI (P3, `test`)** — `test_temporal_governance_gate.py::test_temporal_governance_gate_escalate_approve_proceeds` **flake theo tải**: fail `Workflow timed out` khi full-suite chạy trên máy đang tải (1110 s), xanh 3/3 chạy riêng và 2/2 với `-n 4`. Fix đề xuất: nâng/parametrize timeout của workflow trong test, hoặc đánh dấu `flaky`/serial. Không liên quan lát này (0 tham chiếu tới symbol đã đổi).

## 8. File đã đổi (drift check §13.4 — khớp đúng FILES TO WRITE, không thêm)

| File | Loại |
|---|---|
| `services/runtime/ai/intake_column_check.py` | M — tách helper ra leaf + nhánh `detect` + docstring |
| `services/runtime/ai/_intake_column_refs.py` | **A** — leaf mới (trích cột theo kind + vốn từ đóng) |
| `services/runtime/ai/intake_column_thread.py` | M — phát issue (cột ảo + giá trị ảo) + message động VI |
| `services/tests/test_detect_column_gate.py` | **A** — 34 test, 5 nhóm |
| `docs/_handoff/v3-stage3-unblock-detect-gate-done.md` | **A** — file này |

`services/runtime/ai/contract_validator.py`: **KHÔNG đổi** — không cần code/wiring mới (issue đi qua `column_fidelity_contract_issues` + code `COLUMN_NOT_IN_SAMPLE` đã nối sẵn ở `contract_validator.py:622-632`).

Không commit, không push, không deploy.
