# teach-compose-v2 — Execution Prompt
> Plan: docs/specs/teach-compose-v2.html (B duyệt 2026-10-22, chat: "Duyệt tech compose" — trước bản cuối) · Stages: 5 (S0–S4) · Deliverables: T-0…T-15 (T-1a/T-1b)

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
