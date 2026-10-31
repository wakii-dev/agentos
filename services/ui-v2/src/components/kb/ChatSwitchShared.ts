/**
 * Phần dùng chung của công tắc tạm dừng chatbot (spec kb-doc-faq-lifecycle v2 R-41, D-18):
 * đọc lỗi ghi có mã và làm tươi mọi màn đọc công tắc sau một lần ghi.
 */
import { useCallback } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { configErrorMessage } from "@/components/kb/LifecycleConfigShared";
import { faqErrorCode, staleVersionOf } from "@/lib/kbFaqApi";
import type { KbChatSwitchState } from "@/lib/kbChatSwitchTypes";
import { CHAT_SWITCH_KEYS } from "@/lib/kbChatSwitchLabels";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  stale: { id: "kb.chat-switch-shared.stale", defaultMessage: "Công tắc vừa được người khác thay đổi — đã tải lại trạng thái mới.", description: "Lỗi xung đột" },
  transition: { id: "kb.chat-switch-shared.transition", defaultMessage: "Trạng thái công tắc đã đổi — đã tải lại.", description: "Lỗi trạng thái" },
});

/**
 * Lỗi một thao tác ghi. `conflict` = 409 `STALE_VERSION` (người khác vừa đổi công tắc) hoặc
 * `INVALID_TRANSITION` (đã tắt / đã bật rồi): nơi gọi tải lại trạng thái. Câu chữ ưu tiên
 * `message_vi` của server, rồi bảng mã chung (`ERROR_CODE_MESSAGES`).
 */
export function chatSwitchWriteError(err: unknown, fallback: string): { message: string; conflict: boolean } {
  const stale = staleVersionOf(err);
  if (stale) {
    return {
      message: stale.message_vi || t(MSG.stale),
      conflict: true,
    };
  }
  if (faqErrorCode(err) === "INVALID_TRANSITION") {
    return { message: configErrorMessage(err, t(MSG.transition)), conflict: true };
  }
  return { message: configErrorMessage(err, fallback), conflict: false };
}

/**
 * Sau một lần ghi: đặt trạng thái server trả về (dải đỏ đổi ngay, không chờ nạp lại), rồi
 * làm tươi nhật ký và thông báo của màn chat. `next` vắng ⇒ chỉ nạp lại (409).
 */
export function useChatSwitchRefresh(): (next?: KbChatSwitchState) => void {
  const qc = useQueryClient();
  return useCallback((next?: KbChatSwitchState) => {
    if (next) qc.setQueryData(CHAT_SWITCH_KEYS.state, next);
    else void qc.invalidateQueries({ queryKey: CHAT_SWITCH_KEYS.state, exact: true });
    void qc.invalidateQueries({ queryKey: CHAT_SWITCH_KEYS.log });
    void qc.invalidateQueries({ queryKey: CHAT_SWITCH_KEYS.notice });
  }, [qc]);
}
