/**
 * Thông báo tạm dừng ở màn chat của NHÂN VIÊN (spec kb-doc-faq-lifecycle v2 R-41, R-40):
 * khi công tắc đang tắt, đầu khung chat hiện đúng câu thông báo + đầu mối mà Quản trị đặt.
 *
 * Đọc `GET /kb/chat-switch/notice` (quyền `kb.read`, không lộ người tắt / lý do). Backend
 * fail-closed: không đọc được công tắc ⇒ trả `state: "off"` + câu mặc định. Lỗi phía FE
 * (vd 403) ⇒ không vẽ gì — lượt hỏi vẫn nhận câu thông báo từ chính frame `done`.
 * `useKbChat` làm tươi query này sau mỗi lượt, nên bật lại thì dải biến mất ở lượt kế.
 */
import { useQuery } from "@tanstack/react-query";
import { PauseCircle } from "lucide-react";
import { kbChatSwitchApi } from "@/lib/kbChatSwitchApi";
import { CHAT_SWITCH_COPY as COPY, CHAT_SWITCH_KEYS } from "@/lib/kbChatSwitchLabels";

export function ChatSwitchNotice() {
  const notice = useQuery({
    queryKey: CHAT_SWITCH_KEYS.notice,
    queryFn: () => kbChatSwitchApi.getNotice(),
    retry: false,
  });
  const n = notice.data;
  if (!n || n.state !== "off") return null;

  return (
    <div role="status" className="flex items-start gap-2 rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn">
      <PauseCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <div>
        <p className="whitespace-pre-wrap font-semibold" data-i18n="user-content">{n.message}</p>
        {n.contact.trim() && <p className="mt-1 text-xs">{COPY.contactLabel} {n.contact}</p>}
      </div>
    </div>
  );
}
