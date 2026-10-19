# v3-stage3-unblock — T-15 · cổng cột theo từng BƯỚC/FRAME (TD-0568) · DONE

> Spec: `docs/specs/v3-stage3-unblock.html` · **B CHỌN câu 11 = A (2026-10-19)** · Harness component: **Validation** (§0)
> Nối tiếp: TD-0546 (detect-gate, `docs/_handoff/v3-stage3-unblock-detect-gate-done.md` §7 mục 2 — chính nợ này)
> KHÔNG commit / KHÔNG push / KHÔNG deploy (theo yêu cầu).

## 1. Lỗ đã đóng (root cause theo tầng — §13.3.3)

| | |
|---|---|
| **Hiện tượng** | Phiên `ts_45bb979435d7`: composer dựng ĐÚNG `rename so_tien_ghi→so_tien` → `reconcile key=[ref] compare=[so_tien]` → `detect`. Model viết `expr: abs(so_tien - so_tien_ghi) > 1000 …`. Sau rename + outer-join suffix, frame ở bước kiểm tra chỉ còn `so_tien_left` / `so_tien_right` / `_match` — **không còn vế nào của predicate** — nhưng cổng cột cho **0 issue**. |
| **Tầng sinh lỗi** | `services/runtime/ai/intake_column_thread.py` mô hình chuỗi bằng **MỘT hợp (union) toàn chuỗi**: `known |= produced_columns(op)`. Union **chỉ lớn lên**, nên một tên bị reshape **BỎ** giữa chừng vẫn "known" mãi mãi. |
| **Vì sao lần trước không bắt được** | `produced_columns` được thiết kế **permissive có chủ đích** (docstring: "only ADDS names, never models a reshape DROP") để không chặn oan `derive CL → filter CL`. Permissive + union ⇒ **không thể biểu diễn phép DROP**: đây là giới hạn mô hình, không phải bỏ sót ngẫu nhiên. Vì vậy TD-0568 được ghi là **"cần B quyết"** (có thể chặn oan nhánh song song) chứ không tự sửa. |
| **Lỗi thứ hai (cùng gốc)** | Hợp toàn chuỗi cũng **trộn cột giữa các nhánh song song**: nhánh B đọc cột `MAP` do nhánh A derive thì chạy sẽ crash, nhưng cổng cũ im lặng. |

## 2. Thiết kế đã làm (B chọn A: theo từng bước/frame)

### 2.0 Module mới (leaf) — `services/runtime/ai/_intake_column_flow.py`
`intake_column_thread.py` còn 246/500 LOC nên vẫn đủ chỗ, nhưng engine luồng cột là **mô hình riêng** (frame + DAG) nên tách leaf theo gợi ý task. Leaf chỉ import stdlib + `_synth_params` (stdlib-only) ⇒ **không thể cycle** với `intake_column_check` / `intake_column_thread`.

| File | Trước | Sau | Budget | Ghi chú |
|---|---|---|---|---|
| `services/runtime/ai/_intake_column_flow.py` (mới) | — | **341** | 500 | engine luồng cột theo frame |
| `services/runtime/ai/intake_column_thread.py` | 246 | **300** | 500 | 2 lane dùng engine + union làm fail-open |
| `services/runtime/ai/contract_validator.py` | 634 | **634** | legacy ceiling **634** | nén lại đúng trần ratchet (§6.2) — xem §5.3 |
| `services/runtime/ai/intake_column_check.py` | 308 | **316** | 500 | chỉ docstring (nói đúng mô hình mới) |
| `services/tests/test_column_flow_gate.py` (mới) | — | **674** | 800 | 28 test, 5 nhóm |

### 2.1 Tập cột ĐẦU VÀO của mỗi op = các frame nó THẬT SỰ đọc
`ColumnFlow` đi qua chuỗi theo **cạnh DAG thật**, không phải hợp toàn chuỗi:

- `op_data_refs(op)` — ref theo **ĐÚNG THỨ TỰ TOÁN HẠNG**: `reconcile` lấy `params.left_ref` / `params.right_ref` (đúng chỗ `interpreter._resolve_data` đọc; dung thêm `left`/`right` và bản op-level vì draft/test mang ở đó); op khác lấy `input_ref` (string **hoặc list** cho merge fan-in), fallback `params.input_ref` / `params.from` (cùng 2 chỗ `_intake_build_wiring._multi_input_refs` đọc). Thứ tự quan trọng: đảo left/right là gán sai hậu tố `_left`/`_right`.
- Bước qua op bằng **`_synth_params.columns_after_op`** (mô hình tất định sẵn có của lane sinh; CHỈ ĐỌC, không sửa file đó).
- Khoá namespace giống `interpreter`: mỗi op bind **`op_id`** và **`op_id.output`**; `leave_step` bind tên **output của step** + **step id** theo đúng luật `interpreter._map_outputs` (output trùng tên op → frame op đó; nếu không, `outputs[0]` → op CUỐI, output thứ 2+ → unknown). Ref là **declared input** của step thì đi qua wiring `step["inputs"] = {name: "${upstream}"}` (`spec_workflow._wire_inputs`).

### 2.2 FAIL-OPEN theo từng nhánh — không chặn oan
- `columns_after_op` trả `None` cho mọi reshape chưa mô hình (`aggregate`, `pivot`, `detect`, `fetch`, `llm_generate`, và **mọi op dạng intake-verb**) ⇒ frame đó **UNKNOWN**; op nào đọc frame unknown thì **quay về đúng hành vi union cũ** — nhưng **chỉ nhánh đó**. Nhánh song song giữ cột của chính nó.
- Chuỗi **intake-verb** (không có `input_ref` nào) ⇒ fail-open 100% ⇒ **byte-identical** với trước (xem A/B §4.3).

### 2.3 Hai bất biến an toàn (vì sao được phép THU HẸP một cổng)
1. **Siêu tập, không bao giờ tập con.** Mọi frame engine báo đều **⊇ header thật** ⇒ cột nó không liệt kê là **thật sự không tồn tại** ⇒ không chặn oan. `transform`/`merge` giữ tính siêu tập; **`reconcile` KHÔNG** (suffix `_left`/`_right` làm MẤT tên trần), nên:
2. **`exact` flag.** `header` mẫu (`known_sample_columns`) là **hợp qua các slot**, nên frame gốc nói chung là siêu tập ⇒ `exact=False` ⇒ reconcile được **đệm thêm tên trần của 2 đầu vào** để giữ tính siêu tập. Chỉ frame `exact` mới được phép mất tên. Root là `exact` khi (a) caller cấp `source_columns[ref]`, hoặc (b) chuỗi khai báo **đúng 1 root** (lúc đó hợp mẫu CHÍNH LÀ header của frame đó).
   - **Đếm theo SỐ LẦN KHAI BÁO, không dedupe tên** — một workbook tách theo sheet khai **cùng một `<file>_upload`** ở NHIỀU ingest skill (`_intake_build_parts.build_ingest_skill`), mỗi frame là header của một sheet khác nhau còn mẫu là hợp của chúng. Dedupe sẽ gọi hợp đó là "exact" và reconcile giữa hai sheet sẽ **chặn oan**. Đã chốt bằng test (§4.1 mục E).

### 2.4 Message giữ did_you_mean + cột có tại bước đó
- Danh sách "Các cột có ở bước này" nay là **frame tại đúng bước** (trước là hợp toàn chuỗi) — đúng yêu cầu task.
- did_you_mean nâng lên **2 gợi ý/cột** (`_MAX_SUGGESTIONS`): reconcile tách một cột thành **cặp** `_left`/`_right`, gợi ý một nửa từng khiến model viết `abs(so_tien_left - so_tien_left)`. Câu thật:

```
Bước này dùng cột “so_tien”, “so_tien_ghi” nhưng dữ liệu ở bước này không có cột đó.
Có phải ý bạn là “so_tien” → “so_tien_left” / “so_tien_right”, “so_tien_ghi” → “so_tien_right” / “so_tien_left”?
Các cột có ở bước này: _match, dien_giai, ngay, ngay_ghi, ref, so_tien_left, so_tien_right, tai_khoan.
```

### 2.5 Hợp đồng ở biên đã trace (§8.5)

| Biên | Hai phía đã đọc | Kết quả trace |
|---|---|---|
| ref op ↔ namespace runtime | `_intake_column_flow.op_data_refs`/`op_output_keys` ↔ `specs/interpreter.py:510-511` (`namespace[op_id]`, `namespace[f"{op_id}.output"]`) + `_resolve_data` (reconcile đọc `params.left_ref`/`right_ref`) | khoá khớp 2 phía; test `test_output_keys_match_the_interpreter_namespace`, `test_data_refs_keep_operand_order` |
| output step ↔ ref step sau | `ColumnFlow.leave_step` ↔ `interpreter._map_outputs` + `spec_workflow._wire_inputs` | **dựng bằng `build_workflow_definition` THẬT**: chuỗi phiên có `outputs[0].name` **khác** id op cuối vẫn resolve đúng (test §4.1 nhóm 2) |
| mô hình cột ↔ op thật | `_synth_params.columns_after_op` / `_reconcile_output_columns` ↔ `operations/reconcile.py` (outer-join + suffix + `_match`) | frame reconcile mong đợi `RECON_FRAME` khớp cột op thật sinh; vốn từ `_match` vẫn do test TD-0546 chạy op thật ghim |
| cổng cột ↔ phản hồi T-2 | `column_fidelity_contract_issues` ↔ `_teams_contract._summarize_contract_issues` (blocking theo **code**) ↔ `_chat_contract_feedback._shape` (chỉ chuyển code/where/message) | giữ nguyên code `COLUMN_NOT_IN_SAMPLE` ⇒ vẫn blocking; `test_the_column_gate_is_the_only_blocker` chốt đúng 1 code duy nhất |
| lane readiness ↔ lane activate | `unresolved_columns` ↔ `column_fidelity_contract_issues` | cùng engine; **mức chính xác khác nhau khi root không được nêu tên** — xem §6 mục 2 (đã chốt bằng test, không im lặng) |

## 3. KIỂM ẢNH HƯỞNG — cổng mới có chặn oan quy trình đang đúng không?

Chạy **cổng thật** `contract_validate(definition, known_columns=…)` trên MỌI nguồn có trong repo. Cột `framed` = số op được xét **theo frame** (đường mới), `open` = số op **fail-open** (đường union cũ) — in ra để bảng này **không pass rỗng**.

| Nguồn | cols | ops | roots | framed | open | **ISSUES** |
|---|---|---|---|---|---|---|
| `builtin_usecase1_price_intel` | 8 | 18 | 0 | 0 | 18 | **0** |
| `builtin_usecase2_quality_audit` | 8 | 21 | 0 | 0 | 21 | **0** |
| `builtin_usecase3_fx_reconciliation` | 7 | 17 | 0 | 0 | 17 | **0** |
| `builtin_usecase4_inventory_audit` | 6 | 19 | 0 | 0 | 19 | **0** |
| `builtin_usecase5_web_export` | 7 | 14 | 0 | 0 | 14 | **0** |
| `builtin_usecase6_browser_download` | 0 | 4 | 0 | 0 | 4 | **0** |
| `builtin_usecase7_api_fetch` | 0 | 3 | 0 | 0 | 3 | **0** |
| `intake_schema_defs.INTAKE_EXAMPLE` (build thật) | 8 | 7 | 1 | 1 | 6 | **0** |
| `intake_schema_defs._BRANCHED_DAG_EXAMPLE` (build thật) | 4 | 7 | 2 | **7** | 0 | **0** |
| `intake_schema_defs._BRANCH_OUTPUT_EXAMPLE` (build thật) | 3 | 6 | 1 | **5** | 1 | **0** |
| 15 × `templates/*.json` + 2 × `workforce_seed/packs/*.json` | — | **0** | 0 | 0 | 0 | **0** |
| `services/tests/fixtures/an_khoa_skill_spec.json` | 6 | 3 | 1 | **3** | 0 | **0** |
| **TỔNG** | | **139** | | **16** | **103** | **0** |

**Đọc bảng cho đúng (§12 — không tuyên bố quá bằng chứng):**
- **7 builtin usecase team: 0 chặn oan**, nhưng cả 7 **fetch-rooted** (không có upload ⇒ không có frame gốc) nên **100% fail-open** ⇒ chúng chứng minh "không đổi hành vi", **không** phải vùng phủ của đường mới. Test `test_every_builtin_usecase_team_passes_the_gate` **assert đúng điều đó** (`framed == 0 and fail_open == len(ops)`) để không ai đọc nhầm.
- Vùng phủ thật của đường mới nằm ở **định nghĩa build từ intake** (đúng hình production: `known_columns` chỉ tồn tại khi đã tải mẫu): **16 op framed, 0 issue**. `test_every_shipped_intake_example_passes_the_gate` assert `total_framed >= 10`.
- 15 template + 2 pack là flow **activity** (không có `skill_spec.operations`) ⇒ cổng cột không có gì để xét. Đã **assert** (`_ops_of(definition) == []`, `checked >= 17`) thay vì giả định, nên template tương lai có op sẽ bị test này ép đi qua.
- Golden usecase fixtures (`services/tests/fixtures/usecases/*`) dùng CHÍNH 7 builtin team ở trên (bảng 7 dòng đầu là chúng).
- `workforce_seed/packs` không có op nào ⇒ trùng kết luận handoff TD-0546.

**Bằng chứng chống chặn oan mạnh nhất:** gỡ "đệm siêu tập" của reconcile (§2.3 mục 2) làm **`_BRANCHED_DAG_EXAMPLE` (shipped) ĐỎ** — tức nếu không có bất biến siêu tập thì một intake example đang ship đã bị chặn oan (xem §4.1 mục D).

## 4. Bằng chứng kiểm thử

### 4.1 Đỏ-khi-gỡ (§13.3.4) — gỡ từng mảnh, chạy lại, phục hồi
Lệnh: `pytest services/tests/test_column_flow_gate.py services/tests/test_detect_column_gate.py -q -p no:logging`

| | Gỡ | Test đỏ |
|---|---|---|
| A | cổng activate về hợp toàn chuỗi (`available = set(known)`) | **6 đỏ** — `test_session_predicate_names_only_the_columns_gone_at_that_step` · `test_message_offers_both_halves_of_the_reconcile_pair` · `test_the_column_gate_is_the_only_blocker` · `test_a_stale_name_after_a_rename_needs_no_per_source_header` · `test_a_sibling_branch_cannot_borrow_the_other_branchs_column` · `test_a_union_only_run_degrades_instead_of_blocking` |
| B | lane readiness về hợp toàn chuỗi | **2 đỏ** — `test_readiness_lane_sees_the_same_stale_columns` · `test_readiness_lane_degrades_when_the_roots_are_not_named` |
| C | did_you_mean về 1 gợi ý | **1 đỏ** — `test_message_offers_both_halves_of_the_reconcile_pair` |
| D | bỏ đệm siêu tập của reconcile | **5 đỏ** — `test_a_root_is_exact_only_when_it_is_the_only_one` · `test_root_declarations_are_counted_not_deduped` · `test_a_union_only_run_degrades_instead_of_blocking` · **`test_every_shipped_intake_example_passes_the_gate` (chặn oan thật)** · `test_detect_column_gate.py::test_session_predicate_reaches_the_model_as_the_only_blocker` |
| E | đếm root sau khi dedupe tên (lỗi multi-sheet §2.3) | **1 đỏ** — `test_root_declarations_are_counted_not_deduped` |
| — | phục hồi | **61 passed** (lúc kiểm; nay 62 sau khi thêm test binding output-name) |

> C ban đầu KHÔNG đỏ vì assert đầu tiên của tôi quá lỏng (cả câu message đã chứa 2 nửa qua danh sách cột). Đã siết thành ghim chính xác cụm `“so_tien” → “so_tien_left” / “so_tien_right”` rồi mới đỏ — ghi lại vì đúng là một lần tự bắt lỗi test yếu.

### 4.2 Exit gate (đúng lệnh trong task)
```
PW=$(docker inspect agentos-test-pg --format '{{range .Config.Env}}{{println .}}{{end}}' | sed -n 's/^POSTGRES_PASSWORD=//p')
AGENTOPS_TEST_PG_URL=postgresql://agentos:$PW@127.0.0.1:5434/agentos_test .venv/bin/python -m pytest \
  services/tests/test_column_flow_gate.py services/tests/test_detect_column_gate.py \
  services/tests/test_contract_validator*.py services/tests/test_intake_column*.py \
  services/tests/test_intake_activate_gate.py services/tests/test_group_key_reconcile.py \
  services/tests/test_intake_fetch_columns.py services/tests/test_intake_vietnamese_source_grounding.py \
  -q -n 4 -p no:logging
⇒ 243 passed, 5 skipped — 0 failed
```
(5 skip = các test đọc file mẫu FAF001 thật, **gitignored, không có trên máy này** — xem §4.3 để biết vì sao verdict của chúng không đổi.)

| Yêu cầu exit gate | Test | Kết quả |
|---|---|---|
| shape `rename→reconcile→detect`, `abs(so_tien - so_tien_ghi) > 1000` ⇒ `COLUMN_NOT_IN_SAMPLE` đúng `so_tien_ghi` + `so_tien` (đã thành `_left`/`_right`) | `test_session_predicate_names_only_the_columns_gone_at_that_step` | ✅ 1 issue, `where = step:check_diff:op:findings`, detail nêu đúng 2 tên |
| did_you_mean `so_tien_left/so_tien_right` | `test_message_offers_both_halves_of_the_reconcile_pair` | ✅ ghim cụm `“so_tien” → “so_tien_left” / “so_tien_right”` |
| predicate đúng `col['_match'] != 'match'` ⇒ 0 issue | `test_the_grounded_predicate_stays_clean` (+ `test_the_repaired_predicate_the_message_points_at_is_clean`) | ✅ 0 issue cả khi có và không có `source_columns` |
| 2 nhánh song song, mỗi nhánh giữ cột riêng ⇒ không chặn | `test_a_sibling_branch_cannot_borrow_the_other_branchs_column` | ✅ nhánh đọc cột của nhánh khác bị bắt; chuỗi sửa lại ⇒ 0 issue |
| op không mô hình ⇒ fail-open | `test_an_unmodelled_op_fails_open_for_its_branch_only` | ✅ `(framed, fail_open) == (2, 1)`, 0 issue |
| 7 builtin usecase team + template/pack/golden ⇒ 0 chặn oan, có assert chống rỗng | `TestNoFalseBlockOnShippedFlows` (4 test) | ✅ §3 |
| ruff | `ruff check` trên 5 file | ✅ All checks passed |
| guardrails 0 BLOCKED | `bash scripts/lint-guardrails.sh` (whole-repo) | ✅ `PASSED WITH WARNINGS: 61 warning(s)`, **0 BLOCK**, không warning nào thuộc 5 file này (61 = y nguyên số của handoff TD-0546 ⇒ có sẵn) |
| secret scan | `scripts/secret-scan.sh` trên 5 file | ✅ `BLOCK=0 WARN=0 INFO=0 — CLEAN` |
| mọi file ≤ budget / ceiling | §2.0 | ✅ 341 / 300 / 634 (= trần ratchet) / 316 / 674 |

### 4.3 A/B tương đương cho chuỗi intake-verb (vì 5 test FAF001 bị skip)
File mẫu FAF001 thật là **customer data gitignored**, không có trên máy này ⇒ `test_real_faf001_chain_unresolved_columns` **skip**, nên tôi **không** được nói "đã verify" nó. Thay vào đó tôi chạy **A/B trực tiếp**: cài lại nguyên văn vòng lặp union **CŨ** và so với `unresolved_columns` mới trên cùng chuỗi FAF001 + header tổng hợp 37 cột:

| Chuỗi | mới | cũ | |
|---|---|---|---|
| FAF001 (4 op intake-verb) | 12 phantom, đúng thứ tự `_PHANTOM` | giống hệt | **SAME** |
| `derive MAP → group by MAP` | `[]` | `[]` | **SAME** |
| `derive CL → filter CL` | `[]` | `[]` | **SAME** |
| lowered `rename→reconcile→detect` ở lane phẳng (không nêu root) | `[]` | `[]` | **SAME** (fail-open — §6 mục 2) |

⇒ Chuỗi intake-verb (không ref) đi **đúng đường union cũ**; verdict FAF001 không đổi.

### 4.4 Full suite — so danh sách failed TRƯỚC/SAU

| | Baseline (trước khi sửa) | Sau khi sửa |
|---|---|---|
| Lệnh | `pytest services -q -n 4 -p no:logging` | giống hệt |
| Log | `tmp/t15-baseline.txt` (08:10→08:22, TRƯỚC khi tôi sửa gì) | `tmp/t15-after.txt` (08:41→08:53) |
| Kết quả | **82 failed · 12915 passed · 69 skipped · 44 errors** (687 s) | **82 failed · 12962 passed · 69 skipped · 44 errors** (679 s) |

So danh sách (`comm` trên danh sách `FAILED`+`ERROR` đã sort — `tmp/t15-baseline-failed.txt` vs `tmp/t15-after-failed.txt`, **126 dòng mỗi bên**):

- **NEW FAILED/ERROR: 0** · **FIXED: 0** · hai danh sách **GIỐNG HỆT NHAU**.
- `passed` **+47**, khớp chính xác: **27** test mới của T-15 có lúc chạy (file nay 28 — test `test_a_step_output_whose_name_differs_from_the_op_id_still_resolves` thêm sau khi lượt chạy đã collect) **+ 20** test của file T-14 `services/tests/test_reground_ops.py` (`pytest --collect-only` ⇒ 28 và 20, tổng 48).
- ⇒ **T-15 KHÔNG thêm net-new failure**; và trong lượt này **T-14 cũng không**.

⚠️ **Nhiễu đã biết, ghi rõ theo yêu cầu task:** T-14 chạy **song song trên CÙNG working tree** và đã sửa `services/runtime/ai/team_compose.py`, `services/api/teams_draft_mutations.py`, thêm `services/runtime/ai/_reground_ops.py` + `services/tests/test_reground_ops.py` (mtime 08:27–08:28, tức **sau** baseline và **trong** lượt sau). Vì danh sách failed/error giống hệt baseline nên không cần phân bổ lỗi; nếu lượt sau có failed mới thì chỉ những test chạm 5 file §7 mới tính cho T-15.

### 4.4b Các consumer rộng hơn của cổng cột (ngoài exit gate)

```
pytest services/tests/test_report_projection.py services/tests/test_synth_detect_grounded.py \
       services/tests/test_intake_builder.py services/tests/test_intake_ref_lineage.py \
       services/tests/test_routes_intake.py services/tests/test_teams_unified_flow_be.py \
       services/tests/test_filter_complement_check.py -q -n 4 -p no:logging
⇒ 285 passed · 8 failed · 3 errors
```
**Cả 11 failed/error đều CÓ SẴN** — đã đối chiếu từng cái với `tmp/t15-baseline-failed.txt` (`grep -c` = 1 cho từng tên, 2 cho test parametrize 2 ca): `test_intake_builder::test_three_report_specs_are_schema_valid` (schema enum `json`), `::test_batch_resolution_converges_to_zero_unresolved` (đếm DEAD_END_STEP), 6 × `test_routes_intake::TestSampleColumns::*`, 3 × `TestSessionSourceText::*` (error setup). Không liên quan cột/frame, không sửa ngoài scope (§10).

## 5. Quyết định tự chọn (ghi để B soát)

1. **`source_columns` là một kwarg TÙY CHỌN mới trên `contract_validate` + 2 hàm cổng, chưa có caller production.** Lý do: với **≥2 nguồn có header khác nhau**, `known_columns` (hợp qua slot) **không thể** tách lại thành từng nguồn từ bên trong cổng — và nếu cứ coi hợp đó là header của từng nhánh thì reconcile sẽ **chặn oan** (đã chứng minh: 2 file có cột trần khác nhau, predicate đúng vẫn bị báo). Hai caller duy nhất đang truyền `known_columns` là `services/api/_intake_helpers.py:296` và `services/api/_teams_contract.py:346` — **ngoài FILES TO WRITE** của T-15, nên chỉ nối seam, không tự wire. **Hệ quả thật**: chuỗi **1 nguồn** đã được bảo vệ ngay hôm nay **không cần wire gì** (test `test_a_stale_name_after_a_rename_needs_no_per_source_header`); chuỗi **≥2 nguồn** (đúng ca `ts_45bb979435d7`) cần 1 dòng wiring ở 2 file API đó → **xin B cấp phép file** (nợ đề xuất §6 mục 1).
2. **Giữ code `COLUMN_NOT_IN_SAMPLE`, không mint code mới** — cùng lý do TD-0546 §5.1: blocking-ness do `_HARD_CONTRACT_CODES` ở `services/api/_teams_contract.py` quyết định (ngoài FILES TO WRITE). Code mới ⇒ non-blocking ⇒ phản hồi T-2 không thấy ⇒ mất mục đích.
3. **Lane readiness (`unresolved_columns`) KHÔNG đoán root.** Nó nhận **danh sách op PHẲNG** (`_intake_column_gate._definition_ops`) nên không phân biệt được "ref upload gốc" với "ref producer mà tôi không resolve được"; đoán "root" sẽ **chặn oan bảng checklist người dùng** mỗi khi tên output của step khác id op cuối (có thật: `_intake_build_checks` 3 output, `_intake_build_parts` dùng `out_name`). Chọn phương án an toàn: ref không resolve ⇒ **union (fail-open)**. Khác biệt mức chặt giữa 2 lane được **chốt bằng test** `test_readiness_lane_degrades_when_the_roots_are_not_named` để không ai tưởng là bug im lặng.
4. **`contract_validator.py` bị nén để đúng trần ratchet 634 LOC** (`scripts/.code-health-size-baseline.tsv`): gộp 2 tham số trên một dòng, gọn lại docstring + comment của **chính khối tôi sửa**, gọi hàm 3 dòng. **KHÔNG nâng trần baseline** (§6.2 cấm phình), **KHÔNG format ngoài vùng sửa** (§13.2). File còn **0 dòng dư** — ai thêm vào file này sau phải tách, không nới ratchet.
5. **did_you_mean 2 gợi ý cho MỌI finding**, không chỉ ca reconcile — giới hạn theo kind sẽ là `if kind == "reconcile"` trong hàm phát message, đúng anti-pattern §0 (vá per-case).

## 6. Nợ kỹ thuật cần ghi (KHÔNG tự sửa `TECHDEBT.md` — ngoài FILES TO WRITE)

Xin B/owner ledger 1 dòng đóng + 2 dòng mới:

1. **TD-0568 → `Done`** + evidence: *"Cổng cột đi theo từng frame (`_intake_column_flow.ColumnFlow` + `columns_after_op`), union giữ làm fail-open từng nhánh; bắt đúng `so_tien`/`so_tien_ghi` sau rename+reconcile, nhánh song song không trộn cột; 28 test `services/tests/test_column_flow_gate.py`, đỏ-khi-gỡ 5 nhóm; impact: 7 builtin team + 3 intake example + 15 template + 2 pack + 1 fixture = 0 chặn oan (16 op đi đường frame)."*
2. **Nợ MỚI (P2, `api`)** — *chưa wire `source_columns` cho cổng cột*: `contract_validate(..., source_columns=…)` đã có seam nhưng 2 caller production (`services/api/_intake_helpers.py:296` `readiness_checklist`, `services/api/_teams_contract.py:346`) vẫn chỉ truyền hợp `known_columns`, nên chuỗi **≥2 nguồn khác header** (ca `ts_45bb979435d7`) vẫn degrade (0 issue, không chặn oan nhưng cũng chưa bắt). Fix: lấy map **theo từng slot** từ `intake_spec.sample_columns` (đã có `services/runtime/ai/sample_source_binding.py` + `services/api/_intake_column_gate.known_sample_columns` đọc đúng chỗ đó) rồi truyền `source_columns={<ref upload>: header}`; cần ánh xạ slot → tên ref upload (`<slug>_upload`). **Đã kiểm, không suy đoán:** với `source_columns` truyền tay, cổng bắt đúng 1 issue; không truyền thì 0 issue.
3. **Nợ MỚI (P3, `api`)** — *lane readiness nhận op phẳng*: `_intake_column_gate._definition_ops` làm phẳng ops nên `unresolved_columns` không thấy khai báo input/wiring của step ⇒ không xác định được root ⇒ kém chặt hơn cổng activate (§5 mục 3). Fix: truyền `definition` (hoặc `steps`) thay vì danh sách op phẳng để cả 2 lane dùng cùng `declared_root_refs`.

## 7. File đã đổi (drift check §13.4 — khớp đúng FILES TO WRITE, không thêm)

| File | Loại |
|---|---|
| `services/runtime/ai/_intake_column_flow.py` | **A** — leaf mới: engine luồng cột theo frame (được task cho phép tách) |
| `services/runtime/ai/intake_column_thread.py` | M — 2 lane đi theo frame + union làm fail-open; message theo frame; did_you_mean 2 gợi ý |
| `services/runtime/ai/contract_validator.py` | M — thêm `source_columns` + truyền xuống cổng cột (nén về đúng 634 LOC) |
| `services/runtime/ai/intake_column_check.py` | M — **chỉ docstring**: nói đúng rằng DROP do mô hình frame bắt (trước ghi "caught by the run engine") |
| `services/tests/test_column_flow_gate.py` | **A** — 28 test, 5 nhóm |
| `docs/_handoff/v3-stage3-unblock-T-15-done.md` | **A** — file này |

**KHÔNG đụng** (thuộc T-14 song song / ngoài phạm vi): `_synth_params.py` (chỉ đọc `columns_after_op`), `team_compose.py`, `chat_worker_tools.py`, `teams_draft_mutations.py`, `scripts/.code-health-size-baseline.tsv`, `docs/techdebt/TECHDEBT.md`, `services/api/*`.
Thay đổi của T-14 có trong `git status` cùng tree (`team_compose.py`, `teams_draft_mutations.py`, `_reground_ops.py`, `test_reground_ops.py`) **không phải của T-15**.

Không commit, không push, không deploy.
