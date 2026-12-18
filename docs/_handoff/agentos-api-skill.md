# agentos-api-skill — Execution Prompt
> Plan: docs/specs/agentos-api-skill.html (approved 2026-12-10) · Stages: 2 · Deliverables: T-1..T-6 · GitLab #3049

## TASK
Skill dự án `.claude/skills/agentos-api/` để Claude Code gọi các API AgentOS có sẵn (đọc quy trình, bảng pack, kết nối, run), tài khoản trong file env ngoài repo.

## WORKING DIR
Worktree `tmp/wt-3049`, nhánh `feat/3049-agentos-api-skill` (từ `ci`).

## CONTEXT
- Không đổi backend. Chỉ gọi route đã có; đăng nhập `POST /auth/login` qua ingress (`/api/...`).
- Test của skill là pytest không cần hạ tầng (server HTTP cục bộ của thư viện chuẩn).
- Không chạy bộ pytest `services/` trên máy dev.

## OWNER DECISIONS
OQ-1 chỉ tài khoản mật khẩu · OQ-2 CI + production có ghi, chặn chạy run trên production · OQ-3 mở `.claude/skills/` trong `.gitignore`.

## CONSTRAINTS
G0, G4 (không thêm ngoài spec), G9, P3.1 (không đụng `*agentops*`), P7 (không in/commit bí mật). Không commit, không push trong stage.

## STAGES (DAG)
### Stage 1: T-1 → (T-2 ∥ T-3) — một agent
| Deliverables | FILES TO WRITE |
|---|---|
| T-1, T-2, T-3 | `.gitignore` · `.claude/skills/agentos-api/{SKILL.md,recipes.md,routes.json,env.example,scripts/agentos_api.py,tests/test_agentos_api.py}` |
- Exit gate: `pytest .claude/skills/agentos-api/tests -q` xanh · `ruff check .claude/skills/agentos-api` · `bash scripts/secret-scan.sh <file mới>` CLEAN · `git check-ignore .claude/settings.json` vẫn bị bỏ qua, `.claude/skills/agentos-api/SKILL.md` thì không.
- Handoff: `docs/_handoff/agentos-api-skill-stage-1-done.md`

### Stage 2: T-4 (E2E trên CI) → T-5 (docs) → T-6 (review, scan; commit sau khi người dùng xác nhận)
- Exit gate: `agentos_api.py --whoami` và các công thức đọc chạy qua `ci-agentos.frt.vn`; spec §Tasks cập nhật.
- Handoff: `docs/_handoff/agentos-api-skill-stage-2-done.md`

## ORCHESTRATOR
Kiểm exit gate bằng lệnh, không tin lời kể. FAIL ⇒ G4.3 trong stage đó.
## FINAL EXIT
R/T 100% ✅ · review 0 P0–P1 · scan CLEAN · commit sau khi người dùng thử.
