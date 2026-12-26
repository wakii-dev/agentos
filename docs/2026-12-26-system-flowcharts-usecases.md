# System Flowcharts + Use Cases — Hệ FPT 24/7 (kèm PLAN v2.1)

> 26/12/2025. Bản markdown của bộ flowchart đã duyệt (HTML: system-flowcharts-2612.html). Chuẩn tham chiếu cho Epic UI + ticket D1-D3.

## 1 — Use case map: ai làm gì

| Thực thể | Use cases |
|---|---|
| 👤 **B (Owner)** — chỉ quyết định qua portal | Tạo ticket · Duyệt gate/plan · Trả lời ASK · Merge PR · Chốt policy · Giữ/hủy live-test |
| 🤖 **BOT** (Wakii/AgentOS/Brain + workers) — điều phối & thực thi | Khảo sát · [PLAN] · spawn worker · code/test · [ASK] khi thiếu nghiệp vụ · [DONE]+evidence · cleanup |
| ⚙️ **HARNESS** (portal api, loop 15s) — quản trị | Intake · DAG expand · staffing atomic · dispatch inject · auto-advance · INV1-9 watchdog |

## 2 — Use cases chi tiết (28 cases, gộp 5 nhóm)

### A. Giao việc 👤 B
1. Tạo quickfix 1 repo → lane tuần tự (model A)
2. Tạo epic multi-repo → contract phase trước → subtask per-repo song song (model B room)
3. Giao việc thiếu repo/spec → portal hỏi lại, không dispatch mù
4. Queue đầy → ticket xếp hàng, hiện vị trí + SLA

### B. Quan sát 👤 B ⚙️ system
1. Mở Cockpit 5 giây → health strip (gate chờ · stall · trễ) + seats roster + stream live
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
2. Re-dispatch sau fix → retry ladder (≤2 lần, quá → needs-human)
3. Hủy epic → cancel cascade + room archive + worker cleanup

### E. Bất thường ⚙️ system 🤖 harness
1. Worker im >2h → INV9 stall → escalate needs-you
2. Portal api chết → process manager restart + dead-man SIEM báo
3. Ticket trùng/orphan → intake cleanup + INV duplicate
4. Gate treo >4h → nhắc → escalate ladder
5. Room mới không captain >10' → staffing tay + INV captain-trực

## 3 — Flowchart: vòng đời 1 ticket (happy path)

```mermaid
flowchart TD
    B["👤 B tạo ticket<br/>(Portal — mô tả việc + repo, KHÔNG chọn bot)"]
    H["⚙️ Intake + staffing atomic<br/>validate · DAG expand · room + captain + brief cùng tick"]
    S["🤖 Shape worker<br/>khảo sát → [PLAN] card trong room<br/>(RAI guidance nếu shape/build)"]
    CK{"⛔ CHECKPOINT:<br/>B duyệt plan<br/>SLA 4h → escalate · decided_by người thật"}
    BD["🤖 Build worker<br/>code epic worktree → kẹt [ASK] → [DONE]"]
    QG["⚙️ Quality gate<br/>hard checks + Diff Guard — tách retry code vs flaky"]
    MR["🤖 MR<br/>Draft vào mr_target_branch — không tự merge<br/>(trừ quickfix Policy v1)"]
    RV{"⛔ REVIEW checkpoint<br/>B duyệt cuối"}
    DONE["⚙️ Epic đóng<br/>room archive · worker cleanup · audit log · telemetry"]

    B --> H --> S --> CK --> BD --> QG --> MR --> RV --> DONE
```

## 4 — Flowchart: nhánh bất thường

```mermaid
flowchart TD
    ST{"Worker im >2h?"}
    ST -->|còn sống| OK1["heartbeat ghi đang chạy — chờ tiếp"]
    ST -->|chết| ESC["INV9 escalate → needs-you → B quyết:<br/>re-dispatch (retry ≤2) hay hủy"]
    API{"Portal api chết?"}
    API -->|chết| PM["Process manager KeepAlive<br/>OS tự restart — loop 15s hồi sinh"]
    PM --> DM["Dead-man SIEM<br/>im >1h → cảnh báo người trực"]
    NC{"Room mới không captain >10'?"}
    NC -->|có| STF["Staffing tay + INV captain-trực<br/>(đang chạy thật: 4 rooms đúng)"]
```

## 5 — Autonomy mode (Policy v1)

```mermaid
flowchart TD
    QF["Quickfix ≤1 file<br/>worker tự làm → QG xanh → Warden review"]
    CAP{"Còn cap 3 PR/ngày?"}
    CAP -->|còn| MERGE["Tự merge<br/>decided_by=autonomy(quickfix), audit đầy đủ"]
    CAP -->|hết / fullflow / security| WAIT["→ checkpoint chờ B — không ngoại lệ"]
    MERGE --> AUD["Auditor tuần<br/>quét decided_by=autonomy: tỷ lệ sai + chi phí<br/>→ đề xuất giữ/thu hồi scope"]
```

## 6 — Room lifecycle (đơn vị việc)

```mermaid
flowchart LR
    T["Ticket portal"] --> R["Room epic tạo<br/>staffing atomic"]
    R --> LIVE["Room LIVE: worker panes + hội thoại<br/>= công trường nhìn thấy"]
    LIVE -->|"mr merged + review ✓"| ARCH["Room archive<br/>audit log hoàn chỉnh"]
    LIVE -->|"stall/blocked"| ESC["Escalate portal<br/>→ needs-you"]
```

## 7 — Room được dùng memory của bot chủ

Worker panes trong epic room **đọc được** knowledge/patterns/lessons từ memory của bot sở hữu (context dự án, bài học, pattern client) — qua delegation của bot, không bắt đầu trắng.

Ràng buộc: ghi/vấn quyết thuộc bot (worker không tự sửa memory); memory bot A không lộ cho room bot B (composite identity); memory NDA client chỉ room cùng tenant đọc.
