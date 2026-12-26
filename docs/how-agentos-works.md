# Cách AgentOS hoạt động — với Orca, với tổ chức bot, với B

> 26/12/2025. Tổng hợp từ phân tích code thật (orca_rpc.py, harness_watch.py, chat_rooms.py, company_gates.py) + 15+ tickets vận hành thật + 3 sự cố đã xử lý. Tài liệu này trả lời: AgentOS LÀ gì, NÓ VẬN HÀNH NHƯ THẾ NÀO, NÓ TƯƠNG TÁC VỚI AI, GIỚI HẠN Ở ĐÂU.

## 1. AgentOS là gì

**AgentOS = Ops Bot**: một bot Orca (session riêng, memory riêng — PG portal + knowledge base riêng) kiêm nhiệm 2 vai trong giai đoạn hiện tại:

| Vai | Việc cụ thể |
|---|---|
| **Ops Brain (điều hành)** | Chạy portal api :8080 + harness loop 15s: intake ticket, DAG expand, staffing atomic, dispatch inject, auto-advance, INV1-9 watchdog, SLA escalate |
| **Executor (repo agentos)** | Nhận ticket repo agentos → tự code/test/MR như mọi project bot khác |

Khi tổ chức scale: vai Ops tách thành instance riêng (Ops bot), AgentOS chỉ còn executor repo agentos — đúng nguyên tắc role↔instance đã chốt (PLAN v2.1 mục 10).

## 2. 5 cơ chế AgentOS chạm vào Orca

| # | Cơ chế | Code | Đánh giá |
|---|---|---|---|
| 1 | **RPC facade** — NDJSON qua unix socket, POST /rpc/<method>: orchestration.taskCreate/dispatch/gateResolve, worktree.create, agent.send | orca_rpc.py | ✅ chuẩn thin-wrapper — mutation qua API Orca |
| 2 | **Đọc sqlite trực tiếp** — team-chat.db (rooms/gates/workers) + orchestration.db (tasks/runs) cho UI + watchdog | chat_rooms.py, harness_watch.py | ⚠️ đúng read-only nhưng phụ thuộc canonical path (đã pin contract v1.0.1 + assert #262) |
| 3 | **Kit bins cho mutation team-chat** — chat send/plan, team-orch gate-resolve/worker-start | chat_rooms.py→bins | ✅ mutation phải qua fence |
| 4 | **Dispatch inject** — portal ticket → orchestration.dispatch inject vào bot session | harness.py | ✅ kênh chính |
| 5 | **Process portal api** — chạy thủ công `env-file .env` | — | ❌ điểm yếu: chết im lặng → đang chuyển service manager (anti-stall Tầng 1) |

## 3. Vòng vận hành của AgentOS

```
B tạo ticket portal
→ harness intake (validate org bot + repo ⊆ org_repos)
→ DAG expand (shape/build/quality_gate/mr/review + checkpoint flags)
→ staffing atomic: epic worktree + room + captain seat + [BRIEF] cùng tick
→ dispatch inject bot executor theo repo sở hữu
→ game loop 15s: INV1-9 watchdog + auto-advance phase
→ checkpoint human-only: B duyệt qua portal (decided_by người thật)
→ mr theo mr_target_branch → review checkpoint → merge → epic đóng
```

### 3.1 Intake retry/backoff (đã ship — tk_b6e112b9cc)

DAG expand được bọc trong `expand_with_retry` (`services/api/harness_expand.py`), gọi từ intake `POST /harness/tickets` (`services/api/harness.py:189`):

- **3 attempts** (mặc định), giữa các attempt chờ backoff **2s rồi 5s** (`_BACKOFF_S = (2, 5)`).
- Mỗi attempt bắt đầu **sạch**: các task tạo trong attempt fail bị block qua cleanup trong expand — không retry phi-idempotent.
- Chỉ retry trên `OrcaRpcError` / `asyncio.TimeoutError`; hết attempts → raise lỗi cuối → intake trả **502** `expand lỗi sau 3 attempts (retry/backoff)`.
- Response intake thêm trường **`attempts`** = số attempt đã dùng (`harness.py:212`) — khả quan hoá trên portal.

### 3.2 G3 portal-side validator (upcoming — đang build theo tk_b80c956d4c)

Validator intake portal-side (422 kèm danh sách mục thiếu) đang build — spec: `config/team-chat-kit/docs/G3-VALIDATOR-SPEC.md` (repo wakii). Chưa ship.

**Hạn chế đã biết + đang xử lý:**
- api chết → loop 15s chết → mù (12h stall đã gãy): **anti-stall 3 tầng** — service manager KeepAlive + INV9 + dead-man SIEM
- create_ticket fail không cleanup → orphan DAG: **T2 đã merged** (PR #16) + INV duplicate
- intake không retry khi RPC reset → ticket trùng: **retry/backoff ticket đang chạy**

## 4. AgentOS tương tác với AI trong hệ

| Đối tượng | AgentOS làm gì | Không làm gì |
|---|---|---|
| **Bot Wakii** (project bot) | dispatch inject theo ticket repo wakii; đọc room để quan sát; review ủy quyền | không chat trực tiếp vào room wakii (nếu không qua portal flow) |
| **Team chat** | đọc rooms/messages/gates (read-only); ghi mutation chỉ qua kit bins (send/resolve) | không reimplement fence, không ghi SQL thẳng (F1 đã sửa) |
| **Brain** (org memory) | chưa instance — vai tạm AgentOS; khi có Brain instance: AgentOS giao epic, Brain route | không giữ workflow riêng trong room |
| **Orca app** | RPC + automations watch-pr/schedule | không reimplement scheduler/poller |
| **B (Owner)** | surface mọi thứ cần quyết qua GatesBar/needs-you; quyết định của B có decided_by người thật | không yêu cầu B gõ tin vào room |

## 5. Nguyên tắc AgentOS tuân thủ (contract v1.0.1 + PLAN v2.1)

1. **Thin wrapper** — wrap Orca, không reimplement (hỏi "Orca đã có chưa?" trước khi viết cơ chế mới)
2. **CONSISTENCY SUPREME** — DAG nguồn sự thật duy nhất; mọi surface derive; conformance block-merge
3. **Mutation qua fence** — gate-resolve qua bin; chat send qua bin; không SQL thẳng
4. **Checkpoint human-only** — decided_by người thật; đêm không dừng gate (gói chờ sáng)
5. **Serialization lane** — 1 quickfix/org tại 1 thời điểm; epic per-repo song song qua room
6. **Composite identity** — mọi thực thể (client_id, project_id, bot_id, room_id)

## 6. Sự cố thật đã xử lý (evidence)

| Sự cố | Root cause | Fix |
|---|---|---|
| 12h stall portal api chết | api chạy thủ công | Anti-stall 3 tầng (T1 service manager đang làm + INV9 + dead-man SIEM) |
| 3 ticket trùng khi RPC reset | create_ticket fail không cleanup + intake không retry | T2 PR #16 merged + intake retry/backoff ticket đang chạy |
| P0.1 trùng 2 lần | cùng pattern | INV duplicate merged |
| Pilot room staffing nửa vời (brief có, captain spawn chờ routing) | đúng thiết kế — spawn là bước Brain routing, api chết chặn | recovered + INV9 + staffing test cover |
| Đọc nhầm DB (Wakii→orca) | _WAKII_DIRS fallback sai thứ tự | item #55 — canonical pointer fix |

## 7. Giới hạn hiện tại (chấp nhận có chủ ý)
- Portal api chưa dưới service manager (Tầng 1 đang làm) — stopgap: restart định kỳ + dead-man
- Tổ chức 2 bot — Brain/Warden/Auditor chưa instance (role đã định nghĩa)
- Sandbox gVisor/K8s hoãn — worktree local tạm đủ
- RAI engine chưa cắm — CK2 khảo sát (PR #33 proposal) chờ B duyệt

## 8. Việc tiếp theo của AgentOS (queue)
1. assert-4 conformance (tk_2d5b70af60 — mr dispatched)
2. intake retry/backoff (tk_b6e112b9cc)
3. Anti-stall Tầng 1 service manager + Tầng 3 dead-man
4. T-Epic0 Cockpit + Epic UI A-E (theo PLAN v2.1 mục 3-4 + flowcharts use cases)
5. RAI integration build (sau CK2 proposal được B duyệt)
