/**
 * Công tắc tạm dừng chatbot KB (kill switch) — spec kb-doc-faq-lifecycle v2 R-40, D-18.
 *
 * Tên field giữ ĐÚNG snake_case của `services/api/routes_kb_chat_switch.py` +
 * `services/runtime/knowledge/kb_chat_switch.py` (hợp đồng `KbChatSwitch*` trong
 * `contracts/openapi/agentos-core.yaml`). Không có `tenant_id` trên dây (R-21).
 */

/** `kb_chat_switch.state` — từ vựng đóng (`_kb_vocab.CHAT_SWITCH_STATES`). */
export type KbChatSwitchStateValue = "on" | "off";

/**
 * `GET /kb/chat-switch` (kb.admin) và kết quả của mọi thao tác ghi.
 *
 * Đơn vị CHƯA có dòng công tắc đọc ra `state: "off"`, `seeded: false`,
 * `row_version: 0` (fail-closed); bấm Bật/Tắt với `row_version: 0` sẽ tạo dòng.
 */
export interface KbChatSwitchState {
  state: KbChatSwitchStateValue;
  /** Thông báo mọi kênh hiện khi chatbot tạm dừng. */
  message: string;
  /** Đầu mối liên hệ (có thể rỗng). */
  contact: string;
  /** Lý do tắt — có khi đang tắt. */
  reason: string | null;
  changed_by: string | null;
  changed_at: string | null;
  /** D-12 — gửi lại ĐÚNG số này ở mọi thao tác ghi (409 `STALE_VERSION` khi cũ). */
  row_version: number;
  seeded: boolean;
}

/** `GET /kb/chat-switch/notice` (kb.read) — chỉ thứ nhân viên được thấy, không có người/lý do. */
export interface KbChatSwitchNotice {
  state: KbChatSwitchStateValue;
  message: string;
  contact: string;
}

/** `POST /kb/chat-switch/off` — lý do bắt buộc (≤ 500), `confirm` phải là `true`. */
export interface KbChatSwitchOffInput {
  reason: string;
  confirm: boolean;
  row_version: number;
}

/** `POST /kb/chat-switch/on` — ghi chú tuỳ chọn (≤ 500). */
export interface KbChatSwitchOnInput {
  note?: string | null;
  row_version: number;
}

/** `PUT /kb/chat-switch/message` — thông báo (≤ 2000, không rỗng) + đầu mối (≤ 500). */
export interface KbChatSwitchMessageInput {
  message: string;
  contact: string;
  row_version: number;
}

/** `kb_chat_switch_log.action` (`_kb_vocab.CHAT_SWITCH_LOG_ACTIONS`). */
export type KbChatSwitchLogAction = "off" | "on" | "message";

/** Một dòng nhật ký công tắc (ai, lúc nào, vì sao). */
export interface KbChatSwitchLogEntry {
  id: number;
  action: KbChatSwitchLogAction;
  actor: string;
  created_at: string;
  /** Có ở `off`. */
  reason: string | null;
  /** Tuỳ chọn ở `on` / `message`. */
  note: string | null;
}

/** `GET /kb/chat-switch/log` — phân trang con trỏ (api-contract §3), mới nhất trước. */
export interface KbChatSwitchLogPage {
  entries: KbChatSwitchLogEntry[];
  next_cursor: string | null;
  has_more: boolean;
}
