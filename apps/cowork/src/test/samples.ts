/** One valid instance of each chat card kind (plan §2.3) — shared test fixture. */
import type { CHAT_CARD_KINDS, ChatCard } from "../cards";

export const SAMPLES: Record<(typeof CHAT_CARD_KINDS)[number], ChatCard> = {
  thinking: { card: "thinking", text: "Đang tra quy định…" },
  citation: {
    card: "citation",
    doc_id: "kb_7f1",
    title: "Quy chế nghỉ phép 2026",
    section: "Điều 4",
    url: null,
  },
  clarify: {
    card: "clarify",
    turn_id: "turn_a91c3f",
    reason: "low_confidence",
    question: "Anh chị muốn làm việc nào ạ?",
    allow_free_text: true,
    options: [
      { label: "workflow:wf_leave_request", title: "Xin nghỉ phép", p: 0.52 },
      { label: "kb:default", title: "Hỏi đáp quy trình/quy định", p: 0.48 },
    ],
  },
  next_steps: {
    card: "next_steps",
    options: [{ id: "leave_request", label: "Xin nghỉ phép", kind: "chip" }],
  },
  form: {
    card: "form",
    form_id: "leave_request",
    turn_id: "turn_a91c3f",
    plan_hash: "sha256:7b9c",
    title: "Xin nghỉ phép",
    submit_label: "Tiếp tục",
    fields: [
      {
        name: "start_date",
        type: "date",
        label: "Ngày bắt đầu",
        required: true,
        value: "2026-10-20",
        source: "derived",
      },
      { name: "days", type: "integer", label: "Số ngày", required: true, value: 1, min: 1, max: 30 },
    ],
    advanced: [
      {
        name: "leave_type",
        type: "enum",
        label: "Loại phép",
        required: true,
        values: ["annual", "sick", "unpaid"],
        value: "annual",
      },
    ],
  },
  confirm: {
    card: "confirm",
    turn_id: "turn_a91c3f",
    plan_hash: "sha256:7b9c",
    title: "Xác nhận tạo đơn nghỉ phép",
    effects: "write",
    delegation_level: "L3",
    rows: [
      { label: "Ngày bắt đầu", value: "20/10/2026" },
      { label: "Số ngày", value: "1" },
    ],
    confirm_label: "Tạo đơn",
    cancel_label: "Thôi",
  },
  run_status: {
    card: "run_status",
    run_id: "run_1",
    workflow_id: "wf_leave_request",
    phase: "running",
    step_index: 2,
    steps_total: 4,
    step_id: "check_balance",
    status_text: "Đang kiểm số dư phép…",
    degraded_reason: null,
    artifacts: [],
  },
  approval: {
    card: "approval",
    approval_id: "appr_1",
    run_id: "run_1",
    state: "pending",
    approver_role: "finance.approver",
    approver_display: "Nguyễn Văn A",
    manager_source: "user_override",
    requested_at: "2026-10-16T10:30:00Z",
    decided_by: null,
    decided_at: null,
    comment: null,
  },
  held: {
    card: "held",
    reason: "verify_failed",
    text: "Em giữ lại câu trả lời vì chưa chứng minh được bằng tài liệu.",
  },
};

