# v3-stage3-unblock — T-1 (O-1a) DONE

> Spec: `docs/specs/v3-stage3-unblock.html` (B duyệt 2026-10-18 18:02, câu 1 = **C**) · §Requirements **O-1** · §Design **O-1a** · §Tasks **T-1**
> Vào từ: `docs/_handoff/v3-fix-teach-done.md` §6 (**G-5**, đã tới luật 2 lần §13.3.6 ⇒ đổi cách tiếp cận)
> Thành phần harness: **Context** (ground luật người dùng vào header thật) + **Validation**. KHÔNG "làm LLM đúng hơn" (§0 bất biến 2).
> KHÔNG commit, KHÔNG push, KHÔNG deploy (đúng yêu cầu).

## 0. Kết quả một dòng

Luật người dùng nói bằng lời giờ được composer dựng thành **bước kiểm tra có điều kiện thật** một cách **tất định**: ngưỡng vào `reconcile.tolerance`, hai cột tiền khác tên được bắc bằng **bước `transform rename` có sẵn**, predicate `detect` trỏ vào cột **reconcile thật sự sinh ra** (`col['_match']`). Cổng kích hoạt từ `NEEDS_REFINEMENT step:op_1_detect` → **0 contract issue**; và vẫn **chặn y như cũ** khi luật không có ngưỡng có cấu trúc. 4 nhóm đều có test **đỏ-khi-gỡ đã chứng minh bằng lệnh**.

## 1. FILES WRITTEN (đúng danh sách được phép — không chạm file ngoài)

| File | LOC (budget) | Việc |
|---|---|---|
| `services/runtime/ai/_job_analyzer_schema_parts.py` | 111 (500) | **mới**: `CHECK_COLUMN_ROLES`, `CHECK_OPS`, `BUSINESS_RULE_CHECK_SCHEMA`, `BUSINESS_RULE_ITEM_SCHEMA` — MỘT item schema cho cả 2 tool |
| `services/runtime/ai/job_analyzer.py` | 440 (500) | `business_rules.items` → `BUSINESS_RULE_ITEM_SCHEMA` (bỏ bản inline) |
| `services/runtime/ai/analysis_refiner.py` | 146 (500) | `business_rules.items` từ `{"type":"object"}` trơn → `BUSINESS_RULE_ITEM_SCHEMA`; +1 mục prompt "rule có ngưỡng số ⇒ điền `check`" |
| `services/runtime/ai/_synth_params.py` | **498** (500) | `rule_check` · `amount_diff_check` · `reconcile_tolerance` · `detect_predicate_from_rule` · `detect_checks_from_rules` · `reconcile_rename_map` · `columns_after_op` (+ `ordered_union`, `_column_ref`, `_reconcile_output_columns`, `_transform_output_columns`); `synthesize_op_params` nhận `available_columns` |
| `services/runtime/ai/team_compose.py` | 486 (500) | chèn skill `op_{idx}_align` (`transform rename`) trên nguồn phải trước reconcile; thread `available_columns` qua `columns_after_op` |
| `services/runtime/ai/intake_column_check.py` | **500** (500) | `produced_columns`: nhánh `reconcile` (`_match` + cặp `{f}_left`/`{f}_right`) |
| `services/tests/test_synth_detect_grounded.py` | 458 (800) | **mới** — 21 test, 4 nhóm đỏ-khi-gỡ + boundary trace chạy op thật |

> ⚠️ Nén tài liệu để vào trần LOC: `_synth_params.py` và `intake_column_check.py` đều đã sát trần (498/500 và 500/500) **không có dòng baseline**. Lát sau chạm 2 file này phải tách file trước khi thêm code → đã ghi **TD đề xuất** ở §6.

## 2. Hợp đồng / shape MỚI

### 2.1 `business_rules[].check` (tuỳ chọn, additive)

```jsonc
// business_rules[] item — thêm DUY NHẤT field "check", KHÔNG nằm trong "required"
{
  "id": "br_1", "condition": "chỉ báo chênh lệch trên 1.000 đồng",
  "action": "báo cáo", "priority": 1,
  "check": {                                  // tuỳ chọn
    "column_role": "amount_diff" | "amount" | "date" | "count",   // CHECK_COLUMN_ROLES
    "op":          "gt" | "gte" | "lt" | "lte" | "eq" | "ne",     // CHECK_OPS
    "value":       1000,                      // number (bool bị từ chối)
    "unit":        "VNĐ"                      // tuỳ chọn, CHỈ để hiển thị
  }
}
```

- **MỘT schema** `BUSINESS_RULE_ITEM_SCHEMA` dùng chung cho `job_analyzer.submit_analysis` **và** `analysis_refiner.submit_refined_analysis` (`chat_worker_tools` import `_REFINE_TOOL` verbatim ⇒ lane chat nhận luôn). Test hợp đồng ép `is` cùng object ⇒ không thể drift (y như `DATA_SOURCE_ITEM_SCHEMA`, bài học G-4).
- **Back-compat:** `check` không `required`; mọi consumer `business_rules` hiện có (`rule_coverage`, `analysis_confidence`, `work_chain`, `_chat_worker_prompt`, `_teams_contract`, `spec_generator`…) đọc phòng ngự ⇒ KHÔNG sửa consumer nào.
- **Tiếng Việt / không parse văn xuôi:** số do model đã đọc câu điền vào; `_synth_params` KHÔNG parse `condition`.

### 2.2 `detect` predicate — shape mới của `checks[]`

```jsonc
// TRƯỚC (mọi trường hợp)
{"checks": [{"id": "chk_1", "predicate": "expr: True", "severity": "warn"}]}

// SAU, khi có check ground được
{"checks": [{"id": "chk_1", "predicate": "expr: col['_match'] != 'match'", "severity": "warn"}]}
{"checks": [{"id": "chk_1", "predicate": "expr: col['Số tiền'] >= 5000000", "severity": "warn"}]}
```

- **Luôn dùng dạng `col['<header>']`, KHÔNG dùng tên trần.** ⚠️ **Phát hiện quan trọng, khác mô tả trong spec §Design:** spec ghi predicate là `expr: _match != 'match'` — **dạng đó CHẠY KHÔNG ĐƯỢC**: `expr_engine.check_expr` raise `ExprSecurityError: private/dunder name not allowed: '_match'` (verify bằng lệnh, §3). Dạng `col['_match'] != 'match'` qua được `check_bool_expr` + `row_mask` và `_identifiers_in_expr` vẫn đọc ra `_match` ⇒ cổng cột vẫn thấy tham chiếu. Dạng `col[…]` cũng xử lý luôn header có dấu/khoảng trắng (`'Số tiền'`) ⇒ một dạng duy nhất, không rẽ nhánh.
- **Ghép đôi tất định ngưỡng ↔ predicate:** `amount_diff` ⇒ số vào `reconcile.tolerance`, predicate chỉ còn "cái gì reconcile không gọi là match". Cả hai đọc **cùng một hàm** `amount_diff_check` ⇒ không thể lệch nhau.
- **Role `amount`/`count`** ⇒ chọn **cột thật** xếp hạng theo token của role trong `available_columns`; không có cột khớp ⇒ `None`.
- **Role `date`** ⇒ `None` (so ngày với một số trơn không có nghĩa trung thực) ⇒ giữ scaffold + `NEEDS_REFINEMENT`. Enum giữ theo spec.
- **Từ chối khi mơ hồ (fail-loud, không đoán):** 2 rule `amount_diff` khác ngưỡng ⇒ `amount_diff_check=None` ⇒ `tolerance=0` **và** không sinh predicate (một reconcile chỉ có một tolerance). `lt/lte/eq/ne` cho `amount_diff` ⇒ không có nghĩa tolerance ⇒ cũng không sinh predicate.
- **`gte` chính xác, không lệch biên:** reconcile dùng `abs(diff) > tolerance` (strictly greater) nên `gte 1000` ⇒ `tolerance = math.nextafter(1000, -inf)`; `gt 1000` ⇒ `1000`.

### 2.3 Bước `transform rename` bắc cột khác tên (op có sẵn, KHÔNG đổi hợp đồng `reconcile`)

```jsonc
// skill op_0_align — hiện trong "Các bước xử lý", user sửa được
{"id": "op_align_0", "kind": "transform", "input_ref": "so_ke_toan_noi_bo_data",
 "params": {"rules": [{"type": "rename", "map": {"so_tien_ghi": "so_tien"}}]}}
// reconcile đọc OUTPUT của nó
{"kind": "reconcile", "params": {"key": ["ref"], "compare_fields": ["so_tien"],
  "tolerance": 1000, "key_normalize": ["trim","upper","strip_leading_zeros"],
  "left_ref": "sao_ke_ngan_hang_data", "right_ref": "op_0_align_out"}}
```

Graph thật (đã verify): `so_ke_toan_noi_bo → op_0_align → op_0_reconcile → op_1_detect → report_output → notify_0`; node label `An Phúc`, desc **"Đổi tên cột: so_tien_ghi → so_tien"**.

**Điều kiện nổ (bảo thủ, `{}` khi mơ hồ):** chỉ khi luật có **`amount_diff` check** (đó là lý do duy nhất của bước này — tolerance mà không có gì để so thì vô dụng) **và** đúng 2 header đã biết **và** chưa có cột tiền cùng tên. Ghép theo **hạng** token tiền từng bên, bỏ cặp nào khiến rename trùng tên (op đã fail-closed).

> **Quyết định tự chọn (ghi rõ):** spec §Design không nói bước rename có điều kiện. Em **gate nó theo `amount_diff` check** vì (a) đó chính là mục đích của bước, (b) nhờ vậy **không analysis cũ nào đổi shape** — cụ thể giữ xanh `test_sample_source_binding.py::test_reconcile_joins_on_a_column_the_files_actually_have` (đang ghim `compare_fields == []` là câu trả lời trung thực khi chưa ai nêu ngưỡng). KHÔNG nới/sửa test đó (file ngoài danh sách). Nếu B/orchestrator muốn rename vô điều kiện ⇒ phải cập nhật test đó (patch sẵn ở §6 IR-2).

### 2.4 `produced_columns(reconcile)` (chính xác, không permissive)

```python
produced_columns({"kind":"reconcile","params":{"key":["ref"],"compare_fields":["so_tien"]}})
# -> {"_match", "so_tien_left", "so_tien_right"}     (key joined ON ⇒ giữ tên trần)
```

### 2.5 `synthesize_op_params` — tham số mới

`synthesize_op_params(kind, *, mission="", business_rules=None, source_headers=None, available_columns=None)` — thuần additive keyword; `operation_synthesizer._mock_synthesize` (4 call site) không đổi.
`columns_after_op(op, input_columns) -> list[str] | None` = cột **chính xác** tại input bước sau (hợp đồng **khác** `intake_column_check.produced_columns` vốn PERMISSIVE: sinh code cần chính xác, cổng cần permissive — đã ghi rõ trong docstring). Không mô hình hoá được ⇒ `None` ⇒ bước sau rơi về scaffold + cổng chặn, KHÔNG đoán cột.

## 3. Bằng chứng (lệnh thật, §12)

### 3.1 Phát hiện `_match` trần bị engine từ chối
```
$ .venv/bin/python -c "from services.runtime.specs.expr_engine import check_bool_expr; check_bool_expr(\"_match != 'match'\")"
ExprSecurityError: private/dunder name not allowed: '_match'
$ ... check_bool_expr("col['_match'] != 'match'")      → OK
$ row_mask(df, "expr: col['_match'] != 'match'")       → [False, True, True]
```

### 3.2 Cổng kích hoạt: trước/sau trên CÙNG analysis
```
WITH check     codes=[]                      ← kích hoạt được
WITHOUT check  codes=['NEEDS_REFINEMENT']    ← where=step:op_1_detect:op:op_detect_1 (y như cũ)
```
Không có `COLUMN_NOT_IN_SAMPLE` ở cả hai nhánh (`known_columns` = union 7 header thật).

### 3.3 Boundary trace một giá trị (1000) qua op THẬT (§8.5)
`transform rename → reconcile → detect` với params do composer sinh:
```
tolerance=1000  : A1 match · A2 mismatch(5000↔6500) · A3 match(7000↔7000.5) · A4 missing_right
                  findings → ['A2']
tolerance=0     : A3 cũng mismatch → findings ['A2','A3']   ← đúng hành vi user muốn đổi
```

### 3.4 Test đỏ-khi-gỡ — **chứng minh bằng lệnh cho CẢ 4 NHÓM**

| Nhóm | Cách gỡ | Kết quả |
|---|---|---|
| **ngưỡng** | `"tolerance": reconcile_tolerance(business_rules)` → `"tolerance": 0` | **3 failed**: `test_threshold_reaches_reconcile_tolerance`, `test_the_threshold_the_user_said_changes_the_reported_rows` (+1) |
| **rename** | `reconcile_rename_map` luôn `return {}` | **2 failed**: `test_differently_spelled_amount_columns_are_bridged_by_a_rename_step`, `test_the_threshold_the_user_said_changes_the_reported_rows` |
| **predicate** | `detect` trả lại scaffold `expr: True` cố định | **2 failed**: `test_check_step_gets_a_grounded_predicate_and_activate_stops_refusing`, `test_the_threshold_the_user_said_changes_the_reported_rows` |
| **produced_columns** | xoá nhánh `if kind == "reconcile"` | **1 failed**: `test_produced_columns_models_the_reconcile_outputs` |

Khôi phục từ backup sau mỗi lần gỡ ⇒ `21 passed`.

### 3.5 Exit gate
```
pytest test_synth_detect_grounded.py test_team_composer.py test_teams_unified_flow_be.py \
       test_sample_source_binding.py test_spec_output_deliverable_exclusion.py -q -n 2
→ 125 passed, 2 warnings
```
(baseline trước khi sửa: 104 passed · +21 test mới, **0 test cũ bị sửa/nới**)

### 3.6 Lan toả — 0 net-new failure
`pytest` 36 file liên quan (`_synth_params`/`team_compose`/`intake_column_*`/`job_analyzer`/`analysis_refiner`/`propose_team`/`business_rules`): **710 passed**, 5 đỏ.
**Cả 5 đỏ là PRE-EXISTING**, chứng minh trên `git worktree add --detach tmp/wt-t1-head HEAD` sạch (cùng tập, cùng số):
- `test_spec_workflow.py::TestCrossStepWiring::test_divergent_input_wired_to_sole_dependency_output` (1 failed) + 2 ERROR (`test_orphan_spec_logs_warning`, `test_ambiguous_fanin_left_bare_and_logged`) — HEAD: `1 failed, 27 passed, 2 errors`; nhánh: y hệt.
- `test_intake_extractor.py::test_mock_doisoat_chain_builds_end_to_end`, `test_extraction_validation_grounding.py::test_field_states_demote_fabrication_without_hiding_it`, `test_report_output_validation.py` (2) — HEAD: `4 failed, 100 passed`; nhánh: y hệt.
⇒ **Nhánh KHÔNG thêm net-new failure.** Worktree đã `git worktree remove --force`.

### 3.7 Cổng chất lượng code
```
ruff check <7 file của T-1>                 → All checks passed!
lint-guardrails.sh                          → chỉ còn 1 BLOCKED: services/api/routes_sessions.py (402>400) — file của T-5, KHÔNG phải của T-1
secret-scan.sh <7 file của T-1>             → BLOCK=0 WARN=0 INFO=0 CLEAN
LOC                                         → mọi file ≤ budget (bảng §1)
```
> Ghi nhận trạng thái chung của working tree (các lát song song, không thuộc T-1): `services/api/routes_sessions.py` 402>400 (T-5) và trước đó `routes_workflows.py` 588>584 (T-4) từng BLOCKED — orchestrator cần kiểm ở cổng stage.
> 2 lỗi ruff `F401` ở `intake_from_columns.py` + `spec_workflow.py` cũng **pre-existing trên HEAD** (đã đối chiếu `git show HEAD:…`), không thuộc T-1.

## 4. §13.1 — vị trí · khuôn · canonical path · hợp đồng biên

- **Canonical path tái dùng (không mở đường thứ hai):** param op vẫn CHỈ qua `synthesize_op_params`; op→skill vẫn CHỈ qua `_skill_factory.op_to_skill` (bước align dựng y khuôn `op_{idx}_premerge` đã có ngay cạnh); cột thật vẫn qua `sample_source_binding` (AD-5) → `_headers_by_output_ref`; op `transform rename` + `reconcile.tolerance` + `detect.checks[].predicate` đều là **param/op đã tồn tại**; `grounded_reconcile_columns` **giữ nguyên luật trung thực "chỉ cột cùng tên"**.
- **KHÔNG đổi hợp đồng op nào:** không thêm `compare_pairs`, không op mới, không schema op mới ⇒ không regen contract, không sửa validator / FE picker / golden.
- **Hợp đồng biên đã đọc cả hai phía:**
  | Biên | Phía A | Phía B | Verify |
  |---|---|---|---|
  | tool schema ↔ consumer analysis | `_ANALYZE_TOOL` / `_REFINE_TOOL` | `rule_coverage`/`analysis_confidence`/`work_chain`/`team_compose`/`_teams_contract` | `check` optional ⇒ 0 consumer đổi; test `is`-identity ghim 1 schema |
  | `reconcile` out ↔ `detect` in | `operations/reconcile.py:120` (`_match`, `{f}_left/_right`) | predicate sinh ra + `produced_columns` + `_thread_known_after_op` | chạy op thật §3.3; `unresolved_columns` = `[]` (phantom thật vẫn đỏ) |
  | expr engine ↔ predicate sinh ra | `expr_engine.check_expr` (chặn `_`-prefix) | `_column_ref` → `col['…']` | §3.1 |
  | composer ops[] ↔ FE "Các bước xử lý" | op `transform rename` | node/label/edge | §2.3 (node desc tiếng Việt, edge đúng) |
- **Không bịa:** mọi symbol (`RECONCILE_STATUS_COLUMN`, `row_mask`, `_identifiers_in_expr`, `op_to_skill`, `strip_expr_prefix`, `math.nextafter`) đã grep/đọc/chạy xác nhận.
- **Phạm vi tối thiểu:** không thêm cờ config, endpoint, trang, lib. Không sửa file ngoài danh sách.

## 5. Scope §Tasks T-1

| Deliverable | TT |
|---|---|
| ground bước detect tất định | ✅ `detect_predicate_from_rule` + `detect_checks_from_rules`, chạy thật, cổng về 0 issue |
| ngưỡng có cấu trúc | ✅ `business_rules[].check` (1 schema, 2 tool) → `reconcile.tolerance` |
| ghép cột so sánh khác tên bằng bước rename có sẵn | ✅ `reconcile_rename_map` + skill `op_{idx}_align`, hiện trong graph, user sửa được |
| nhánh `reconcile` cho `produced_columns` | ✅ `_match` + cặp `{f}_left/_right` (chính xác) |
| test đỏ-khi-gỡ **mỗi** nhóm | ✅ 4/4 chứng minh bằng lệnh (§3.4) |
| ruff sạch · guardrails 0 BLOCKED (file T-1) · LOC trong budget | ✅ (§3.7) |

## 6. INTEGRATION REQUEST (file NGOÀI danh sách — KHÔNG sửa, orchestrator áp)

### IR-1 · `services/runtime/ai/intake_column_thread.py` — bỏ nhân đôi hậu tố (P2, nên áp cùng stage)

**Vấn đề (đã đo):** `_thread_known_after_op` tính fan-out `{c}_left`/`{c}_right` trên `out` (= `known | produced_columns(op)`). Nay `produced_columns(reconcile)` đã trả `_match` + `so_tien_left/_right`, nên fan-out suffix **lần hai**:

```
known = {ref, ngay, dien_giai, so_tien}
hiện tại : n=19  → thêm 6 tên vô nghĩa: _match_left, _match_right,
                   so_tien_left_left, so_tien_left_right, so_tien_right_left, so_tien_right_right
```
Vô hại cho cổng (chỉ permissive thêm) nhưng **lọt vào picker**: `intake_column_provenance._emitted_columns` báo `known_after - known` là "cột bước này sinh ra" ⇒ user thấy 6 tên rác.

**Patch đề nghị (1 dòng — đã verify trả về đúng 13 tên như trước, không mất tên hợp lệ nào):**
```diff
     out = known | produced_columns(op)
     kind = str(op.get("op") or op.get("kind") or "").strip().lower()
     if kind == "reconcile":
-        out = out | {f"{c}_left" for c in out} | {f"{c}_right" for c in out} | {"_match"}
+        # fan-out permissive tính trên ``known`` (TRƯỚC produced_columns), vì produced_columns
+        # nay mô hình hoá CHÍNH XÁC cặp hậu tố của reconcile — suffix lần hai sinh tên rác
+        # (``so_tien_left_left``) rồi lọt vào picker provenance.
+        out = out | {f"{c}_left" for c in known} | {f"{c}_right" for c in known} | {"_match"}
     return out
```
Verify: `_thread_known_after_op({ref,ngay,dien_giai,so_tien}, reconcile_op)` → **13** tên, khớp hệt baseline trước T-1.

### IR-2 · `services/tests/test_sample_source_binding.py` — CHỈ cần nếu B muốn rename **vô điều kiện**

Hiện **KHÔNG cần** (đã gate theo `amount_diff` check ⇒ test đang xanh). Nếu sau này bỏ gate thì `test_reconcile_joins_on_a_column_the_files_actually_have` sẽ đỏ ở assert `params["compare_fields"] == []`, và phải sửa thành ghim hợp đồng MỚI (có bước rename + `compare_fields == ["so_tien"]`) — **không phải nới assertion**; luật trung thực của `grounded_reconcile_columns` vẫn do `test_grounded_columns_prefer_an_identifier_and_compare_shared_amounts` (cùng file) ghim.

### IR-3 · Nợ kỹ thuật đề xuất (ledger §10) — orchestrator ghi vào `docs/techdebt/TECHDEBT.md`

| Sev | Area | Mô tả | Fix đề xuất |
|---|---|---|---|
| P2 | api | `_synth_params.py` **498/500** và `intake_column_check.py` **500/500**, không có dòng baseline ⇒ lát sau chạm 2 file này **bắt buộc tách trước khi thêm code** | tách `columns_after_op` + helper cột sang `services/runtime/ai/_op_columns.py`; tách phần `produced_columns` sang `intake_column_produced.py` (cùng khuôn re-export cuối module như `intake_letter_refs`/`intake_column_thread`) |
| P3 | api | `referenced_columns` **không phủ kind `detect`** ⇒ predicate của `detect` (kể cả cột phantom) không bị cổng cột kiểm. Nay detect đã có predicate thật nên đáng đóng, nhưng bật lên là **mở cổng mới** cho mọi flow đang chạy ⇒ ngoài scope T-1 | thêm nhánh `detect: checks[].predicate` vào `referenced_columns` + `resolve_transform_columns`, chạy lại parity/golden trước khi bật |
| P3 | api | `column_role: "date"` có trong enum nhưng không ground được (so ngày với number) ⇒ luật dùng role đó rơi về `NEEDS_REFINEMENT` | hoặc bỏ `date` khỏi enum, hoặc thêm `value_kind: "days"` để `date` có nghĩa số |

## 7. Những gì T-1 **chưa** làm (đúng scope, lát khác)

- **O-1b** (trả `contract_validate` về model trong cùng lượt) = **T-2**, file riêng (`_chat_contract_feedback.py`, `chat_worker_tools.py`) — không chạm.
- **E2E 5 lượt O-1 với model thật qua ingress kind** (`https://agentos.test:8443`, lane Playwright `teach`, ngưỡng ≥4/5) = **T-9 (Stage 4)**. T-1 chỉ chứng minh tầng tất định bằng unit + op thật + cổng contract; **chưa chạy** model thật — nói rõ để không overstate.
- Không `deploy-fast.sh`, không `kubectl`, không commit/push (đúng yêu cầu).

## 8. Lệnh tái lập

```bash
PW=$(docker inspect agentos-test-pg --format '{{range .Config.Env}}{{println .}}{{end}}' | sed -n 's/^POSTGRES_PASSWORD=//p')
AGENTOPS_TEST_PG_URL=postgresql://agentos:$PW@127.0.0.1:5434/agentos_test .venv/bin/python -m pytest \
  services/tests/test_synth_detect_grounded.py services/tests/test_team_composer.py \
  services/tests/test_teams_unified_flow_be.py services/tests/test_sample_source_binding.py \
  services/tests/test_spec_output_deliverable_exclusion.py -q -n 2 -p no:logging   # → 125 passed
.venv/bin/ruff check services/runtime/ai/_synth_params.py services/runtime/ai/_job_analyzer_schema_parts.py \
  services/runtime/ai/job_analyzer.py services/runtime/ai/analysis_refiner.py \
  services/runtime/ai/team_compose.py services/runtime/ai/intake_column_check.py \
  services/tests/test_synth_detect_grounded.py                                     # → All checks passed!
bash scripts/lint-guardrails.sh                                                     # → T-1 files: 0 BLOCKED
```
