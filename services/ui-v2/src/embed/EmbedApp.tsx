/**
 * Khung của trang chat nhúng: chờ app host đưa token rồi mới dựng trang chat.
 *
 * Bốn trạng thái, không có trạng thái "im lặng":
 *   waiting     — đã báo `ready`, chờ token đầu tiên;
 *   ready       — có token ⇒ dựng `EmbedKbChatPage`;
 *   no_session  — host không đưa token trong thời hạn (hoặc trang không chạy trong WebView);
 *   expired     — đang dùng mà token bị từ chối và host không cấp được token mới.
 * Hai trạng thái lỗi đều có nút "Thử lại" (báo lại `ready`) và nút đóng để app host quyết định tiếp.
 */
import { useEffect, useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { EmbedKbChatPage } from "@/embed/EmbedKbChatPage";
import type { HostBridge } from "@/embed/hostBridge";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  waiting: { id: "embed.app.waiting", defaultMessage: "Đang kết nối…", description: "Spinner khi chờ app đưa phiên đăng nhập vào trang chat" },
  noSession: { id: "embed.app.no-session", defaultMessage: "Không nhận được phiên đăng nhập từ ứng dụng. Vui lòng thử lại hoặc đóng rồi mở lại chat.", description: "Lỗi khi app không đưa token cho trang chat" },
  expired: { id: "embed.app.expired", defaultMessage: "Phiên đăng nhập đã hết hạn. Vui lòng thử lại hoặc đăng nhập lại ứng dụng.", description: "Lỗi khi token bị từ chối và không lấy được token mới" },
  notConfigured: { id: "embed.app.not-configured", defaultMessage: "Trang chat chưa được cấu hình địa chỉ máy chủ — liên hệ quản trị.", description: "Lỗi cấu hình: thiếu hoặc sai embedApiBase" },
  retry: { id: "embed.app.retry", defaultMessage: "Thử lại", description: "Nút thử kết nối lại" },
  close: { id: "embed.app.close", defaultMessage: "Đóng", description: "Nút đóng chat, báo app đóng màn hình" },
});

type Phase = "waiting" | "ready" | "no_session" | "expired";

export function EmbedApp({ bridge, apiBaseOk }: { bridge: HostBridge; apiBaseOk: boolean }) {
  const [phase, setPhase] = useState<Phase>("waiting");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!apiBaseOk) return undefined;
    let alive = true;
    setPhase("waiting");
    const stopListening = bridge.onAuthFailed(() => {
      if (alive) setPhase("expired");
    });
    void bridge.requestInitialToken().then((token) => {
      if (alive) setPhase(token ? "ready" : "no_session");
    });
    return () => {
      alive = false;
      stopListening();
    };
  }, [bridge, apiBaseOk, attempt]);

  const close = () => bridge.notify({ type: "close" });

  if (!apiBaseOk) {
    return (
      <div className="flex min-h-dvh flex-col justify-center gap-3 bg-bg p-4">
        <ErrorNote message={t(MSG.notConfigured)} />
        <Button type="button" variant="ghost" onClick={close}>{t(MSG.close)}</Button>
      </div>
    );
  }

  if (phase === "ready") {
    return (
      <MemoryRouter>
        <EmbedKbChatPage onClose={close} />
      </MemoryRouter>
    );
  }

  if (phase === "waiting") {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-bg">
        <Spinner label={t(MSG.waiting)} />
      </div>
    );
  }

  return (
    <div className="flex min-h-dvh flex-col justify-center gap-3 bg-bg p-4">
      <ErrorNote message={phase === "expired" ? t(MSG.expired) : t(MSG.noSession)} />
      <Button type="button" onClick={() => setAttempt((n) => n + 1)}>{t(MSG.retry)}</Button>
      <Button type="button" variant="ghost" onClick={close}>{t(MSG.close)}</Button>
    </div>
  );
}
