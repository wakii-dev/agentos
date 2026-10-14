# kb-pre-server — Execution Prompt
> B 2026-10-13 14:06 "làm hết đi". Không đụng máy (không restart ollama/app). Không commit trong stage. Không deploy trong Stage 1 (orchestrator deploy 1 lần ở Stage 2).

## TASK
Hoàn tất mọi việc làm được trước khi có server: held-out chủ quyền, overlay helm, gói kiểm tra ngày deploy, retrieval TD-0341, transcript mới-nhất + xem tin cũ hơn TD-0343, nợ nhỏ từ review.

## AUTONOMOUS DECISIONS
- TD-0343: mở hội thoại hiện 50 tin MỚI nhất; nút "Xem tin cũ hơn" ở đầu khung (cursor `before`), cùng pattern phân trang api-contract §3.
- Held-out: agent viết KHÔNG được đọc guard policy/prompt (§7.3).

## STAGES
| Stage | Agent | FILES TO WRITE |
|---|---|---|
| 1 | A1 heldout-writer | `services/tests/fixtures/guard_golden/heldout.json` (append only) |
| 1 | B helm | `infra/helm/values-{on-prem,fpt-cloud,fpt-ai-factory,hyperscaler-aws,hyperscaler-gcp}.yaml`, TECHDEBT TD-0338 |
| 1 | C release-check | NEW `services/runtime/ai/eval/kb_release_check.py` + fixture + test, `docs/devops-deployment/kb-selfhost-deploy-runbook.md` (Phase 9–10 trỏ tới lệnh) |
| 1 | D retrieval | `knowledge/hybrid.py`, `knowledge/search_tool.py`, `ai/kb_answer_stages.py` (retrieve), test |
| 1 | E transcript | `api/routes_kb_chat.py`, `ai/kb_answer_store.py`, `api/admission.py`, `ui-v2/src/{lib/kbApi.ts,lib/kbTypes.ts,components/kb/useKbChat.ts,pages/KbChat.tsx,+ new component}`, tests |
| 1 | F infra-debt | `api/sse_bus_redis.py`, `runtime/cache.py`, `infra/k8s/local/pgbouncer.yaml`, `requirements*.txt`, tests |
| 2 | orchestrator | deploy api worker ui-v2 |
| 3 | A2 bakeoff, D-measure, E-e2e, C-run (tuần tự trên ollama) | handoff only |
| 4 | senior review → scan → commit → push |

## CONSTRAINTS
§0 §4.5 §5 §6.2 §7 §13 (root cause, test đỏ-khi-gỡ, luật 2 lần; KHÔNG chạm hằng số cổng FAQ/verifier/R-7, KHÔNG sửa guard policy). TECHDEBT.md: mỗi agent chỉ sửa Status dòng của mình; dòng mới để orchestrator thêm (tránh trùng ID).
