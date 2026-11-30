/**
 * Khung của trang chat nhúng: chờ app host đưa token rồi mới dựng trang chat.
 *
 * Bốn trạng thái, không có trạng thái "im lặng":
 *   waiting     — đã báo `ready`, chờ token đầu tiên;
 *   ready       — có token ⇒ dựng `EmbedKbChatPage`;
 *   no_session  — host không đưa token trong thời hạn (hoặc trang không chạy trong WebView);
 *   expired     — đang dùng mà token bị từ chối và host không cấp được token mới.
 * Hai trạng thái lỗi đều có nút "Thử lại" (báo lại `ready`) và nút đóng để app host quyết định tiếp.
 *
 * Có `session` (đổi token SSO → token Keycloak, `embedSession.ts`): chỉ dựng trang chat khi đổi được
 * token; đổi hỏng thì lời lỗi theo lý do — app chưa được phép (`client_not_allowed` /
 * `tenant_not_allowed`), tài khoản xung đột (`account_conflict`), còn lại dùng lời "không nhận được phiên".
 */
import { useEffect, useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { EmbedKbChatPage } from "@/embed/EmbedKbChatPage";
import type { EmbedSession } from "@/embed/embedSession";
import type { HostBridge } from "@/embed/hostBridge";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  waiting: { id: "embed.app.waiting", defaultMessage: "Đang kết nối…", description: "Spinner khi chờ app đưa phiên đăng nhập vào trang chat" },
  noSession: { id: "embed.app.no-session", defaultMessage: "Không nhận được phiên đăng nhập từ ứng dụng. Vui lòng thử lại hoặc đóng rồi mở lại chat.", description: "Lỗi khi app không đưa token cho trang chat" },
  expired: { id: "embed.app.expired", defaultMessage: "Phiên đăng nhập đã hết hạn. Vui lòng thử lại hoặc đăng nhập lại ứng dụng.", description: "Lỗi khi token bị từ chối và không lấy được token mới" },
  notConfigured: { id: "embed.app.not-configured", defaultMessage: "Trang chat chưa được cấu hình địa chỉ máy chủ — liên hệ quản trị.", description: "Lỗi cấu hình: thiếu hoặc sai embedApiBase" },
  notAllowed: { id: "embed.app.not-allowed", defaultMessage: "Ứng dụng này chưa được phép dùng chat hỏi đáp — liên hệ quản trị.", description: "Lỗi khi máy chủ từ chối app hoặc công ty của token (client_not_allowed / tenant_not_allowed)" },
  accountConflict: { id: "embed.app.account-conflict", defaultMessage: "Tài khoản đăng nhập đang xung đột với một tài khoản có sẵn — liên hệ quản trị.", description: "Lỗi khi máy chủ không tự liên kết được tài khoản (account_conflict)" },
  retry: { id: "embed.app.retry", defaultMessage: "Thử lại", description: "Nút thử kết nối lại" },
  close: { id: "embed.app.close", defaultMessage: "Đóng", description: "Nút đóng chat, báo app đóng màn hình" },
});

type Phase = "waiting" | "ready" | "no_session" | "expired";

type SessionSource = Pick<EmbedSession, "getToken" | "refreshToken" | "lastFailure">;

/** Lời lỗi theo lý do đổi phiên; `null` ⇒ dùng lời mặc định của trạng thái. */
function failureMessage(session: SessionSource | undefined): string | null {
  const reason = session?.lastFailure() ?? null;
  if (reason === "client_not_allowed" || reason === "tenant_not_allowed") return t(MSG.notAllowed);
  if (reason === "account_conflict") return t(MSG.accountConflict);
  return null;
}

export function EmbedApp({ bridge, apiBaseOk, session }: { bridge: HostBridge; apiBaseOk: boolean; session?: SessionSource }) {
  const [phase, setPhase] = useState<Phase>("waiting");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!apiBaseOk) return undefined;
    let alive = true;
    setPhase("waiting");
    const stopListening = bridge.onAuthFailed(() => {
      if (alive) setPhase("expired");
    });
    void bridge
      .requestInitialToken()
      .then(async (sso) => {
        if (!sso || !session) return sso;
        // Đổi token SSO lấy token Keycloak trước khi dựng trang chat: lỗi cấu hình/quyền hiện ngay.
        return session.getToken() ?? (await session.refreshToken());
      })
      .then((token) => {
        if (alive) setPhase(token ? "ready" : "no_session");
      });
    return () => {
      alive = false;
      stopListening();
    };
  }, [bridge, apiBaseOk, session, attempt]);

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
      <ErrorNote message={failureMessage(session) ?? (phase === "expired" ? t(MSG.expired) : t(MSG.noSession))} />
      <Button type="button" onClick={() => setAttempt((n) => n + 1)}>{t(MSG.retry)}</Button>
      <Button type="button" variant="ghost" onClick={close}>{t(MSG.close)}</Button>
    </div>
  );
}
