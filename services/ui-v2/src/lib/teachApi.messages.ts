/**
 * Chữ của `lib/teachApi.ts` — message descriptor, dịch lúc gọi qua `t()` (spec ui-i18n-en
 * T-8). Tách file riêng vì `teachApi.ts` đã chạm ngân sách 500 dòng.
 */
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  chatFailed: { id: "teach.teach-api.chat-failed", defaultMessage: "Cuộc trò chuyện bị gián đoạn — vui lòng thử lại.", description: "Lỗi lượt hội thoại Dạy việc khi server không gửi câu riêng" },
});

/** Câu chung khi một lượt hội thoại Dạy việc lỗi (đọc lúc gọi — theo ngôn ngữ đang chọn). */
export function chatFailedMessage(): string {
  return t(MSG.chatFailed);
}
