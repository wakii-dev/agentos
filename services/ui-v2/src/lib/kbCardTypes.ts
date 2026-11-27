/**
 * Thẻ chat của Cổng ý định (spec tax-reconciliation-onboarding R-1) — tập con của
 * union `chat_card` mà Tím Portal vẽ. Tách khỏi `kbTypes.ts` (rules §6.2); `kbTypes`
 * re-export toàn bộ nên nơi gọi không đổi import.
 */

// ── Thẻ chat của Cổng ý định (tập con của union `chat_card` mà Tím Portal vẽ) ──
// Hợp đồng nguồn: `services/runtime/ai/chat_card_schema.py`. Thẻ lạ ⇒ bỏ qua
// (union đóng — client gặp `card` chưa biết thì vẫn hiện chữ, không vỡ lượt).

import type { RunSummaryResultTable } from "@/lib/teachRunResultApi";

export interface KbConfirmRow {
  label: string;
  value: string;
}

export interface KbConfirmCard {
  card: "confirm";
  turn_id: string;
  plan_hash: string;
  title: string;
  effects: "read" | "write" | "irreversible_external";
  delegation_level: string;
  rows: KbConfirmRow[];
  confirm_label: string;
  cancel_label: string;
  /** #2521: thẻ của lượt chat dán ticket (quy trình tiếp nhận) — client tự xác nhận một lần, không vẽ thẻ. */
  auto_confirm?: boolean;
  /**
   * Nút "Sửa": các ô nhập của quy trình điền sẵn giá trị của kế hoạch đang chờ (cùng thẻ
   * `form` — gửi đi qua `onSubmitForm`, server lập kế hoạch lại và trả thẻ xác nhận MỚI).
   * Vắng ⇒ thẻ không có nút Sửa. Chỉ để hiển thị; xác nhận không tin giá trị phía client.
   */
  edit_form?: KbFormCard;
}

export type KbRunPhase =
  | "pending" | "running" | "awaiting_approval" | "awaiting_login"
  | "degraded" | "succeeded" | "partially_failed" | "failed" | "cancelled";

export interface KbRunStatusCard {
  card: "run_status";
  run_id: string;
  workflow_id: string;
  phase: KbRunPhase;
  step_index: number;
  steps_total: number;
  step_id: string | null;
  status_text: string;
  degraded_reason: string | null;
  /** Vì sao `awaiting_login` đang chờ: `session` = phiên đăng nhập hết hạn; `connection`/vắng = cần đăng ký kết nối. */
  wait_kind?: "session" | "connection";
  /** #2418: người phải đăng nhập lại khi lượt chờ phiên của người khác (Monitor đứng tên tra cứu). */
  wait_for?: string;
  artifacts: string[];
}

export interface KbNextStepOption {
  /** `kind: "link"` ⇒ đường dẫn trong Portal (vd `/workflows/new/ts_…`). */
  id: string;
  label: string;
  kind: "chip" | "link";
}

export interface KbNextStepsCard {
  card: "next_steps";
  turn_id?: string | null;
  options: KbNextStepOption[];
}

export interface KbIntentOption {
  /** Nhãn ý định — gửi lại qua `intent_label` khi người dùng chọn. */
  label: string;
  title: string;
  p: number;
}

export interface KbIntentClarifyCard {
  card: "clarify";
  turn_id: string;
  reason: string;
  question: string;
  allow_free_text: boolean;
  options: KbIntentOption[];
}

export interface KbHeldCard {
  card: "held";
  reason: string;
  text: string;
}

/** Kiểu ô của thẻ form (`chat_card_schema.FIELD_TYPES`). */
export type KbFormFieldType =
  | "text" | "number" | "integer" | "date" | "datetime" | "enum" | "boolean" | "file";

/**
 * Một ô của thẻ form — khớp `chat_cards._build_field` (spec access-request-chat-self-service
 * R-1, bảng biên "Thẻ form server ↔ Portal FE"). `name/type/label/required/value/source`
 * luôn có; phần còn lại tuỳ ô. `note` = câu của server (vd lý do giá trị lần trước bị bác).
 */
export interface KbFormField {
  name: string;
  type: KbFormFieldType;
  label: string;
  required: boolean;
  value: string | number | boolean | null;
  /** `derived` = server suy ra (vd từ link đã dán), `user` = người dùng đã gõ, `default` = khai báo. */
  source: "derived" | "user" | "default";
  note?: string | null;
  min?: number | null;
  max?: number | null;
  max_length?: number | null;
  /** Lựa chọn của ô `enum`. */
  values?: string[];
  /** Gợi ý theo từng lựa chọn, song song `values` (cùng độ dài; vắng ⇒ không hint) — R-2. */
  value_hints?: (string | null)[];
  /** File mẫu đã lưu của ô tệp (spec run-input-sample-file R-5); vắng ⇒ không có nút tải. */
  sample?: KbFormFieldSample;
}

/**
 * Định danh file mẫu trên ô tệp — khớp `contracts/schemas/chat-card.schema.json` (`sample`, đóng,
 * đủ 4 khoá). Chỉ định danh, không URL: client tự xin link ở route `?role=sample` bằng token của mình.
 */
export interface KbFormFieldSample {
  workflow_id: string;
  input_name: string;
  version: number;
  filename: string;
}

/**
 * Thẻ form trong chat (R-1/R-2): chỉ các ô còn thiếu. `form_id` = nhãn ý định
 * (`workflow:<id>`); gửi lại qua `KbChatRequest.form`. Trên Portal `advanced` luôn rỗng
 * (server gọi với `only=`), nhưng vẫn khai để khớp hợp đồng chung với Cowork.
 */
export interface KbFormCard {
  card: "form";
  form_id: string;
  turn_id: string;
  plan_hash: string;
  title: string;
  submit_label: string;
  fields: KbFormField[];
  advanced: KbFormField[];
}

/**
 * Phiếu duyệt của lượt chạy đang chờ (`chat_card_schema` CARD_APPROVAL) — chỉ có trong
 * thẻ của tin về lượt chạy khi lượt chạy dừng chờ người duyệt (R-8/R-12).
 */
export interface KbApprovalCard {
  card: "approval";
  approval_id: string;
  run_id: string;
  state: "pending" | "approved" | "rejected";
  approver_role: string;
  approver_display: string;
  manager_source: "keycloak" | "hrm" | "user_override";
  requested_at: string;
  decided_by: string | null;
  decided_at: string | null;
  comment: string | null;
  /**
   * Người ĐANG XEM quyết định được không, ngay lúc đọc (spec chat-inline-approval R-2). Server
   * phủ khi trả `done` + `GET /kb/conversations/{id}`, không lưu trong transcript. Vắng ⇒ chỉ đọc.
   */
  can_decide?: boolean;
  /** Vì sao người đang xem không quyết định được: câu của server, hiện nguyên văn. */
  blocked_reason?: string | null;
}

/**
 * Thẻ kết quả lượt chạy (`chat_card_schema` CARD_RUN_RESULT) — Portal chỉ vẽ `results`
 * (spec chat-run-result-tables R-4): bảng kết quả khai ở `result_steps`, cùng shape
 * `RunSummaryResultTable`, ≤ 8 bảng × ≤ 20 dòng. Các trường khác của thẻ (số đếm, file…) Portal
 * kb-chat không vẽ; thẻ không có `results` ⇒ không vẽ gì (như trước).
 */
export interface KbRunResultCard {
  card: "run_result";
  run_id: string;
  results?: RunSummaryResultTable[];
}

export type KbChatCard =
  | KbConfirmCard | KbRunStatusCard | KbNextStepsCard | KbIntentClarifyCard | KbHeldCard
  | KbFormCard | KbApprovalCard | KbRunResultCard;

/** `KbChatRequest.form` — giá trị của một thẻ form (routes_kb_chat.KbFormBody, ≤ 32 ô). */
export interface KbChatForm {
  /** `turn_id` của thẻ đang trả lời. */
  of_turn: string;
  form_id: string;
  values: Record<string, unknown>;
}

/**
 * Body `POST /kb/chat/confirm` (routes_kb_chat_intent.KbConfirmBody). Portal luôn gửi
 * `follow: true` (access-request-chat-self-service R-8/R-12): câu trả lời là stream SSE
 * cùng từ vựng `/kb/chat` — `card` (thẻ `run_status` mỗi lần lượt chạy đổi), `done`
 * (tin về lượt chạy đã ghi vào hội thoại), `error`.
 */
export interface KbConfirmRequest {
  turn_id: string;
  plan_hash: string;
  decision: "approve" | "cancel";
  follow: boolean;
  /** Hội thoại đang mở (phải của chính người gọi, nếu không ⇒ 404); `null` ⇒ server mở mới. */
  conversation_id: string | null;
}

/**
 * Body `POST /kb/chat/recheck` (KbRecheckBody) — nút `recheck:<run_id>` "Em đăng nhập
 * rồi, kiểm lại" (R-8): chạy lại đúng yêu cầu của lượt chạy cũ, trả cùng stream như confirm.
 */
export interface KbRecheckRequest {
  chip_id: string;
  conversation_id?: string | null;
}

/**
 * `kb_message.next_step` của tin về lượt chạy (`kb_run_message.envelope`, R-12): thẻ mà
 * lượt đang chạy đã hiện (thẻ `run_status` cuối, phiếu duyệt, chip kiểm lại). `null` với
 * mọi câu trả lời KB.
 */
export interface KbRunNextStep {
  /** Lượt hiệu lực: lượt cuối của chuỗi chuyển giao (spec chat-inline-approval R-1). */
  run_id: string;
  /** `run_recap` = tin tóm tắt tự động sau tin kết quả (spec kb-chat-run-recap R-5), `cards: []`. */
  kind: "run_follow" | "run_result" | "run_recap";
  phase: KbRunPhase;
  cards: KbChatCard[];
  /** Mọi lượt tin này nói thay khi có chuyển giao; vắng ⇒ chỉ một lượt `run_id`. */
  chain_run_ids?: string[];
  /** Chỉ trên tin `run_result`: server sẽ gửi thêm tin `run_recap` (R-7); vắng ⇒ không chờ. */
  recap_expected?: boolean;
}
