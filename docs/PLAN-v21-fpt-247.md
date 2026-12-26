# PLAN.md v2.1 — Hệ thống Coding 24/7 Nội bộ FPT Software (Orca Server + Multi-Project RAG/MCP)

> Bản tổng hợp đầy đủ 26/12/2025 — incorporate TOÀN BỘ quyết định + thảo luận + lessons từ vòng triển khai thật (15+ tickets, 10 PR merged, 2 pilot, 3 sự cố). Mọi ticket/spec/PR sau này PHẢI tham chiếu tài liệu này + có mục Consistency check.

## 0. Architecture Invariants — CONSISTENCY SUPREME (ưu tiên cao nhất)

1. **1 DAG = 1 nguồn sự thật duy nhất** — mọi surface (room chat, Cockpit, INV watchdog, Jira/Linear sync, telemetry) DERIVE từ DAG. Room không tự giữ trạng thái; mọi action trong room phải update DAG; một trạng thái = mọi mặt hiển thị giống nhau — lệch nhau là bug render, không phải 2 sự thật. Enforcement: `check:portal-conformance` block-merge mọi PR chạm kit/harness/portal.
2. **Checkpoint human-only đúng vai**: bot trực tiếp làm việc; checkpoint chỉ bạn quyết qua portal với `decided_by` người thật. Quickfix ≤1 file tự resolve theo Policy v1 (cap 3 PR/ngày, Warden+tests xanh). Night-mode: đêm không dừng gate — gói chờ sáng duyệt theo priority P1-P3.
3. **Phân tầng kit↔harness**: harness nắm orchestration semantics; kit nắm local enforcement (fence, plan-gate hook); mutation mọi lớp qua fence. Phụ thuộc 1 chiều harness→kit.
4. **Composite identity 4 tầng**: `(client_id, project_id, bot_id, room_id)` — enforce nhất quán ở MỌI surface. Thiếu 1 tầng = NDA leak. Bot↔session hiển thị: 1 bot 1 quả cầu, bóng session bên trong; composite `(bot_id, room_id)`/`(bot_id, pane)`.
5. **Contract-first**: mọi ticket/spec có hợp đồng verbatim; vi phạm = dừng + ASK.
6. **Completion plan bắt buộc**: item in-progress phải có kế hoạch hoàn thiện (bước còn lại, executor, SLA, điều kiện đóng); watchdog tại dispatch (stall >2h → escalate); heartbeat 30' báo trực tiếp wakii.
7. **Staffing atomic**: tạo room = wake captain + seed seat + gán việc liền trong cùng tick — worktree không bao giờ mồ côi, room active phải có captain trực (>10' = bất thường → INV).

## 1. Mục tiêu & Định vị
- Vận hành coding/AI-DLC 24/7 cho outsourcing/delivery nhiều khách hàng, nhiều repo, NDA nghiêm ngặt, **không cần người canh đêm**, bàn giao qua **Draft PR/MR** (không auto-merge, trừ quickfix ≤1 file theo Policy v1).
- Định tuyến mã nguồn nhạy cảm về **FPT AI Factory**; bổ trợ **CodeVista/TestVista** (vai guidance shape/build — thay vai RAI khi cắm, không song song); SSO/IdP + SIEM nội bộ; ISO 27001/SOC 2.

## 2. Trạng thái đã hoàn tất (nền có thật — không làm lại)
| Thành phần | PR |
|---|---|
| Contract v1.0.0 + v1.0.1 (Layering/3 kênh/Policy) | #245/#246 |
| Phase 1 kit: containment theo file + fail-loud + P1.4 harness | #247/#261 |
| Brain Bot + staffing atomic + V1 routing + PolicyGate schema | #249 |
| P0.3 structured payload [ASK]/[DECISION] | #251 |
| P6.1 conformance gate `check:portal-contract` | #253 |
| P2 schema stability + SCHEMA-CHANGELOG | #261 |
| Containment tests 4 case | #254 |
| Portal: staffing-on-create + INV captain-trực 10' | #21 |
| Portal: V4 seats + room activity presence + SeatsRoster | #23 |
| Portal: gate theo bot trong panel + card inline | #10 |
| Portal: mr_target per repo + webhook + map unique + CI + captain trực | #12/#13/#27/#25/#18 |
| Regression #240 + F6 + Brain build QG | #242 |

## 3. Lộ trình triển khai thực tế

### D1 — Multi-tenant foundations (CHẶN NDA LEAK — đang queued đầu tiên)
1. Composite identity 4 tầng: schema team-chat.db + orchestration.db + portal API + FE
2. Brain org memory tenant-scoped `org.brain.<client_id>.*` — brain không ghép context chéo tenant (test assert)
3. Room epic gắn tenant; Cockpit/ChatRooms filter theo client
4. Migration dữ liệu cũ → `client_id='default'`
- **Verify**: test chéo-tenant (đọc tenant khác = DENY/empty); conformance xanh; migration idempotent

### D2 — 24/7 sống sót (anti-stall 3 tầng đã chốt)
1. **Tầng 1 Process manager**: portal api chạy `orca serve service install` (KeepAlive OS). Launchd+python keychain hang đã gặp — fallback: SessionCreate=true + grant keychain 1 lần, hoặc lazy-import cryptography/krb5, hoặc supervisor khác; plist draft + wrapper đã để trong repo (scripts/portal-api-service.sh)
2. **Tầng 2 INV9 trong harness loop 15s**: room open + ticket running + room im > 2h (`anti_stall.stall_hours`) → escalate room + needs-you; ghost cleanup weekly harness-side
3. **Tầng 3 Dead-man ping** → SIEM nội bộ FPT — im > 1h → cảnh báo người trực
- **Night-mode policy**: đêm không dừng gate — checkpoint → gói trạng thái chờ sáng (duyệt theo P1-P3); đêm chỉ chạy phase không checkpoint + read-first

### D3 — RAG pipeline MVP (dual-pipeline)
1. Code indexer: AST chunking (tree-sitter/cAST) + incremental sync (`content_hash`) + LSP references
2. Doc/Spec indexer: `updated_at`, `doc_status`, độ ưu tiên nguồn; vòng đời `Active/Maintenance/Archived`
3. PostgreSQL + pgvector (`FORCE RLS`, `SET LOCAL`), tenant-scoped collection
4. `search_context_hybrid` + `get_minimal_context` fallback
- Qdrant/GraphRAG/GraphRAG đa tầng: HOÃN

### Deferred (note làm sau)
- Sandbox gVisor/K8s + Squid allowlist + credential proxy — worktree local + TTL tạm đủ giai đoạn đầu
- Chia sẻ writable pnpm store xuyên khách hàng
- Dead-man external healthchecks.io — thay bằng SIEM nội bộ ở D2

## 4. 7 Nhóm tính năng cốt lõi (mapping trạng thái)
1. **Task Intake & Readiness Gate** — intake có sẵn; thêm label/dự án bật AI, AC/repro check, triage rủi ro → plan-only
2. **Multi-Tenant Isolation** — D1 + secret/PII redaction + Audit Log (D4 gateway/redaction thiết kế riêng sau D1)
3. **Dual-Pipeline RAG & MCP** — D3
4. **Autonomous Orchestrator** — có sẵn + concurrency cap RAM/CPU + circuit breaker `max_retries/max_duration/max_cost_per_task`
5. **Verification Gatekeeper** — hard checks + Diff Guard + Self-Review độc lập (Warden)
6. **HITL Handover** — có sẵn + đồng bộ Jira/Linear/GitLab
7. **Observability & FinOps** — T4 telemetry (đã giao) + dashboard chi phí/project + slop meter 30 ngày + kill-switch

## 5. MCP 3 tầng (định tuyến theo tenant + loại ticket)
- **Tầng 1 tự động (read-first & draft)**: classify_intent, search_context_hybrid (Zoekt+OpenSearch+Milvus RRF), get_*_context, impact_analysis_graph, query_function_graph, find_symbol, trace_*, rde_*, data_shape_gate, reasoning_gate_scan, clarify_*, qge_*, create_feature_branch, commit_changes, create_merge_request (Draft), jira_brief_from_ticket, jira_add_comment
- **Tầng 2 HITL**: promote_to_uat/prod, rollback, ship_multi_deploy, request_*_review/approval, track_hitl_decision, qge_pre_uat/pre_prod, start_hotfix, ams_*_gate, ams_ship_hotfix, ams_escalate_incident (đêm: chỉ triage/diagnose + suggest_workaround + generate_rca)
- **Tầng 3 batch/hoãn đêm**: estimate_ticket, classify_backlog, smart_sprint_plan, get_team_velocity, flutter_*, get_figma_*, provision_test_clone

## 6. Flow vận hành End-to-End (đã chạy thật 15+ tickets)
1. Intake & NDA Gate → chặn/hỏi lại nếu thiếu spec hoặc tắt `allow_24_7_coding`
2. Queue & Tenant Guard → `flow_id`, idempotency `flow_id+step_id`, `SET LOCAL` RLS, concurrency & kill-switch
3. Triage & Shape → classify_intent + RAG/LSP + rde_* + qge_analyze_shape; nhạy cảm → plan-only
4. Sandboxed Execution → worktree (sandbox gVisor hoãn) + execute_flow → branch & commit
5. Verification Gatekeeper → hard checks + Diff Guard + qge_pre_ci_gate; tách retry code (≤2-3 vòng) khỏi infra/flaky
6. Draft Handover & HITL → Draft MR/PR, Audit Log, Jira/Slack; checkpoint chờ sáng theo priority

## 7. Contract tối thiểu & Audit Log (per `flow_id`)
`client_id, project_id, ticket_id, nda_tier, model_route, actor_hash(SHA-256), mcp_tools_called, files_read, diff_stats, retry_count, duration_sec, token_cost, outcome(draft_mr|plan_only|needs_human|blocked), failure_category(code|spec|infra|policy)`

## 8. Checkpoint-per-step (CK1 đang build — tk_b895c72e0a)
- Flag `checkpoint: true|false` per phase trong DAG template — phase có checkpoint → hoàn thành = CHỜ DUYỆT người (tái dùng pattern skip-advance của review), không auto-advance
- Config per ticket-type: fullflow `shape[CK]→build→quality_gate→mr[CK]→review[CK]`; quickfix chỉ `mr[CK]`; discovery chỉ checkpoint cuối
- UI: card ở room + queue "Chờ bạn" Cockpit; decided_by người thật; SLA 4h → nhắc → escalate
- RAI enrichment (khi cắm): card shape/build kèm bối cảnh RAI

## 9. RAI Usage Model (B chốt) — BỔ TRỢ, KHÔNG THAY THẾ
- RAI KHÔNG thay harness DAG — DAG là nguồn sự thật tiến độ duy nhất
- RAI chỉ bổ trợ **2 bước Shape + Build**: guidance phương pháp cho worker (golden loop, change_points) + checkpoint enrichment cho B (design context, pattern, rủi ro)
- Các phase khác KHÔNG dùng RAI
- Phân vai: harness = LÀM GÌ & KHI NÀO; RAI (shape/build) = LÀM SAO & AI CHỊU TRÁCH NHIỆM; room = công trường; B = quyết định
- Tiền điều kiện cắm: khảo sát RAI engine ai-native-client (CK2 — tk_5f704b3cdd queued) + B duyệt báo cáo
- Khi room + RAI: room = 1 flow RAI đang chạy; chỉ Captain chạm RAI MCP (mở/submit/confirm/escalate); workers không đụng; HITL confirmed_by từ portal; room mirror mọi RAI transition; room đóng = flow completed
- INV9 mở rộng: room im vì flow `awaiting_X` quá SLA → escalate (chờ B, không tự skip/override)

## 10. Bot roster & identity display
- Hiện tại: 2 project bot thật — **Wakii** (executor+coordinator repo wakii), **AgentOS** (Ops+executor repo agentos)
- Core bots thiết kế: Brain (não — đã merge code, chưa có instance; vai tạm do AgentOS), Warden (review độc lập — bắt buộc trước autonomy rộng), Auditor (audit + telemetry + PolicyProposer)
- Workers: on-demand spawn per việc (smith/weaver/forge/mason/scout) — không bot thường trú
- Hiển thị: 1 bot 1 quả cầu + bóng session bên trong; aggregate trạng thái; automation chats KHÔNG hiển thị như bot (filter — bug đang fix)
- Thêm project bot mới: runbook BOT-ONBOARDING.md (đã merged PR #249)

## 11. Câu hỏi đã CHỐT (không còn mở)
1. Merge authority: standing có điều kiện (Warden+tests xanh, cap 3 PR/ngày, fullflow checkpoint luôn human) ✓
2. bot_stuck: 30ph ✓ — SLA: gate 4h / ASK 24h ✓
3. Autonomy scope: per org + rules per type (quickfix ≤1 file; fullflow human-only không ngoại lệ) ✓
4. Quickfix: KHÔNG miễn review checkpoint ✓
5. Delivery: 5→3 kênh (inject / portal decision slot / open-items poll) ✓
6. Sandbox: HOÃN ✓ — RAI scope: chỉ shape/build ✓ — RAI thay DAG: KHÔNG ✓

## 12. Mảnh ghép đang suy nghĩ (khi B sẵn sàng)
1. Ranh giới ủy quyền có expiry (ma trận ai quyết gì, thu hồi thế nào)
2. Memory learning loop — checkpoint từ chối/bài học ghi org.brain, quy tắc đọc lại
3. Room lifecycle chuẩn (epic nhiều tuần, archive, mở lại)
4. RAI engine ownership + SLA (ai-native-client)
5. Việc ngoài code có qua team chat không
6. Tách Ops bot khỏi AgentOS kiêm nhiệm (theo số ticket/tuần)

## 13. Lessons learned (sự cố thật → hợp đồng)
- Orca restart giết portal api → 12h stall: anti-stall 3 tầng (D2) + INV9 + dead-man SIEM
- create_ticket fail không cleanup → orphan DAG: T2/PR #16 merged + INV duplicate
- Dispatch đâm active dispatch → ticket FAILED: ủy quyền reset terminal gốc + serialization lane
- Dual-DB split-brain: canonical path pin + F3 assert + assert conformance #262
- Plan-gate double-source: gate-resolve qua bin (F1) + containment theo file (P0.2/CK1)
- Watchdog false positive (đọc dispatched_at không re-check status): heartbeat logic đã sửa — watchdog FP nguy hiểm hơn im lặng
- Reset orchestration xóa 281 tasks (lỗi coordinator): destructive command phải duyệt văn bản + backup DB trước

## 14. Acceptance Checklist portal (verify by eye — hết = đạt)
1. Team chat panel render rooms (không kẹt "…") — phụ thuộc fix dual-DB item #55
2. Roster đủ 2 bot quả cầu (Wakii + AgentOS) — ĐÃ FIX ✓
3. Không nút trùng (Bản đồ ×2) — còn mở
4. Auth hiển thị nhất quán — còn mở
5. INV staffing cảnh báo đúng rooms thiếu captain — ĐANG CHẠY ĐÚNG ✓
6. Counters live cập nhật đúng — ĐÃ XÁC NHẬN ✓

## 15. Queue thực thi hiện tại (thứ tự)
1. CK1 checkpoint-per-step (đang build — AgentOS)
2. Staffing-on-create fix (đang chạy) — mr chờ
3. assert-4 conformance mở rộng (PR #262 merged ✓) — thêm assert layering/unification theo PR #263
4. intake retry/backoff (B duyệt ✓)
5. Anti-stall 3 tầng (PR #31 merged Tầng 2 ✓; Tầng 1 service manager + Tầng 3 dead-man SIEM queue)
6. P3.1-3 cắt dư + T-#60 E2BIG + T-Epic0 Cockpit
7. Epic UI A-E + Warden/Auditor instance + dead-man external (tuỳ B)

## Bổ sung 26/12 — Room dùng memory bot chủ
Worker panes trong epic room đọc được knowledge/patterns/lessons từ memory bot sở hữu (qua delegation) — không bắt đầu trắng. Ghi/vấn quyết thuộc bot; composite identity chặn chéo bot; memory NDA chỉ room cùng tenant. (chi tiết: Working Methodology nguyên tắc 8)

## Bổ sung 26/12 (B chốt) — SINGLE FLOW: mọi thứ đi theo 1 flow, data consistent

**Nguyên tắc tối thượng (trên cả consistency)**: toàn bộ state của tổ chức đi qua **MỘT data flow duy nhất**:

```
TEAM-CHAT.DB + ORCHESTRATION.DB (canonical, 1 nơi)
        │
        ▼
WAKII MCP SERVER (host độc lập với portal api — 1 cổng đọc/ghi duy nhất)
   • pin canonical path bên trong
   • composite identity + tenant filter server-side
   • filter automation chats khỏi bot entities
   • expose: rooms/messages/gates/workers/tasks/gates-decisions (versioned schema)
   • mutation expose = gọi kit bins bên trong (vẫn qua fence)
        │
        ▼
MỌI CONSUMER (portal FE + harness INV + heartbeat + hooks + scripts)
   ← chỉ được consume qua MCP — ĐỌC TRỰC TIẾP SQLITE = CẤM (conformance chặn)
```

**Điều kiện sống còn**: MCP server host ĐỘC LẬP với portal api — portal chết, MCP vẫn sống (trở thành mắt giám sát portal).

**Migration bắt buộc có deadline**: giai đoạn chuyển song song 2 kênh chỉ được tồn tại tới deadline chốt — sau đó conformance chặn mọi `sqlite.connect` trực tiếp ngoài MCP (assert mới trong check:portal-contract).

**Điều này giải quyết**: dual-DB, FP watchdog, roster lệch, schema drift, NDA enforcement rải rác, heartbeat FP — toàn bộ nhóm consistency, tại 1 điểm.

## Bổ sung 26/12 (v2) — Storage tách per client + Retention mechanism

**Storage quyết định (B + AgentOS đồng ý):**
- **Team chat DB: TÁCH FILE per client** — team-chat-internal.db / team-chat-ICT.db / team-chat-LC.db — NDA isolation ở tầng storage vật lý (không phụ thuộc app filter)
- **Orchestration.db: GIỮ CHUNG + org_id column** — coordinator cross-client view cần cho dispatch (bằng chứng: run run_0f00432c4ce6 chứa tasks của cả internal + client orgs); org_id column đủ tenant filter cho scheduling (dữ liệu scheduling không nhạy cảm như chat content)
- **MCP gateway (SF1): VẪN DUY NHẤT** — routing table client→db path bên trong; consumer không thấy sqlite

**Impact systems phải migrate theo (AgentOS nhận implement trong D1-wakii/SF1):**
- Kit bins + team-db: `_WAKII_DIRS` single-path → routing table client→db path (SF1 MCP giữ 1 gateway, routing bên trong)
- Portal harness (open_room_for_worktree, INV9, checkpoint_waiting, context_suffix đọc team-chat): route theo client — trong D1-wakii/SF1, không nhảy vào D1-agentos đang build
- F3 assert user_version + SCHEMA-CHANGELOG + P2 migration-checklist: **per file** — mỗi client độc lập version
- INV9 stall detect: room activity per client db — heartbeat routing theo client
- Portal PG (employee_sessions): GIỮ client_id column trên PG chung (auth + org filter đã chặn NDA ở app level; NDA vật lý chỉ áp dụng content files team-chat)

## Bổ sung 26/12 (v2) — Retention mechanism (data lớn dần)

**Config per client (wakii.yaml `retention:` per org):**
- `message_days: 90` (mặc định) — chat messages hot window
- `event_days: 180` — audit events giữ lâu hơn chat
- `task_days: 180` — tasks completed
- `archive_dir` per client — file nén archive theo NDA retention (hợp đồng mỗi client khác nhau)
- Audit log (gate_decisions, events decision.made) giữ THEO NDA HỢP ĐỒNG (dài hơn chat)

**Retention job** (harness loop đánh dấu hoặc automation out-of-process side wakii — theo layering: semantics harness, liveness out-of-process):
- Rows cũ hơn hot window → MOVE sang archive (bảng archive cùng db hoặc file nén per client) → purge sau → VACUUM reclaimed
- Phân biệt: audit log (gate_decisions, decision.made) giữ THEO NDA HỢP ĐỒNG — dài hơn chat
- MCP: archived data = cold storage — query qua archive endpoint (tùy chọn) hoặc chỉ audit-readable
- Orchestration.db cùng cơ chế: tasks completed cũ → archive

**Verify retention**: size db không tăng vô hạn; archived rows vẫn đếm/tra được; purge đúng retention; VACUUM reclaimed; conformance không đỏ.
