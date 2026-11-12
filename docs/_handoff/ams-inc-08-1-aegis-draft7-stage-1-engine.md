# ams-inc-08-1-aegis (bản nháp 7) — stage 1: engine (T-25 / R-16 / AD-58, #2007)

> Spec: `docs/specs/ams-inc-08-1-aegis.html` (B duyệt 2026-11-12). Nhánh `fix/2007-ams-inc-08-1-aegis`. Chưa commit.

## Vị trí (G4.1)

Harness: **Context** (biến của lượt — blackboard mà mọi `${ref}` / guard đọc) + Orchestration (3 engine).

| File | Thay đổi |
|---|---|
| `services/runtime/run_vars.py` (mới, 45 dòng, stdlib) | `DECLARED_INPUTS_PATCH = "run-vars-declared-inputs-v1"`, `seed_declared_inputs(vars_, declared)` |
| `services/runtime/workflow.py` (+3, 2195 ≤ trần 2218) | import; trong `RunWorkflow.run` ngay sau `vars_.setdefault("run_id", run_id)`: `if workflow.patched(DECLARED_INPUTS_PATCH): seed_declared_inputs(vars_, wf_def.get("inputs"))` |
| `services/runtime/executor.py` (+2, 619 = trần 619) | import; trong `Executor._run` sau `run_id`/`initiator`: `seed_declared_inputs(vars_, wf.inputs)` |
| `services/runtime/workflow_frontier.py` | **Không sửa.** Frontier nhận đúng `vars_` của `RunWorkflow.run` (đã seed) và gộp kết quả bằng `setdefault` ⇒ cùng luật tự nhiên. Đã chứng minh bằng test Temporal thật đi qua frontier. |
| `services/tests/test_run_vars_declared_inputs.py` (mới, 13 test) | xem dưới |

Mẫu theo: `step_for_each.py` (hằng patch id + module stdlib import trong sandbox), `test_temporal_dag_order_divergence.py` (WorkflowEnvironment time-skipping).

## Hợp đồng hàm

`seed_declared_inputs(vars_: dict, declared: list|tuple|None) -> dict` — với mỗi khai báo (dict của định nghĩa đã nạp, hoặc `dsl.WorkflowInput`) có `name` là chuỗi khác rỗng mà `name not in vars_`: `vars_[name] = deepcopy(default)` (thiếu default ⇒ `None`). Tên đã có (lượt truyền vào, kể cả giá trị `None`; khoá engine như `run_id`) giữ nguyên; khai báo hỏng bỏ qua; `declared` không phải list/tuple ⇒ không làm gì. Sửa tại chỗ và trả `vars_`. Chỉ đổi biến trong bộ nhớ — `inputs` lưu của lượt (`runs.inputs_json`, `create_run`) không đổi (test khẳng định trên executor).

Ngữ nghĩa `||`: `workflow_resolve._lookup` / `executor` dùng `refs.walk_path`, thiếu khoá và `None` cho cùng kết quả ⇒ `${pl || …}` với `None` rơi sang vế sau; guard / `${x?}` / fail-loud ref đọc như trước.

## Test (offline, `--noconftest -o addopts=''`)

- `services/tests/test_run_vars_declared_inputs.py`: **13 passed** — helper (4), dev executor linear + fan-in, thiếu `pl` ⇒ `"ICT1"` / truyền `pl="X"` ⇒ `"X"` (4), Temporal `RunWorkflow` thật trên time-skipping server qua frontier fan-in + chain, cùng 2 ca (4), gate patch (1).
- **Đỏ khi revert** (bỏ 2 dòng gọi trong `workflow.py` + `executor.py`): `5 failed, 8 passed` — `test_executor_unsupplied_input_keeps_its_name[linear|fanin]`, `test_temporal_unsupplied_input_keeps_its_name[fanin|chain]`, `test_temporal_seeding_is_behind_its_patch`. Khôi phục ⇒ `13 passed`.
- Lân cận (`test_temporal_dag_order_divergence`, `test_run_workflow_replay`, `test_s1c_fix_replay`, `test_s1c_data_for_each`, `test_for_each_parent_row_temporal`, `test_workflow_module_split`, `test_barrier_registry`, `test_template_frontier_safety`, `test_executor`, `test_chat_run_followup_recheck`): 75 passed, 1 skipped; 6 ERROR = thiếu fixture `pg_store` (cần PG); 1 FAILED `test_for_each_parent_row_temporal::…writes_its_row…` cần PG — **đỏ y hệt trên HEAD sạch** (worktree tạm, đã xoá).
- `ruff check` 4 file: sạch. `scripts/lint-guardrails.sh --staged` (stage tạm rồi `git reset`): PASS, 9 cảnh báo `except Exception` đều là dòng có sẵn.

## Chưa kiểm

- Chưa kiểm: pytest PG trên EKS (`scripts/test-eks.sh services/tests/test_run_vars_declared_inputs.py …` + các test lân cận cần `pg_store`) — tạm miễn G13 (local-overrides), sẽ chạy ở chốt chặn trước commit/MR.
- Chưa kiểm: phát lại history Temporal thật của lượt cũ trên cluster (chỉ dựa vào gate `workflow.patched`) — tạm miễn G13 (local-overrides), sẽ chạy ở chốt chặn trước commit/MR.
- Chưa kiểm: chạy lại FADS-51725 trên CI (T-29).

## Ghi chú cho orchestrator / reviewer

- Hành vi đổi có chủ ý: workflow nào cố tình đọc `${x}` từ khoá phẳng của một bước trong khi `x` cũng là ô đầu vào khai sẵn không truyền, nay đọc giá trị mặc định/`None` của ô (đúng R-16). Kết quả run của dev executor (`set_run_status(outputs=_pluck_serializable(ctx.vars))`) nay có thêm các khoá ô đầu vào chưa truyền (`None`/default).
- Ô có `default` nay có giá trị đó trong biến từ đầu lượt (trước đây không nơi nào áp default khi lượt không truyền — `run_param_check.typed_run_inputs` chỉ áp cho ô số bị để trống).
- DRY (ngoài phạm vi file, không sửa): `services/runtime/ai/chat_run_followup.py::blackboard` tự dựng lại cùng luật nhưng luôn `None` (không dùng `default`) — nên chuyển sang `seed_declared_inputs` ở một issue `kind::tech-debt`.

## Review G8 Pass 10 (2026-11-12)

- `services/tests/_golden_fake_engine.py`: engine giả của golden offline nay gọi `seed_declared_inputs` (trước đó chỉ đưa ô có `default`, nên vẫn mô phỏng lỗi cũ). 54 file test golden/pack offline: nhánh và ci f10a17b3 cùng `53 failed, 1200 passed, 24 errors`, danh sách đỏ + thông báo trùng từng dòng.
- Quét hồi quy pack thành phẩm: chỉ INC-08.1 `pl`, W1-02 `${monitor || ''}` (28 workflow chuyển giao không truyền `monitor`; `monitor` của `jira_get_issue` là tên hiển thị) và SR-10.1 `approver_from: ${monitor?}` đọc tên trần sau bước sinh khoá cùng tên; cả ba nay đúng ghi chú của ô. Chi tiết: spec Reviewer Log Pass 10.
