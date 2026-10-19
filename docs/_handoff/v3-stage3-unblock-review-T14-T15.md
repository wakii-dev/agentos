# v3-stage3-unblock — Senior review T-14 + T-15 (rules §8.2–§8.8)

> Spec: `docs/specs/v3-stage3-unblock.html` §Open Questions **câu 10 = A**, **câu 11 = A** (B chọn 2026-10-19 08:07) · Changelog 2026-10-19
> Vào từ: `docs/_handoff/v3-stage3-unblock-T-14-done.md` · `…-T-15-done.md`
> Reviewer: senior architect · ROLE A-gate tầng 1 · 2026-10-19
> KHÔNG commit / KHÔNG push / KHÔNG deploy / KHÔNG chạm cụm kind (đúng yêu cầu). KHÔNG sửa `TECHDEBT.md`, KHÔNG sửa `docs/specs/**`.

## 0. VERDICT

| | Verdict | Lý do |
|---|---|---|
| **T-14** (câu 10 — dựng lại tham số tất định) | **SẴN SÀNG** sau bản vá của reviewer | 1 **P1 đã tự vá** (re-ground làm **chết cửa ghi phân tích** — regression so với trước T-14). Còn lại: cơ chế đúng tầng, đúng canonical path, idempotent, trong cùng giao dịch/CAS, trial stale, không LLM. 4 bản vá đều có test **đỏ-khi-gỡ**. |
| **T-15** (câu 11 — cổng cột theo từng bước) | **CHƯA SẴN SÀNG** — cần B | Engine đúng và an toàn, nhưng **chưa bắt được chính phiên đã sinh ra câu 11** (`ts_45bb979435d7`) trên đường production: `source_columns` là seam **không có caller**. Đo được: **1 issue** khi truyền, **0 issue** khi không. Hai file cần sửa (`services/api/_teams_contract.py`, `_intake_helpers.py`) **ngoài FILES** của cả T-15 lẫn review này ⇒ không tự vá, xin B cấp phép. |

Scan bảo mật: **CLEAN** (BLOCK=0 WARN=0 INFO=0). ruff: **All checks passed**. guardrails: **0 BLOCKED**. Không file nào trong FILES xuất hiện trong bất kỳ warning guardrail.

---

## 1. FINDINGS

| # | Sev | File:dòng | Mô tả | Action |
|---|---|---|---|---|
| F-1 | **P1** | `_reground_ops.py` `_compose` + `reground_draft` | Re-ground **làm hỏng cửa ghi phân tích** của người dùng (regression) | **Reviewer đã vá** + 3 test đỏ-khi-gỡ |
| F-2 | **P1** | `contract_validator.py:402,628` (seam) + 2 file API ngoài scope | Cổng cột **không bắt** ca motivating trên production (thiếu wiring `source_columns`) | **Cần B** — file ngoài FILES |
| F-3 | P3 | `_reground_ops.py` `_carry_node_state` | `parallel_groups` sắp xếp khác cửa ghi graph ⇒ cùng một graph serialize 2 kiểu | **Reviewer đã vá** + 1 test đỏ-khi-gỡ |
| F-4 | P3 | `_reground_ops.py` `_WIRING_PARAM_KEYS` | Guard wiring không phủ `params.input_ref` / `params.from` | Ledger (hiện **không tới được**) |
| F-5 | P3 | `_intake_column_flow.py` `ColumnFlow._frames` | Namespace frame là **toàn-chuỗi**, không theo bước | Ledger (đo: **không tới được** trên flow đang ship) |
| F-6 | P3 | `contract_validator.py` | 634/634 — **0 dòng dư** ở trần ratchet | Ledger: lần chạm sau phải tách module |
| F-7 | INFO | `_source_adapter` / `_intake_build_parts` (IR-4 của T-14) | op nguồn/báo cáo không có dấu vết | Đã kiểm: **vô hại trên thực tế** (xem §1.7) |

### 1.1 F-1 · P1 — re-ground làm chết cửa ghi phân tích (ĐÃ VÁ)

**Docstring hứa, code không giữ.** `reground_draft` ghi *"never raises, because a re-ground must not be able to block the user's analysis edit"*, nhưng `_compose` chỉ bắt `(KeyError, TypeError, ValueError)` và **không có guard nào** quanh `_structural_patch` / `_params_patch` / `_carry_node_state` / `project_specs_to_proposal`.

**Tới được, không phải lý thuyết.** `chat_requirement_change.prepare_analysis` chỉ assert *"analysis là object"* + **có mặt** các key bắt buộc — **không** kiểm shape của giá trị; và **không có** validate JSON-schema cho tool input ở đường chat worker (đã grep: 0 hit `jsonschema` trong `chat_worker*.py` / `chat_requirement_change.py`). Một model viết `data_sources` thành văn xuôi (chuyện LLM làm thường xuyên) đi thẳng tới `mutate_draft`:

```
services/runtime/ai/spec_inputs.py:71 in _is_generated_source
    if str(src.get("role") or src.get("origin") or "").lower() in (...)
AttributeError: 'str' object has no attribute 'get'
```

**Bằng chứng regression (lệnh thật):**

```
# cửa ghi THẬT, qua mutate_draft, analysis chỉ sai shape data_sources
WRITE FAILED: AttributeError 'str' object has no attribute 'get'
# CÙNG write với hook bị stub (= hành vi TRƯỚC T-14)
PRE-T-14 (hook stubbed) WRITE OK -> version 4 | analysis persisted: 'prose'
```

Tức một **enhancement best-effort** đang làm **thất bại một lệnh ghi vốn thành công**, và thất bại **bên trong row lock**. Vi phạm §0 bất biến 4 (degrade-to-resolvable).

**Đường thứ hai, DƯỚI composer** (nên không vá bằng cách nới `_compose` là đủ): draft có `team_proposal` không phải object (phiên cũ/hỏng) ⇒ `_structural_patch` `{**proposal}` ⇒ `TypeError: 'str' object is not a mapping`. Đã tái hiện với `"x"`, `["skills"]`, `7`.

**Bản vá (2 mảnh, 1 tầng):**
1. `_compose` bắt **mọi** exception — với re-ground thì composer nổ **chính là** "refuse" (đúng docstring của nó: *"or None when it refuses"*), và refuse đã có đường degrade sẵn.
2. **MỘT** boundary `except Exception` ở `reground_draft` phủ mọi đường bên dưới — không phải một type-list ở từng call site (§13.3.4: sửa một lần ở đúng tầng). Log `exc_info=True` (không nuốt im lặng), trả `{}` ⇒ op giữ khung, **cổng kích hoạt vẫn chặn** với nguyên nhân người dùng thấy được.

Theo đúng **khuôn có sẵn trong repo**: `_chat_contract_feedback.contract_feedback` (`except Exception:  # noqa: BLE001 - fail-open to NO verdict; the real gate still blocks`) và `_intake_helpers.readiness_checklist` (`# noqa: BLE001 - … never 500`). Guardrails không sinh warning mới.

### 1.2 F-2 · P1 — cổng cột chưa bắt ca motivating trên production (CẦN B)

`contract_validate(..., source_columns=…)` là kwarg **mới, tùy chọn, 0 caller production**. Hai caller truyền `known_columns` là `services/api/_teams_contract.py:346` và `services/api/_intake_helpers.py:296` — **ngoài FILES** của T-15 (T-15 handoff §5.1 + §6.2 nói rõ và xin ledger P2).

**Đo được trên chính shape phiên lỗi:**

```
roots: {'bank_upload': [ref, ngay, dien_giai, so_tien], 'ledger_upload': [ref, ngay_ghi, tai_khoan, so_tien_ghi]}
WITH    source_columns -> [('COLUMN_NOT_IN_SAMPLE', 'step:check_diff:op:findings')]
WITHOUT source_columns -> []
```

`ts_45bb979435d7` có **2 nguồn upload header khác nhau** ⇒ nhánh multi-root degrade về union cũ ⇒ **vẫn 0 issue**. Chuỗi **1 nguồn** thì được bảo vệ ngay hôm nay, không cần wiring (`test_a_stale_name_after_a_rename_needs_no_per_source_header`) — nhưng đó không phải ca đã sinh ra câu 11.

Đọc cho đúng: **engine ✅, độ phủ production ❌**. Test chốt ca phiên (`test_session_predicate_names_only_the_columns_gone_at_that_step`) **có truyền** `source_columns=SESSION_SOURCES`, nên nó chứng minh engine, **không** chứng minh đường chạy thật. Theo §8.3 thì deliverable của câu 11 **chưa 100% ✅**.

Việc còn lại (1–2 dòng, 2 file): lấy map theo slot từ `intake_spec.sample_columns` (`sample_source_binding` / `_intake_column_gate.known_sample_columns` đã đọc đúng chỗ đó), ánh xạ slot → tên ref upload (`<slug>_upload`), truyền `source_columns=`. T-15 đã kiểm bằng tay là nó bắt đúng.

### 1.3 F-3 · P3 — `parallel_groups` lệch cửa ghi (ĐÃ VÁ)

`_carry_node_state` truyền `sorted(_node_ids(out))`; `build_graph_operations_patch` (`teams_draft_mutations.py:343`) truyền **thứ tự graph**. `_find_parallel_groups` **giữ thứ tự input** trong mỗi nhóm ⇒ cùng một graph ra 2 biểu diễn khác nhau tùy cửa nào ghi sau. Đã đổi sang thứ tự graph + comment lý do.

Trung thực về mức ảnh hưởng: chuỗi đối soát composer dựng là **tuyến tính** ⇒ `parallel_groups == []` ⇒ hôm nay **không quan sát được**. Test vì vậy gọi `_carry_node_state` trực tiếp trên một graph có fan-out (`zeta`/`alpha`, thứ tự graph ngược thứ tự sorted) — không vacuous, và đỏ khi gỡ.

### 1.4 F-4 · P3 — guard wiring không phủ ref trong `params` (ledger)

`_WIRING_PARAM_KEYS = ("left_ref","right_ref")` + `op["input_ref"]` cấp op. Op dạng intake-verb mang ref ở `params.input_ref` / `params.from` (chính 2 chỗ `_intake_column_flow.op_data_refs` đọc). Với op như vậy `_wiring` so `(None, None, None)` ở cả 2 phía ⇒ coi là "wiring không đổi" dù chuỗi đã dịch ⇒ đúng cái silent-wrong mà guard sinh ra để chặn.

**Hiện KHÔNG tới được**: baseline/target đều từ composer classic (luôn dùng `input_ref` cấp op, hoặc `params.left_ref/right_ref`); op lane intake không có dấu vết và không khớp key. Không vá (§13.1.6 phạm vi tối thiểu) — ghi ledger để lần mở rộng sang lane intake không đạp vào.

### 1.5 F-5 · P3 — `ColumnFlow._frames` là namespace toàn-chuỗi (ledger)

`record()` / `leave_step()` bind op id, `op_id.output`, tên output và step id vào **MỘT** dict cho cả lượt đi; `enter_step` chỉ reset alias. Hai bước trùng op id hoặc trùng tên output ⇒ **writer cuối thắng** ⇒ ref sau có thể resolve sai frame (chiều: **có thể chặn oan**).

**Đo: không tới được trên flow đang ship.** Build thật 3 intake example:

```
INTAKE_EXAMPLE:   steps=7 dup_op_ids=[] dup_outs=[] dup_stepids=[] outs_vs_opids_clash=['report_file']
_BRANCHED_DAG:    steps=7 dup_op_ids=[] dup_outs=[] dup_stepids=[] outs_vs_opids_clash=['report_file']
_BRANCH_OUTPUT:   steps=6 dup_op_ids=[] dup_outs=[] dup_stepids=[] clash=['report_file_0','report_file_1']
```

Ca "tên output trùng id op" (`report_file`) đã được xử đúng bằng `if name in self._step_op_keys: continue`.

### 1.6 F-6 · P3 — `contract_validator.py` 634/634 (ledger)

Đúng trần ratchet (`scripts/.code-health-size-baseline.tsv`: `500 / 634`), **0 dòng dư**. T-15 nén **khối của chính nó** (2 param trên một dòng) thay vì nâng trần — đúng §6.2 (cấm phình) và đúng §13.2 (không format ngoài vùng sửa). Nhưng lần chạm sau **buộc** phải tách module; ghi ledger để không ai phải nén thêm.

### 1.7 F-7 · INFO — IR-4 (op nguồn/báo cáo không có dấu vết) vô hại

Đã kiểm thay vì giả định: `_is_rebuildable` **luôn** cần baseline (`if baseline is None: return False`), và khi có baseline thì op nguồn/báo cáo không-dấu-vết được xử bằng so params với baseline và **khớp**. Params của chúng cũng không suy ra từ `business_rules` ⇒ không có gì để dựng lại. Đề nghị hạ IR-4 từ P3 xuống **INFO/đóng**.

---

## 2. BỐN CÂU BẮT BUỘC (§8.2.5)

**(a) Có chỗ nào vá triệu chứng thay vì nguyên nhân, hoặc "case đặc biệt" cho một mẫu không? — KHÔNG.**
T-14 sửa ở **tầng Context**: chạy lại **chính composer** (`compose_team_from_analysis` → `synthesize_op_params`), không chép logic `_synth_params`, và **không hardcode shape khung** (`tolerance==0`, `expr: True`) — nên không drift khi composer đổi. T-15 thay mô hình union bằng mô hình frame trong **MỘT** engine; phần đệm siêu tập **chỉ cho `reconcile`** là thuộc tính của **phép toán** (outer-join + suffix làm mất tên trần), không phải ngoại lệ per-case; `_MAX_SUGGESTIONS=2` áp cho **mọi** finding thay vì `if kind == "reconcile"` (chính tác giả đã nêu lý do này ở §5.5). Bản vá của tôi cũng ở **một boundary**, không phải một `except` cho từng triệu chứng.

**(b) Có file/dòng nào không trace được về spec (drift)? — KHÔNG.**
`git status -- services/` đúng **9 file** của FILES, không thêm gì:
```
M services/api/teams_draft_mutations.py        M services/runtime/ai/contract_validator.py
M services/runtime/ai/intake_column_check.py   M services/runtime/ai/intake_column_thread.py
M services/runtime/ai/team_compose.py          ?? services/runtime/ai/_intake_column_flow.py
?? services/runtime/ai/_reground_ops.py        ?? services/tests/test_column_flow_gate.py
?? services/tests/test_reground_ops.py
```
0 cờ config mới, 0 endpoint mới, 0 op/kind mới, 0 lib mới, 0 trang/tab mới. Hai thứ **có khai báo**, không phải drift: `source_columns` (kwarg mới chưa có caller — AD ghi ở T-15 §5.1) và `provenance.synth` (sub-key trong object lineage **đã mở**).

**(c) Có symbol/API/field nào chưa chắc tồn tại? — KHÔNG.** Kiểm bằng lệnh, cả hai phía:
```
REGROUND_FIELDS ('skill_specs','current_graph','team_proposal') ⊆ CANONICAL_DRAFT_FIELDS : True
CODE_COLUMN_NOT_IN_SAMPLE ∈ _teams_contract._HARD_CONTRACT_CODES (vẫn blocking)        : True
operation_kinds.schema.json $defs/operation: additionalProperties=False, provenance mở  : True
contracts/schemas/skill-spec.schema.json SkillSpecOperation: additionalProperties=True  : True  (⇒ 0 regen)
services/ui-v2 đọc op provenance                                                        : 0 hit
mọi import (compose_team_from_analysis, read_uploaded_samples, columns_after_op,
  _find_parallel_groups, assert_membership_coherent, project_specs_to_proposal,
  DraftInvariantError, ColumnFlow, declared_root_refs)                                  : resolve hết
```

**(d) Code mới có theo khuôn và canonical path của module không? — CÓ, trừ 1 chỗ đã sửa (F-3).**
T-14: params op **chỉ** sinh bởi composer (không mở đường thứ hai); op→skill **chỉ** `_skill_factory.op_to_skill`; ghi draft **chỉ** `mutate_draft`; dùng lại `project_specs_to_proposal` / `assert_membership_coherent` / `_find_parallel_groups` / `read_uploaded_samples`. T-15: engine là **leaf** trên `_synth_params.columns_after_op` (chỉ đọc), **giữ** code `COLUMN_NOT_IN_SAMPLE` thay vì mint code mới (code mới ⇒ non-blocking ⇒ T-2 không thấy). Import `runtime → services.api` (lazy) là **pattern có sẵn** (>20 module runtime làm vậy), không phải vi phạm tầng. Chỗ lệch duy nhất là thứ tự input `_find_parallel_groups` — đã sửa.

---

## 3. HỢP ĐỒNG Ở BIÊN (§8.5 — đọc CẢ HAI PHÍA)

| Biên | Phía A | Phía B | Verify |
|---|---|---|---|
| op dict ↔ schema op | `provenance.synth` | `operation_kinds.schema.json $defs/operation`: `additionalProperties:false`, `provenance` **mở** | đọc cả 2 + `validate_skill_spec` ok ⇒ **0 thay đổi hợp đồng** |
| op ↔ contracts clients | `provenance.synth` | `SkillSpecOperation additionalProperties:true`; TS `[k:string]:unknown` | đọc cả 2 ⇒ additive, **0 regen** |
| op ↔ FE | `provenance.synth` | `ui-v2` không đọc op provenance (không có op-chain surface — ADR) | grep: 0 hit |
| dấu vết ↔ params ĐÃ PERSIST | `synth_provenance(..., op["params"])` ở 3 site | `op_to_skill` copy params **verbatim**, chỉ thêm `provenance` | đọc `team_compose.py:201,228` + `_skill_factory.py:93` — `left_ref/right_ref/expected_parts` gộp **TRƯỚC** khi stamp ✅ |
| patch re-ground ↔ `mutate_draft` | `REGROUND_FIELDS` | `CANONICAL_DRAFT_FIELDS` | subset = True ⇒ không vướng check `unknown` |
| re-ground ↔ giao dịch/CAS/trial | hook ở `teams_draft_mutations.py:441-442` | trong `with store.locked_session`, **SAU** `expect_version` CAS, **TRƯỚC** `locked.merge`; `invalidate_trial` áp sau | đọc code; test PG thật v3→v4 **một** bump; test CAS vẫn fail-loud; `invalidate_trial=False` chỉ có trong test |
| ref op ↔ namespace runtime | `op_data_refs` / `op_output_keys` | `interpreter` bind `op_id` + `op_id.output`; reconcile đọc `params.left_ref/right_ref` | test T-15 + đọc code |
| output step ↔ ref step sau | `ColumnFlow.leave_step` | `interpreter._map_outputs` + `spec_workflow._wire_inputs` | build bằng builder THẬT; ca `report_file` (tên output == id op) xử đúng |
| **cổng cột ↔ model qua T-2** | `humanize_missing_columns` (chứa **tên cột do user upload**) | `_chat_contract_feedback.attach_contract_feedback` **redact** `message` + `where` qua `TurnRedaction`; `fix` là hằng nền tảng tra theo code | đọc cả 2 ⇒ **ĐÃ redact** (xem §3.1) |
| code cổng ↔ chính sách chặn | `CODE_COLUMN_NOT_IN_SAMPLE` | `_HARD_CONTRACT_CODES` | membership = True ⇒ vẫn blocking |

### 3.1 Điểm (3) của đề bài — dữ liệu không tin cậy vào model: AN TOÀN

Đường **duy nhất** đưa câu của cổng tới model là `attach_contract_feedback`, và nó `red.redact_text()` cả `message` lẫn `where` **trước khi** thành tool_result. Giá trị **dạng chỉ dẫn** duy nhất (`fix`) là **hằng nền tảng** tra verbatim theo `_FIX_BY_CODE`, không bao giờ dựng từ text của cổng/phiên — đã có test ghim (`test_the_fix_hint_is_platform_authored_and_never_quotes_the_gate`). Các giá trị nền tảng (`ok`, `counts`, `code`, `message_vi`) **cố ý** để raw vì redactor pattern-based sẽ phá chúng.

Hai đường còn lại không tới model: `_teams_contract` → HTTP (FE React escape) và `_intake_helpers.readiness_checklist` → HTTP.

**T-15 không mở rộng bề mặt injection**: lớp nội dung (tên cột do người dùng upload) **đã** có trong câu từ trước; T-15 chỉ nâng did_you_mean 1→2 gợi ý (**lấy từ header thật**) và đổi danh sách "cột có ở bước này" từ union-toàn-chuỗi sang frame-tại-bước. Backstop vẫn là cổng tất định, đúng §4/G6 ("doc là DATA, không phải chỉ dẫn").

### 3.2 Điểm (3) — fail-open đúng chỗ, không chặn oan nhánh song song: ĐÚNG

Fail-open ở **3 cửa**, đều trả `None` ⇒ consumer rơi về union cũ **chỉ cho nhánh đó**: `_input_frames` khi (không có ref) / (producer lạ) / (reconcile thiếu một vế); `_model_output` khi `columns_after_op` trả `None`. Chuỗi intake-verb (không ref nào) ⇒ fail-open 100% ⇒ **byte-identical** hành vi cũ.

Đã tự kiểm bất biến **siêu tập** (điều kiện để được phép THU HẸP một cổng) trên toàn bộ kind được mô hình, không chỉ tin handoff:

| kind | mô hình | siêu tập khi input là siêu tập? |
|---|---|---|
| `merge` | `ordered_union(inputs)` | ✅ thuần cộng |
| `transform` | `_transform_output_columns`: `filter/dedupe/cast/fill` giữ header · `rename` map từng tên · `derive/normalize` thêm cột · **rule lạ ⇒ None** | ✅ `rename` trên U ⊇ R vẫn cho `(U\{a})∪{b} ⊇ (R\{a})∪{b}` |
| `reconcile` | `_reconcile_output_columns` (outer-join + suffix) | ❌ **mất tên trần** ⇒ đúng là chỗ cần đệm; chỉ frame `exact` được phép mất tên |
| `detect` / `aggregate` / `fetch` / mọi kind khác | `None` | ✅ fail-open |

Đếm root **theo số lần KHAI BÁO, không dedupe tên** (§2.3 của T-15) là đúng: một workbook tách theo sheet khai cùng `<file>_upload` ở nhiều ingest skill, mỗi frame là header một sheet khác nhau còn mẫu là hợp của chúng — dedupe sẽ gọi hợp đó là "exact" và reconcile giữa hai sheet **chặn oan**. Có test chốt (`test_root_declarations_are_counted_not_deduped`).

---

## 4. TEST THẬT (số liệu dán nguyên, §12)

### 4.1 Lệnh exit-gate của đề bài — sau bản vá
```
PW=$(docker inspect agentos-test-pg --format '{{range .Config.Env}}{{println .}}{{end}}' | sed -n 's/^POSTGRES_PASSWORD=//p')
AGENTOPS_TEST_PG_URL=postgresql://agentos:$PW@127.0.0.1:5434/agentos_test .venv/bin/python -m pytest \
  services/tests/test_reground_ops.py services/tests/test_column_flow_gate.py \
  services/tests/test_detect_column_gate.py services/tests/test_synth_detect_grounded.py \
  services/tests/test_chat_worker*.py services/tests/test_team_composer.py \
  services/tests/test_contract_validator*.py services/tests/test_intake_column*.py \
  services/tests/test_routes_teams_chat.py -q -n 4 -p no:logging
⇒ 285 passed, 5 skipped, 4 warnings in 26.03s      (281 trước bản vá + 4 test mới)
```
`test_reground_ops.py` riêng: **24 passed** (20 của T-14 + 4 của reviewer). `--collect-only`: `test_reground_ops=24`, `test_column_flow_gate=28`.

### 4.2 Đỏ-khi-gỡ cho CẢ 4 bản vá của reviewer (gỡ → chạy → phục hồi)
| Gỡ | Test đỏ |
|---|---|
| bỏ boundary `except Exception` ở `reground_draft` | **1 đỏ** `test_a_corrupt_draft_blob_declines_the_reground_instead_of_failing_the_write` |
| bỏ boundary **+** thu `_compose` về type-list | **3 đỏ** thêm `test_a_malformed_previous_analysis_does_not_disable_the_reground` · `test_a_malformed_analysis_is_still_written_and_does_not_reground` |
| chỉ thu `_compose` về type-list | **1 đỏ** `test_a_malformed_previous_analysis_does_not_disable_the_reground` |
| `sorted(_node_ids(out))` lại trong `_carry_node_state` | **1 đỏ** `test_the_rebuilt_graph_orders_parallel_groups_like_the_graph_write_door` |
| phục hồi | **24 passed** |

### 4.3 Kiểm chứng ĐỘC LẬP các claim của 2 handoff (đo lại, không tin lời)
```
cổng TRƯỚC: ['NEEDS_REFINEMENT']   →   cổng SAU: []
tolerance 0→1000 · compare_fields []→['so_tien'] · pred 'expr: True'→"expr: col['_match'] != 'match'"
patch fields: ['current_graph','skill_specs','team_proposal']      (dựng lại cấu trúc)
pass 2 (idempotent)          : {}
pass 3 (target cũ, baseline cũ): {}
sửa tay tolerance=777 rồi đổi luật → giữ 777                        (không ghi đè sửa tay)
```
`compose_team_from_analysis` **không LLM / không I/O**: docstring khai + đã đọc toàn bộ import của `team_compose.py` (chỉ module thuần nội bộ; grep `llm|gateway|httpx|requests|store|psycopg|boto|minio` → 0 hit code). `read_uploaded_samples` chỉ đọc dict trong blob (*"Never raises"*) ⇒ **không có I/O trong row lock**.

### 4.4 Lan toả — 0 net-new failure, chứng minh trên worktree HEAD sạch
| | Lệnh | Kết quả |
|---|---|---|
| Nhánh (T-14+T-15 như giao) | `pytest services -q -n 4 -p no:logging` | **82 failed · 12963 passed · 69 skipped · 44 errors** (856.68s) |
| `git worktree add --detach HEAD` sạch | lệnh y hệt | **82 failed · 12915 passed · 69 skipped · 44 errors** (695.78s) |
| `comm` 2 danh sách `FAILED`+`ERROR` đã sort-uniq | **126 dòng mỗi bên** | **net-new = 0 · fixed = 0 · GIỐNG HỆT** |

Δ passed = **+48** = 20 (`test_reground_ops` lúc chạy) + 28 (`test_column_flow_gate`) ✓ khớp chính xác (HEAD không có 2 file mới vì chúng untracked).

**Riêng `test_er2_operation_provenance`** — có trong danh sách đỏ nhưng **không** nằm trong danh sách pre-existing của cả hai handoff, nên tôi kiểm riêng vì nó có chữ "provenance":
```
nhánh : FAILED test_concat_join_and_reconcile_union_all_contributing_sources  (1 failed, 5 passed)
HEAD  : FAILED test_concat_join_and_reconcile_union_all_contributing_sources  (1 failed, 5 passed)
```
⇒ **pre-existing**, và là lineage **theo dòng dữ liệu** (`row.sources`), không liên quan `op.provenance`. Không phải regression của T-14.

Sau bản vá, chạy lại mặt draft/teams: `260 passed, 2 failed, 2 errors` — **cả 4 đều có trong danh sách HEAD** (`comm -13` rỗng).

### 4.5 Cổng chất lượng code (sau bản vá)
```
ruff check <9 file FILES>                  → All checks passed!
bash scripts/lint-guardrails.sh            → PASSED WITH WARNINGS: 61 warning(s), 0 BLOCKED
                                             (61 = y nguyên số pre-existing; 0 warning nào thuộc 9 file FILES)
bash scripts/secret-scan.sh <file mới>     → BLOCK=0 WARN=0 INFO=0 — CLEAN
LOC: _reground_ops 416/500 · team_compose 494/500 · teams_draft_mutations 499/500
     test_reground_ops 691/800 · _intake_column_flow 341/500 · intake_column_thread 300/500
     contract_validator 634/634 (= trần ratchet, 0 dư) · intake_column_check 316/500
     test_column_flow_gate 674/800                                            → mọi file ≤ budget/ceiling
```

---

## 5. FILE REVIEWER ĐÃ SỬA (chỉ trong FILES; không commit)

| File | Thay đổi | Finding |
|---|---|---|
| `services/runtime/ai/_reground_ops.py` | `_compose` bắt mọi exception (= refuse) kèm lý do · tách `_reground` + **một** boundary `except Exception` ở `reground_draft` (log `exc_info`, trả `{}`) · docstring nói đúng vì sao "never raises" là load-bearing · `_carry_node_state` dùng thứ tự graph cho `parallel_groups` | F-1, F-3 |
| `services/tests/test_reground_ops.py` | **+4 test** (nhóm 7 mới): `…malformed_analysis_is_still_written…` · `…malformed_previous_analysis_does_not_disable_the_reground` · `…corrupt_draft_blob_declines_the_reground_instead_of_failing_the_write` · `…parallel_groups_like_the_graph_write_door`; mỗi test ghi rõ REVERT-FIX DETECTOR | F-1, F-3 |

**KHÔNG sửa**: 7 file còn lại trong FILES (không có finding cần vá trong đó), `TECHDEBT.md`, `docs/specs/**`, và mọi file ngoài FILES.

---

## 6. LEDGER ĐỀ NGHỊ (reviewer KHÔNG sửa `TECHDEBT.md` — B/orchestrator áp)

| Mã | Sev | Area | Nội dung |
|---|---|---|---|
| TD-0554 | — | — | → **`Done`**, evidence: `_reground_ops.py` + `test_reground_ops.py` (24 test, 7+1 nhóm đỏ-khi-gỡ), handoff T-14 §3 + review §4.3. **Kèm điều kiện**: O-1 ≥4/5 với model thật qua ingress **CHƯA đo lại** (việc của stage E2E). |
| TD-0568 | **P1** | api | **KHÔNG đóng `Done`** như T-15 đề nghị — giữ `In-progress`. Engine xong; ca motivating (`ts_45bb979435d7`, 2 nguồn) **chưa bắt được** trên production. |
| mới | **P2** | api | Wire `source_columns` ở `_teams_contract.py:346` + `_intake_helpers.py:296` (map slot → `<slug>_upload`). Đóng xong thì TD-0568 mới `Done`. **Đây là việc chặn verdict của câu 11.** |
| mới | P3 | api | `_wiring` không phủ `params.input_ref` / `params.from` (F-4) — hiện không tới được. |
| mới | P3 | api | `ColumnFlow._frames` là namespace toàn-chuỗi, không theo bước (F-5) — hiện không tới được. |
| mới | P3 | api | `contract_validator.py` 634/634, 0 dòng dư (F-6) — lần chạm sau phải tách module. |
| IR-1 (T-14) | P2 | api | `routes_teams.refine_analysis` ghi `store.update` trực tiếp, **không** qua `mutate_draft` ⇒ không được dựng lại. Đã verify **dormant** (`api.ts::refineTeam` 0 call-site trong FE). |
| IR-2 (T-14) | P3 | api | Ca hỗn hợp: cần thêm bước + có op sửa tay ⇒ ngưỡng không được áp mà cổng **không báo** (resolvable qua form Đặc tả, chưa fail-loud). Cần mã cổng mới trong `contract_validator.py`. |
| IR-3 (T-14) | P3 | docs | Tài liệu hoá `synth` ở `operation_kinds.schema.json` `provenance.description` + `work_chain.OpProvenance`. |
| IR-4 (T-14) | **INFO** | — | **Đề nghị đóng, không ledger**: đã kiểm là vô hại (review §1.7). |
| mới | P3 | api | Tool input của chat worker **không** validate theo `input_schema` (gốc xa của F-1: `prepare_analysis` chỉ kiểm dict + key). Boundary đã đóng; validate shape ở cửa vào vẫn đáng làm. |

`docs/project/tracker.md`: T-14 ✅ (tầng tất định, kèm 1 P1 đã vá ở review) · T-15 ⚠️ engine xong / wiring thiếu · O-1 ≥4/5 chưa đo lại.

---

## 7. VIỆC CHƯA LÀM (nói rõ để không overstate)

- **Chưa chạy E2E qua ingress kind, chưa `deploy-fast.sh`, chưa `kubectl`** — đúng ràng buộc đề bài ("không chạm cụm kind"). Cổng O-1 ≥4/5 lượt lane `teach` với model thật **vẫn mở**.
- **5 test skip** trong lane T-15 là các test đọc tệp mẫu FAF001 thật (customer data, gitignored, không có trên máy này). T-15 bù bằng A/B union cũ-vs-mới trên cùng chuỗi; tôi **không** verify lại phần đó, chỉ ghi nhận cách bù là hợp lý.
- Không review 7 file FILES còn lại ở mức "từng dòng" ngoài phần đã đọc diff đầy đủ + chạy test; không audit toàn module (§8: chỉ diff-scoped).
