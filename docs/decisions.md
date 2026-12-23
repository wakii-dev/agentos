# Decision log — nền tảng công ty bot

> 1 dòng/quyết định kiến trúc đã chốt với B (Hoivu). Ngày · Quyết · Lý do ngắn.
> Session mới đọc trang này là hiểu vì sao hệ như hiện tại. Chi tiết đầy đủ trong spec tương ứng.

## 2026-12-22 — Kiến trúc nền

- **Orca/Wakii = core runtime duy nhất** — captain/workers/gates/team-chat.db đã chạy thật; không dựng engine điều phối mới. Bọc ngoài (platform) thay vì sửa runtime: sửa runtime = phá điểm mạnh (state ngoài context, tick-turn, audit atomic).
- **AgentOS cũ = donor skeleton** — giữ ai/guard/redactor/eval/migrations/portal skeleton; xoá ~2.8M dòng sản phẩm cũ. Repo = donor + platform mới.
- **Bridge gộp vào api** — `services/api/orca_rpc.py`, 1 process FastAPI duy nhất; bỏ package TS `orca-bridge/`. (Ban đầu service riêng — gộp khi B duyệt, đơn giản hoá dev + auth chung.)
- **Dev thuần máy Mac, không docker/k8s** — PG native Homebrew (`agentos_dev` + pgvector); EKS tooling dormant. Luật G13 cũ nằm trong rules.md DEPRECATED.
- **Tên env test giữ legacy `AGENTOPS_TEST_PG_URL`** — carve-out được phép (P7 cũ); bẫy đã gặp: viết nhầm `AGENTOS_TEST_PG_URL` → conftest raise.

## 2026-12-22 — Mô hình công việc

- **Một cửa vào chat: `POST /chat/hook`** — envelope `{channel, channel_msg_id, thread_id, sender, body}`; web = JWT, kênh ngoài = `X-Channel-Token` per channel; idempotent theo `(channel, msg_id)`. Thêm Zalo/Telegram/Slack = thêm adapter, KHÔNG sửa lõi.
- **1 ticket = 1 session riêng** (mô hình orca nguyên văn) — worktree + brief + transcript + tokens riêng. Chờ hỏi-đáp = session paused (`waiting`); làm lại = session mới `--retry-of`; cấm tái dùng session chéo ticket.
- **Trạng thái task = enum orca nguyên văn** `working|blocked|waiting|done` + dot-variants (`agent-status-types.ts`) — platform không đặt state riêng, UI khớp Wakii thật.
- **Vòng đời ticket = lặp hỏi-đáp + verify, không phải 1-lần-chạy-xong** — worker hỏi thẳng người giao (không relay captain), verify tự động (donor eval) trước review worker, nghiệm thu người giao cuối cùng.
- **Sinh ticket là OPTIONAL** — triage captain: hỏi/tra cứu → trả lời trực tiếp, REQ đóng `answered` không ticket; chỉ việc thật mới sinh ticket.
- **Improve nhỏ = reopen ticket cũ** — không sinh ticket mới; lịch sử cải tiến tích lũy trên 1 ticket.
- **Ticket lớn = parent + sub (tối đa 2 mức)** — parent KHÔNG có session, chỉ tổng hợp; sub = session riêng; plan duyệt 1 lần cho cả cây.
- **Epic theo git-flow** — nhánh `epic/<id>` từ main; sub branch từ epic; merge gate vào epic; epic xong → gate tổng về main; epic ngắn hạn ≤1-2 tuần; fix nóng main trực tiếp.
- **Captain điều phối thuần** — không tự thi công, mỗi turn 1 việc nhỏ (SOUL.md); nhiều task song song → trần `max_concurrent_tickets` + serialize khi trùng file + inbox REQ card (captain pull theo tick, không bị bắn tin).
- **REQ router deterministic** theo `project_id + domain` — nhiều team per project + team đa project (many-to-many, `team_projects`); 1 captain N room.

## 2026-12-22 — Định danh & dữ liệu

- **Commit theo bot account riêng** — author = bot viết code, trailer `Ticket:` + `Requested-by:` + `Reviewed-by:`; cấm commit dưới account người (giả mạo nguồn gốc).
- **Quản trị team/repo DB-first** — admin tạo team + chia repo qua Portal (`/admin/*`); `repos/teams/team_repos/admin_audit` trong PG; `.team.yaml` chỉ là seed import; không audit = không có nút.
- **Multi-repo per project + host affinity** — `.team.yaml`/DB khai `repos[].hosts[]`; dispatch spawn worker trên host giữ worktree; ticket chéo repo = N session + contract-first, không sync trực tiếp.
- **Team đa project chống lẫn ngữ cảnh** — KB/brief nạp theo dispatch brief của project đó; captain không giữ tri thức project trong bộ nhớ dài hạn.
- **Phân quyền 3 vai per-project** — member (giao việc + duyệt của mình) / lead (gate nhóm, merge gate tổng) / admin (quản trị). Quyền = data.
- **Memory 4 kho, tất cả qua duyệt** — KB repo (MR) · SOUL charter (retro) · episodic (db+PG, chỉ tra) · `company_learning_entries` (đề xuất captain duyệt); mọi tầng là tài sản ngoài context model.
- **Hai tầng đánh thức — LLM chỉ tỉnh khi có việc (R-5b)** — tick 2s + tin "yên tĩnh" + digest = deterministic 0 token; session LLM chỉ spawn khi có event thật (mention/dispatch/gate/trả lời).

## 2026-12-22 — UI & quy mô

- **Portal: 2 view mặc định theo vai** — member → "Việc của tôi" (task list đơn giản; nhân viên là KHÁCH HÀNG của đội bot, không phải quản lý bot); admin/lead → bản đồ công ty JARVIS HUD.
- **Visual: JARVIS HUD** — dark duy nhất, hologram cyan (`--hud-*` token), nét 1px, arc-reactor node, scan-line nhạt; đọc được > hoành tráng.
- **Kênh chat ngoài (Zalo/Telegram/Slack) = spec riêng sau** — lõi hook đa kênh đã dựng trong R-8; adapter từng kênh cần xác minh riêng.
- **RAI MCP gate 3 điểm chốt** — trước code lớn / trước merge / trước deploy; cắm sau khi có việc thật chảy qua pipeline.
- **Mục tiêu quy mô 100 người** — 7-10 team, worker pool trên server headless Linux (`orca serve`), autoscaler theo user online (drain-only, hysteresis, trần ngân sách LLM).
- **SP-11 vòng học máy** — DX score + MTTR chuẩn hoá phải GIẢM theo quý; memory→guard: rule lặp 2 lần trong KB tự thành gate deterministic.

- **Auth pha 1: cookie `SameSite=Strict` + same-origin (không CORS khác origin) = chống CSRF không cần token** · JWT TTL 7 ngày tuyệt đối, không refresh-token · secret từ `.env` (pydantic-settings) · user seed đầu = admin · login rate-limit 5/phút/email in-memory.

## Chờ quyết

- Số issue GitLab cho commit P0 (hoặc duyệt `AGENTOS_STATUS_SKIP`) — chặn mọi commit.
- Host Linux đầu tiên (OQ-1 platform-scale) + deploy key GitLab cho repo khách (OQ-2).
- OQ-2 live-map: `chat_send` scope mobile được phép? — đo 1 đêm trước P3.
- **2026-12-22 — Session guard fail-closed 401 (không 500)**: thiếu `AGENTOS_AUTH_SECRET` lúc có request → trả 401; fail-loud chỉ ở boot. 500 che bug, 401 đúng ngữ nghĩa.

## Quyết 2026-12-22 — Bot & đa repo (discuss với B)
- **Bot = of orca, platform không nhân bản**: bỏ bảng `bots` trong DB — bot đọc live từ orca RPC (worker_list/status.get). Platform chỉ lưu **binding mỏng**: `bot_repo` (bot chủ quản repo — 1 repo 1 dev-bot, memory + credential bám repo) và `team_bindings`.
- **Thi công bám repo, điều phối bám team**: dev-bot 1-1 repo; captain team repo-agnostic — phân tích, tách sub, giao, verify. Reviewer bot độc lập, không review repo mình viết.
- **Đa repo: CÓ — đa project: KHÔNG.** Task đa repo: captain tách + contract-first (schema chốt trước khi code song song). Task xuyên project: requester tự tạo ticket riêng từng project. Bỏ captain-of-captains + epic rollup (SP-7 chỉ còn là ý tưởng tương lai trong roadmap).
- Charter (SOUL.md) giữ nguyên file orca native; platform Phase 4 chỉ làm editor ghi file qua runtime agent — không đưa charter vào DB.
- Worker pool không chuyên môn hoá tag — routing theo binding repo.
