/**
 * Nhãn, khoá query và giới hạn của **công tắc tạm dừng chatbot KB** phía Portal
 * (spec kb-doc-faq-lifecycle v2 R-41, R-40, D-18; T-22). Tách khỏi `kbLabels.ts`
 * (rules.md §6.2 budget); nhãn lượt tạm dừng trong chat ở `kbLabels.verdictLabel`.
 *
 * Không có luật nghiệp vụ nào ở đây: trạng thái, quyền, `row_version` đều do server quyết
 * (`routes_kb_chat_switch.py`); FE chỉ báo sớm giới hạn độ dài (cùng số của server) và
 * đọc lỗi có mã.
 */
import type { KbChatSwitchLogAction, KbChatSwitchStateValue } from "@/lib/kbChatSwitchTypes";

/** Khoá TanStack Query — mọi màn dùng chung để một lần ghi làm tươi cả dải đỏ lẫn chat. */
export const CHAT_SWITCH_KEYS = {
  state: ["kb", "chat-switch"] as const,
  log: ["kb", "chat-switch", "log"] as const,
  notice: ["kb", "chat-switch", "notice"] as const,
};

/** Giới hạn của server (`kb_chat_switch.py`: lý do / ghi chú ≤ 500, thông báo ≤ 2000, đầu mối ≤ 500). */
export const CHAT_SWITCH_REASON_MAX = 500;
export const CHAT_SWITCH_MESSAGE_MAX = 2000;
export const CHAT_SWITCH_CONTACT_MAX = 500;

export const CHAT_SWITCH_STATE_LABEL: Record<KbChatSwitchStateValue, { text: string; cls: string }> = {
  on: { text: "● Đang hoạt động", cls: "bg-status-ok-bg text-status-ok" },
  off: { text: "⏻ Đang tắt", cls: "bg-status-err-bg text-status-err" },
};

export const CHAT_SWITCH_LOG_ACTION_LABEL: Record<KbChatSwitchLogAction, { text: string; cls: string }> = {
  off: { text: "Tắt", cls: "bg-status-err-bg text-status-err" },
  on: { text: "Bật lại", cls: "bg-status-ok-bg text-status-ok" },
  message: { text: "Sửa thông báo", cls: "bg-status-info-bg text-status-info" },
};

/** Chữ trên màn (theo mockup `mockup-kb-quan-tri_v2.html`, mục Cấu hình → Kill switch). */
export const CHAT_SWITCH_COPY = {
  subTab: "⏻ Kill switch",
  bannerTitle: "⏻ Chatbot đang TẮT — nhân viên chỉ nhận thông báo tạm dừng.",
  bannerOpenAdmin: "Mở Kill switch để bật lại",
  bannerOpenOther: "Xem chi tiết",
  /** Đơn vị chưa có dòng công tắc: server coi là tắt (fail-closed, D-18). */
  notSeeded: "Chưa có công tắc cho đơn vị — chatbot tạm dừng cho tới khi Quản trị bật.",
  onHint:
    "Tắt = dừng toàn bộ phần trả lời của chatbot (FAQ và tìm trong văn bản) cho mọi nhân viên. " +
    "Tải văn bản, duyệt FAQ, duyệt OCR vẫn làm bình thường. Bật lại thủ công, không hẹn giờ.",
  turnOff: "⏻ Tắt chatbot ngay",
  turnOn: "▶ Bật lại chatbot",
  offTitle: "Tắt chatbot",
  onTitle: "Bật lại chatbot",
  offWarning: "Toàn bộ nhân viên sẽ ngừng nhận câu trả lời (cả FAQ và tìm trong văn bản) ngay lập tức. Họ chỉ thấy thông báo:",
  offAck: "Tôi hiểu chatbot sẽ dừng trả lời cho mọi nhân viên cho tới khi được bật lại thủ công.",
  offNeedReason: "Nhập lý do tắt.",
  offNeedAck: "Tick xác nhận trước khi tắt.",
  onBody: "Chatbot sẽ trả lời lại bình thường ngay sau khi bật.",
  offDone: "Đã tắt chatbot. Nhân viên đang nhận thông báo tạm dừng.",
  onDone: "Đã bật lại chatbot.",
  messageTitle: "Thông báo nhân viên nhận được khi chatbot tắt",
  messageRequired: "Nội dung thông báo không được để trống.",
  messageSaved: "Đã lưu thông báo.",
  logTitle: "Nhật ký bật / tắt",
  contactLabel: "Liên hệ:",
} as const;
