# kb-platform-wave2 — Execution Prompt

> Plans (B duyệt 2026-10-11): `docs/specs/llm-cache-and-serving.html` (T-1…T-7, T-9 phần đo; T-8 vLLM chờ GPU),
> `docs/specs/kb-entity-layer.html` (T-1…T-8; OQ-1 = **B**), `docs/specs/llm-guardrails.html` T-14, TD-0313.
> Stages: 4 · theo `.kiro/steering/rules.md` §1, §2, §13.

## TASK
Wave 2 của KB/nền tảng LLM: ổn định khi model chậm (TD-0313), guard luôn nêu nhóm khi chặn (T-14), cache câu trả lời đã verify + singleflight + cache rewrite + đẩy FAQ, lớp thực thể/quan hệ + chuẩn hoá `kb_fact`, nhãn phạm vi trên UI (phương án B); E2E + golden + load test.

## WORKING DIR
`<repo-root>` (frt-aix-bo), nhánh `feat/khoipd-kb-policy-chatbot` (tách từ `ci`).

## CONTEXT
- Mọi tier LLM tự host (ADR-0057): light/standard/vision = `gemma4:26b-a4b`, guard = `gemma4:e4b`, qua ollama máy dev (`localhost:11434`; trong cluster `http://host-ollama.ho-agentops.svc.cluster.local:11434/v1`). KHÔNG gọi Anthropic.
- Test PG: `bash tmp/pgtest.sh <pytest args>` (port-forward 5433 đang chạy — KHÔNG tắt); SQL read-only `bash tmp/pgq.sh "SQL"`. FE: Node 20 (`source ~/.nvm/nvm.sh; nvm use 20`).
- Settings mới ĐÃ có (Stage 0, orchestrator): `services/api/kb_serving_settings.py` — `answer_cache_enabled/ttl_s/semantic_enabled(False)/semantic_tau`, `singleflight_wait_s`, `rewrite_cache_ttl_s`, `faq_promote_min_hits(5)/window_days(30)`, `llm_max_concurrency(8)/llm_concurrency_wait_s`, `guard_timeout_s(10)`. Đọc qua `from services.api.config import settings` + `getattr(settings, "<name>", <default>)`. KHÔNG sửa `services/api/config*.py`.
- Golden mốc: `data/knowledge-base/golden/runs/20261011-guard-full-v6` (fair 90,43%, chặn nhầm 0,11%, verify_failed 55).

## QUYẾT ĐỊNH B
- Cache: semantic hit TẮT mặc định; xoá khi nguồn đổi + TTL 7 ngày; promote FAQ N=5/30 ngày; H100 vs B200 quyết bằng số đo; guard replica riêng.
- Entity: 8 predicate đóng, LLM không tự đặt; trùng tên ⇒ người xử, không tự gộp; attribute rác giữ lịch sử, status rejected, chỉ attribute đã map vào đường trả lời; AGE chỉ khi câu quan hệ ≥15–20% và CTE không đủ.
- **Cây phạm vi: phương án B** — KHÔNG mở rộng tổ tiên lúc retrieval; UI ghi rõ "Đang xem phạm vi X" + cách bỏ chọn. `parent_id` vẫn thêm cho tra cứu/hiển thị.
- Guard (T-14): block PHẢI nêu nhóm policy; bỏ luật "block không nêu nhóm ⇒ allow".

## CONSTRAINTS
`.kiro/steering/rules.md` §0, §3, §4, §5, §6, **§13 (bắt buộc: đọc module + callers + 1 ví dụ làm khuôn trước khi viết; canonical path; không bịa; không vẽ vời; gặp lỗi theo 13.3, luật 2 lần)**. File ≤500 LOC (route ≤400), migration idempotent + RLS, SQL parameterized, metric cho call ngoài. Context7 cho API thư viện mới. Mỗi agent CHỈ sửa file trong cột FILES TO WRITE; cần sửa file khác ⇒ ghi vào báo cáo, không sửa. Không commit. Cập nhật đúng dòng task của mình trong spec §Tasks.

## STAGES (DAG)

### Stage 1 — song song (6 agent, không trùng file)
| Agent | Deliverables | FILES TO WRITE | Khuôn / canonical |
|---|---|---|---|
| S1-stab | TD-0313 | `services/runtime/ai/llm_concurrency.py` (mới), `services/runtime/ai/llm_service.py`, `services/runtime/ai/llm_streaming.py`, file định nghĩa route `/health` + probe trong `infra/helm/agentops-api/templates/deployment.yaml` nếu cần (KHÔNG sửa guard/) | `llm_breaker.py` pattern |
| S1-guard | guardrails T-14 + guard timeout (`guard_timeout_s`) | `services/runtime/ai/guard/{engine,prompt}.py`, `default_policy.json`, `services/tests/test_guard_*.py`, `services/runtime/ai/eval/guard_bakeoff.py` nếu cần | prompt hiện có |
| S1-cache | cache T-1, T-2 (API ACL re-check), T-4 (semantic, tắt), T-5 singleflight | `services/runtime/ai/answer_cache.py` (mới, có thể tách `answer_cache_acl.py`), `services/runtime/ai/singleflight.py` (mới), tests mới | `services/runtime/cache.py`, `guard/engine.py` cache, `knowledge/hybrid.py` SQL ACL |
| S1-rewrite | cache T-6 (cổng follow-up + cache rewrite; bake-off e4b vs 26b chỉ báo số) | `services/runtime/ai/kb_rewrite.py`, `kb_rewrite_switch.py` nếu cần, tests rewrite | `kb_rewrite.py` |
| S1-entity | entity T-1, T-2, T-3, T-4 (migrations, registry, fact subject/attribute_key, dò lại 153 mâu thuẫn dry-run), T-5 phần dữ liệu (`kb_scope.parent_id`, KHÔNG đổi retrieval) | `services/runtime/migrations/kb_entity_layer.py` (mới) + đăng ký registry migration, `services/runtime/knowledge/{entity_store,attribute_registry,fact_normalize}.py` (mới), `services/runtime/knowledge/fact_store.py`, tests mới | `knowledge_policy_kb_sources.py`, `faq_gate.verify_span` |
| S1-label | entity T-8 (nhãn relational/multi_hop cho golden, thị phần) + R-5 UI phương án B (nhãn "Đang xem phạm vi X" + bỏ chọn — kiểm cái đã có trước) | `services/runtime/ai/eval/kb_golden_relational.py` (mới), ui-v2 `components/kb/*Scope*`/`KbChat*` + `lib/kbLabels.ts` | `kb_golden_build.py`, chip "Áp dụng cho" hiện có |

Exit gate: `bash tmp/pgtest.sh services/tests/test_guard_*.py services/tests/test_kb_*.py services/tests/test_llm*.py services/tests/test_answer_cache*.py services/tests/test_singleflight*.py services/tests/test_kb_entity*.py services/tests/test_migration*.py -q` xanh; FE `check:fe` + `vitest` xanh; guard bake-off thật R-7 PASS. Handoff `docs/_handoff/kb-platform-wave2-stage-1-done.md`.

### Stage 2 — nối vào luồng (3 agent)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| S2-cachewire | cache T-1 nối vào `kb_answer` (đọc trước T2, ghi sau verifier + guard), T-3 invalidation (supersede/archive/kb_conflict), T-7 promote FAQ qua `faq_gate`, metric R-14 | `services/runtime/ai/kb_answer.py`, `kb_answer_stages.py`, `knowledge/supersede.py`, `knowledge/conflict_gate.py`/`faq_publish.py` (hook), `knowledge/source_store.py` (archive hook), tests |
| S2-entitywire | entity T-6 (thay_thế/sửa_đổi khi ingest, span bắt buộc), T-7 retrieval entity-aware 1–3 hop CTE (giữ ACL/scope) | `activities/kb_ingest.py`/`kb_derive.py`, `knowledge/search_tool.py`, `knowledge/hybrid.py`, `knowledge/entity_*.py`, tests |
| S2-loadtest | script load test p95↔concurrency qua ingress (cache T-9 phần kind) | `services/runtime/ai/eval/kb_load_test.py` (mới) |

Exit gate: test xanh; trace 1 câu hỏi lặp lại ⇒ lần 2 cache hit qua ingress (log/metric). Handoff stage-2.

### Stage 3 — E2E + đo (1 agent D + nền)
deploy-fast (`--helm api worker`, `ui-v2`); Playwright e2e:kb (+ kịch bản nhãn phạm vi, cache hit); guard bake-off thật; golden KB full (nền) — fair ≥ 89,4% (mốc 90,43% −1), chặn nhầm ≤1%, 0 leak; load test 1→N (ghi điểm bão hoà, pod API không restart); số hit-rate cache; dry-run mâu thuẫn trước/sau. Handoff stage-3.

### Stage 4 — Senior review → scan → commit
Reviewer model cao nhất; §8 + 4 câu §13; boundary: cache ↔ kb_answer frame, entity ↔ retrieval, UI nhãn ↔ BE scope.

## ORCHESTRATOR
Đọc lại spec mỗi stage · kiểm exit gate bằng lệnh · FAIL ⇒ §13.3 trong stage · ghi handoff · stage kế.

## ERROR RECOVERY
Agent trả thiếu ⇒ chạy lại phần thiếu · ollama/kind chết ⇒ khởi động lại, không mock · golden ~90 phút chạy nền.

## FINAL EXIT
R/T đã duyệt ✅ (trừ T-8 vLLM chờ GPU) · golden + guard đạt ngưỡng · Playwright xanh · load test không restart pod · review 0 P0–P1 · scan CLEAN · commit.
