# kb-alpha-release — Execution Prompt
> B 2026-10-13 11:28: "về phía coding cần làm gì nữa để release làm hết đi; server là track riêng". Không đụng máy local (không restart ollama, không tắt app của B). Không deploy server.

## TASK
Đóng mọi việc CODE còn lại cho alpha KB trên nhánh `feat/khoipd-kb-policy-chatbot`, đo lại, senior review, scan, commit + push nhánh (KHÔNG merge).

## CONTEXT
- 82 file chưa commit (kb-dialog-quality stage 1–4, phân trang lịch sử chat, URL tiếng Anh `/kb-chat` `/content-safety`, luật slug).
- Máy local đang swap nặng (2 model ~40 GB) ⇒ eval chậm; dùng mẫu, concurrency thấp, không coi latency local là số prod.
- Test PG: `AGENTOPS_TEST_PG_URL=postgresql://agentops:agentops@127.0.0.1:5433/agentops` (port-forward 5433).

## QUYẾT ĐỊNH B
- "làm hết đi" = duyệt các mục code đang chờ: TD-0328 OQ-1 (policy data, đã đo ≥ baseline R-7), guard retry có giới hạn (TD-0333).

## STAGES
### Stage 1 (song song, không trùng file)
| Agent | Việc | FILES TO WRITE |
|---|---|---|
| R followup | câu hỏi nối tiếp T1→T2 abstain (5/8 lượt tụt), TD-0330 pay-date, TD-0329 | `knowledge/hybrid.py`, `knowledge/search_tool.py`, `ai/kb_rewrite*.py`, `ai/kb_answer_router.py`, `ai/kb_answer_evidence*.py`/`evidence_gate.py`, test |
| G guard | TD-0333 retry lỗi kết nối (không retry timeout) + TD-0328 OQ-1 (data) + bake-off | `ai/guard/engine.py`, `ai/guard/default_policy.json`, DB policy, test guard |
| S small | "cảm ơn" → lời đáp cảm ơn; e2e TD-0337; đổi 2 tên file tiếng Việt; TD-0335 KPI report; runbook prod §2.4 "1 replica" lỗi thời | `ai/kb_persona.py`, `ai/intent_seed.py`, `ai/kb_answer.py` (chỉ nhánh closing), `ui-v2/e2e/*`, `ai/eval/kb_golden_report.py`, `docs/devops-deployment/production-deployment-runbook.md`, file đổi tên + tham chiếu |
### Stage 2 — orchestrator: deploy kind, golden mẫu (single + multiturn) + guard bake-off, so run trước.
### Stage 3 — senior review (model cao nhất) + tự vá, lặp tới 0 P0–P1.
### Stage 4 — scan → commit → push nhánh.

## CONSTRAINTS
§0, §4.5 (fail-closed giữ nguyên), §7 (không hạ ngưỡng), §13 (root cause, test đỏ-khi-gỡ, luật 2 lần; vùng cổng FAQ đã sửa 1 lần ⇒ KHÔNG nới FAQ gate, sửa ở tầng khác), §6.2 budget.
