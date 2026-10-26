# leave-request-aegis — Execution Prompt
> Plan: docs/specs/leave-request-aegis.html (B duyệt 2026-10-26) · Stages: 4 · Deliverables: T-1..T-9

## TASK            Người dùng kiểm tra (getLeaveRequests/getLeaveTypes) và tạo đơn nghỉ phép (createLeaveRequest) thật trong Inside qua aegis, từ chat.
## WORKING DIR     /Users/llg94th/Workplace/agentos, nhánh `feat/leave-request-aegis` (tách từ `ci` @ 9f72a150)
## CONTEXT         Transport aegis + seed server `lc-inside-service` đã có (spec mcp-aegis-inside). Đường chat→tool: `ai/mcp_chat_plan.py`.
                   Test PG: `AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5433/agentos .venv/bin/python -m pytest <files> -q -p no:cacheprovider`
                   (port-forward `kubectl --context kind-agentos port-forward -n agentos-infra pod/postgres-postgresql-0 5433:5432`). Kind chưa có app (chỉ infra).
## QUYẾT ĐỊNH B    OQ-1 = B (createLeaveRequest L2 không destructive; xác nhận plan_hash của người dùng là HITL; bước approval chỉ khi ≥ L3; ADR).
                   OQ-4 = bỏ server mock inside/ssc khỏi pack. OQ-5 = chưa đưa người làm thay. OQ-6 = smoke CI đọc + tạo 1 đơn thử.
## CONSTRAINTS     rules §0/§3.2 (không file/hàm production theo use case), §4, §5 (PG-only), §6 (budget LOC, config), §13. Không commit trong stage.

## STAGES (DAG)
### Stage 1
| Agent | T | FILES TO WRITE |
|---|---|---|
| A | T-1 (R-3) | `services/runtime/tools/mcp_arg_format.py` (mới), `services/runtime/tools/mcp_client_hub.py`, `services/tests/test_mcp_arg_format.py` (mới) |
| B | T-2 (R-2) | `services/runtime/ai/mcp_chat_plan.py` (chỉ `reply_text`/`tool_reply`), test cạnh test hiện có của mcp_chat_plan |
| C | T-3 (R-5) | `services/runtime/tools/mcp_catalog_sync.py` hoặc `mcp_catalog_aegis.py`, test refresh hiện có |
- Exit gate: pytest các file test đụng tới xanh; `bash scripts/lint-guardrails.sh` trên file đổi không BLOCK.
- Handoff: docs/_handoff/leave-request-aegis-stage-1-done.md

### Stage 2: T-4 (R-4: intent/slots.py, tools/mcp_options.py, workforce_seed/pack_checks.py) ∥ T-5 (OQ-1=B: ai/mcp_chat_plan.py tool_graph + gate tĩnh, ADR)
### Stage 3: T-6 pack 1.3.0 + mock fixture
### Stage 4: T-7 E2E kind → T-8 smoke CI → T-9 docs, review §8, scan §9, commit sau khi user test

## ORCHESTRATOR    đọc lại spec mỗi stage · tự verify exit gate bằng lệnh · ghi handoff · stage kế
