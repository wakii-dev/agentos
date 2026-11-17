/**
 * Trung tâm thông báo của shell (spec portal-notifications T-2): một chuông + một chồng toast cho
 * mỗi tab. Vị trí IA: thành phần của shell, mọi người đã đăng nhập đều thấy, không gắn capability,
 * không phải mục nav. Không có QueryClient (test shell dựng trần) ⇒ không render — cùng cách
 * `FeedbackButton` giữ shell chạy độc lập.
 */
import { useContext, useState } from "react";
import { QueryClientContext } from "@tanstack/react-query";
import { NotificationBell } from "@/components/notifications/NotificationBell";
import { ToastStack } from "@/components/notifications/ToastStack";
import { useNotificationFeed } from "@/components/notifications/useNotificationFeed";

export function NotificationCenter() {
  const client = useContext(QueryClientContext);
  return client ? <NotificationCenterInner /> : null;
}

function NotificationCenterInner() {
  const feed = useNotificationFeed();
  const [open, setOpen] = useState(false);
  const { clearToasts } = feed;

  const setPanel = (next: boolean) => {
    // Mở panel = đã thấy mọi thứ ở đó ⇒ bỏ toast đang chờ (toast cũng không hiện khi panel mở).
    if (next) clearToasts();
    setOpen(next);
  };

  return (
    <>
      <NotificationBell
        open={open}
        onOpenChange={setPanel}
        items={feed.items}
        unread={feed.unread}
        loading={feed.loading}
        isError={feed.isError}
        onOpenItem={feed.open}
        onMarkRead={feed.markRead}
        onMarkAll={feed.markAllRead}
      />
      <ToastStack
        toasts={feed.toasts}
        hidden={open}
        onDismiss={feed.dismiss}
        onOpen={feed.open}
        onOverflow={() => setPanel(true)}
      />
    </>
  );
}
