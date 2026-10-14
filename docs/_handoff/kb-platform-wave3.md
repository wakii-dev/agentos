# kb-platform-wave3 — Execution Prompt

> B (2026-10-11): "làm hết cả 3" — TD-0315 (DB pool), guard có ngữ cảnh hội thoại (llm-guardrails T-15), chuẩn bị serving vLLM (TD-0306, chưa có GPU ⇒ chuẩn bị + verify bằng render/lint, không chạy model) — rồi performance test + tối ưu cho enterprise 25k nhân viên (spec mới `enterprise-scale-25k`, cần B duyệt trước khi code).
> Theo `.kiro/steering/rules.md` §1, §2, §13.

## WORKING DIR
`<repo-root>` (frt-aix-bo), nhánh `feat/khoipd-kb-policy-chatbot` (tách từ `ci`).

## CONTEXT
- Model tự host qua ollama máy dev (gemma4:26b-a4b, guard gemma4:e4b). Không gọi Anthropic.
- Test PG `bash tmp/pgtest.sh …`, SQL `bash tmp/pgq.sh "…"`; port-forward 5433 đang chạy.
- Load test tool: `python -m services.runtime.ai.eval.kb_load_test` (wave 2: ổn tới 8 user, 12 user nghẽn DB pool max 5 — TD-0315).
- Settings mixin cho serving: `services/api/kb_serving_settings.py`.

## STAGE 1 (song song, không trùng file)
| Agent | Việc | FILES TO WRITE |
|---|---|---|
| W3-db | TD-0315: đo số kết nối/turn + thời gian giữ; không giữ kết nối DB qua thời gian chờ LLM; pool size ≥ concurrency LLM + dư; metric pool | `services/runtime/db_pool.py`, `services/api/routes_kb_chat.py`, `services/api/_kb_db.py`, `services/runtime/ai/kb_answer_stages.py`, `services/runtime/ai/kb_answer_cache.py`, chart values `infra/helm/agentops-{api,worker}/values*.yaml` (chỉ env DB pool), tests |
| W3-guardctx | llm-guardrails T-15: guard đầu vào xem được ngữ cảnh hội thoại (câu đã viết lại / lượt trước, đã redact) | `services/runtime/ai/guard/{engine,prompt}.py`, `services/runtime/ai/kb_answer.py`, `services/runtime/ai/chat_agent_guard.py`, tests guard, spec llm-guardrails |
| W3-vllm | TD-0306 chuẩn bị: chart vLLM (composer + guard tách replica), overlay mẫu prod cho api/worker, runbook | `infra/helm/vllm/**` (mới), `infra/helm/agentops-{api,worker}/values-prod-selfhost.example.yaml` (mới), `docs/runbook/vllm-selfhost.md` (mới) |
| W3-spec | Spec `docs/specs/enterprise-scale-25k.html` (capacity model từ số đo thật, kiến trúc mục tiêu, kế hoạch perf test, OQ cho B) | chỉ file spec đó |

Exit gate: test xanh; helm template vllm render được; load test lại 1→16 qua ingress không nghẽn DB pool. Stage 2: review → scan → commit. Spec enterprise trình B.
