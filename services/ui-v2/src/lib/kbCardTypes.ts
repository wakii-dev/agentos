/**
 * Thẻ chat của Cổng ý định (spec tax-reconciliation-onboarding R-1) — tập con của
 * union `chat_card` mà Tím Portal vẽ. Tách khỏi `kbTypes.ts` (rules §6.2); `kbTypes`
 * re-export toàn bộ nên nơi gọi không đổi import.
 */

// ── Thẻ chat của Cổng ý định (tập con của union `chat_card` mà Tím Portal vẽ) ──
// Hợp đồng nguồn: `services/runtime/ai/chat_card_schema.py`. Thẻ lạ ⇒ bỏ qua
// (union đóng — client gặp `card` chưa biết thì vẫn hiện chữ, không vỡ lượt).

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

export type KbChatCard =
  | KbConfirmCard | KbRunStatusCard | KbNextStepsCard | KbIntentClarifyCard | KbHeldCard;

/** Body `POST /kb/chat/confirm` (routes_kb_chat_intent.KbConfirmBody). */
export interface KbConfirmRequest {
  turn_id: string;
  plan_hash: string;
  decision: "approve" | "cancel";
}

/** `POST /kb/chat/confirm` → `data`. */
export interface KbConfirmResult {
  cancelled: boolean;
  run_id: string | null;
  workflow_id: string | null;
  run_path: string | null;
  card: KbRunStatusCard | null;
  /**
   * Câu trả lời trích kết quả hệ thống khi việc là MỘT công cụ MCP và chạy xong kịp
   * (mcp-enablement R-7) — đã qua guard đầu ra ở server. Vắng/`null` ⇒ chỉ có thẻ lượt chạy.
   */
  reply?: string | null;
}
