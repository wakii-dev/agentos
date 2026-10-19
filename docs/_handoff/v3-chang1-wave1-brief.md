# Chặng 1 · Wave 1 — luật chung cho mọi agent (đọc TRƯỚC khi làm)

## ⛔ GUARD THƯ MỤC (bắt buộc, lệnh đầu tiên của MỌI shell)
Sự cố 2026-10-15: agent chạy ở thư mục mặc định `/Users/koi/Documents/workspaces/frt-aix-bo` (repo **v2**, người khác đang làm) và ghi nhầm code v3 vào đó. Vì vậy:
- Mọi lệnh shell phải `cd /Users/koi/Documents/workspaces/agentos && ...` (hoặc dùng `working_dir` = đường dẫn đó). Mọi đường dẫn file dùng **tuyệt đối** dưới `/Users/koi/Documents/workspaces/agentos/`.
- Kiểm trước khi sửa bất kỳ file nào: `git -C /Users/koi/Documents/workspaces/agentos remote get-url origin` phải kết thúc bằng `aix-bo/agentos.git`. Sai ⇒ DỪNG, báo lỗi.
- TUYỆT ĐỐI không đọc-ghi `/Users/koi/Documents/workspaces/frt-aix-bo`. Bản tham khảo của lần chạy nhầm (code viết theo tên v2, CHỈ ĐỌC để tham khảo ý tưởng/test, KHÔNG copy nguyên): `/Users/koi/Documents/workspaces/_backup-v3-misplaced-20261016-0110/untracked/` và `tracked-vs-HEAD.patch`.

Repo `/Users/koi/Documents/workspaces/agentos` · HEAD `35e4362` · spec `docs/specs/v3-digital-workforce.html` (B duyệt) · SDD `docs/design/v3-digital-workforce-sdd.html` · quyết định `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` · luật `.kiro/steering/rules.md` (§0, §3, §5, §6, §13 bắt buộc).

## Môi trường (đã có, đừng dựng lại)
- Python: `.venv/bin/python` (3.12). Node 26 (ui-v2 vitest chạy bằng Node 20: `npx -y -p node@20 node node_modules/.bin/vitest run` nếu Node 26 đỏ sẵn). Rust: `export PATH=$HOME/.cargo/bin:$PATH`.
- Test PG riêng của v3: container `agentos-test-pg` → `export AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test AGENTOS_DB_URL=$AGENTOPS_TEST_PG_URL`. Lưu ý handoff review: cổng 5434 rớt kết nối khi `-n auto` lớn ⇒ dùng `-n 4` tối đa, chạy theo file của mình.
- Cluster v3: `--context kind-agentos` (ns `agentos`, `agentos-infra`), ingress `https://agentos.test:8443` (curl `--resolve agentos.test:8443:127.0.0.1`). User demo `finance.lead`/`demo` (login `POST /api/auth/login`). LLM = FPT Cloud (đã cấu hình).
- TUYỆT ĐỐI không chạm `kind-ho-agentops`, `kind-frt-data`, repo `frt-aix-bo`.

## Ranh giới file (chống write-conflict giữa agent song song)
- Chỉ sửa đúng FILES TO WRITE của mình. Test: chỉ TẠO file test mới của mình (`services/tests/test_<feature>_*.py`) hoặc sửa test của chính module mình sở hữu.
- **KHÔNG sửa**: `services/api/app.py` (đăng ký router), `services/api/permissions.py`, `contracts/**`, `services/runtime/migrations/**` (trừ agent `schema`), `services/ui-v2/src/lib/nav.ts`, router FE. Cần thay đổi ở đó ⇒ ghi chính xác vào handoff mục **"INTEGRATION REQUESTS"** (đoạn code/DDL/permission/path cần thêm). Stage integration sẽ áp.
- Route mới: decorator KHÔNG prefix `/api/`, path theo resource không tiền tố version, theo `contracts/openapi/agentos-core.yaml` nếu path đã có; lệch ⇒ ghi INTEGRATION REQUESTS cho contract.
- DB: chỉ dùng bảng/cột đã có trong `services/runtime/migrations/agentos_core.py` + `_status_vocab.py` (grep xác nhận). Thiếu ⇒ INTEGRATION REQUESTS (DDL).

## Chất lượng
- §13.1: đọc module + nơi gọi + 1 ví dụ cùng loại trước khi viết; canonical path; không bịa symbol; không vẽ vời.
- Auth default DENY (`require_permission`), SQL parameterized (psycopg), env qua config module, metric `agentos_*`, không bare except.
- Test RED-khi-gỡ cho logic mới; chạy test của mình + test liên quan; đỏ có sẵn ⇒ chứng minh trên HEAD bằng `git stash`/worktree rồi ghi vào handoff (orchestrator ghi ledger).
- Context7 cho lib mới (ghi version vào handoff).
- KHÔNG commit. Ghi handoff `docs/_handoff/v3-chang1-w1-<agent>-done.md` SỚM và cập nhật sau mỗi bước (tránh bị huỷ vì idle): files changed · API shape · test count thật · INTEGRATION REQUESTS · nợ phát hiện.
