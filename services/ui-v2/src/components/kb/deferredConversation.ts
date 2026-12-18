/**
 * Hội thoại MỚI mà lượt đầu được theo dõi ngay (thẻ `auto_confirm`): URL chỉ đổi SAU khi
 * stream theo dõi xong (#2997). Đổi trước thì effect "đổi hội thoại" huỷ đúng stream đó.
 */
import { useEffect, useRef, useState } from "react";

export function useDeferredConversation(onCreated: (id: string) => void) {
  const created = useRef(onCreated);
  useEffect(() => {
    created.current = onCreated;
  }, [onCreated]);
  const [api] = useState(() => {
    let pending: string | null = null; // đã tạo, URL chưa tới
    let moved: string | null = null; // đổi URL do chính mình ⇒ giữ màn
    return {
      defer(id: string) {
        pending = id;
      },
      pending: () => pending,
      /** Đổi URL ngay; `keepScreen` = giữ lượt tạm và câu lỗi qua lần đổi đó. */
      open(keepScreen: boolean) {
        if (!pending) return;
        if (keepScreen) moved = pending;
        const id = pending;
        pending = null;
        created.current(id);
      },
      /** Gọi khi URL đổi hội thoại: `true` ⇒ lần đổi của `open(true)`, đừng dọn màn. */
      arrived(id: string | undefined): boolean {
        const own = moved !== null && moved === id;
        pending = null;
        moved = null;
        return own;
      },
    };
  });
  return api;
}
