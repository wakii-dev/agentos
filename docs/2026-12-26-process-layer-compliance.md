# Process Layer Compliance — Quy trình superpowers tương thích hệ thống

> 26/12/2025. Doc thảo luận: cách lớp quy trình (brainstorming/writing-plans/execution) tương thích với kiến trúc hệ thống (PLAN v2.1). Trạng thái: NHÁP chờ B góp ý từng mục.

## 1. Vấn đề — quy trình đang chạy NGOÀI hệ thống

| Hiện tượng | Hậu quả thật đã gãy |
|---|---|
| Plan/spec nằm trong bot home, DAG không biết | P6.1 mr xong nhưng DAG không auto-advance — items "in-progress" mãi |
| Hợp đồng dispatch sống trong mailbox | Mailbox cũ không đọc = hợp đồng mất (mail trễ/mất) |
| Từ chối plan/checkpoint biến mất trong hội thoại | Không có memory learning — cùng lỗi lặp lại |
| Tracking qua items wakii rời rạc | Portal Cockpit không thấy quy trình — B không quan sát được |
| Gate = "hỏi tôi trong chat" | Không decided_by cấu trúc, không SLA tự động, không audit |

## 2. Nguyên tắc — quy trình PHẢI qua 4 test consistency

1. **1 nguồn sự thật**: tiến độ quy trình nằm trong DAG (orchestration.db) — session/room/docs chỉ hiển thị
2. **Mọi action update DAG**: brainstorm xong → spec artifact đăng ký; checkpoint từ chối → DAG ghi quyết định
3. **Một trạng thái một hình**: room, Cockpit, Heartbeat, item wakii đều đọc cùng DAG — lệch = bug render
4. **Mỗi artifact có địa chỉ repo**: spec/plan/contract sống trong repo (commit), chỉ tham chiếu qua DAG

## 3. Mapping: skill superpowers ↔ thành phần hệ thống

| Bước superpowers | Thành phần hệ thống | Artifact chính thức |
|---|---|---|
| Brainstorming | Phase shape (checkpoint human) | Spec doc commit repo + epic ticket DAG |
| Writing-plans | DAG expand (harness) | Plan doc + DAG phases theo spec |
| Contract dispatch | Dispatch inject | Contract = ticket spec verbatim trong DAG |
| Execution (worker) | Room worker pane | [PLAN]/[DONE] cards trong room |
| Checkpoint | Gate CK flag | Gate row + portal "Chờ bạn" |
| Rejection | `taskUpdate` rejected + Brain memory | Lesson record `org.brain.<client>.lessons` |
| Completion | DAG complete | Audit log + telemetry T4 |

## 4. Mô hình chi tiết — quy trình chuẩn 7 bước

```
① BRAINSTORM (superpowers brainstorming skill)
   → Output: spec doc → COMMIT repo (docs/specs/)
   → Đăng ký: epic ticket DAG (phase list theo spec)
   → Room epic + staffing atomic tự tạo (D1 đã merge)

② PLAN (superpowers writing-plans skill)
   → Output: plan doc → COMMIT repo (docs/plans/)
   → DAG phases trỏ plan doc; checkpoint flags per phase
   → Phase shape → CHECKPOINT B duyệt spec (hoặc auto nếu quickfix)

③ EXECUTE — tuần tự per phase, mỗi phase:
   → Contract dispatch (verbatim từ plan)
   → Worker room pane làm → [PLAN]/[DONE] trong room
   → Phase checkpoint (nếu flag) → B duyệt qua portal → advance

④ REJECT/LESSON — mọi từ chối:
   → DAG ghi rejected + lý do (structured)
   → Brain memory: org.brain.<client>.lessons — pattern học được
   → Heartbeat + INV soi — không lesson nào mất

⑤ MR → Quality gate → Warden (khi có) → Draft PR
⑥ CHECKPOINT cuối → B duyệt merge
⑦ CLOSE — audit log + telemetry + memory learning kết thúc
```

## 5. Ticket Spec Template — chuẩn hợp đồng (mọi ticket phải theo)

```markdown
# Ticket: <tên>
- **Spec nguồn**: <path trong repo> (bắt buộc — không spec-inline-only)
- **Plan nguồn**: <path> (nếu epic)
- **Scope**: <files/steps>
- **Verify**: <tests + evidence bắt buộc>
- **Branch/MR target**: <theo mr_target_branch>
- **Checkpoint flags**: <phase nào cần B duyệt>
- **Completion plan**: <bước còn lại + SLA + điều kiện đóng>
- **Consistency check**: <chứng minh không tạo nguồn sự thật thứ hai>
- **Watchdog**: <automation id giám sát>
```

Thiếu bất kỳ mục nào → ticket không hợp lệ, executor ASK lại (không tự điền).

## 6. Vai trò trong quy trình mới

| Ai | Làm | Không làm |
|---|---|---|
| **B** | Duyệt checkpoint qua portal; chốt policy; chọn ticket | Không gõ room, không code, không chọn cách kỹ thuật |
| **Brain/Bot coordinator** | Viết contract từ spec; dispatch; watchdog; review ủy quyền; tổng hợp metrics; ghi memory learning | Không code thay worker; không tự quyết checkpoint; không giữ state riêng |
| **Worker** | Code/test theo contract; [PLAN]/[DONE]/[ASK] đúng protocol | Không đụng RAI; không tự merge ngoài policy; không bỏ checkpoint |
| **Warden** | Review độc lập mọi MR tự-merge | Không code |
| **Auditor** | Audit decided_by + telemetry + PolicyProposer | Không code |

## 7. Những gì cần XÂY (gap implementation)

| # | Mảnh | Repo | Ước lượng | Ghi chú |
|---|---|---|---|---|
| G1 | Epic ticket auto-register từ spec commit | agentos (harness intake mở rộng: đọc docs/specs/ khi PR merged) | ~1-2 ngày | Đóng vòng "spec = DAG" |
| G2 | Checkpoint rejection → Brain lessons record | wakii (Brain memory writer) | ~0.5 ngày | Mảnh 3 — memory learning |
| G3 | Contract template validator | wakii (kit) | ~0.5 ngày | Ticket thiếu mục → từ chối intake |
| G4 | Room mirror DAG state (render cards từ DAG) | portal FE | ~1-2 ngày | Epic A — đang queue |
| G5 | Night-mode pack/unpack | agentos harness | ~1 ngày | Đã chốt nguyên tắc |
| G6 | Dead-man → SIEM FPT | agentos | ~0.5 ngày | Tầng 3 anti-stall |
| G7 | Telemetry T4 (token/cost/duration) | agentos | ~1 ngày | Feeds FinOps dashboard |

## 8. Migration — từ quy trình hiện tại

- Bước 1: chuẩn hóa template (mục 5) — áp dụng ticket mới ngay, không cần code (contract-first đã làm)
- Bước 2: G3 validator — intake từ chối ticket thiếu mục
- Bước 3: G2 memory learning — với Brain instance
- Bước 4: G1 auto-register — đóng vòng hoàn toàn
- Những quy trình đang dở (D1, staffing, CK1): chạy tiếp theo hợp đồng cũ, KHÔNG retrofit

## 9. Mở — chưa quyết

1. **Rất nhỏ (quickfix bot nội bộ)**: có cần qua DAG không? Đề xuất: có, nhưng flag nhẹ (1-phase DAG) — consistency không ngoại lệ
2. **Brain instance chạy khi nào**: sau D1 hay song song W3?
3. **Spec doc ngôn ngữ**: Việt/Anh hay song ngữ?
4. **Checkpoint rejection có cần B ghi lý do bắt buộc không** (để memory học có dữ liệu)?

## 10. Bổ sung (B yêu cầu 26/12) — Bot Inventory & Capacity Check bắt buộc

Mọi brainstorming + writing-plans PHẢI mở đầu bằng bước **"Bot Inventory & Capacity Check"** — nhìn vào những con bot hiện có trước khi đề xuất bất kỳ việc mới:

**Inventario 2 nhóm bot:**
1. **Bot System (core — vai tổ chức)**: Ops/Brain (điều hành), Warden (review độc lập), Auditor (audit + telemetry) — kiểm tra: vai nào đã có instance chạy, vai nào còn là khung chưa dựng
2. **Bot Project (executor per repo)**: Wakii (repo wakii), AgentOS (repo agentos), project bot khác — kiểm tra: lane còn trống không, đang gánh gì, serialize queue dài bao nhiêu

**Quy tắc route theo inventory:**
- Việc mới route vào bot project sở hữu repo TRƯỚC, chỉ spawn bot mới khi: repo/project mới (chưa có bot), hoặc tải vượt lane hiện tại
- Việc điều hành/cảnh báo mới → bot System (Brain/Ops) — không tạo bot project làm Ops
- Kết quả inventory ghi vào plan doc (mục "Bot assignment") — mọi ticket spec phải ghi executor bot cụ thể

**Enforcement**: writing-plans skill bắt buộc có mục "Bot assignment" — thiếu = plan chưa xong. Brain memory `org.brain.<client>.bots.inventory` cập nhật mỗi lần fleet thay đổi (thêm/bớt bot, đổi vai).

## 11. Mảnh thiếu (B chỉ ra 26/12) — Follow plan = tương thích AgentOS tự động

**Nguyên tắc**: làm đúng theo plan (contract verbatim + spec chuẩn) thì output **TỰ ĐỘNG tương thích AgentOS** — không cần bước "kiểm tra tương thích" riêng sau. Muốn vậy, plan/spec phải nhúng sẵn các ràng buộc của AgentOS.

**"AgentOS Compatibility Check" — mục BẮT BUỘC trong mọi spec/plan/ticket (cùng Consistency check + Bot assignment):**

| # | Ràng buộc phải có trong spec | Đảm bảo gì |
|---|---|---|
| 1 | Format intake chuẩn harness (fields portal cần: title/spec/branch/mr_target/checkpoint flags) | Ticket vào DAG không bị từ chối intake |
| 2 | Phases map DAG template + checkpoint flags theo ticket-type | Auto-advance + checkpoint đúng |
| 3 | Artifacts commit canonical repo (docs/specs, docs/plans) | Spec/plan là DAG artifact, không mất trong mailbox |
| 4 | Mutation chỉ qua bin/RPC fence | Không bypass hệ bảo vệ |
| 5 | Composite identity đủ tầng (client/project/bot/room) | Không NDA leak |
| 6 | RAI scope chỉ shape/build (nếu dùng) | Không double-source |
| 7 | mr_target_branch đúng per repo | MR không vào nhánh sai |
| 8 | decided_by người thật mọi checkpoint | Audit hợp lệ |

**Enforcement**: G3 validator (contract template check) mở rộng — intake từ chối ticket thiếu mục AgentOS Compatibility. Conformance suite thêm assert: mọi spec committed phải có đủ 8 ràng buộc.

**Hệ quả**: "follow the plan" ≠ chỉ làm đúng việc — mà là làm đúng việc **đúng hình thức hệ thống đòi**. Đây là lý do contract verbatim quan trọng: hợp đồng không chỉ nói LÀM GÌ mà nói LÀM SAO ĐÚNG HÌNH THỨC.

## 12 (bổ sung 26/12) — Room dùng memory bot chủ

Worker panes trong room đọc knowledge/patterns/lessons từ memory bot sở hữu qua delegation — không bắt đầu trắng. Ghi/vấn quyết thuộc bot. Memory bot A không lộ room bot B; memory NDA chỉ room cùng tenant. Ghi vào Working Methodology nguyên tắc 8 chi tiết.
