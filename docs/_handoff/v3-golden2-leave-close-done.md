# v3-golden2-leave · đóng slice — trả nợ TD-0465/0466/0467 + E2E cuối (2026-10-17)

> Sub-agent không chạy được (2 lần `MODEL_TEMPORARILY_UNAVAILABLE`) ⇒ orchestrator làm trực tiếp, mọi gate verify bằng lệnh.

## Thay đổi

| Nợ | File | Tóm tắt |
|---|---|---|
| **TD-0465** tách nhiệm vụ | `services/api/routes_approvals.py` (+`_assert_not_initiator`), `services/api/error_registry.py` (+`APPROVAL_SELF_DECISION` 403 `/problems/approval-self-decision`), `services/tests/test_approvals_separation_of_duties.py` (mới) | `runs.initiator` == người quyết định ⇒ 403, reason `self_approval_forbidden`, kể cả `platform.admin`, cả đường re-delivery khi đã terminal. Không cờ, không cột. Run không có initiator ⇒ giữ định tuyến theo role. |
| **TD-0466** Idempotency-Key | `services/runtime/ai/chat_confirm.py` (`consume_confirmation(idempotency_key=)` ghi `response_data` trong cùng UPDATE · `find_replay` · `record_run`), `services/api/routes_chat_gateway.py` (388 LOC), `services/api/_chat_dispatch.py` (+`run_context`, `remember_run`) | Retry cùng key + cùng owner + cùng plan_hash ⇒ relay lại **cùng run**, không tạo run mới (vẫn qua gate `runs.trigger`). Khác key ⇒ 409 như cũ. Chưa ghi run_id (start đang bay/lỗi) ⇒ không replay. Không DDL. |
| **TD-0467** | `services/tests/test_intake_fetch_columns.py`, `services/tests/test_intake_builder.py` | 8/10 xanh (double nhận `**_kw`; assert theo `_fetch_receipt` mà `spec_workflow` cố ý thêm). 2 đỏ còn lại là hành vi builder ⇒ **TD-0470**. |
| golden | `scripts/golden2-leave.sh` b8 | Hợp đồng mới: same-key retry ⇒ cùng run + `runs` không đổi; other-key ⇒ 409. |
| lint | `apps/cowork/src-tauri/src/auth.rs:593`, `tests/ipc_surface.rs:355` | 2 comment chứa tên cũ bị `lint-guardrails` BLOCK ⇒ đổi lời. |

## Bằng chứng (output thật)

```
pytest test_approvals_separation_of_duties.py + gating_sse_approvals_tenant + governance_policy_enforcement + rbac_matrix + rbac → 107 passed
  gỡ _assert_not_initiator → 3 failed, 2 passed (đỏ-khi-gỡ)
pytest test_chat_*.py test_guard_surfaces.py → 131 passed
  gỡ nhánh replay ở route → 1 failed · bỏ stamp key trong SQL → 1 failed (đỏ-khi-gỡ)
pytest test_intake_fetch_columns.py test_intake_builder.py → 94 passed, 2 failed (TD-0470, trước đó 10 failed)
error_contract_inventory --check-baseline → passed · lint-guardrails → PASSED WITH WARNINGS (0 BLOCK) · legacy_name_gate → 0 hit
deploy-fast.sh api → pod mới Running, code mới có trong pod (grep find_replay = 3)
golden2-leave.sh → exit 0, 51 PASS (gồm b8 same-key retry → same run, other-key → 409; b11 âm tính)
cargo test --test golden2_host_e2e -- --ignored → ALL PASS (PKCE ×2, b1→b15, người xin decide ⇒ 403)
apps/cowork playwright → 6 passed · cargo test 74+17 · cargo fmt --check sạch
```

## Không verify được (nói rõ)

- SoD **trên cụm sống** với admin: `admin.platform` ở tenant `long_chau`, quy trình nghỉ phép seed ở `fptshop` ⇒ admin không mở được quy trình (guard chặn). Bằng chứng SoD = 5 test trên PG thật qua route thật + host E2E (người xin `finance.lead` decide ⇒ 403).
- Cửa sổ native (máy khoá màn hình) và bước trình duyệt hệ thống (thiếu `/etc/hosts`, TD-0469).
