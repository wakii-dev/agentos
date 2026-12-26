# CK2 — Khảo sát RAI engine (báo cáo cho B duyệt)

> Ticket tk_6f67f830d3 (CK2 — discovery, repo agentos). Trạng thái: PROPOSAL v1 — KHÔNG build integration, chờ B duyệt. Nguồn: khảo sát 26/12 (draft chat Owner + memory/rai-architecture-decisions.md).

## 1. RAI engine là gì, chạy ở đâu

- **Engine = server-side hosted MCP** `https://rai.frt.vn/mcp` (AI-DLC "AI Context Engine", FRT) — KHÔNG chạy trên máy; agent chỉ là MCP client. Local companion: `rai-client-sync` MCP (python3, `~/Documents/ai-native-client/tools/rai-client-sync-mcp/server.py`) đồng bộ skill/knowledge mỗi phiên.
- **Repo client**: `~/Documents/ai-native-client` — installer (`install.sh` / `install.ps1`), tools, repositories, mcp.example.json.
- **Auth**: JWT Keycloak (RS256) — lấy bằng `scripts/get-token.sh`, nhúng Bearer vào `~/.kiro/settings/mcp.json`; hết hạn ⇒ mọi tool 401 ⇒ chạy lại get-token (không retry tự động).
- **Knowledge pack**: distill `RAI.md` **rai_version 1.2.0** — installer copy vào `~/.kiro/steering/RAI.md`; hook rai-client-sync tự đồng bộ; version đổi ⇒ re-distill + cập nhật `X-RAI-Version`.

## 2. Bản chất vận hành (golden loop)

`execute_flow(flow, issue_key, user_input)` → loop qua `session_id` + 8 actions (confirm/submit/revise/skip/override/start/cancel/escalate) tới `status: completed`. Status domain: in_progress / awaiting_confirmation (checkpoint HITL) / awaiting_input (agent tự generate — **engine không tự sinh nội dung**) / blocked (unblock table 2.5) / completed / cancelled.

- **8 flows** (auto-classify khi flow rỗng), phase đánh dấu `b3_shape`, `b5_build`, `b6_verify` — khớp 1-1 với harness shape/build/quality_gate.
- **HITL**: checkpoint `awaiting_confirmation` + `confirmed_by` = identity người thật Wakii gõ trong room (CẤM tên agent/JWT/header). Rate-limit 2 confirm <10s ⇒ stop.
- **Error recovery**: sai 2 lần cùng lỗi ⇒ escalation — không thử lần 3.

## 3. Wiring vào captain (hiện trạng đã có)

- **Đã ship sẵn phía Wakii**: agent `captain-rai` + team `ba-rai` / `be-rai` / `fe-rai` (~/.claude/agents/) — captain-rai là RECEIVER điều phối thuần, rule "mọi request đụng sản phẩm đi qua engine RAI khi có ticket — captain KHÔNG tự implement ngoài execute_flow"; việc dài là của WORKERS; team-chat design/review/done như captain thường.
- **AgentOS harness**: RAI MCP gate 3 điểm chốt đã ghi decisions.md (trước code lớn / trước merge / trước deploy) — "cắm sau khi có việc thật chảy qua pipeline". Spec 2026-12-24-agentos-wakii-flow-design: RAI spine là **giai đoạn 2 tuỳ chọn**, KHÔNG chạy song song harness trên cùng ticket — chuyển đổi là quyết định riêng.

## 4. Cài máy mới (runbook tóm tắt)

1. Clone `ai-native-client` + `bash install.sh` (phân phối RAI.md vào `~/.kiro/steering/` + cài hook rai-client-sync tự đồng bộ).
2. Cấu hình MCP: server `rai` → `https://rai.frt.vn/mcp` + Bearer JWT từ `scripts/get-token.sh` (Keycloak account member).
3. Đưa agents `captain-rai` + `*-rai` vào bots (knowledge pack đi kèm).
4. Kiểm tra: `execute_flow` trả PhaseResult có `X-RAI-Version: 1.2.0`; thiếu ⇒ `_rai_setup_required`.

## 5. Đối chiếu usage model B chốt với kiến trúc hiện có

| Yêu cầu B | RAI hiện có | Khớp? |
|---|---|---|
| RAI CHỈ bổ trợ Shape (guidance phương pháp + enrichment checkpoint) | b3_shape sinh requirements/design/wireframe; checkpoint HITL blocking | ✅ tự nhiên |
| RAI CHỈ bổ trợ Build (golden loop/change_points) | b5_build code_generation + get_build_context/change_points; b6_verify quality gates | ✅ tự nhiên |
| Phase khác KHÔNG dùng RAI | engine khác phase — harness chỉ gọi tại shape/build | ✅ (wire có chủ đích) |
| Harness = LÀM GÌ & KHI NÀO; RAI = LÀM SAO & AI CHỊU TRÁCH NHIỆM | harness DAG scheduling; RAI execute_flow sở hữu method + HITL confirmed_by | ✅ đúng phân vai |
| Checkpoint-per-step (CK1) decided_by người thật | RAI awaiting_confirmation + confirmed_by — cùng triết lý HITL | ✅ tương thích thiết kế |

## 6. Rủi ro + điều kiện cắm

- **JWT Keycloak là dependency vận hành** — hết hạn = mọi tool chết; cần cron/token-refresh hoặc escalation rõ (đã có rule captain-rai).
- **RAI hosted (frt.vn)** — mạng/availability ngoài kiểm soát; harness phải là spine chính, RAI enrichment fail-safe (RAI chết ⇒ phase vẫn chạy không enrichment).
- **Không 2 spine trên 1 ticket** — RAI enrichment CHỈ bổ trợ nội dung cho worker tại shape/build, KHÔNG mở execute_flow trên ticket harness (giữ nguyên tắc flow-design giai đoạn 1).
- Người viết nội dung = agent (client_generate) — engine không sinh; enrichment chất lượng phụ thuộc knowledge pack.

## 7. Đề xuất

1. B duyệt báo cáo → làm rõ "RAI MCP gate 3 điểm chốt" ánh xạ CK1 checkpoint (shape/mr) hay giữ độc lập.
2. Nếu duyệt RAI enrichment: ticket kế = wiring guidance-only tại shape/build (không execute_flow) + runbook cài máy mới đầy đủ.
3. Giữ harness spine duy nhất — RAI chết không chặn pipeline.
