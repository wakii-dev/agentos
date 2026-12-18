/** Lời báo lỗi của stream hỏi đáp / theo dõi lượt chạy (`useKbChat`). */
import { ApiError } from "@/lib/http";
import { formatApiError } from "@/lib/teachErrors";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  streamBroken: { id: "kb.use-kb-chat.stream-broken", defaultMessage: "Phiên trả lời bị gián đoạn — vui lòng thử lại.", description: "Lỗi luồng trả lời bị đứt" },
  retryAfter: { id: "kb.use-kb-chat.retry-after", defaultMessage: "{message} (thử lại sau {s}s)", description: "Lỗi kèm thời gian chờ; {message} = câu server, {s} = số giây" },
  tooFast: { id: "kb.use-kb-chat.too-fast", defaultMessage: "Bạn gửi hơi nhanh — vui lòng chờ một chút rồi thử lại.", description: "Lỗi gửi quá nhanh" },
});

export const streamBroken = (): string => t(MSG.streamBroken);

/**
 * Lời báo lỗi stream thân thiện. Quota (R-8) trả HTTP 429 với thân JSON
 * `{detail:{message_vi, retry_after}}` — hiện câu tiếng Việt đó (kèm "thử lại sau Ns")
 * thay vì chuỗi thô "429 Too Many Requests". Mọi lỗi khác qua bộ định dạng chung
 * `formatApiError` — KHÔNG render thông điệp lỗi thô (vd "500 Server Error", TD-0414).
 */
export function friendlyStreamError(err: unknown): string {
  if (err instanceof ApiError && err.status === 429) {
    try {
      const detail = (JSON.parse(err.body) as {
        detail?: { message_vi?: string; retry_after?: number };
      }).detail;
      if (detail?.message_vi) {
        return detail.retry_after
          ? t(MSG.retryAfter, { message: detail.message_vi, s: detail.retry_after })
          : detail.message_vi;
      }
    } catch {
      // Thân không phải JSON → rơi xuống câu chung bên dưới.
    }
    return t(MSG.tooFast);
  }
  return formatApiError(err, streamBroken());
}
