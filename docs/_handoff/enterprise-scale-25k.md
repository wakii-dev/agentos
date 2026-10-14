# enterprise-scale-25k — Execution Prompt

> Plan: `docs/specs/enterprise-scale-25k.html` — B duyệt 2026-10-11 ("chốt", OQ-1…OQ-9; OQ-9 = (b) phát từng câu đã kiểm, "làm hệ thống xịn xò, không compromise").
> Theo `.kiro/steering/rules.md` §1, §2, §13. Stages: 3.

## TASK
Đưa nền tảng KB/LLM lên mức enterprise 25k nhân viên: API scale ngang (SSE qua Redis pub/sub), quota Redis, PgBouncer + PG read replica, Redis HA, backpressure, multi-AZ manifests, SLO observability, streaming từng câu đã kiểm, Redis best practice; perf test qua ingress (thiết kế 1.250 CCU, stress 2.500) + golden không tụt.

## WORKING DIR
`<repo-root>` (frt-aix-bo), nhánh `feat/khoipd-kb-policy-chatbot` (tách từ `ci`).

## CONTEXT
- Local = kind 1 node (≈23 GB), ollama máy dev (gemma4:26b-a4b + e4b) — throughput model laptop rất thấp. **Perf test tầng nền tảng dùng LLM simulator** (OpenAI-compatible, TTFT/token-rate cấu hình được, chạy trong cluster, CHỈ cho perf test, chọn bằng config overlay `values-perf.yaml` — không phải mock trong E2E chức năng). Golden + Playwright vẫn chạy model thật.
- GPU chưa có ⇒ T-6 (vLLM pool) và T-12 (golden trên vLLM) chặn; chart đã sẵn (wave 3). Multi-AZ không test được trên 1 node ⇒ manifests + `helm template` + drain test giả lập.
- Đã có: Redis 1 pod, PG 1 pod, Keycloak, OTel collector (không có Prometheus/Grafana trong cluster). k6 v2.0.0 cài trên máy. Load tool: `services/runtime/ai/eval/kb_load_test.py`.
- Test PG `bash tmp/pgtest.sh …`; SQL `bash tmp/pgq.sh "…"`. FE Node 20.

## QUYẾT ĐỊNH B
OQ-1 CCU thiết kế 5% = 1.250 (stress 10% = 2.500); SLO R-1…R-6 như spec; HA multi-AZ ngay, DR region sau; 2×H100 baseline; FPT Cloud chính, giữ k8s chuẩn để sang AWS; dữ liệu mặc định VN; Redis cho pub/sub + R-17 best practice; OQ-9 (b).

## CONSTRAINTS
rules.md §0, §3, §4 (R-5 llm-guardrails: KHÔNG hiện chữ chưa kiểm — streaming (b) phải giữ nguyên tắc này), §5, §6, **§13**. Mỗi agent CHỈ sửa file trong cột FILES TO WRITE. Context7 cho mọi thư viện/chart/flag mới (Redis pub/sub client, PgBouncer, bitnami/CloudNativePG, k6). Không commit.

## STAGE 1 — song song (8 agent)
| Agent | Task | FILES TO WRITE |
|---|---|---|
| E1-bus | T-1 SSE bus → Redis pub/sub (+ fallback in-process khi 1 replica/Redis down có cảnh báo), gỡ ghim replica, HPA | `services/api/sse_bus.py`, `services/api/sse_drain.py`, `services/api/routes_streams.py` nếu cần, mới `services/api/sse_bus_redis.py`, `infra/helm/agentops-api/values*.yaml` (replicas/HPA/env), `templates/hpa.yaml` nếu chưa có, tests |
| E1-quota | T-2 rate limit/quota Redis token bucket per-tenant+per-user, 429 + Retry-After; áp cho `/kb/chat`, `/ai/*` | mới `services/api/rate_limit_redis.py`, `services/api/routes_ai.py` (thay in-memory), `services/api/routes_kb_chat.py` (chỉ gắn dependency quota), tests |
| E1-stream | T-14 (OQ-9 b) phát từng câu đã kiểm: verifier theo câu, guard đầu ra theo cụm 2–3 câu, chưa qua thì chưa hiện, không rút lại; frame tiến trình ≤1 s (đang tìm / tìm thấy N / đang soạn / đang kiểm) | `services/runtime/ai/kb_answer_stages.py`, `kb_answer_verify.py`, `kb_answer_frames.py`, mới `kb_answer_progressive.py`, ui-v2 `pages/KbChat*`/`lib/useKbChat*`/`lib/sse.ts`/`kbLabels.ts` nếu cần, tests (BE + vitest) |
| E1-redis | T-15 / R-17: module quy ước key `services/runtime/redis_keys.py`; audit + sửa mọi key hiện có (guard verdict, answer cache + reverse index giới hạn, singleflight, rewrite cache, sot_cache); kiểm TTL; tách logical DB theo mục đích (cache/lock/pubsub) qua config URL | mới `redis_keys.py`, `services/runtime/cache.py`, `services/runtime/ai/answer_cache.py`, `answer_cache_semantic.py`, `singleflight.py`, `kb_rewrite_cache.py`, `services/runtime/ai/guard/engine.py` (CHỈ hàm key/cache), `services/runtime/sot_cache.py`, tests |
| E1-data | T-3 PgBouncer (transaction mode) + T-4 PG read replica + T-5 Redis Sentinel trên kind (chart/manifests trong `infra/helm/bootstrap` hoặc `infra/k8s/local`), read-DSN routing cho retrieval/audit-read (db_pool hỗ trợ `AGENTOPS_DB_READ_URL`, fallback primary) + Redis client sentinel-aware | `infra/k8s/local/*` hoặc `infra/helm/bootstrap/*` (mới), `services/runtime/db_pool.py`, `services/runtime/knowledge/hybrid.py` (CHỈ chọn conn đọc), `services/runtime/cache.py`?? — KHÔNG (E1-redis sở hữu; ghi yêu cầu vào handoff), runbook `docs/runbook/data-ha-local.md`, tests |
| E1-bp | T-7 backpressure: admission bounded queue (wait có hạn) trước khi vào semaphore LLM; quá hạn ⇒ frame "Em đang bận" lịch sự (không 503); metric queue depth/wait | `services/runtime/ai/llm_concurrency.py`, mới `services/api/admission.py`, tests (KHÔNG sửa routes_kb_chat — E1-quota sở hữu; cung cấp dependency để Stage 2 gắn) |
| E1-ops | T-8 SLO observability: metric TTFT/full/tenant (label tenant bounded), Prometheus + Grafana trên kind (kube-prometheus-stack hoặc tối giản), recording rules + burn-rate alerts, dashboard JSON; T-10 JWKS cache verify/test; T-9 multi-AZ: anti-affinity + topologySpread + PDB trong templates api/worker/vllm | mới `infra/observability/**`, `services/runtime/knowledge/metrics.py` (thêm metric TTFT/full), `services/api/auth*.py` (JWKS cache nếu thiếu), `infra/helm/agentops-{api,worker}/templates/{deployment,pdb}.yaml`, `infra/helm/vllm/templates/deployment.yaml`, tests |
| E1-perf | LLM simulator (OpenAI-compatible stream, TTFT/tok-s/error-rate cấu hình) + overlay `values-perf.yaml`; k6 scripts kịch bản S1 ramp, S2 steady peak, S3 spike, S4 soak (rút gọn local), S5 fairness, F1–F5 failure injection; runner + report | mới `tools/llm_sim/**` (Dockerfile + app), `infra/kind/llm-sim.yaml`, `infra/helm/agentops-{api,worker}/values-perf.yaml`, `perf/k6/**`, `docs/runbook/perf-test.md` |

Exit gate: test xanh (`test_guard_* test_kb_* test_knowledge* test_llm* test_answer_cache* test_singleflight* test_migration* test_ai_gateway test_config* test_rbac_matrix test_chat_agent* test_db_pool* + test mới`), FE check + vitest, helm lint/template các chart, k6 script `k6 inspect` OK. Handoff `docs/_handoff/enterprise-scale-25k-stage-1-done.md`.

## STAGE 2 — tích hợp + đo (2 agent tuần tự trong 1 stage)
- E2-int: gắn admission vào `/kb/chat`, deploy tất cả lên kind (data HA, Redis Sentinel, PgBouncer, Prometheus/Grafana, API 3 replica + HPA, llm-sim cho perf), Playwright 2 lần (model thật), trace event qua 2 pod.
- E2-perf: chạy S1→S5 + F1–F5 với llm-sim qua ingress; báo cáo SLO pass/fail theo tầng nền tảng; số pod/CPU/RAM mỗi tầng ⇒ cập nhật capacity model trong spec; golden full model thật (nền) không tụt (fair ≥ 89,3%, chặn nhầm ≤1%, 0 leak).
Handoff stage-2.

## STAGE 3 — Senior review → scan → commit (+ casan-assess nếu chạy được)

## FINAL EXIT
R/T ✅ trừ T-6/T-12 (GPU) và phần đo multi-AZ thật · SLO tầng nền tảng đạt ở 1.250 CCU (với llm-sim) · stress 2.500 không 503/không restart · golden không tụt · review 0 P0–P1 · scan CLEAN · commit.

## STAGE 0 (orchestrator, đã xong)
Settings mới trong `services/api/kb_serving_settings.py` (đọc qua `settings.<name>`; KHÔNG agent nào sửa file config): `sse_bus_mode`, `redis_cache_url/redis_lock_url/redis_pubsub_url`, `redis_sentinels/redis_sentinel_master`, `db_read_url`, `quota_enabled/quota_user_rpm/quota_tenant_rpm`, `admission_max_inflight/admission_queue_wait_s`, `stream_guard_batch_sentences`. Lưu ý: đã có rate limiter tenant dùng Redis khi có `REDIS_URL` (`config.py` ~dòng 408, `get_redis_url`) — E1-quota phải tái dùng/mở rộng, không viết cái thứ hai. Cần setting khác ⇒ ghi vào báo cáo, orchestrator thêm.
