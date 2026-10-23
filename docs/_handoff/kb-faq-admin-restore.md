# kb-faq-admin-restore — Execution Prompt
> Plan: `docs/specs/kb-faq-admin-restore.html` (B duyệt 2026-10-22) · Stages: 4 · Deliverables: 16 (T-1…T-16) + OQ-7 (rules)

## TASK
Khôi phục chất lượng sinh FAQ (golden FAQ làm cổng, context, gate mới, chọn biến thể bằng số đo trên H100) và
màn quản trị KB (OCR, "4 mắt" thành dữ liệu, menu, UAT pack + lane), theo RCA `docs/_handoff/kb-v3-regression-rca.md`.

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos/tmp/wt-kb-restore`, nhánh `fix/v3-kb-faq-admin-restore` (tách từ `origin/ci`;
merge lại `origin/ci` trước khi push). Python: `/Users/koi/Documents/workspaces/agentos/.venv/bin/python`.

## CONTEXT
- Code sinh FAQ v3 = v2 a51e47ba; chất lượng tụt do đổi Sonnet → Gemma 4 26B-A4B (H100). Mọi tier text cùng model/endpoint.
- Test PG: `AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test`, **`-n 0`**, từng file/chunk. **Cấm cổng 5433 (v2 live).**
- E2E: kind `kind-agentos`, `https://agentos.test:8443` (resolve 127.0.0.1). Mutex `/private/tmp/claude-501/kind-lock` (mkdir; ghi file `owner`).
- CI chỉ-đọc: `KUBECONFIG=/Users/koi/Documents/workspaces/agentos/.env.ci/kubeconfig`, SELECT only; ngoại lệ duy nhất: lệnh sửa OCR sau khi phiên chính "go".

## QUYẾT ĐỊNH B (2026-10-22, tất cả theo khuyến nghị)
- OQ-1 (b): `sod_mode` thêm `no_self_edit`, mặc định tắt (= v2), UI Portal + audit.
- OQ-2: `etl_v2/repair_ocr_status.py` khoá theo idmap + trạng thái v2; dry-run → gửi phiên chính → chờ "go" → ghi thật trên CI.
- OQ-3: không commit văn bản HR; nội dung golden ở bucket eval; repo chỉ manifest + held-out sạch PII.
- OQ-4: `kb.faq.reasoning_effort` override theo lời gọi qua gateway; không đổi tier dùng chung.
- OQ-5: KB admin ở vị trí 3; không làm lối tắt.
- OQ-6: chỉ sinh lại FAQ máy sinh chưa ai chạm, chỉ sau khi golden đạt trên kind; bản mới là candidate trong chuỗi duyệt.
- OQ-7: luật "port phải đo được so với v2" → `rules.md` §1.11 + `_template.html` (đã làm ở commit stage 0).
- OQ-8: gate chặt hơn được chấp nhận nếu 0 false-block trên FAQ v2-Sonnet.

## CONSTRAINTS (lặp lại trong mọi brief sub-agent)
- rules §0, §3, §4.1–4.3, §5, §6 (LOC budget: route 400 · tsx 300 · test 800 · khác 500), §7, §13.
- Không commit trong stage (orchestrator commit ở ranh giới stage, `--author="KhoiPD <KhoiPD@fpt.com>"`, không AI attribution,
  không `--no-verify`/hooksPath). **Không `git stash`.**
- Không in secret; chỉ đọc field có tên trong file credential; không probe endpoint bằng secret khác.
- LLM chỉ H100 tiers; không Anthropic/external.
- UI đổi → hướng dẫn VN/EN (orchestrator gộp ở cuối stage từ đoạn văn agent ghi trong handoff).
- TD id mới: dải **TD-1300…TD-1319** dành cho spec này (đã kiểm trống trên mọi nhánh remote + worktree 2026-10-22).

## STAGES (DAG)

### Stage 1 — song song — Reads: spec
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| golden | T-1, T-2 | `ai/eval/kb_faq_golden_{build,run,score,report}.py`, `ai/eval/thresholds.yaml` (mục `kb_faq_golden`), `services/tests/fixtures/kb_faq_golden/*`, `services/tests/test_kb_faq_golden_{build,score}.py` |
| faq | T-3, T-8 | `knowledge/faq_gate.py`, `faq_gate_text.py`, `faq_qualifier.fixture.json`, `faq_derived.py`, `faq_gen.py`, `faq_gen_context.py`, `faq_gen_prompts.py`, `services/runtime/kb_settings_store.py`, `ai/gateway.py` (nếu cần), `services/ui-v2/src/lib/labels.ts`, tests `test_kb_faq_gate_quality.py`, `test_kb_faq_gen_context.py` |
| etl | T-4 | `etl_v2/plan_knowledge.py`, `value_map_check.py`, `reconcile.py`, `repair_ocr_status.py`, `contracts/naming-map.json`, `test_etl_v2_ocr_status.py` |
| nav-bff | T-5, T-6 | `services/ui-v2/src/lib/nav.ts`, `nav.test.ts`, `services/bff/src/authRoutes.ts` + test BFF |
| sod | T-7 | `knowledge/approval_chain.py`, `faq_approval.py`, migration mới + registry, `services/api/routes_kb_approval.py`, `kbApprovalTypes.ts`, `ApprovalStagesTab.tsx`, tests approval |
| ingest | T-10 | `knowledge/doc_quality.py`, `metrics_extra.py`, `activities/kb_derive.py`, `test_kb_doc_quality_stub.py` |
- Exit gate: lệnh exit gate của từng T-x trong spec §Tasks (PG 5434 `-n 0`); `npm run check:fe`; `cd services/bff && npm run check`; `make contracts-check`.
- Handoff: `docs/_handoff/kb-faq-admin-restore-stage-1-done.md`. Sau commit: chạy dry-run OCR trên CI → gửi phiên chính.

### Stage 2 — Reads: stage-1-done
| golden | T-12 | `ai/eval/kb_release_check_faq.py`, `kb_release_check.py`, `test_kb_release_check_faq.py` |
| regen | T-9 | `knowledge/faq_regen.py`, `faq_regen_cli.py`, `test_kb_faq_regen.py` |
- Exit gate: `pytest services/tests/test_kb_release_check*.py services/tests/test_kb_faq_regen.py` (PG 5434 `-n 0`).

### Stage 3 — kind (giữ mutex) — Reads: stage-2-done
| measure | T-11 | chỉ settings/data + §Design-6 (orchestrator ghi spec) |
| uat | T-13 | `docs/guides/kb-uat-pack.html`, `services/ui-v2/e2e/kb-uat.spec.ts`, `playwright.config.ts`, `scripts/e2e-local.sh`, `Makefile` |
- Exit gate: golden FAQ biến thể thắng exit 0; `npx playwright test --project=kb-uat` xanh qua ingress.

### Stage 4 — Reads: stage-3-done
T-14 sinh lại trên kind · T-15 CI (sửa OCR sau "go", `scripts/kb-uat-ready.sh`) · T-16 docs + E2E + golden chat + senior review + scan → commit → merge origin/ci → push → MR.

## ORCHESTRATOR
Đọc lại spec mỗi stage · chạy stage bằng sub-agent · tự verify exit gate bằng lệnh · FAIL ⇒ §13.3 trong stage đó ·
ghi handoff · commit ở ranh giới stage · stage kế.

## ERROR RECOVERY
Agent trả thiếu ⇒ chạy lại phần thiếu scope hẹp · hạ tầng chết ⇒ khởi động lại, không mock · việc lâu ⇒ chạy nền ·
Context7 không có ⇒ ghi `unverified` · không biến thể nào đạt ngưỡng ⇒ DỪNG, báo B kèm số đo (không hạ ngưỡng).

## FINAL EXIT
R/T 100% ✅ · golden FAQ đạt ngưỡng trên kind + so run trước · `kb-uat` xanh · golden chat không tụt · review 0 P0–P1 ·
scan CLEAN · merge origin/ci · push · MR vào `ci`.
