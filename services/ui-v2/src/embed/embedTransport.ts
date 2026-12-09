/**
 * Token nào đi làm Bearer, theo kênh host đã chọn (spec R-13, AD-26) — MỘT chỗ quyết định cho `main.tsx`.
 *
 * - `webview` / `none`: host (app di động) đưa token SSO ⇒ đổi lấy token Keycloak qua
 *   `POST {base}/embed/session` (`embedSession.ts`); transport gắn token Keycloak đổi được.
 * - `iframe`: web host đăng nhập CÙNG realm Keycloak của AgentOS ⇒ token host đưa vào ĐÃ là token
 *   Keycloak, dùng thẳng làm Bearer. KHÔNG bao giờ gọi `/embed/session` (token đó không phải token SSO,
 *   đổi phiên chắc chắn hỏng). Không có `session` ⇒ `EmbedApp` đi nhánh không-session.
 *
 * `base === null` (cấu hình gốc API sai/thiếu) ⇒ không transport, không session: trang hiện lỗi cấu
 * hình và không gửi token đi đâu.
 */
import type { BearerTransport } from "@/lib/authTransport";
import { createEmbedSession, type EmbedSession } from "@/embed/embedSession";
import type { HostBridge, HostChannelKind } from "@/embed/hostBridge";

export interface EmbedTransportSetup {
  /** Transport cần cài; `null` khi không có gốc API hợp lệ. */
  readonly transport: BearerTransport | null;
  /** Phiên đổi token SSO — chỉ kênh `webview` / `none`; kênh `iframe` luôn `undefined`. */
  readonly session: EmbedSession | undefined;
}

export interface EmbedTransportOptions {
  readonly channel: HostChannelKind;
  readonly bridge: Pick<HostBridge, "getToken" | "refreshToken" | "reportAuthFailed">;
  /** Gốc API đã qua `resolveEmbedApiBase`, hoặc `null`. */
  readonly base: string | null;
  /** Tiêm vào để test. */
  readonly fetch?: typeof fetch;
}

export function setupEmbedTransport(options: EmbedTransportOptions): EmbedTransportSetup {
  const { channel, bridge, base } = options;
  if (base === null) return { transport: null, session: undefined };

  if (channel === "iframe") {
    // Phương thức của bridge là closure (không dùng `this`) nhưng vẫn bọc lại để không phụ thuộc điều đó.
    return {
      transport: {
        kind: "bearer",
        base,
        getToken: () => bridge.getToken(),
        refreshToken: () => bridge.refreshToken(),
        onAuthFailed: () => bridge.reportAuthFailed(),
      },
      session: undefined,
    };
  }

  const session = createEmbedSession({ base, bridge, fetch: options.fetch });
  return {
    transport: {
      kind: "bearer",
      base,
      getToken: session.getToken,
      refreshToken: session.refreshToken,
      onAuthFailed: session.onAuthFailed,
    },
    session,
  };
}
