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
import { kbLabel, translatedTable } from "@/lib/kbI18n";
import { defineMessages } from "@/lib/i18n";

const MSG = defineMessages({
  stateOn: { id: "kb.chat-switch-labels.state-on", defaultMessage: "● Đang hoạt động", description: "Trạng thái công tắc: bật" },
  stateOff: { id: "kb.chat-switch-labels.state-off", defaultMessage: "⏻ Đang tắt", description: "Trạng thái công tắc: tắt" },
  logOff: { id: "kb.chat-switch-labels.log-off", defaultMessage: "Tắt", description: "Nhật ký: tắt" },
  logOn: { id: "kb.chat-switch-labels.log-on", defaultMessage: "Bật lại", description: "Nhật ký: bật lại" },
  logMessage: { id: "kb.chat-switch-labels.log-message", defaultMessage: "Sửa thông báo", description: "Nhật ký: sửa thông báo" },
  copySubTab: { id: "kb.chat-switch-labels.copy-sub-tab", defaultMessage: "⏻ Kill switch", description: "Chữ màn Kill switch `subTab`" },
  copyBannerTitle: { id: "kb.chat-switch-labels.copy-banner-title", defaultMessage: "⏻ Chatbot đang TẮT — nhân viên chỉ nhận thông báo tạm dừng.", description: "Chữ màn Kill switch `bannerTitle`" },
  copyBannerOpenAdmin: { id: "kb.chat-switch-labels.copy-banner-open-admin", defaultMessage: "Mở Kill switch để bật lại", description: "Chữ màn Kill switch `bannerOpenAdmin`" },
  copyBannerOpenOther: { id: "kb.chat-switch-labels.copy-banner-open-other", defaultMessage: "Xem chi tiết", description: "Chữ màn Kill switch `bannerOpenOther`" },
  copyNotSeeded: { id: "kb.chat-switch-labels.copy-not-seeded", defaultMessage: "Pháp nhân chưa có công tắc chatbot — chatbot tạm dừng cho tới khi Quản trị bật.", description: "Chữ màn Kill switch `notSeeded`" },
  copyOnHint: { id: "kb.chat-switch-labels.copy-on-hint", defaultMessage: "Tắt = dừng toàn bộ phần trả lời của chatbot (FAQ và tìm trong văn bản) cho mọi nhân viên. Tải văn bản, duyệt FAQ, duyệt OCR vẫn làm bình thường. Bật lại thủ công, không hẹn giờ.", description: "Chữ màn Kill switch `onHint`" },
  copyTurnOff: { id: "kb.chat-switch-labels.copy-turn-off", defaultMessage: "⏻ Tắt chatbot ngay", description: "Chữ màn Kill switch `turnOff`" },
  copyTurnOn: { id: "kb.chat-switch-labels.copy-turn-on", defaultMessage: "▶ Bật lại chatbot", description: "Chữ màn Kill switch `turnOn`" },
  copyOffTitle: { id: "kb.chat-switch-labels.copy-off-title", defaultMessage: "Tắt chatbot", description: "Chữ màn Kill switch `offTitle`" },
  copyOnTitle: { id: "kb.chat-switch-labels.copy-on-title", defaultMessage: "Bật lại chatbot", description: "Chữ màn Kill switch `onTitle`" },
  copyOffWarning: { id: "kb.chat-switch-labels.copy-off-warning", defaultMessage: "Toàn bộ nhân viên sẽ ngừng nhận câu trả lời (cả FAQ và tìm trong văn bản) ngay lập tức. Họ chỉ thấy thông báo:", description: "Chữ màn Kill switch `offWarning`" },
  copyOffAck: { id: "kb.chat-switch-labels.copy-off-ack", defaultMessage: "Tôi hiểu chatbot sẽ dừng trả lời cho mọi nhân viên cho tới khi được bật lại thủ công.", description: "Chữ màn Kill switch `offAck`" },
  copyOffNeedReason: { id: "kb.chat-switch-labels.copy-off-need-reason", defaultMessage: "Nhập lý do tắt.", description: "Chữ màn Kill switch `offNeedReason`" },
  copyOffNeedAck: { id: "kb.chat-switch-labels.copy-off-need-ack", defaultMessage: "Tick xác nhận trước khi tắt.", description: "Chữ màn Kill switch `offNeedAck`" },
  copyOnBody: { id: "kb.chat-switch-labels.copy-on-body", defaultMessage: "Chatbot sẽ trả lời lại bình thường ngay sau khi bật.", description: "Chữ màn Kill switch `onBody`" },
  copyOffDone: { id: "kb.chat-switch-labels.copy-off-done", defaultMessage: "Đã tắt chatbot. Nhân viên đang nhận thông báo tạm dừng.", description: "Chữ màn Kill switch `offDone`" },
  copyOnDone: { id: "kb.chat-switch-labels.copy-on-done", defaultMessage: "Đã bật lại chatbot.", description: "Chữ màn Kill switch `onDone`" },
  copyMessageTitle: { id: "kb.chat-switch-labels.copy-message-title", defaultMessage: "Thông báo nhân viên nhận được khi chatbot tắt", description: "Chữ màn Kill switch `messageTitle`" },
  copyMessageRequired: { id: "kb.chat-switch-labels.copy-message-required", defaultMessage: "Nội dung thông báo không được để trống.", description: "Chữ màn Kill switch `messageRequired`" },
  copyMessageSaved: { id: "kb.chat-switch-labels.copy-message-saved", defaultMessage: "Đã lưu thông báo.", description: "Chữ màn Kill switch `messageSaved`" },
  copyLogTitle: { id: "kb.chat-switch-labels.copy-log-title", defaultMessage: "Nhật ký bật / tắt", description: "Chữ màn Kill switch `logTitle`" },
  copyContactLabel: { id: "kb.chat-switch-labels.copy-contact-label", defaultMessage: "Liên hệ:", description: "Chữ màn Kill switch `contactLabel`" },
});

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
  on: kbLabel(MSG.stateOn, "bg-status-ok-bg text-status-ok"),
  off: kbLabel(MSG.stateOff, "bg-status-err-bg text-status-err"),
};

export const CHAT_SWITCH_LOG_ACTION_LABEL: Record<KbChatSwitchLogAction, { text: string; cls: string }> = {
  off: kbLabel(MSG.logOff, "bg-status-err-bg text-status-err"),
  on: kbLabel(MSG.logOn, "bg-status-ok-bg text-status-ok"),
  message: kbLabel(MSG.logMessage, "bg-status-info-bg text-status-info"),
};

/** Chữ trên màn (theo mockup `mockup-kb-quan-tri_v2.html`, mục Cấu hình → Kill switch) — dịch lúc đọc. */
export const CHAT_SWITCH_COPY = translatedTable({
  subTab: MSG.copySubTab,
  bannerTitle: MSG.copyBannerTitle,
  bannerOpenAdmin: MSG.copyBannerOpenAdmin,
  bannerOpenOther: MSG.copyBannerOpenOther,
  notSeeded: MSG.copyNotSeeded,
  onHint: MSG.copyOnHint,
  turnOff: MSG.copyTurnOff,
  turnOn: MSG.copyTurnOn,
  offTitle: MSG.copyOffTitle,
  onTitle: MSG.copyOnTitle,
  offWarning: MSG.copyOffWarning,
  offAck: MSG.copyOffAck,
  offNeedReason: MSG.copyOffNeedReason,
  offNeedAck: MSG.copyOffNeedAck,
  onBody: MSG.copyOnBody,
  offDone: MSG.copyOffDone,
  onDone: MSG.copyOnDone,
  messageTitle: MSG.copyMessageTitle,
  messageRequired: MSG.copyMessageRequired,
  messageSaved: MSG.copyMessageSaved,
  logTitle: MSG.copyLogTitle,
  contactLabel: MSG.copyContactLabel,
});
