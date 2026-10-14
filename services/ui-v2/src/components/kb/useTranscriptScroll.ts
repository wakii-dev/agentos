/**
 * Vị trí cuộn của khung transcript (TD-0343) — một ref, hai hành vi.
 *
 *  1. **Mở hội thoại ⇒ xuống ĐÁY.** Trang đầu server trả là các tin MỚI NHẤT, nên
 *     chỗ người dùng đang dở nằm ở cuối khung; mở ra mà đứng ở đầu khung thì lại
 *     đúng cái lỗi vừa sửa (thấy tin cũ nhất trước). Chữ đang stream cũng tính là
 *     "tin mới" nên khung đi theo câu trả lời đang chạy.
 *  2. **Chèn tin CŨ HƠN lên đầu ⇒ KHÔNG nhảy.** Thêm nội dung phía trên làm
 *     `scrollHeight` dài ra, nếu giữ nguyên `scrollTop` thì đoạn đang đọc bị đẩy
 *     xuống. Nên trước khi nạp ta ghi lại khoảng cách tới ĐÁY và đặt lại
 *     `scrollTop` theo khoảng cách đó sau khi DOM đã dài ra — đoạn đang đọc nằm y
 *     chỗ cũ, các tin cũ hơn xuất hiện ở phía trên.
 *
 * Chạy trong `useLayoutEffect` (không phải `useEffect`): phải đặt lại `scrollTop`
 * TRƯỚC khi trình duyệt vẽ, nếu không người dùng thấy một nhịp nhảy.
 */
import { useCallback, useLayoutEffect, useRef } from "react";

export interface TranscriptScroll {
  /** Gắn vào vùng cuộn của transcript. */
  scrollRef: React.RefObject<HTMLDivElement | null>;
  /** Gọi NGAY khi bấm "Xem tin cũ hơn", trước khi trang cũ về. */
  keepPositionForOlder: () => void;
}

export function useTranscriptScroll(
  conversationId: string | undefined,
  messageCount: number,
  liveLength: number,
): TranscriptScroll {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  /** Khoảng cách tới đáy đã ghi lại; `null` = lần cập nhật này cứ xuống đáy. */
  const keptFromBottom = useRef<number | null>(null);

  const keepPositionForOlder = useCallback(() => {
    const el = scrollRef.current;
    keptFromBottom.current = el ? el.scrollHeight - el.scrollTop : null;
  }, []);

  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const keep = keptFromBottom.current;
    keptFromBottom.current = null;
    el.scrollTop = keep === null ? el.scrollHeight : el.scrollHeight - keep;
  }, [conversationId, messageCount, liveLength]);

  return { scrollRef, keepPositionForOlder };
}
