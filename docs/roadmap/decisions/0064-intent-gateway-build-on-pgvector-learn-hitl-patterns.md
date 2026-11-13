# ADR-0064 — Cổng ý định: BUILD router kNN trên pgvector + JobPlan typed + policy gate deny→ask→allow; ADOPT mẫu approval Temporal; LEARN Goose / OpenAI Agents SDK / Google ADK / UiPath / n8n / Claude Code; không ADOPT thư viện router

**Status:** Proposed — chờ B duyệt cùng `approve spec v3-digital-workforce`
**Date:** 2026-10-14 (vòng 3)
**Decider:** KhoiPD (B — Builder, CTO)
**Author (M):** agent (Claude Code) · nghiên cứu bởi sub-agent (verified docs/releases 2026-10-14)
**Approver (A):** **KhoiPD (CTO)** — ⬜ chờ ký **Responsible AI Checklist** (`docs/governance/responsible-ai-checklist.md`) trước merge; miễn RAI phải ghi trong một ADR riêng (rules §11).
**BMAD Delegation Level:** **L3** (cổng này quyết việc gì được chạy/ghi thay người dùng)
**Affected pillars / streams:** Pillar 04 (`services/runtime/ai/intent/`, `kb_answer_router.py`, `chat_agent.py`, `workflow.py` approval) · Pillar 06 (policy gate, HITL `human_tasks`)
**Related plan(s):** spec R-14, T-15 · kiến trúc §7 (D7), §9–§10 · ADR-0048 (cascade), 0049/0063 (decision tier), 0053 (5 bước), 0058
**Reuse strategy:** **BUILD** router (~200 LOC trên pgvector đã có) · **ADOPT** mẫu approval Temporal (signal + `request_id` + `wait_condition(timeout)` + thang escalate) · **EXTRACT concept** semantic-router (Route = utterances + ngưỡng fit từ golden) · **LEARN** Goose (3 lớp quyền + fail-closed khi policy hỏng), OpenAI Agents SDK (`interruptions[]` + approve/reject sticky + guardrail trước duyệt), Google ADK (`request_confirmation{hint,payload-schema}` + `before_tool_callback` chain + `escalate`), UiPath Action Center (task object có catalog/priority/assignment-policy-as-data), n8n (resume URL per execution + Limit Wait Time), Claude Code (deny→ask→allow first-match; classifier không vượt deny) · **AVOID** copy code n8n (Sustainable Use License, không OSI), ADOPT semantic-router (CVE-2026-42208 supply-chain, dependency thừa).

---

## Context

Hôm nay `kb_answer_router.py` chỉ có 5 nhãn KB, chat không kích hoạt được quy trình/kỹ năng, decision tier chưa nối, độ chính xác ý định không có bake-off riêng (xem kiến trúc §7 "Hiện trạng"). Spec R-14 yêu cầu một cổng dùng chung cho web, RAI Cowork, FPT Chat, A2A. Câu hỏi: dùng thư viện router có sẵn hay tự xây, và học mẫu HITL/policy của ai.

Đã kiểm 2026-10-14: semantic-router (MIT, 0.1.16) có khái niệm đúng nhưng kéo encoder/index riêng và vừa bị yank 0.1.7–0.1.14 vì pin `litellm` rò credential (CVE-2026-42208); vllm-project/semantic-router là tầng chọn model, sai độ cao; RouteLLM dormant. Pattern HITL/policy tốt nhất: Temporal approval (docs chính thức, chính stack của ta), OpenAI Agents SDK 0.23.1, Google ADK 2.12.0, Goose 1.54.0, UiPath Action Center (RN 9/2026), n8n 2.43.5 (license SUL — chỉ học), Claude Code permissions.

## Decision

1. **Router T0 BUILD trên pgvector**: bảng `intent_example(tenant_id, owner_sub, label, text, embedding)`; nhãn mở (`kb:*`, `workflow:<id>`, `skill:<archetype>`, `action:<tool>`, `teach`, `brain`); ví dụ sinh từ tên/mô tả quy trình, kỹ năng, descriptor tool, FAQ đã publish và **câu user đã xác nhận**; **lọc RBAC trước similarity**; top-k + ngưỡng per-intent + margin top-1/top-2 ⇒ `route | clarify | fallback`; ngưỡng **fit từ golden** (ý tưởng semantic-router), lưu Settings.
2. **T1** = decision tier theo ADR-0063 (Choice top-k, Noul "hỏi/làm", Score đủ tham số). Mơ hồ ⇒ **clarify có lựa chọn**, không đoán.
3. **JobPlan typed** biên dịch xác định: target tồn tại, RBAC, schema tham số (forced tool-call điền, code validate — ADR-0053 b2–b3), ngày/giờ/số tính bằng code, `missing[]` ⇒ elicitation.
4. **Policy gate** thứ tự **deny → ask → allow, first-match, không theo độ đặc hiệu; classifier/model không bao giờ vượt deny** (Claude Code); 3 lớp quyết "đọc hay ghi": policy tường minh (policy_dsl/delegation L) → annotation tool (`readOnlyHint`, `risk_level`) → classifier (chỉ khi hai lớp trên không quyết) (Goose); **policy store hỏng ⇒ fail-closed** (Goose v1.27).
5. **HITL = Temporal approval pattern (ADOPT)**: bước duyệt là `@workflow.signal` chỉ nhận khi `decision.request_id == pending_request_id`; `wait_condition(timeout)`; thang: hết hạn → escalate quản lý (ADR-0058: người thật) → auto-reject; signal mang `{approver, decision, comment, ts, level}` làm audit; dùng Update + validator khi UI cần xác nhận đồng bộ; idempotency key cho signal lặp.
6. **Yêu cầu duyệt là dữ liệu có cấu trúc** (ADK `request_confirmation{hint, payload-schema}`; OpenAI `ToolApprovalItem`): một inbox duyệt duy nhất (`human_tasks`) cho mọi bề mặt (Portal, overlay Cowork, chip chat, FPT Chat); duyệt lồng nhau (A2A, sub-run) **nổi lên inbox cha**; quyết định sticky theo định danh tool trong phạm vi run; **guardrail chạy trước khi người thấy yêu cầu duyệt** (không làm phiền người với thứ policy sẽ chặn).
7. **Task duyệt theo mẫu UiPath Action Center**: catalog (loại việc), trạng thái `Unassigned → Pending → Completed` (không đảo), priority, **chính sách phân công là dữ liệu** (theo quản lý của agent, round-robin, theo tải), reminder/SLA; kênh gửi-và-chờ **trừu tượng hoá kênh** (n8n): cùng một request_id dù trả lời qua Portal, Cowork hay FPT Chat; hai tầng "đậu" (ngắn: Redis, dài: PG) như n8n.
8. **Đo**: golden ý định per-tenant, strict accuracy + confusion matrix + ECE; runner exit≠0 dưới ngưỡng; mọi câu đã xác nhận quay về `intent_example` (học bằng dữ liệu, không prompt — §0).

## Cập nhật quyết định (B, 2026-10-14 — vòng 3)

### 9. Bốn chế độ làm việc (kiểu Claude) — user chọn, nhưng CHỈ dưới trần policy của admin

| Chế độ | L0–L1 | L2 (ghi **đảo ngược được**) | L3+ (**không** đảo ngược) |
|---|---|---|---|
| **Hỏi trước** | hỏi | hỏi | hỏi |
| **Lập kế hoạch** | chạy | trình kế hoạch, chờ OK | trình kế hoạch, chờ OK |
| **Tự chạy an toàn** | chạy | chạy | hỏi |
| **Autonomous** | chạy | chạy | **hỏi** — trừ khi **admin tenant mở trần** cho bộ phận/quy trình đó ⇒ chạy, **có Undo 30 s** trước khi gửi đi |

Luật (MUST):
- Chế độ của user là **trần dưới**: `hiệu lực = min(chế độ user, trần policy admin)`. Không có chế độ nào cho user tự nâng quyền; **policy gate deny → ask → allow, first-match vẫn thắng** (Decision §4) — chế độ chỉ có thể làm **chặt hơn**, không bao giờ lỏng hơn.
- **Undo 30 s** là một **cổng giữ (hold) xác định** trước hiệu ứng ra ngoài (gửi mail, nộp tờ khai, ghi hệ thống công ty): job vào trạng thái `held` 30 s, user bấm Undo ⇒ `cancelled`, không gửi; hết 30 s ⇒ gửi. Áp dụng khi và chỉ khi admin đã mở trần cho L3+ ở Autonomous. Hiệu ứng **không thể giữ** (đã gửi, không hoàn tác được) thì không được dùng Undo thay cho duyệt.
- **Mọi L3+ ghi audit** (ai mở trần, chế độ nào, user nào, run nào, có Undo hay không, kết quả).
- Chế độ là **dữ liệu** (per tenant / bộ phận / quy trình / user), không hardcode; đọc qua policy store, policy hỏng ⇒ **fail-closed** (Decision §4).

### 10. Sửa sự thật + ràng buộc khác

- **`JobPlan.kind` KHÔNG có `agentic`** (board review §8 dòng 14): B loại Agent Loop Core (OQ-5) ⇒ mọi plan phải **biên dịch xác định** được; việc không biên dịch được ⇒ `clarify` hoặc **human task**, không có nhánh "để model tự chạy".
- **Khi T1 chưa có endpoint vLLM ⇒ `clarify-only`** (ADR-0063 vòng 3): T0 kNN + hỏi lại có lựa chọn; **không** đoán bằng ngưỡng xác suất chưa hiệu chỉnh. Ngưỡng **per-intent** chỉ được đặt **sau bake-off đầu** (fit từ golden, lưu Settings).
- **Confirm đã học là owner-scoped**: một câu user xác nhận chỉ trở thành ví dụ cho **chủ sở hữu** đó; **thăng lên tenant-wide bằng job định kỳ có re-eval** (đo lại trên golden/held-out trước khi thăng), không thăng tức thời theo một lần xác nhận.
- **Golden ý định ≥ 300 câu**: **synthetic do một sub-agent độc lập sinh** (không thấy policy/prompt/ngưỡng), B/nghiệp vụ **duyệt mẫu 30 câu**; fixture tracked, PII-clean.
- **Retention/partition** (board review §8 dòng 40): `intent_event` (và các bảng ghi nhiều khác) MUST **partition theo tháng + DETACH** theo khuôn `services/runtime/migrations/domain_period_dataset.py`, chạy cùng cron `services/runtime/memory/maintenance.py`.

## Cập nhật (B, 2026-10-25 — ADR-0094)

- **S3 (decision tier) chỉ chạy khi tenant bật `intent.decision_enabled`** (mặc định tắt) **và** tier đã triển khai. Tắt ⇒ Stage A + clarify tự quyết; đây là route mặc định (R-0).
  - Router không bao giờ gọi LLM tổng quát (ADR-0094).
- **S4 điền tham số trước khi compile.** Thứ tự: giá trị người gọi → giá trị code đọc được từ câu (`intent/slots.py`: ngày tương đối theo `tenant_timezone`, kỳ, mã theo `pattern`, enum, số, chữ trong ngoặc kép).
  - Sau đó **chỉ khi** khoá `intent.slot_model_fill` bật: IR-7 tier `light` (`intent/slot_model.py`), kiểm schema + giá trị phải có trong câu.
  - Hai cách đọc ⇒ hỏi lại, không đoán.
  - Thẻ xác nhận đánh dấu giá trị máy đọc từ câu chat.

## Consequences

### Positive
- Zero dependency mới cho router; tận dụng pgvector + e5 đã chạy cho KB; mẫu HITL là của Temporal (ta đã dùng) nên bền, audit sẵn.
- Một inbox duyệt, một thứ tự policy cho mọi bề mặt ⇒ không có đường lách guard/duyệt (test hợp đồng như `test_guard_surfaces.py`).

### Negative
- Phải xây golden ý định tiếng Việt và cơ chế fit ngưỡng; phải refactor `kb_answer_router` + chat wizard (bỏ `CHAT_TOOLS` tĩnh).
- Không có thư viện chịu trách nhiệm hộ; code router là của ta (nhưng nhỏ).

### Neutral
- `kb_answer.py` cascade giữ nguyên; chỉ được gọi qua `kind=kb_answer`.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | ADOPT aurelio semantic-router | Thêm encoder/index abstraction không cần (đã có pgvector), dependency tree vừa có CVE supply-chain. |
| A2 | Để LLM tự chọn tool/quy trình (agent loop) cho mọi câu | Trái §0 (reliability từ harness); không đo được; hành động ghi không thể để model tự quyết (ADR-0053). Agent loop là track song song (OQ-5) chỉ cho việc không biên dịch được. |
| A3 | ADOPT OpenAI Agents SDK / ADK làm runtime HITL | Trạng thái duyệt của họ không bền/không authenticated (docs tự cảnh báo); Temporal đã có durable state + signal. |
| A4 | Copy code HITL của n8n | License Sustainable Use (không OSI) cấm dùng trong sản phẩm đa tenant; chỉ học mẫu. |

## Implementation Tasks

### Backend
- `services/runtime/ai/intent/{router,plan,dispatch}.py` (mới); migration `intent_example` (+ `owner_sub`) + `intent_event` (**partition tháng**, khuôn `services/runtime/migrations/domain_period_dataset.py`); ngưỡng → `services/api/config_tunables.py` (hiện có).
- `services/runtime/workflow.py` (hiện có) — approval signal theo mẫu Temporal (`request_id`, timeout, escalate, Update+validator) + **cổng giữ Undo 30 s** cho L3+ ở chế độ Autonomous đã mở trần; `human_inbox.py` (mới) / `human_tasks` + catalog/priority/assignment policy (dữ liệu).
- `services/runtime/ai/chat_agent.py` (hiện có) — bỏ `CHAT_TOOLS` tĩnh, lấy tool từ registry qua Cổng ý định.
- **Chế độ làm việc là dữ liệu**: bảng/policy `work_mode` (per tenant/bộ phận/quy trình/user) + `hiệu lực = min(user, trần admin)`; đọc qua policy store, fail-closed.
- Contract test: mọi bề mặt hội thoại đăng ký phải đi qua Cổng ý định + guard (mở rộng `services/tests/test_guard_surfaces.py`).

### Eval
- `services/runtime/ai/eval/intent_bakeoff.py` (ADR-0063) + confusion matrix; golden VN ≥ 300 câu **synthetic do sub-agent độc lập sinh**, B duyệt mẫu 30 câu.

### Tests
- Đỏ-khi-gỡ: user chọn Autonomous mà admin không mở trần ⇒ L3+ vẫn **hỏi**; Undo trong 30 s ⇒ **0 lời gọi ra ngoài**; `JobPlan.kind = 'agentic'` ⇒ schema từ chối; policy store hỏng ⇒ fail-closed.

## References

- Báo cáo nghiên cứu lane E (2026-10-14): Temporal approval pattern docs; OpenAI Agents SDK HITL/guardrails docs (0.23.1); ADK confirmation/callbacks (2.12.0); Goose releases 1.54.0; UiPath Action Center release notes 2026; n8n Wait node docs + LICENSE.md; Claude Code permissions docs; semantic-router PyPI (yanked 0.1.7–0.1.14).
- SoT quyết định: `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` §6, §8 · Board review `docs/architecture/v3-digital-workforce-board-review.html` §8 dòng 14, 40
- ADR-0048, 0049, 0053, 0058, **0063** · spec R-14 · kiến trúc §7.
