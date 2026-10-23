# teach-compose-v2 — Execution Prompt
> Plan: docs/specs/teach-compose-v2.html (B duyệt 2026-10-22, chat: "Duyệt tech compose" — trước bản cuối; **B duyệt đổi phạm vi 2026-10-23** — vòng thầy–trò) · Stages: 12 (S0–S10, gồm S5b) · Deliverables: T-0…T-35 (T-1a/T-1b, T-17a/T-17b) · **B 2026-10-23 lần 2: không trần lượt, ngữ cảnh là lõi**

## TASK
Dựng lại khâu soạn quy trình dạy việc quanh **Process IR có kiểu**: LLM chỉ trích phần tử (kèm bằng chứng), bộ biên dịch tất định IR → DAG qua `op_to_skill`, node `pending` + cổng kích hoạt, chạy khô trên file mẫu + kiểm nghiệp vụ, golden v2 (trung bình 3 run ≥ 0.9, draft-strict + executable-strict).

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos/tmp/wt-golden`, nhánh `feat/v3-teach-compose-golden` cắt từ `origin/ci` @ `d7620b4` (đã có MR !22). Trước push: merge `origin/ci`, chạy lại gate.

## CONTEXT
- Bản phân tích gốc: scratchpad `golden-analysis.md` (nhóm A1/A2/B–G, trần, dao động). Tiền nhiệm: `docs/specs/teach-recorded-workflow-e2e.html` (D-21 số đo, OQ-11).
- Đo mới nhất (v1): golden 0.6957, held-out 0.6818 (MEAS5).
- Test PG: CHỈ cổng 5434, `-n 0`, template riêng mỗi agent (TD-1407) qua plugin `scratchpad/fi/plug/fi_private_template.py` + `FI_PRIVATE_TEMPLATE=<tên riêng>`; xoá DB tạm sau khi chạy. 5433 CẤM. Không in DSN.
- Kind dùng chung: mutex `/private/tmp/claude-501/kind-lock` (mkdir, có trap nhả); KHÔNG bao giờ cướp khoá; `--context kind-agentos`; không prune Docker; không chạm `*agentops*`.
- Ledger: TD mới từ dải trống đã kiểm (≥ TD-1600, kiểm `git grep` trên mọi nhánh remote + worktree trước khi dùng). ADR mới ≥ 0092 (kiểm trống).

## QUYẾT ĐỊNH B (2026-10-22)
1. Quy tắc không biên dịch được ⇒ node `pending` trong graph, cổng kích hoạt chặn (đảo AD-FIN1).
2. Golden protocol v2: dòng mẫu + câu trả lời soạn sẵn; báo draft-strict VÀ executable-strict; giữ số protocol cũ; cổng = trung bình 3 run ≥ 0.9.
3. Nhóm D: concat ở node upload tính là merge chỉ khi kết quả trên file mẫu giống hệt.
4. Rule IR là hợp đồng mới. "Back to basic, làm lại kiến trúc" — không vá composer cũ.

## CONSTRAINTS
rules §0, §1–§2, §3 (một đường `op_to_skill`, không per-case, INV-1/INV-2), §4 (tier tự host, guard, redact, KHÔNG gửi `response_format` cho openai_compat trừ khi Context7 + kiểm thật cho phép qua `extra_body` — OQ), §5, §6, §7, §13. Không thử endpoint bằng secret của bất kỳ file nào. Commit theo ranh giới stage (hook đầy đủ, không `--no-verify`, không biến bỏ qua trừ commit chỉ-docs có lý do).

## STAGES (DAG) — nguồn đầy đủ: spec §Tasks
- **S0** (song song): T-0 hợp đồng IR · T-1a golden v2 (agent độc lập A) · T-1b held-out v2 (agent độc lập B) · T-2 executor `run_date`/`select` · T-3 metric + gói nền. Gate: `make contracts-check`; pytest file của từng task; scorer load cả hai bộ.
- **S1** (song song): T-4 trích xuất + đồng thuận · T-5 lắp IR + validate + quản trị + nghiệp vụ · T-6 biên dịch Rule IR + IR→DAG + pending · T-7 runner/scorer v2 + luật D. Gate: pytest `test_process_ir_*` + scorer; biên dịch offline các phân tích lưu trữ.
- **S2** (song song, hợp đồng biên D-20): T-8 điều phối + chạy khô + cổng pending · T-9 hỏi lại = IR patch · T-10 phiên bản phiên + cờ `teach.compose_v2` + chọn đường · T-11 Portal (INV-1, không editor op-chain). Gate: pytest + `npm run check:fe && npm run test`.
- **S3** (kind, có khoá): T-12 deploy + lane `teach_recorded`, `teach_recorded_generic` (v2 bật) + lane v1 (cờ tắt) · T-13 golden v2 + held-out v2 × 3 run, kèm v1 cùng image. Gate: lane PASS; trung bình 3 run ≥ 0.9 cả draft- lẫn executable-strict (nếu không đạt ⇒ §13.3, không hạ ngưỡng).
- **S4**: T-14 senior review loop (0 P0–P1) · T-15 đồng bộ tài liệu + scan → commit → push → MR vào `ci` (mô tả tiếng Việt, không merge).

## ORCHESTRATOR
Đọc lại spec mỗi stage · chạy stage bằng sub-agent (brief có luật cấm thử secret) · tự verify exit gate bằng lệnh · FAIL ⇒ §13.3 (luật 2 lần) · handoff `docs/_handoff/teach-compose-v2-stage-N-done.md` · stage kế.
## ERROR RECOVERY
Agent trả thiếu ⇒ chạy lại phần thiếu · kind bị giữ ⇒ làm phần không cần kind, chờ khoá · Context7 không có ⇒ `unverified`.
## FINAL EXIT
T-0…T-15 ✅ · lane xanh · golden v2 mean-of-3 ≥ 0.9 (draft + executable) · review 0 P0–P1 · scan CLEAN · MR mở.

---

# ĐỔI PHẠM VI 2026-10-23 — vòng thầy–trò (S5–S9)

## QUYẾT ĐỊNH B (2026-10-23, nguyên văn)
"ừ ok em, làm thôi, cái nào bí, 2 vòng mà ko ra thì hỏi, chứ đừng cố, có khi mình lại có concept khác về hướng người dùng tốt hơn"
- Dạy = hội thoại lặp thầy↔trò: Tím đề xuất TỪNG kỹ năng (phần tử IR, id ổn định, chữ cái + tên Việt) → giải thích (tất định, D-24) → bài kiểm tra trên dòng mẫu thật với lý do từng dòng (tất định từ executor, D-23) → người dạy xác nhận / sửa (sửa = IrEdit, D-25) → KHOÁ → kỹ năng kế; nối dây theo chữ cái/tên (D-26); bài thi cuối so kết quả mong muốn (D-27); kích hoạt chỉ khi thi đạt @ `ir_digest`.
- Cổng CHÍNH = R-24: golden v3 + held-out v3 với học trò mô phỏng, mean-of-3 ≥ 0.90 (min ≥ 0.87) ca đạt bài thi — ~~trong N(ca) lượt~~ **N đã bỏ (B 2026-10-23, lần 2 — xem dưới)**. Draft/executable-strict một-phát = CHỈ BÁO CÁO (R-10).
- Giữ: IR SoT duy nhất, `compile_ir` → `op_to_skill`, node pending, json_schema per-tier (ADR-0092). Phiên mới khi cờ `teach.compose_v2` BẬT ⇒ `compose_version "v3"`; công tắc không đổi (D-30).

## QUYẾT ĐỊNH B (2026-10-23, lần 2 — chốt OQ-9, nguyên văn)
"không cần trần đâu, nhiều cái nó phức tạp lắm, phải dạy cả ngày ấy chứ, nhưng cái cần là phải context tốt, không để nói hồi thành hallucination loại hết"
- **Không trần lượt** ở bất kỳ cổng nào (R-24, D-27, OQ-9 đã quyết). Bài dạy kéo dài nhiều giờ/nhiều ngày, dạy tiếp được trên phiên/thiết bị khác từ trạng thái server (R-28, D-32: `team_sessions.data.process_ir.loop`, ghi chỉ qua `mutate_draft` + `expect_version`; Portal hydrate qua `teachReducer.ts`). Bỏ cả trần 3 lời sửa/kỹ năng cho v3 (AD-SPEC4-1; v2 giữ R-9).
- **Ngữ cảnh là yêu cầu lõi** (R-29…R-33, D-33…D-36): SoT = trạng thái bài dạy, không phải bản ghi chat; mọi lời gọi LLM v3 qua `process_ir/context.py` (ngân sách theo `ContextCallKind`, phần bắt buộc vượt ⇒ `CONTEXT_BUDGET_EXCEEDED`, không gọi model); không bao giờ đưa tin assistant/lượt kỹ năng khác vào model; kỹ năng khoá bất biến với LLM (`LOCKED_ELEMENT_TOUCHED`); cổng bằng chứng từng trường (`field_grounding.py`, `IR_UNGROUNDED` trước bài thi); định tuyến chủ đề (`topic_router.py` + `refs.py`, phân loại chỉ đề xuất + xác nhận).
- **Cổng mới:** (1) tỉ lệ đạt bài thi mean-of-3 ≥ 0.90, min ≥ 0.87, golden v3 và held-out v3 (R-24); (2) toàn vẹn ngữ cảnh trên bài dạy dài 50–150 lượt (R-34, D-37): (a) 0 thay đổi ngoài ý muốn trên kỹ năng khoá, (b) 0 lá giá trị không bằng chứng tới bài thi, (c) `mean3(dài) − mean3(ngắn) ≥ −0.03` và ca hồi quy cặp ≤ 1 — riêng từng bộ. Số lượt + số sửa: chỉ báo cáo. Draft/executable-strict một-phát: chỉ báo cáo (R-10).

## LUẬT 2 VÒNG CỦA B (mọi stage S5–S10, chặt hơn §13.3.6)
Một phần (exit gate hoặc phép đo của nó) sửa **2 vòng** mà chưa đạt ⇒ **DỪNG phần đó**, KHÔNG làm vòng 3 (kể cả "đổi cách tiếp cận"). Orchestrator viết `docs/_handoff/teach-compose-v2-stop-<part>.md`: nhóm lỗi + đếm, gốc theo tầng (file:dòng), 2 vòng đã thử + số đo trước/sau, và **≥ 2 concept UX/thiết kế thay thế** có ưu/nhược — rồi gửi B và chờ. Các phần độc lập khác vẫn chạy tiếp. "Vòng" = một lần sửa + đo lại đúng phép đo đã trượt.
**Áp cho cổng toàn vẹn ngữ cảnh:** chỉ số (a), (b) hoặc (c) của R-34 sửa 2 vòng chưa đạt ⇒ DỪNG, `docs/_handoff/teach-compose-v2-stop-context-integrity.md` (nhóm vi phạm + đếm, gốc theo tầng, 2 vòng + số trước/sau, ≥ 2 concept) — gửi B, chờ.

## CONSTRAINTS bổ sung
- INV-1: state vòng dạy chỉ qua `teachReducer.ts` (sub-reducer `teachLessonReducer.ts`); không `localStorage`/`sessionStorage` cho state bài dạy. INV-2: không editor op-chain/params; nút chỉ Đúng rồi/Khoá, Chạy kiểm tra, Mở khoá, xác nhận định tuyến, focus chat.
- Lý do từng dòng + lời giải thích + tóm tắt kỹ năng cho model + bộ lắp ngữ cảnh: KHÔNG LLM (grep cấm import gateway trong `explain.py`, `explain_copy.py`, `verbalize.py`, `context.py`, `field_grounding.py`, `lesson_state.py`, `refs.py`); lý do phải đối chiếu khớp executor (`explain_mismatch`).
- Mọi lời gọi LLM của phiên v3 đi qua `context.assemble` (một đường); `process_ir/` không import `teams_chat_store`; v2 giữ nguyên đường cũ.
- Route mới dưới `/teach/{id}/lesson/...` (KHÔNG `/teach/{id}/skills/...`). Không tiền tố `/api`.
- File đầy budget: `routes_teams_propose.py` 400, `routes_teams_chat.py` 400, `app.py` 500, `teachApi.ts` 500, `chat_worker_tools.py` 500 ⇒ không làm phình (file mới / gộp dòng).
- Học trò mô phỏng chỉ đọc loop view như Portal thấy (scorer toàn vẹn đọc thêm `element_digest` mờ + `ExamResult.grounding`); test hợp đồng cấm đọc `process_ir`. Held-out v3 do agent C; bộ sinh bài dạy dài do agent D độc lập (không đọc prompt/IR/scorer/code `process_ir/`).
- Không thử endpoint bằng secret của bất kỳ file nào; không chép IP/host nội bộ vào spec/fixture.

## STAGES mới (DAG) — nguồn đầy đủ: spec §Tasks T-16…T-35
### Stage 5 — hợp đồng + fixture — ✅ XONG (chưa commit)
T-16 (t16: 219 passed; `test_process_ir_*` 418 passed / 1 đỏ mong đợi `test_process_ir_compose.py:203` → REQUEST R1 giao T-29; `make contracts-check` OK) · T-17a (`build_cases_v3.py --check` OK 23 ca/107 kỹ năng) · T-17b (24 ca/93 kỹ năng, PASS). Nguồn: `docs/_handoff/teach-compose-v2-stage-5-{t16,t17a,t17b}.md`. Orchestrator viết `teach-compose-v2-stage-5-done.md` gộp 3 handoff + đồng bộ AD-T16-*/AD-T17A-*/AD-T17B-* vào spec §D-18.

### Stage 5b — hợp đồng bài dạy dài + bộ sinh (song song) — Reads: stage-5-done
| Agent | T | FILES TO WRITE |
|---|---|---|
| c5b | T-29 | `contracts/schemas/teach-skill-loop.schema.json`, `contracts/generated/**`, `process_ir/enums.py`, `process_ir/metrics.py`, `process_ir/refs.py` (mới), `services/tests/test_teach_skill_loop_schema.py`, `test_process_ir_metrics.py`, `test_process_ir_refs.py` (mới), `test_process_ir_compose.py` (`:203`) |
| d5b (độc lập D) | T-30 | `services/runtime/ai/eval/teach_compose_long_session.py` (mới), `fixtures/teach_compose_golden/perturbations_v3.json` (mới), `fixtures/teach_compose_golden/README.md`, `services/tests/test_teach_compose_long_session.py` (mới) |
- Exit gate: `make contracts-gen && make contracts-check`; pytest file của T-29/T-30 (PG 5434, template riêng, `-n 0`); `test_process_ir_*.py` 0 đỏ; `bash scripts/secret-scan.sh services/tests/fixtures/teach_compose_golden`.
- Handoff: `docs/_handoff/teach-compose-v2-stage-5b-done.md`.

### Stage 6 — lõi tất định + nền ngữ cảnh (song song) — Reads: stage-5b-done
| Agent | T | FILES TO WRITE |
|---|---|---|
| e6 | T-18 | `process_ir/explain.py`, `process_ir/explain_copy.py`, `services/tests/test_process_ir_explain.py` |
| w6 | T-20 | `process_ir/wiring.py`, `services/tests/test_process_ir_wiring.py` |
| x6 | T-21 | `process_ir/exam.py`, `services/tests/test_process_ir_exam.py` |
| k6 | T-31 | `process_ir/context.py` (mới), `process_ir/extract.py`, `process_ir/prompts.py`, `services/tests/test_process_ir_context.py` (mới) |
| g6 | T-32 | `process_ir/field_grounding.py` (mới), `services/tests/test_process_ir_field_grounding.py` (mới) |
| s6 | T-33 | `process_ir/lesson_state.py` (mới), `services/tests/test_process_ir_lesson_state.py` (mới) |
- Canonical: bài kiểm tra = node của `compile_ir` qua `dryrun` (`dryrun.py:255`); lá điều kiện qua `compile_rules` + `conditions_mask`; bài thi = `_intake_golden.compute_golden_diff` (import lười); định vị bằng chứng = `validate.locate` (`:110`) + `business_checks.read_amounts` (`:64`) + `assemble._cell_ok` (`:184`); ghi state = `teams_draft_mutations.mutate_draft` (`:416`, `expect_version`); tham chiếu = `refs.py`; LLM chỉ qua `complete_with_tool(json_schema_output=True)` sau `context.assemble` (T-20 theo hợp đồng D-33).
- Exit gate: pytest `test_process_ir_*.py` (PG) — file mới xanh, không thêm đỏ; đỏ-khi-gỡ theo §Tasks; `grep -n "llm_service\|complete_with_tool" services/runtime/ai/process_ir/{explain,explain_copy,exam,context,field_grounding,lesson_state,refs}.py` = 0; `grep -n teams_chat_store services/runtime/ai/process_ir/` = 0; `ruff`; `lint-guardrails.sh` BLOCK=0.
- Handoff: `docs/_handoff/teach-compose-v2-stage-6-done.md`.

### Stage 7 — vòng kỹ năng + định tuyến + Portal + học trò (song song) — Reads: stage-6-done
| Agent | T | FILES TO WRITE |
|---|---|---|
| l7 | T-19 | `process_ir/skill_loop.py`, `process_ir/ir_edit.py`, `process_ir/verbalize.py`, `process_ir/clarify.py`, `services/tests/test_process_ir_{skill_loop,ir_edit,verbalize,clarify}.py` |
| r7 | T-34 | `process_ir/topic_router.py` (mới), `services/tests/test_process_ir_topic_router.py` (mới) |
| p7 | T-23 | `services/ui-v2/src/components/teach/{teachLessonReducer,teachLessonModel}.ts`, `teachReducer.ts`, `Teach{LessonPanel,SkillCard,SkillTestTable,WiringPanel,ProcessGraph,ExamPanel,RouteConfirm}.tsx` + test, `services/ui-v2/src/lib/teachLessonApi.ts`, `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` |
| s7 | T-24 | `services/runtime/ai/eval/teach_compose_student.py` (mới), `teach_compose_{run,score,report}.py`, `services/tests/test_teach_compose_student.py`, `test_teach_compose_score_v3.py` |
- Exit gate: pytest T-19/T-34/T-24 (PG); `cd services/ui-v2 && npm run check:fe && npm run test`; `.tsx` ≤ 300 LOC; grep runner/report: không điều kiện cổng theo số lượt.
- Handoff: `docs/_handoff/teach-compose-v2-stage-7-done.md`.

### Stage 8 — nối sản phẩm + chấm toàn vẹn (song song) — Reads: stage-7-done
| Agent | T | FILES TO WRITE |
|---|---|---|
| a8 | T-22 | `services/api/routes_teach_lesson.py` (mới), `services/api/app.py` (không tăng LOC), `process_ir/version.py`, `services/runtime/ai/chat_worker_v2.py`, `services/api/routes_teach.py`, `services/api/_teams_contract.py`, `services/tests/test_teach_lesson_api.py` (mới), `test_teach_compose_version.py` |
| i8 | T-35 | `services/runtime/ai/eval/teach_compose_long_run.py` (mới), `services/runtime/ai/eval/teach_compose_integrity.py` (mới), `services/tests/test_teach_compose_integrity.py` (mới) |
- Exit gate: pytest T-22/T-35 + `test_guard_surfaces.py` + `test_teach_rec_fin_question_gate.py` (PG); test hợp đồng prompt R-29/R-30 (bài dạy 150 lượt qua API, LLM double ghi mọi prompt); `lint-guardrails.sh` BLOCK=0.
- Handoff: `docs/_handoff/teach-compose-v2-stage-8-done.md`.

### Stage 9 — kind (mutex kind-lock, `--context kind-agentos`) — Reads: stage-8-done
- T-25: `./scripts/deploy-fast.sh api worker ui-v2 bff`; lane `teach_recorded`, `teach_recorded_generic` cờ bật (v3) + cờ tắt (v1); Playwright `teach-lesson` (vòng dạy + dạy tiếp ở browser context mới); `/metrics` D-28 + D-33…D-36 qua ingress.
- T-26: (1) `teach_compose_run --protocol v3 --repeat 3` golden v3 + held-out v3 ⇒ `teach_compose_report --mean --gate v3` exit 0 (mean ≥ 0.90, min ≥ 0.87); (2) `teach_compose_long_run --repeat 3` ⇒ `teach_compose_integrity --gate --short <run dir (1)>` exit 0 (a = 0, b = 0, Δ ≥ −0.03, hồi quy cặp ≤ 1, cả hai bộ); ô báo cáo: số lượt/sửa, một-phát ≥ 1 run, cách nói quy tắc 47 × 3, tỉ lệ token ước lượng/thực.
- Gate FAIL ⇒ §13.3 + **luật 2 vòng của B** (vòng 3 = STOP + concept; với (2) dùng file `stop-context-integrity`).

### Stage 10 — khép
- T-27 senior review (model cao nhất) tới 0 P0–P3 actionable; T-28 đồng bộ spec/tracker/TECHDEBT (TD-1602 cho v3)/rules §4.3 (caller json_schema: `clarify` v3, `wiring.py`, `topic_router.py`); scan; commit chỉ khi người dùng xác nhận; push/MR khi được yêu cầu.

## FINAL EXIT (phần đổi phạm vi)
T-16…T-35 ✅ · R-24 đạt (cả golden v3 và held-out v3) · R-34 đạt (a = 0, b = 0, không tụt) · lane v3 + v1 xanh · Playwright `teach-lesson` (gồm dạy tiếp) xanh · review 0 P0–P1 · scan CLEAN — hoặc một file STOP gửi B theo luật 2 vòng.
