# Test Evidence — Run-time parameter surfacing fix (RC1 / RC2 / RC3)

> Scope: fix "hỏi lúc chạy" run-time parameter không hiện trên run-form + crash coerce.
> 3 root causes, boss-approved (RC3 = L3 gate, human-approved).
>
> Code changed:
> - `services/runtime/ai/spec_inputs.py` — RC1 `normalize_curly_user_params` (+`_slug_param_name`).
> - `services/runtime/ai/spec_workflow.py` — RC2 (normalize+`sync_user_param_inputs` ở seam chung `build_workflow_definition`) + RC3 (`_wire_inputs` bỏ qua `source:"user"`).
> - `services/tests/test_contract_validator.py` — cập nhật test theo hành vi mới (auto-surface thay vì dangling).

## Môi trường test
- Harness **PostgreSQL-only** (không SQLite) — theo `docs/_handoff/test-harness-pg-only-execution.md`.
- PG = kind cluster `postgres-postgresql.ho-agentops-infra` qua port-forward:
  ```
  kubectl port-forward -n ho-agentops-infra svc/postgres-postgresql 15432:5432
  set AGENTOPS_TEST_PG_URL=postgresql://agentops:agentops@localhost:15432/agentops
  set PYTHONUTF8=1
  ```
- User `agentops`: `rolcreatedb=True`, `rolsuper=False` (đủ CREATE DATABASE cho flip-template, **thiếu** CREATEROLE/superuser).

---

## Run 1 — Unit lõi (RC1 helper + RC2 sync + build/wire) ✅
```
pytest services/tests/test_user_param_sync.py \
       services/tests/test_spec_workflow.py \
       services/tests/test_spec_workflow_topo_sort.py -n0 -q
```
```
47 passed in 99.49s
```

## Run 2 — Contract validator (sau khi cập nhật test) ✅
```
pytest services/tests/test_contract_validator.py -n0 -q
```
```
42 passed in 82.16s
```
- `test_dangling_param_ref_caught` → đổi thành `test_undeclared_param_ref_is_auto_surfaced`:
  hành vi mới (đúng theo RC2) là `${nam_sinh}` **được auto-declare thành `source:"user"` run-input** (hiện trên run-form) thay vì bị coi là dangling → không còn `UNRESOLVED_REF`. Đây là behavior change CỐ Ý, đã được sếp duyệt.

## Run 3 — Interpreter param substitution + recording params + activate ✅
```
pytest services/tests/test_activate_flow.py \
       services/tests/test_interpreter_param_substitution.py \
       services/tests/test_recording_run_params.py ... -n0 -q
```
- `test_interpreter_param_substitution.py`, `test_recording_run_params.py`: **PASSED**.
- `test_activate_flow.py`: PASSED (1 skipped — "Requires real PostgreSQL — audit functions use psycopg directly").

## Run 4 — Standalone pure-logic verify (RC1/RC2/RC3 + regression) ✅
Script tạm (đã xóa) build definition từ fixture n4/n5/n6:
- RC1: `{{năm sinh}}` → `${nam_sinh}`; `{{runtime.*}}` giữ nguyên.
- RC2: sync khai `nam_sinh` (source:user, `>=` → decimal); `workflows.inputs` có `nam_sinh`.
- RC3: `nam_sinh` wire `${nam_sinh}` (KHÔNG dính bảng upstream) — cả ca chưa-khai (n4/n5) và đã-khai (n6).
- Regression: team literal `1990` → inputs + wiring **net-zero**.
```
ALL RC1/RC2/RC3 CHECKS PASSED
```

---

## ⚠️ Failures do MÔI TRƯỜNG (KHÔNG phải do code) — 12 test
Toàn bộ 12 test seed/usecase fail cùng một nguyên nhân hạ tầng, **không liên quan** thay đổi (thay đổi là pure function, không đụng DDL/migration):

```
psycopg.errors.UndefinedTable: relation "workflows" does not exist
WARNING ... permission denied to create role  (CREATE ROLE domain_writer — cần CREATEROLE)
WARNING ... permission denied to create extension "vector"  (cần superuser)
```

Danh sách:
- `test_usecase1_seed_activatable.py` (5), `test_usecase2/3/4/5_..._one_click` (mỗi cái 1), `test_usecase7_seed_activatable.py` (3).

**Nguyên nhân:** user `agentops` qua port-forward thiếu quyền CREATEROLE/superuser nên flip-template migration không dựng đủ schema (bảng `workflows` + role sandbox + pgvector). Cần chạy trên PG có quyền đầy đủ (CI / kind với superuser).

## ❓ Cần cung cấp thêm để chạy trọn vẹn
1. **PG test có quyền đầy đủ**: một DSN với user CREATEROLE + superuser (hoặc pre-create role `domain_writer` + `CREATE EXTENSION vector`), để 12 test seed/usecase + toàn bộ suite chạy được. Đây là điều kiện golden net-zero (RC3) sếp yêu cầu.
2. **CI run**: đẩy nhánh → chạy `be-checks` + `conformance-gate` + full `pytest` trên PG chuẩn của CI.
3. **E2E trên kind** (deploy.md §11): `./scripts/deploy-fast.sh` rồi tạo đội có param qua UI, xác nhận run-form **hỏi param** + chạy **lọc đúng** + **không crash** (bằng chứng end-to-end, không thay được bằng pytest).
4. **casan-assess** `scripts/casan-assess.py --floor 3.5` + **RAI checklist** (L3).

## Tóm tắt
| Nhóm | Kết quả |
|---|---|
| Unit lõi (RC1/RC2/build/wire) | ✅ 47 passed |
| Contract validator (đã update) | ✅ 42 passed |
| Interpreter param / recording / activate | ✅ passed (1 skip env) |
| Pure-logic RC1/RC2/RC3 + regression | ✅ passed |
| Seed/usecase (12) | ⚠️ FAIL do môi trường (thiếu quyền PG), KHÔNG do code |

---

## Run 5 — Golden net-zero (superuser `postgres`) — cập nhật kết luận
```
AGENTOPS_TEST_PG_URL=postgresql://${PGUSER}:${PGPASSWORD}@localhost:15432/postgres
pytest test_usecase1..7_seed_activatable.py test_golden_e2e.py test_golden_tax.py -n0 -q
```
```
11 failed, 53 passed in 134.99s
```
- ✅ **`test_golden_e2e.py` + `test_golden_tax.py` PASS** — golden templates build+run qua `build_workflow_definition` (đường tôi sửa RC2/RC3) reproduce đúng golden → **net-zero cho golden suite chính**.
- ✅ Các usecase test không-persistence PASS.
- ⚠️ 11 fail = `test_usecase*_seed_activatable` (seed-persistence) — **cùng lỗi `relation "workflows" does not exist` KỂ CẢ khi chạy superuser `postgres`**.
  → Không phải lỗi quyền, không phải code (pure build logic; `test_golden_e2e/tax` cùng đường build đều xanh). Là **harness provisioning DB** cho nhóm seed (store của `_harness.run_team`/`_fresh_store` không nhận DB đã migrate trong flip-clone local). Cần chạy ở **CI** hoặc **in-cluster** để xác nhận trọn vẹn.

**Kết luận golden net-zero:** đường build chính đã chứng minh xanh (golden_e2e + golden_tax). Nhóm seed-persistence còn kẹt do harness local, không do thay đổi.
