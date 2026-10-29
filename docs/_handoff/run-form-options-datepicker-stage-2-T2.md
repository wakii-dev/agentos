# run-form-options-datepicker — Stage 2 / T-2 done (BFF input-options)

> Spec: docs/specs/run-form-options-datepicker.html (R-1, R-3, §Design "BFF mới") · Handoff tổng: run-form-options-datepicker.md

## Files changed
- `services/api/_run_form_options.py` (MỚI, 109 LOC) — logic: gom input có `x-agentos-options-from`, `parse_source` → `load_options` qua hub (token người gọi, `worker_id = workflow_worker(conn, "workflow:<id>")`), cache 1 lần/`OptionsSource`/request (kể cả lỗi), lỗi → câu tiếng Việt riêng input (giữ nguyên `str(exc)` khi `reason == "sso_required"`).
- `services/api/routes_v2_workflows.py` (+28 LOC → 155) — route `GET /v2/workflows/{wf_id}/input-options` (`Depends(current_principal)` + `Depends(bearer)`), compose `routes_workflows.get_workflow` (cùng `inputs` đã enrich, cùng 404), thêm `_get_store()` helper + import `tenant_of`. Không prefix `/api`.
- `services/runtime/ai/metrics.py` (+6) — counter `agentos_run_form_options_total{outcome}`; outcome ∈ `loaded` | `failed` (mỗi input) | `no_source` (mỗi request không có input nào khai nguồn).
- `services/tests/test_run_form_options.py` (MỚI, 8 test) — fixture `client`/`store`/`tools` theo khuôn `test_approval_amendments.py` (monkeypatch `mcp_policy.resolve_tool_policy` + `mcp_client_hub.call_tool`).

## Response shape
```
200 {"options": {"<input_name>": {"choices": [{"value": str, "label": str, "hint": str|null}],
                                  "error": str|null}}}
```
- Chỉ input có `x-agentos-options-from` xuất hiện; không có ⇒ `{"options": {}}`.
- Nguồn lỗi (`OptionsSourceError` | `McpCallError`) ⇒ `choices: []` + `error`; input khác giữ nguyên choices. Không 500 vì nguồn.
- Workflow lạ / khác tenant ⇒ 404 (`WORKFLOW_NOT_FOUND`, như `v2_get_workflow`).

## Tests (8)
choices + hint từ hub giả, chỉ input có nguồn · không nguồn ⇒ `{}` · 1 nguồn lỗi, input khác vẫn có · tool không phải read ⇒ error, hub không gọi · SSO reason giữ nguyên · 404 unknown + cross-tenant · cùng nguồn 2 input ⇒ hub gọi 1 lần · nguồn malformed ⇒ error riêng.

## Exit gate (đã chạy 2026-10-29)
- `.venv/bin/python -m py_compile <4 file>` → OK
- `uvx ruff check <4 file>` → All checks passed!
- `wc -l services/api/routes_v2_workflows.py` → 155 (≤ 400)
- `bash scripts/lint-guardrails.sh | tail -3` → `FAILED: 1 error(s), 326 warning(s)`; lỗi duy nhất `BLOCKED: services/runtime/ai/chat_card_schema.py (501 LOC > 500)` — file Stage 1, CÓ SẴN, không thuộc T-2; không dòng nào nêu 4 file của T-2.

## Chưa verify
- pytest CHƯA chạy local (không có Postgres, `.venv` thiếu fastapi/pytest) — CI chạy `services/tests/test_run_form_options.py`.
- Chưa E2E qua kind (deploy-fast + curl `https://agentops.test/api/v2/workflows/<id>/input-options`).
- Nợ Stage 1 cần xử trước commit: `chat_card_schema.py` 501 LOC (tách hoặc baseline).
