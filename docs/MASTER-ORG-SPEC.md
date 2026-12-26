# MASTER SPEC — Hệ thống Tổ chức Agent FPT 24/7 (Orca + Harness + Team Chat + Brain + RAI + MCP)

> v1.2 — 26/12/2025. v1.0 26/12; v1.1 amend 5 điểm (B review); Tài liệu TỔNG HỢP DUY NHẤT: kiến trúc hệ thống, mọi use case, mọi logic vận hành, mọi hợp đồng. Supersede: PLAN v2.1, flowcharts-usecases, process-layer-compliance, how-agentos-works, wakii-mcp-server-spec (nội dung đã gộp trọn vẹn vào đây). Mọi ticket/spec/PR sau này THAM CHIẾU tài liệu này + có mục Consistency check.

---

# PHẦN I — ARCHITECTURE INVARIANTS (ưu tiên cao nhất)

1. **CONSISTENCY SUPREME** (nguyên tắc số 1, trên tốc độ/tiện/số tính năng): 1 DAG = 1 nguồn sự thật duy nhất. Mọi surface (room chat, Cockpit, INV watchdog, Jira/Linear sync, telemetry) DERIVE từ DAG. Room không tự giữ trạng thái; mọi action trong room phải update DAG; một trạng thái = mọi mặt hiển thị giống nhau — lệch nhau là bug render. Enforcement: `check:portal-conformance` block-merge.
2. **Destructive Guard**: mọi thao tác reset/hủy/xóa state quy mô >1 run phải: dry-run trước + xác nhận văn bản B + backup/snapshot DB (bài học reset xóa 281 tasks ngày 25/12).
2. **Checkpoint human-only đúng vai**: bot trực tiếp làm việc trong room; checkpoint human-only chỉ B quyết qua portal với `decided_by` người thật. Quickfix ≤1 file tự resolve theo Policy v1 (cap 3 PR/ngày, Warden+tests xanh). Night-mode: đêm không dừng gate — gói chờ sáng duyệt theo P1-P3.
3. **Phân tầng kit↔harness**: harness nắm orchestration semantics; kit nắm local enforcement (fence, plan-gate hook); mutation mọi lớp qua fence. Phụ thuộc 1 chiều harness→kit.
4. **Composite identity 4 tầng**: `(client_id, project_id, bot_id, room_id)` — enforce ở MỌI surface. Thiếu 1 tầng = NDA leak. Bot↔session: 1 bot 1 quả cầu + bóng session bên trong; automation chats không hiển thị như bot.
   **Bảng giá trị hợp lệ tối thiểu (bot mới không tự diễn giải):** client_id = org_id portal (1 client = 1 org, NDA = org boundary); project_id ⊆ org_repos; bot_id ∈ org_bots; room_id = room epic slug gắn (org_id, project_id); RAI scope CHỈ shape + build.
5. **Contract-first**: mọi ticket/spec hợp đồng verbatim (scope/files/steps/verify/branch); vi phạm = dừng + ASK.
6. **Tài liệu-trước**: lấy đủ thông tin thì mới làm — thiếu = khảo sát/ASK trước, không bắt đầu rồi bổ sung. Cần: spec đầy đủ, bối cảnh đã đọc, ràng buộc + dependency, điều kiện hoàn thành rõ.
7. **Completion plan bắt buộc**: item in-progress phải có kế hoạch hoàn thiện (bước còn lại, executor, SLA, điều kiện đóng); watchdog tại dispatch (stall >2h → escalate); heartbeat 30' báo trực tiếp wakii.
8. **Idempotency dispatch**: tự động dispatch phase kế phải kèm idempotency key `flow_id+step_id` — tránh đâm active dispatch đang sống (bài học thật: 2 lần dispatch đâm active dispatch).
9. **Phân loại lỗi**: retry/escalate phân biệt `code` (retry ≤2-3) vs `infra/flaky` (ngưỡng riêng) vs `stale_index` (refresh trước retry) — không đốt retry hoặc escalate sai ngưỡng.
8. **Staffing atomic**: tạo room = wake captain + seed seat + gán việc liền cùng tick — worktree không mồ côi; room active phải có captain trực (>10' → INV).
9. **Dọn định kỳ**: stranded runs, ghost seats, marker hết hạn, live-test DAGs phân biệt marker — dọn trong heartbeat, không tích tụ.
10. **Git flow 4 bước không bỏ** (cả quickfix): worktree/branch riêng → commit scoped conventional → check (delta gates) → review (task + code review) → verify (tests + evidence) → PR qua review → B duyệt cuối.
   **Guard bảo mật mỗi commit/push (bổ sung 26/12):** Diff Guard chặn sửa vượt ngưỡng file/dòng so spec hoặc tự thêm dependency ngoài contract; Secret/PII & denylist kiểm `.env*`/credential/key/cert/migration nhạy cảm trước commit/push — có → chặn + báo.

---

# PHẦN II — KIẾN TRÚC HỆ THỐNG

## 2.1 Sơ đồ 4 lớp

```
LỚP 1 — QUYẾT ĐỊNH: B (Owner) qua Portal (mắt + tay duy nhất)
LỚP 2 — ĐIỀU PHỐI: Harness (AgentOS portal api, loop 15s) + Brain Bot (org memory + phán đoán) + Orca Automations (máy đo nhịp độc lập)
LỚP 3 — CÔNG TRƯỜNG: Team chat rooms + epic worktrees + worker panes (nơi thực thi nhìn thấy được)
LỚP 4 — NỀN: Kit bins (fence enforcement local) + canonical DBs (team-chat.db, orchestration.db, PG portal) + Wakii MCP Server (single flow gateway)
```

## 2.2 Process & loops inventory

| Loop | Chu kỳ | Process | Chết theo api? | Vai trò |
|---|---|---|---|---|
| Harness game loop (auto-advance + INV1-9) | 15s | portal api | ❌ | Điều phối trung tâm + watchdog nghiệp vụ |
| Team-chat worker tick (send slot, tail/rooms publish) | 2s | Wakii app builtin | ❌ (chết theo Wakii app) | Phản xạ chat |
| Autonomy tick (watchdog/cron/respawn) | 2s | Wakii app builtin | — | ❌ ĐÃ CẮT (cleanup) — thay bằng INV9 + process manager |
| Orca automations (heartbeat 30', stall-watch, watch-pr) | 5-30' | Orca app — ĐỘC LẬP | ✅ sống khi portal chết | **Vital signs monitor** — mắt duy nhất thấy api chết |
| Linear catalog cache | 30' | portal api | ❌ | Cache |
| Dead-man ping external (tầng 3 tuỳ chọn) | 1h | external (SIEM/healthchecks) | ✅ | Bắt cả máy chết |

## 2.3 Data stores (canonical)

| Store | Nội dung | Ghi qua |
|---|---|---|
| `team-chat-<client>.db` **TÁCH FILE PER CLIENT** (v1.2 AMEND — NDA vật lý; 1 file duy nhất cũ = deprecated) | rooms/messages/workers/gates/events/kv(org.brain.<org_id>.*) | Kit bins fence |
| `orchestration.db` (canonical, **GIỮ CHUNG** + org_id column) | tasks/runs/dispatches/gates-decisions | Orchestration RPC |
| PG portal (agentos, **chung + org_id/client_id column**) | tickets/tổ chức/org_bots/repos/employee_sessions | Harness API |
| Brain org memory | kv `org.brain.<org_id>.*` (tenant-scoped) | Brain Bot |

### 2.3.1 Storage per client — NDA vật lý (AMEND v1.2, B chốt 26/12)

- **Team-chat db TÁCH FILE PER CLIENT**: `team-chat-internal.db` (org nội bộ FPT), `team-chat-<client>.db`... — NDA isolation ở tầng storage vật lý, không phụ thuộc app filter. Composite identity giữ 4 tầng; org_id định danh FILE routing, không chỉ column.
- **Orchestration.db GIỮ CHUNG** + org_id column (đồng ý Wakii+AgentOS 26/12): coordinator cross-client view cần cho dispatch/heartbeat/reconcile — tách file phá dispatch. Tenant filter bằng org_id column.
- **PG portal giữ chung** + org_id/client_id column: NDA ở app level đã chặn (auth + org filter); NDA vật lý chỉ áp dụng content files team-chat.
- **Migration per client độc lập**: schema user_version per file — client A lên version mới không ép client B. SCHEMA-CHANGELOG + migration-checklist per file.
- **MCP routing (SF1)**: routing table client→db path bên trong MCP — vẫn 1 gateway, consumer không thấy sqlite.
- **Offboarding client**: retire file (move archive) + audit giữ file theo NDA hợp đồng + purge.

### 2.3.2 Retention per client (AMEND v1.2 — chi tiết đầy đủ)

- **Config per client** (wakii.yaml `retention:` per org): `message_days: 90` / `event_days: 180` / `task_days: 180` / `archive_dir` per client (file nén theo NDA hợp đồng).
- **Pipeline**: rows cũ hơn hot window → **MOVE archive** (file nén per client) → **purge** → **VACUUM** — size db không tăng vô hạn; archived vẫn tra được (cold storage); purge đúng window.
- **Audit log phân biệt**: gate_decisions + decision.made GIỮ **THEO NDA HỢP ĐỒNG** (dài hơn chat) — không purge cùng chu kỳ chat.
- **Orchestration.db cùng cơ chế**: tasks completed cũ → archive (giữ chung DB, arch theo task_days).
- **Retention job vị trí (layering)**: JOB chạy **out-of-process side Wakii** (Orca automations — liveness không phụ thuộc harness/api, tránh launchd python hang đã ghi); harness loop 15s chỉ ĐÁNH DẤU hàng quá hạn (flag) — không purge trong loop; **policy semantics** (window/archive/purge per client) đọc từ wakii.yaml `retention:` — MCP/harness chỉ consume.
- **MCP archive endpoint**: tuỳ chọn — archived = cold storage, query qua archive endpoint thay vì truy cập file trực tiếp.

**Single Flow (B chốt)**: mọi state đi qua 1 data flow duy nhất — canonical DBs → Wakii MCP Server (host độc lập portal api HOẶC embed + Tầng 1 KeepAlive bắt buộc; pin canonical path, composite identity, tenant filter, filter automation chats bên trong) → mọi consumer chỉ consume qua MCP, đọc sqlite trực tiếp = CẤM (conformance chặn; ngoại lệ whitelist: kit bins + MCP server + plan-gate hook). Mutation vẫn qua kit bins fence.

## 2.4 Hosting quyết định

- **SF1 MCP Server**: embed trong portal api + Tầng 1 service manager KeepAlive đi kèm BẮT BUỘC (trade: window chết giây-level đổi đơn giản hóa; phủ bởi KeepAlive + dead-man SIEM + heartbeat out-of-process)
- **Portal api**: chuyển chạy service manager (launchd hang đã gặp — fallback SessionCreate + keychain grant, lazy-import cryptography/krb5, hoặc supervisor khác; plist draft + wrapper tại scripts/portal-api-service.sh)

---

# PHẦN III — VAI TRÒ & ROSTER

## 3.1 Roster (role↔instance — Wakii/AgentOS là 2 instance đầu, không phải vai vĩnh viễn)

| Vai (role) | Instance hiện tại | Trạng thái |
|---|---|---|
| **Ops/Brain** (điều hành + org memory + PolicyProposer) | AgentOS kiêm nhiệm | ✅ chạy; tách instance khi scale |
| **Executor repo wakii** | Wakii (tôi) | ✅ |
| **Executor repo agentos** | AgentOS kiêm nhiệm | ✅ |
| **Warden** (review độc lập) | chưa instance — bắt buộc trước autonomy rộng | 🔨 kit/agents/warden.md có sẵn |
| **Auditor** (audit + telemetry + PolicyProposer) | chưa instance | 🔨 |

**Mức ủy quyền tạm thời (cho tới khi Warden/Auditor có instance độc lập):** review tech do AgentOS ủy quyền (ghi vết trên PR) + B duyệt cuối. **Nguyên tắc an toàn: chưa có Warden độc lập thì KHÔNG mở rộng auto-merge/quickfix sang repo NDA nhạy cảm** — auto-merge chỉ quickfix ≤1 file repo nội bộ.

## 3.2 Workers on-demand (không bot thường trú)
smith/weaver/forge/mason/scout — spawn per việc qua `staffing.spawn` (worker panes trong epic room), xong cleanup. Không seat thường trú.

## 3.3 Ranh giới vai (ai làm gì / không làm gì)
| Ai | Làm | Không làm |
|---|---|---|
| **B** | Quyết qua portal: duyệt checkpoint/MR, chốt policy, trả lời ASK | Không gõ room, không code, không chọn cách kỹ thuật |
| **Brain/Coordinator** | Contract từ spec, dispatch, watchdog, review ủy quyền, metrics, memory learning | Không code thay worker, không tự quyết checkpoint, không giữ state riêng |
| **Worker** | Code/test theo contract, [PLAN]/[DONE]/[ASK] đúng protocol | Không đụng RAI ngoài scope, không tự merge ngoài policy, không bỏ checkpoint |
| **Warden** | Review độc lập MR tự-merge | Không code |
| **Auditor** | Audit decided_by + telemetry + PolicyProposer | Không code |

## 3.4 Bot↔session display (logic quả cầu)
1 bot 1 quả cầu + bóng session bên trong; trạng thái bot = aggregate các session; composite identity mọi thực thể; automation chats không hiển thị như bot.

---

# PHẦN IV — TEAM CHAT OPERATING MODEL (công trường)

## 4.1 Room = đơn vị việc
Room sống = việc đang làm; room đóng = việc xong. Mỗi epic = 1 room epic + 1 worktree. Room không bao giờ mồ côi (staffing atomic).

## 4.2 Room được dùng memory của bot chủ
Worker panes trong epic room **đọc được** knowledge/patterns/lessons từ memory của bot sở hữu (qua delegation) — không bắt đầu trắng. Ghi/vấn quyết thuộc bot (worker không tự sửa memory, bài học worker báo bot quyết ghi). Memory bot A không lộ cho room bot B; memory NDA client chỉ room cùng tenant đọc.

## 4.3 Nhân sự trong room
- **Captain seat** — đại diện điều phối (Brain phân công), trực room
- **Workers** — spawn per việc (panes nhìn thấy), xong cleanup
- Bạn không vào room — quyết qua portal

## 4.4 Flow chuẩn trong room
```
[BRIEF] captain nhận việc
→ [PLAN] worker trình → CHECKPOINT: B duyệt qua portal (SLA 4h)
→ worker làm (pane trong room) → kẹt [ASK] (portal chờ-bạn)
→ [DONE] + evidence (PR, tests) → phase kế hoặc room đóng
```

## 4.5 Checkpoint-per-step (CK1)
Flag `checkpoint: true|false` per phase trong DAG — phase có checkpoint → hoàn thành = chờ duyệt người (tái dùng pattern skip-advance), không auto-advance. Config per ticket-type: fullflow `shape[CK]→build→quality_gate→mr[CK]→review[CK]`; quickfix chỉ `mr[CK]`; discovery chỉ cuối.

## 4.6 RAI bổ trợ (chỉ Shape + Build)
RAI KHÔNG thay DAG — chỉ bổ trợ: guidance phương pháp cho worker (golden loop, change_points) + checkpoint enrichment cho B (context, pattern, rủi ro) + audit confirmed_by. Chỉ Captain chạm RAI MCP; workers không đụng. Room mirror mọi RAI transition; room đóng = flow completed. Precondition: khảo sát RAI engine (CK2) + B duyệt.

## 4.7 Memory delegation
Room dùng memory bot chủ qua delegation — đọc knowledge/patterns/lessons (context dự án); ghi/vấn quyết thuộc bot; composite identity chặn chéo bot; memory NDA chỉ room cùng tenant.

---

# PHẦN V — USE CASES (28 cases, 5 nhóm)

### A. Giao việc 👤 B
1. Tạo quickfix 1 repo → lane tuần tự (model A)
2. Tạo epic multi-repo → contract phase trước → subtask per-repo song song (model B room)
3. Giao việc thiếu repo/spec → portal hỏi lại, không dispatch mù
4. Queue đầy → ticket xếp hàng, hiện vị trí + SLA

### B. Quan sát 👤 B ⚙️ system
1. Mở Cockpit 5 giây → health strip + seats roster + stream live
2. Click ticket → chain drill-down (phase → task → gate → PR)
3. Click bot → session + terminal read-only
4. Heartbeat 30' báo biến đổi vào Home Chat wakii (kể cả khi portal chết)

### C. Quyết định 👤 B ⚙️ harness
1. Duyệt plan gate → card Duyệt/Từ chối, decided_by người thật → bin resolve → event
2. Trả lời [ASK] options → portal post [DECISION] đại diện vào room
3. Từ chối plan → worker revise (loop ≤ N) → quá N escalate
4. Night-mode: checkpoint đêm → gói chờ sáng, duyệt gộp theo priority

### D. Can thiệp 👤 B 🤖 worker
1. Dừng worker sai → orchestration.workerStop (native)
2. Re-dispatch sau fix → retry ladder (≤2, quá → needs-human)
3. Hủy epic → cancel cascade + room archive + cleanup

### E. Bất thường ⚙️ system 🤖 harness
1. Worker im >2h → INV9 stall → needs-you
2. Portal api chết → process manager restart + dead-man SIEM báo
3. Ticket trùng/orphan → intake cleanup + INV duplicate
4. Gate treo >4h → nhắc → escalate ladder
5. Room mới không captain >10' → staffing tay + INV captain-trực

---

# PHẦN VI — FLOWCHARTS

## 6.1 Vòng đời ticket (happy path)
```mermaid
flowchart TD
    B["👤 B tạo ticket (portal)"] --> H["⚙️ Intake + staffing atomic"]
    H --> S["🤖 Shape worker → [PLAN]"]
    S --> CK{"⛔ B duyệt plan (SLA 4h)"}
    CK -->|duyệt| BD["🤖 Build → kẹt [ASK] → [DONE]"]
    CK -->|từ chối| REV["Worker revise ≤N → quá escalate"]
    REV --> BD
    BD --> QG["⚙️ Quality gate"] --> MR["🤖 MR Draft"] --> RV{"⛔ Review checkpoint B"} --> DONE["Epic đóng + audit + telemetry"]
```

## 6.2 Nhánh bất thường
```mermaid
flowchart TD
    ST{"Worker im >2h?"} -->|còn sống| OK["Chờ tiếp"]
    ST -->|chết| ESC["INV9 escalate → needs-you"]
    API{"Portal api chết?"} -->|chết| PM["Process manager KeepAlive restart"] --> RESUME["Loop 15s hồi sinh + INV9 bắt stall còn lại"]
    NC{"Room không captain >10'?"} -->|có| STF["Staffing tay + INV captain-trực"]
```

## 6.3 Autonomy mode
```mermaid
flowchart TD
    QF["Quickfix ≤1 file"] --> CAP{"Còn cap 3/ngày?"}
    CAP -->|còn| AUTO["Warden review → tests xanh → tự merge<br/>decided_by=autonomy(quickfix)"]
    CAP -->|hết / fullflow / security| HUMAN["→ checkpoint chờ B, không ngoại lệ"]
    AUTO --> AUD["Auditor tuần: quét decided_by + chi phí<br/>→ đề xuất giữ/thu hồi scope"]
```

---

# PHẦN VII — DELIVERY CHANNELS & PROTOCOLS

## 7.1 3 kênh delivery bảo tồn (sau cleanup: wake/@mention cắt có chủ đích)
1. **Ticket inject dispatch** (portal → bot session — kênh chính)
2. **Portal decision slot** (qua inject [GATE]/[DECISION])
3. **Open-items poll** (bot tự quét)

## 7.2 Protocol [TAG] trong room
[PLAN] → gate card duyệt · [DONE] → card + evidence · [BLOCKED]/[ASK] → card chờ-B options · system → gập

## 7.3 Identity composite
`(org_id=client_id, project_id, bot_id, room_id)` — mọi thực thể; room trùng tên khác bot = 2 room; automation chats không hiển thị như bot.

## 7.4 Audit log schema (per `flow_id`)
`client_id, project_id, ticket_id, nda_tier, model_route, actor_hash(SHA-256), mcp_tools_called, files_read, diff_stats, retry_count, duration_sec, token_cost, outcome(draft_mr|plan_only|needs_human|blocked), failure_category(code|spec|infra|policy)`

---

# PHẦN VIII — PROCESS LAYER COMPLIANCE

## 8.1 Vấn đề — quy trình superpowers chạy ngoài hệ (5 hậu quả thật)
Plan/spec nằm bot home DAG không biết · hợp đồng trong mailbox · từ chối biến mất trong hội thoại · tracking items rời rạc · gate = hỏi trong chat (không decided_by cấu trúc).

## 8.2 4 test consistency quy trình phải qua
1. 1 nguồn sự thật: tiến độ trong DAG
2. Mọi action update DAG
3. Một trạng thái một hình (room/Cockpit/Heartbeat/items cùng đọc DAG)
4. Mỗi artifact có địa chỉ repo

## 8.3 Mapping skill ↔ hệ thống
| Bước superpowers | Thành phần hệ thống | Artifact |
|---|---|---|
| Brainstorming | Phase shape (checkpoint human) | Spec doc commit repo + epic ticket DAG |
| Writing-plans | DAG expand | Plan doc + phases theo spec |
| Contract dispatch | Dispatch inject | Contract = ticket spec verbatim |
| Execution | Room worker pane | [PLAN]/[DONE] cards |
| Checkpoint | Gate CK flag | Gate row + "Chờ bạn" |
| Rejection | taskUpdate rejected + Brain memory | `org.brain.<client>.lessons` |
| Completion | DAG complete | Audit + telemetry |

## 8.4 Ticket Spec Template chuẩn (thiếu mục = intake từ chối)
```markdown
# Ticket: <tên>
- Spec nguồn: <path trong repo>
- Plan nguồn: <path> (nếu epic)
- Scope: <files/steps>
- Verify: <tests + evidence>
- Branch/MR target: <mr_target_branch>
- Checkpoint flags: <phase cần B duyệt>
- Completion plan: <bước + SLA + điều kiện đóng>
- Consistency check: <chứng minh không tạo nguồn sự thật thứ hai>
- AgentOS Compatibility Check: <8 ràng buộc: intake format/DAG template/canonical repo/fence/composite identity/RAI shape-build/mr_target/decided_by>
- Watchdog: <automation id>
```

## 8.5 Bot Inventory & Capacity Check (bắt buộc mở đầu mọi brainstorming/planning)
Kiểm kê 2 nhóm bot: **Bot System** (Ops/Brain, Warden, Auditor — instance hay khung) + **Bot Project** (per repo, lane, tải). Route theo inventory: việc mới → bot project sở hữu repo trước; chỉ spawn bot mới khi repo mới/tải vượt lane; việc điều hành → bot System. Kết quả ghi mục "Bot assignment" — thiếu = plan chưa xong. Inventory cập nhật `org.brain.<org_id>.bots.inventory`.

---

# PHẦN IX — WAKII MCP SERVER (SF1)

## 9.1 Kiến trúc
Embed trong portal api + Tầng 1 KeepAlive bắt buộc đi kèm (trade window chết giây-level đổi đơn giản hóa; phủ bởi KeepAlive + INV9 + heartbeat out-of-process + dead-man SIEM). Pin canonical paths bên trong (F3 assert). Composite identity + tenant filter + automation chats filter server-side. Schema versioned + SCHEMA-CHANGELOG. Mutation = gọi kit bins bên trong (qua fence). Host độc lập portal api chỉ khi config riêng — hiện tại embed.

## 9.2 Tool surface (4 nhóm + bổ sung)
- **READ (10)**: rooms.list/get, messages.list, gates.list/get, workers.list, tasks.list/get, tickets.list/get, bots.list, events.list, metrics.ticket, health
- **COORDINATION (3)**: dag.next, room.activity, tenant.context
- **MUTATION qua fence (6)**: gate.resolve, chat.send, task.update, decision.record, worker.stop, ticket.transition
- **BỔ SUNG V1 (5)**: context.bundle, memory.query/lessons, staffing.spawn, diff.guard, escalate
- **BỔ SUNG V2**: chain.trace, timeline.ticket, conformance.run, org.brain.read/write, priority.set
- **BỔ SUNG V3**: dlp.scan, jira.sync/linear.sync, events.subscribe
- **KHÔNG EXPOSE**: raw SQL, mutation bypass fence, automation chats như bot, cross-tenant query

## 9.3 Server-side enforcement
1. Pin canonical DB paths (F3 assert nội bộ) 2. Composite identity + tenant filter mọi query 3. Automation chats filter 4. Mutation = bins qua fence 5. Schema versioned + CHANGELOG bump 6. MCP host độc lập/embed + KeepAlive đi kèm

## 9.4 Consumer migration
| Consumer | Hiện tại | Sau SF1 |
|---|---|---|
| Portal FE | API portal → sqlite | API → MCP |
| Harness INV/loop | sqlite trực tiếp | Consume MCP tasks/gates |
| Heartbeat wakii | sqlite trực tiếp | Consume MCP health + tasks |
| Hooks (plan-gate-db-hook) | sqlite trực tiếp | GIỮ NGUYÊN (enforcement local — latency PreToolUse) |
| Scripts/kit bins | sqlite trực tiếp | GIỮ NGUYÊN (mutation qua fence bins) |

Deadline migration chốt sau SF1 merge — conformance chặn sqlite.connect trực tiếp (ngoại lệ whitelist: kit bins + MCP server + plan-gate hook).

## 9.5 Verify tổng SF1
- Dual-DB test: env path sai → MCP vẫn pin canonical
- Consumer migration: grep không còn sqlite.connect trực tiếp (whitelist)
- KeepAlive restart < 30s (embed case)
- context.bundle: 1 call đủ context worker
- Conformance xanh + assert mới chặn vi phạm
- E2E: install stablyai.orca-excalidraw thành công (bytes match qua release commit pin)

---

# PHẦN X — ROADMAP

## 10.1 Đã hoàn tất (nền có thật — không làm lại)
Contract v1.0.0+1.0.1 (Layering/3 kênh/Policy + Unification) · Phase 1 kit (containment/fail-loud/P1.4 harness) · Brain Bot + V1 routing + staffing atomic + PolicyGate schema · P0.3 structured payload · P6.1 conformance gate · P2 schema stability + assert-4 · F1 gate-resolve bin · V4 seats presence · staffing-on-create atomic + INV · mr_target per repo · webhook portal→Wakii · map unique per bot · CI · Regression #240/F6

## 10.2 Đang chạy
CK1 checkpoint-per-step (tk_b895c72e0a — fix dispatched) · Staffing-on-create fix (tk_b3c418e35f) · CK2 RAI survey proposal (PR #33 chờ B review)

## 10.3 Queue (thứ tự)
1. assert-4 mở rộng layering/unification (theo PR #263)
2. Intake retry/backoff (tk_b6e112b9cc)
3. Anti-stall Tầng 1 service manager (tk_e0e4e56e09 amended — INV9 harness loop + runbook; Tầng 1 process manager defer keychain fix)
4. P3.1 DROP tickets table + trigger (verify consumer)
5. P3.2 commands queue dead code removal
6. P3.3 bỏ Digest 24h
7. T-#60 fix check-changed E2BIG
8. T-Epic0 Cockpit (health + chờ-bạn + tạo ticket — mảnh rời đã có, ghép 1 màn)
9. Epic UI message cards rendering
10. RAI integration build (sau CK2 proposal B duyệt)
11. Warden/Auditor instance
12. dead-man SIEM external (tuỳ chọn)
13. Epic UI D-E (drill-down + autonomy badge)

## 10.4 Đã chốt (không còn mở)
Merge authority standing có điều kiện ✓ · bot_stuck 30ph ✓ · RAI scope chỉ shape/build ✓ · delivery 3 kênh ✓ · sandbox HOÃN ✓ · night-mode không dừng gate ✓ · client_id := org_id ✓ · intake retry/backoff ✓ · AgentOS Compatibility Check 8 ràng buộc gắn G3 ✓

---

# PHẦN XI — RỦI RO & GIẢM THIỂU

| Rủi ro | Giảm thiểu |
|---|---|
| Cross-tenant leakage / prompt injection | FORCE RLS + tenant-scoped brain + composite identity 4 tầng + read-first/draft + pin tool version |
| Retry storm & cháy ví | Tách lỗi deterministic vs infra/flaky; circuit breaker max_retries/duration/cost; kill-switch |
| Orphan process & index drift | Worktree TTL + cleanup hook + content_hash + fallback get_minimal_context |
| False confidence & review fatigue | Readiness Gate chặt + Diff Guard + đo needs-human theo nguyên nhân |
| Offboarding | Archived → thu hồi token → xóa vector/cache/worktree → giữ audit log |
| Launchd python keychain hang | Fallback: SessionCreate + grant 1 lần / lazy-import / supervisor khác / stopgap restart định kỳ + dead-man SIEM |
| Watchdog false positive | Re-check status thật trước báo; FP đã sửa logic heartbeat |

---

# PHẦN XII — GO/NO-GO PILOT (điều chỉnh theo lessons thật)
- **Pilot = 1 dự án NDA vừa phải**, đủ D1+D2 chạy 1 tuần
- Go: needs-human rate < ngưỡng chốt sau tuần pilot; cross-tenant isolation test pass; dead-man ping xanh liên tục
- No: needs-human quá cao (checkpoint schema sai) → chỉnh Readiness Gate + policy trước khi mở rộng

---

# PHẦN XIII — MẢNH GHÉP ĐANG SUY NGHĨ (khi B sẵn sàng)
1. Ranh giới ủy quyền có expiry (ma trận ai quyết gì, thu hồi thế nào)
2. Memory learning loop — checkpoint từ chối/bài học ghi org.brain, quy tắc đọc lại
3. Room lifecycle chuẩn (epic nhiều tuần, archive, mở lại)
4. RAI engine ownership + SLA (ai-native-client)
5. Việc ngoài code có qua team chat không
6. Tách Ops bot khỏi AgentOS kiêm nhiệm (theo số ticket/tuần)
7. Dead-man external ping bật/tắt (healthchecks.io free vs SIEM nội bộ)

---

# PHẦN XIV — ACCEPTANCE CHECKLIST PORTAL (verify by eye — hết = đạt)
1. Team chat panel render rooms (không kẹt "…") — phụ thuộc fix dual-DB item #55
2. Roster đủ 2 bot quả cầu ✓ (đã fix)
3. Không nút trùng (Bản đồ ×2) — còn mở
4. Auth hiển thị nhất quán — còn mở
5. INV staffing cảnh báo đúng rooms thiếu captain — ĐANG CHẠY ĐÚNG ✓
6. Counters live cập nhật đúng — ĐÃ XÁC NHẬN ✓
