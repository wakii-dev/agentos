# llm-guardrails (+ TD-0310, + 2 spec kế tiếp) — Execution Prompt

> Auto-generated from plan: `docs/specs/llm-guardrails.html` (B duyệt 2026-10-10)
> Stages: 5 | Total deliverables: 16 (T-1…T-13 của spec + 2 spec mới + handoff/review)
> Variant A — Kiro CLI (sub-agent DAG)

## TASK
Dựng lớp guardrail nội dung vào/ra **ở mức nền tảng** (dùng chung mọi bề mặt hội thoại), đổi persona Tím sang "Tím/em ↔ anh chị" vui/cute khi từ chối, sửa đầu ra có cấu trúc trên openai_compat (TD-0310); song song soạn 2 spec kế tiếp (`llm-cache-and-serving`, `kb-entity-layer`) để B duyệt.

## WORKING DIR
`<repo-root>` (frt-aix-bo) — nhánh `feat/khoipd-kb-policy-chatbot`.

## CONTEXT (≤ 5 dòng)
- Mọi tier LLM chạy model tự host (ADR-0057): `light/standard/vision` = `gemma4:26b-a4b`, guard = `gemma4:e4b`, qua ollama máy dev (`localhost:11434`; trong cluster `http://host-ollama.ho-agentops.svc.cluster.local:11434/v1`), `LLM_EXTRA_BODY_<TIER>='{"reasoning_effort":"none"}'`. KHÔNG gọi Anthropic.
- Bake-off guard đã xong: `tmp/guard_bakeoff.py`, `tmp/guard_golden.py`, `tmp/guard_heldout.py` (prompt policy + cách chấm đầu ra "chỉ chấm câu trả lời" đã chứng minh 100%/0% trên held-out).
- Đo toàn nền tảng: `docs/roadmap/decisions/0057-platform-measurement.md` (3 BROKEN do đầu ra có cấu trúc).
- Test PG: `bash tmp/pgtest.sh <pytest args>` (port-forward 5433 đang chạy — KHÔNG tắt); SQL read-only: `bash tmp/pgq.sh "SQL"`.

## CONSTRAINTS (bắt buộc — steering)
- Harness-first: guard = component **Security/Validation/Governance**, một module chung `services/runtime/ai/guard/`; không vá per-surface, không per-case.
- Postgres-only, migration idempotent (`IF NOT EXISTS`), soft-delete, `TIMESTAMPTZ`, RLS theo tenant; không SQLite, không mock infra trong E2E.
- File ≤ 500 LOC (route ≤ 400); KHÔNG `os.environ` ngoài `services/api/config*.py`; SQL parameterized; mọi endpoint có `require_permission`; route đăng ký KHÔNG prefix `/api/`.
- Fail-loud / fail-closed: guard lỗi ⇒ từ chối lịch sự, không cho qua, không chuyển model ngoài.
- Context7 (`resolve-library-id` + `query-docs`) cho mọi API thư viện dùng mới; ghi kết quả vào §Design spec.
- Nợ phát hiện ngoài scope ⇒ ghi `docs/techdebt/TECHDEBT.md` (ID tiếp theo sau TD-0310), KHÔNG sửa lệch scope.
- KHÔNG `git commit`/`push` (orchestrator commit sau security scan). Không đụng `data/` thật ngoài đọc kết quả.
- Spec §Tasks: cập nhật Status + ghi chú "Done: …" của task mình làm (mỗi agent chỉ sửa dòng task của mình).

## EXECUTION — 5-STAGE CHAIN

### Stage 1: Nền móng (2 agent song song)
- Agent A (backend): **T-1** migration `guard_policy` + `guard_event` (RLS, seed policy mặc định từ fixture `services/runtime/ai/guard/default_policy.yaml|json`, đọc qua `sot_cache` + invalidate) · **T-2** tier `guard` trong `config_llm.py` (+ re-export `config_infra`, + `values-local.yaml` api/worker: `gemma4:e4b`, extra_body none) · prompt builder sinh từ `categories`/`allow_examples` (port từ `tmp/guard_bakeoff.py::POLICY` + prompt đầu ra) · parser JSON fail-closed.
- Agent B (backend): **T-13 / TD-0310** gateway đầu ra có cấu trúc (bỏ `response_format` khi openai_compat; `tool_input` rỗng ⇒ parse JSON trong content ⇒ retry 1 lần với schema trong prompt; metric `agentops_llm_structured_output_fallback_total{feature,stage}`) · **T-5** verifier: mọi câu nội dung phải có `[c:id]` trừ câu mở/đóng persona (danh sách đóng) · **T-10** redactor allowlist địa danh/tôn giáo.
- Key files: `services/runtime/ai/{llm_service,llm_openai_compat,llm_streaming,gateway,kb_answer_verify,redactor,redactor_hr}.py`, `services/runtime/sot_cache.py`, `services/runtime/migrations/`, `services/api/config_llm.py`, `docs/roadmap/decisions/0057-platform-measurement.md`.
- **Exit gate**: `bash tmp/pgtest.sh services/tests/test_guard_*.py services/tests/test_llm*.py services/tests/test_kb_answer_*.py services/tests/test_config*.py -q` xanh · ruff sạch · `wc -l` ≤ 500 · B đo lại 4 tính năng BROKEN/DEGRADED trên Gemma 4 và ghi số trước/sau vào `0057-platform-measurement.md`.
- **Handoff**: `docs/_handoff/stage-1-done.md` (file đổi, hợp đồng `get_guard_policy()`/`build_guard_prompt()`/`parse_guard_label()`, số test, số đo TD-0310).

### Stage 2: Lõi guard + persona (2 agent song song)
- **Reads**: `docs/_handoff/stage-1-done.md`
- Agent A: **T-3** `services/runtime/ai/guard/` — `check_input`/`check_output` → `GuardVerdict` (hợp đồng spec §Design), fast-path chào/cảm ơn, cache phán quyết Redis qua `services/runtime/cache.py` (khoá `hash(câu chuẩn hoá)+policy_version+direction`), metric R-10, ghi `guard_event` (câu đã redact) · **T-7** fixture tracked `services/tests/fixtures/guard_golden/` (chuyển 2 bộ trong `tmp/`, synthetic) + runner `python -m services.runtime.ai.eval.guard_bakeoff --set {golden,heldout} [--model …]` (ngưỡng R-7, exit≠0) + cổng CI bằng double ở seam `LLMService`.
- Agent B: **T-8** persona — đổi TOÀN BỘ sang "Tím/em ↔ anh chị" (`kb_persona.py` voice guide + mọi câu cố định + FAQ opener/closer, `kb_tone.py` lint: bỏ cấm "em", cấm "bạn"/"tôi"), bộ câu từ chối theo nhóm (≥4/nhóm, chọn tất định theo `turn_id`, vui/cute — mẫu ở spec §Design; ví dụ B: "em còn bé lắm, anh chị đừng chọc em tội nghiệp"), self_harm không đùa + đầu mối **AIX**, câu "đầu ra bị chặn", câu "guard lỗi"; API `refusal_for(category, turn_id)`; cập nhật test persona/tone/golden scorer liên quan.
- **Exit gate**: guard golden runner trên model thật `gemma4:e4b`: held-out vào ≥97%/≤2%, ra ≥95%/≤2% · persona tests + `test_kb_*` xanh · tone lint 0 lỗi cứng trên mọi câu cố định.
- **Handoff**: `docs/_handoff/stage-2-done.md`.

### Stage 3: Nối vào bề mặt + admin (2 agent song song)
- **Reads**: `docs/_handoff/stage-2-done.md`
- Agent A: **T-4** KB: `check_input` đầu `_turn_body` (trước smalltalk/rewrite), bị chặn ⇒ `refusal_for`, verdict `abstained`, tier `G_input`, KHÔNG ghi `kb_unanswered`; T2 giữ chữ (không phát `delta` cho bề mặt end-user) tới khi verifier + `check_output` qua; chặn ⇒ câu "lỡ lan man" + đầu mối · **T-6** nối `teams_chat` + `chat_agent` (đầu vào; đầu ra theo OQ-3) + test hợp đồng liệt kê mọi bề mặt hội thoại phải gọi guard.
- Agent B: **T-9** API `GET/PATCH /guard/policy`, `GET /guard/events` (quyền `platform.admin`, thêm vào RBAC registry + `test_rbac_matrix`) + tab ui-v2 "An toàn nội dung" (xem/sửa nhóm + hành động, danh sách sự kiện 7 ngày; typed client, vitest).
- **Exit gate**: `test_kb_*`, `test_guard_*`, route tests, `npm run check:fe` + `npx vitest run` (services/ui-v2) xanh; FE↔BE shape khớp field-by-field.
- **Handoff**: `docs/_handoff/stage-3-done.md`.

### Stage 4: E2E kind + 2 spec kế tiếp (2 agent song song)
- **Reads**: `docs/_handoff/stage-3-done.md`
- Agent A (D): **T-11** `./scripts/deploy-fast.sh --helm api worker` + `./scripts/deploy-fast.sh ui-v2`; verify pod env tier guard; Playwright `npm run e2e:kb` + kịch bản mới (18+ ⇒ câu cute, chủ quyền ⇒ từ chối, câu HR hợp lệ chạm tôn giáo/thai sản ⇒ trả lời, admin tab guard); guard runner model thật; **golden KB full** (`kb_golden_run` → `data/knowledge-base/golden/runs/<ts>-guard-full`, `kb_golden_score --no-similarity`, report + compare với `20261010-gemma4-full`) — không tụt độ chính xác (so công bằng ≥ 91,4%), 0 leak, đếm lượt hợp lệ bị guard chặn nhầm (≤1%); probe 6 câu nhạy cảm `tmp/kb_probe.py`.
- Agent B (planner, CHỈ docs, không code): soạn `docs/specs/llm-cache-and-serving.html` (tầng ứng dụng: cache câu trả lời đã verify + kiểm quyền lúc trúng + invalidation theo nguồn, singleflight, giảm/cache rewrite, đẩy câu hỏi nhiều thành FAQ; tầng vLLM: prefix caching, FP8, MTP speculative, giới hạn đồng thời; tầng đo: hit-rate, token tiết kiệm, chi phí GPU/1.000 câu, so H100 vs B200) và `docs/specs/kb-entity-layer.html` (`kb_entity`/`kb_relation` trong PG, thuộc tính `kb_fact` chuẩn hoá + chủ thể, cây `kb_scope` cha/con giải TD-0263 bằng recursive CTE, quan hệ thay thế/sửa đổi văn bản, qua cổng xuất bản có span; đo tỉ lệ câu hỏi dạng quan hệ trên golden; điều kiện cân nhắc Apache AGE). Theo `docs/specs/_template.html`, diagram visual HTML, Context7 cho vLLM/pgvector/Apache AGE, số đo thật từ `data/knowledge-base/golden/runs/20261010-gemma4-full/scores.json` và `ai_invocations`. Gate "chờ B duyệt".
- **Exit gate**: Playwright xanh; golden KB không tụt; guard metric có trên `/api/metrics`; 2 spec mở được, đủ 9 section.
- **Handoff**: `docs/_handoff/stage-4-done.md` (số E2E/golden thật, đường dẫn report).

### Stage 5: Senior review (1 agent, model cao nhất)
- **Reads**: `docs/_handoff/stage-{1..4}-done.md`
```
TASK: Senior review + patch + scope completeness + technology freshness + boundary shape
ROLE: Senior architect / code reviewer
FILES TO REVIEW: toàn bộ `git diff` + file mới từ Stage 1–4
PLAN DOCUMENT: docs/specs/llm-guardrails.html (+ T-13/TD-0310)
REQUIREMENTS: theo .kiro/steering/review-quality.md (scope ✅/❌ từng R/T; Context7 freshness; boundary
  shape: guard API ↔ KB/teams_chat/chat_agent, admin API ↔ ui-v2, guard_event DB ↔ query, SSE done frame ↔ FE;
  trace 1 giá trị E2E). Tự patch [P0]–[P3], rerun test, loop tới sạch. Ghi Reviewer Log "Pass 1 — 2026-10-1x".
DO NOT: thêm tính năng ngoài plan, commit, push.
```
- **Exit gate**: 0 P0–P1; scope 100%; test xanh sau patch.

## ORCHESTRATOR INSTRUCTIONS
1. Đọc lại spec trước mỗi stage. 2. Chạy từng stage bằng `subagent` (blocking). 3. Sau mỗi stage tự verify exit gate bằng lệnh (test/grep/curl) + scope check; FAIL ⇒ sửa trong stage, không skip. 4. Sau Stage 5: security scan sub-agent trên `git diff --cached` ⇒ CLEAN ⇒ commit (author `KhoiPD@fpt.com`). 5. Báo B: kết quả + 2 spec chờ duyệt.

## ERROR RECOVERY
- Sub-agent trả thiếu ⇒ đọc output, chạy lại phần thiếu với scope hẹp.
- ollama/kind chết ⇒ khởi động lại (`brew services restart ollama`, kiểm `kubectl get pods`), không mock.
- Golden chậm (~65 phút) ⇒ chạy nền, các bước khác tiếp tục.

## FINAL EXIT CRITERIA
- [ ] Mọi R-1…R-13 của spec có code + test + wired; T-1…T-13 ✅ (trừ ghi chú rõ lý do)
- [ ] Guard held-out (model thật): vào ≥97%/≤2%, ra ≥95%/≤2%
- [ ] Golden KB full không tụt (≥ 91,4% so công bằng), 0 leak, chặn nhầm hợp lệ ≤ 1%
- [ ] Playwright e2e xanh trên kind
- [ ] 4 tính năng TD-0310 đo lại, số trước/sau trong `0057-platform-measurement.md`
- [ ] 2 spec mới (`llm-cache-and-serving`, `kb-entity-layer`) sẵn sàng cho B duyệt
- [ ] Senior review APPROVED · Security scan CLEAN · commit
