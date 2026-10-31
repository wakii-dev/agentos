/**
 * Dải đỏ **"⏻ Chatbot đang TẮT"** trên mọi tab của màn quản trị KB (spec kb-doc-faq-lifecycle
 * v2 R-41, §6 #6). S10 gắn nó vào `KbAdmin` (trên dải tab) và truyền `onOpen` mở sub-tab
 * Cấu hình → Kill switch.
 *
 * Đọc CÙNG cache với panel (`CHAT_SWITCH_KEYS.state`) nên tắt / bật xong là dải đổi ngay.
 * Nút: người có `kb.config` thấy "Mở Kill switch để bật lại", vai khác "Xem chi tiết".
 * Không đọc được công tắc (403 / lỗi mạng) ⇒ không vẽ gì: dải này là tín hiệu, không phải
 * cổng — server vẫn chặn trả lời (fail-closed).
 */
import { useQuery } from "@tanstack/react-query";
import { fmtDateTime } from "@/lib/format";
import { kbChatSwitchApi } from "@/lib/kbChatSwitchApi";
import { CHAT_SWITCH_COPY as COPY, CHAT_SWITCH_KEYS } from "@/lib/kbChatSwitchLabels";
import { useCanConfigure } from "@/components/kb/LifecycleConfigShared";
import { Button } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  offBy: { id: "kb.chat-switch-banner.off-by", defaultMessage: "Tắt bởi {by} lúc {at} · Lý do: {reason}", description: "Ai tắt, lúc nào, lý do" },
});

export function ChatSwitchBanner({ onOpen, enabled = true }: { onOpen: () => void; enabled?: boolean }) {
  const canWrite = useCanConfigure();
  const state = useQuery({
    queryKey: CHAT_SWITCH_KEYS.state,
    queryFn: () => kbChatSwitchApi.getSwitch(),
    enabled,
  });
  const s = state.data;
  if (!s || s.state !== "off") return null;

  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl bg-status-err-bg px-4 py-3 text-sm text-status-err"
    >
      <span className="font-semibold">{COPY.bannerTitle}</span>
      <span className="text-xs">
        {s.seeded
          ? t(MSG.offBy, { by: s.changed_by || "—", at: fmtDateTime(s.changed_at), reason: s.reason || "—" })
          : COPY.notSeeded}
      </span>
      <span className="grow" />
      <Button variant="ghost" className="px-3 py-1 text-xs" onClick={onOpen}>
        {canWrite ? COPY.bannerOpenAdmin : COPY.bannerOpenOther}
      </Button>
    </div>
  );
}
