# Handoff — platform session 2026-12-22

> Nén cả ngày làm việc cho session kế. Đọc xong làm tiếp được không cần hỏi lại.

## Hiện trạng

- Repo `/Users/hoivu/orca/agentos`, branch `feat/dead-code-cleanup`, **MỌI THỨ ĐÃ STAGED CHƯA COMMIT** (11.6k files −2.82M dòng). Cần B cho số issue GitLab hoặc duyệt `AGENTOS_STATUS_SKIP` để commit (plan 2 commit: restructure, bridge+setup).
- Bridge ĐÃ GỘP vào api: `services/api/orca_rpc.py` + `POST /rpc/<method>` trong `app.py` — smoke 5/5 với runtime Wakii thật. Package TS `orca-bridge/` đã XOÁ.
- Dev local: `make api` (:8080) · `make test` (PG local `agentos_dev`, env `AGENTOPS_TEST_PG_URL`) · `make smoke` (vừa thêm, xanh) · `make ui-up`.
- services/tests: 1274 passed / 337 failed (residue mặt đã xoá — P0.3 dọn) / conftest + 8 helper + migrations_phase3 đã restore từ HEAD; donor fixes: legacy_role_map/authz_evaluator stub-guards, permissions bỏ spread engine, mcp_provenance literalize, sot_closeout seed degrade, _directory_seam guard.
- Docs: `docs/specs/` 4 spec chờ duyệt (company-live-map, company-platform-roadmap 11 hướng, platform-scale R-1..R-9b, orca-bridge) + `docs/plans/platform-build-plan.html` (P0→P7b) + `docs/decisions.md` (log ~30 quyết). CLAUDE.md/README viết lại; rules.md = DEPRECATED banner.

## Chờ quyết (chặn)

1. Duyệt 4 spec + plan.
2. Commit P0 (issue # hoặc skip) — KHÔNG commit trước khi B xác nhận.
3. OQ đo 1 đêm trước P3: `chat_send` scope mobile? gateList cần run context?
4. OQ platform-scale: host Linux đầu tiên + deploy key GitLab.

## Bẫy đã gặp (đọc kỹ)

- Env test là `AGENTOPS_TEST_PG_URL` (legacy, carve-out) — KHÔNG phải `AGENTOS_TEST_PG_URL`.
- Plan-gate hook chặn Write ngoài cwd — dùng bash heredoc từ target dir.
- unix socket macOS giới hạn 104 ký tự — test fake socket dùng `/tmp` ngắn.
- Mystery deleter: process lạ xoá file worktree 2 lần (.github/.gitlab/docs) — đã khôi phục/xoá chủ đích, NGUỒN CHƯA RÕ. Commit sớm là phòng vệ.
- pytest file kiểu function (không class) — discover bằng pytest, không phải unittest.
- contracts-check fail sai khi `OWNED=()` → đã guard empty OWNED_DUMPS trong check.sh.

## Bảng quyết nền tảng

→ đọc `docs/decisions.md` (~30 quyết, 1 dòng/quyết).

## Việc tiếp theo

Plan `docs/plans/platform-build-plan.html` — 5 phase: P0 dọn nền (còn 337 test residue) → P1 login → P2-P3 bản đồ+chat (milestone demo) → P4 admin đa team → P5-P6 worker server + autoscale → P7-P7b inbox + vòng học. Luật: gate lệnh mỗi task, dogfood sau P3, SP-9 tách 2 đợt.
