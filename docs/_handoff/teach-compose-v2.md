# teach-compose-v2 — Execution Prompt
> Plan: docs/specs/teach-compose-v2.html (B duyệt 2026-10-22, chat: "Duyệt tech compose" — trước bản cuối; **B duyệt đổi phạm vi 2026-10-23** — vòng thầy–trò) · Stages: 10 (S0–S9) · Deliverables: T-0…T-28 (T-1a/T-1b, T-17a/T-17b)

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
- Cổng CHÍNH = R-24: golden v3 + held-out v3 với học trò mô phỏng, mean-of-3 ≥ 0.90 (min ≥ 0.87) ca đạt bài thi trong N(ca) = k + 4 (trần 12) lượt nội dung (OQ-9). Draft/executable-strict một-phát = CHỈ BÁO CÁO (R-10).
- Giữ: IR SoT duy nhất, `compile_ir` → `op_to_skill`, node pending, json_schema per-tier (ADR-0092). Phiên mới khi cờ `teach.compose_v2` BẬT ⇒ `compose_version "v3"`; công tắc không đổi (D-30).

## LUẬT 2 VÒNG CỦA B (mọi stage S5–S9, chặt hơn §13.3.6)
Một phần (exit gate hoặc phép đo của nó) sửa **2 vòng** mà chưa đạt ⇒ **DỪNG phần đó**, KHÔNG làm vòng 3 (kể cả "đổi cách tiếp cận"). Orchestrator viết `docs/_handoff/teach-compose-v2-stop-<part>.md`: nhóm lỗi + đếm, gốc theo tầng (file:dòng), 2 vòng đã thử + số đo trước/sau, và **≥ 2 concept UX/thiết kế thay thế** có ưu/nhược — rồi gửi B và chờ. Các phần độc lập khác vẫn chạy tiếp. "Vòng" = một lần sửa + đo lại đúng phép đo đã trượt.

## CONSTRAINTS bổ sung
- INV-1: state vòng dạy chỉ qua `teachReducer.ts` (sub-reducer `teachLessonReducer.ts` ghép như form/device/live). INV-2: không editor op-chain/params; nút chỉ Đúng rồi/Khoá, Chạy kiểm tra, Mở khoá, focus chat.
- Lý do từng dòng + lời giải thích: KHÔNG LLM (grep cấm import gateway trong `explain.py`, `explain_copy.py`, `verbalize.py`); lý do phải đối chiếu khớp kết quả executor (`explain_mismatch` nếu lệch).
- Route mới dưới `/teach/{id}/lesson/...` (KHÔNG `/teach/{id}/skills/...` — đã thuộc `routes_teams_specs.py`). Không tiền tố `/api`.
- File đầy budget: `routes_teams_propose.py` 400, `routes_teams_chat.py` 400, `app.py` 500, `teachApi.ts` 500, `chat_worker_tools.py` 500 ⇒ không làm phình (file mới / gộp dòng).
- Học trò mô phỏng chỉ đọc loop view như Portal thấy; test hợp đồng cấm đọc `process_ir`. Held-out v3 do agent C độc lập (khác A, B, A3), không đọc prompt/IR/scorer/golden.
- Không thử endpoint bằng secret của bất kỳ file nào; không chép IP/host nội bộ vào spec/fixture.

## STAGES mới (DAG) — nguồn đầy đủ: spec §Tasks T-16…T-28
### Stage 5 — hợp đồng + fixture (song song) — Reads: spec D-21…D-30
| Agent | T | FILES TO WRITE | Khuôn / canonical |
|---|---|---|---|
| c5 | T-16 | `contracts/schemas/process-ir.schema.json`, `contracts/schemas/teach-skill-loop.schema.json` (mới), `contracts/generated/**`, `process_ir/assemble.py` (`IR_VERSION`), `process_ir/extract.py` (hằng `"2.0"`), `process_ir/enums.py`, `process_ir/metrics.py`, `services/tests/test_process_ir_schema.py`, `test_teach_skill_loop_schema.py` (mới), `test_process_ir_metrics.py` | T-0 (contract-first, `make contracts-gen`), T-3 (enum/metric) |
| g3 (A3) | T-17a | `fixtures/teach_compose_golden/cases_v3.json`, `README.md` (v3), `tools/build_cases_v3.py` | T-1a `build_cases_v2.py --check` |
| h3 (C) | T-17b | `fixtures/teach_compose_golden/heldout_v3.json` | T-1b (độc lập, chỉ R-17…R-25 + D-27) |
- Exit gate: `make contracts-gen && make contracts-check`; pytest 3 file T-16 (PG 5434, template riêng `agentos_v2_c5_tmpl`, `-n 0`); `build_cases_v3.py --check`; `python -c` kiểm held-out v3; `bash scripts/secret-scan.sh services/tests/fixtures/teach_compose_golden`.
- Handoff: `docs/_handoff/teach-compose-v2-stage-5-done.md`.

### Stage 6 — lõi tất định (song song) — Reads: stage-5-done
| Agent | T | FILES TO WRITE |
|---|---|---|
| e6 | T-18 | `process_ir/explain.py`, `process_ir/explain_copy.py`, `services/tests/test_process_ir_explain.py` |
| l6 | T-19 | `process_ir/skill_loop.py`, `process_ir/ir_edit.py`, `process_ir/verbalize.py`, `process_ir/clarify.py`, `services/tests/test_process_ir_{skill_loop,ir_edit,verbalize}.py` |
| w6 | T-20 | `process_ir/wiring.py`, `services/tests/test_process_ir_wiring.py` |
| x6 | T-21 | `process_ir/exam.py`, `services/tests/test_process_ir_exam.py` |
- Canonical: bài kiểm tra = node của `compile_ir` chạy qua đường `dryrun` (`dryrun.py:255`); lá điều kiện biên dịch bằng `compile_rules` + `conditions_mask` (`_conditions_vectorised.py:156`)/expr engine; edit = `clarify.reextract`/`ops_between`/`assert_only_target_changed` + `compose.persist`→`mutate_draft`; bài thi = `_intake_golden.compute_golden_diff` (`_intake_golden.py:173`, import lười); cột hai phía = `ground_columns.side`. LLM chỉ qua `complete_with_tool(json_schema_output=True)`.
- Exit gate: pytest `test_process_ir_*.py` (PG) — file mới xanh, không thêm đỏ so baseline; test đỏ-khi-gỡ theo §Tasks; `grep -n "llm_service\|complete_with_tool" services/runtime/ai/process_ir/{explain,explain_copy,verbalize,skill_loop,ir_edit,exam}.py` = 0; `ruff`; `lint-guardrails.sh` BLOCK=0.
- Handoff: `docs/_handoff/teach-compose-v2-stage-6-done.md`.

### Stage 7 — nối sản phẩm + đo (song song) — Reads: stage-6-done
| Agent | T | FILES TO WRITE |
|---|---|---|
| a7 | T-22 | `services/api/routes_teach_lesson.py` (mới), `services/api/app.py` (không tăng LOC), `process_ir/version.py`, `services/runtime/ai/chat_worker_v2.py`, `services/api/routes_teach.py`, `services/api/_teams_contract.py`, `services/tests/test_teach_lesson_api.py` (mới), `test_teach_compose_version.py` |
| p7 | T-23 | `services/ui-v2/src/components/teach/{teachLessonReducer,teachLessonModel}.ts`, `teachReducer.ts`, `Teach{LessonPanel,SkillCard,SkillTestTable,WiringPanel,ProcessGraph,ExamPanel}.tsx` + test, `services/ui-v2/src/lib/teachLessonApi.ts`, `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` |
| s7 | T-24 | `services/runtime/ai/eval/teach_compose_student.py` (mới), `teach_compose_{run,score,report}.py`, `services/tests/test_teach_compose_student.py`, `test_teach_compose_score_v3.py` |
- Exit gate: pytest T-22/T-24 + `test_guard_surfaces.py` + `test_teach_rec_fin_question_gate.py`; `cd services/ui-v2 && npm run check:fe && npm run test`; `.tsx` ≤ 300 LOC.
- Handoff: `docs/_handoff/teach-compose-v2-stage-7-done.md`.

### Stage 8 — kind (mutex kind-lock, `--context kind-agentos`) — Reads: stage-7-done
- T-25: `./scripts/deploy-fast.sh api worker ui-v2 bff`; lane `teach_recorded`, `teach_recorded_generic` cờ bật (v3) + cờ tắt (v1); Playwright project mới `teach-lesson` (`services/ui-v2/e2e/teach-lesson.spec.ts` + `playwright.config.ts`); `/metrics` D-28 qua ingress.
- T-26: `teach_compose_run --protocol v3 --repeat 3` golden v3 + held-out v3 ⇒ `teach_compose_report --mean --gate v3` exit 0; ô báo cáo: một-phát (draft-strict pha plan, executable-strict giao thức v2) ≥ 1 run; cách nói quy tắc 47 × 3.
- Gate FAIL ⇒ §13.3 + **luật 2 vòng của B** (vòng 3 = STOP + concept).

### Stage 9 — khép
- T-27 senior review (model cao nhất) tới 0 P0–P3 actionable; T-28 đồng bộ spec/tracker/TECHDEBT (TD-1602 cho v3)/rules §4.3; scan; commit chỉ khi người dùng xác nhận; push/MR khi được yêu cầu.

## FINAL EXIT (phần đổi phạm vi)
T-16…T-28 ✅ · R-24 đạt (cả golden v3 và held-out v3) · lane v3 + v1 xanh · Playwright `teach-lesson` xanh · review 0 P0–P1 · scan CLEAN — hoặc một file STOP gửi B theo luật 2 vòng.
