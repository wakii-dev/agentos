/**
 * Turning the host's session errors into something the user can act on.
 *
 * Separate from `main.ts` because that module boots the view on import; this one
 * is pure, so the copy for the states that matter can be pinned by a unit test.
 *
 * The host's error codes are short and stable (`cowork::ipc::IpcError`
 * serializes as `code[:detail]`), so this is a lookup on the code — never
 * parsing of prose. Two of them carry the weight:
 *
 * * `session_expired` — the realm refused the stored refresh token. The host has
 *   already dropped it, so the only correct UI is the login surface **with a
 *   reason**. B: "refresh lỗi invalid_grant ⇒ về màn login rõ ràng (không im
 *   lặng)".
 * * `browser_dns` — the realm's hostname does not resolve for the system
 *   browser. The host pins DNS for its own calls, but a browser is another
 *   process; the remedy is one line in `/etc/hosts`, which only a person with
 *   admin rights can add, so the message has to say exactly that.
 */

/** Human copy for a session failure, in the product's voice. */
export function describeAuthError(error: unknown): string {
  const raw = String(error);
  if (raw.includes("session_expired")) {
    return "Phiên đăng nhập đã hết hạn. Anh chị đăng nhập lại giúp em nhé.";
  }
  if (raw.includes("browser_dns")) {
    return `Máy chưa phân giải được ${dnsHost(raw)}. Anh chị thêm dòng "127.0.0.1 ${dnsHost(raw)}" vào /etc/hosts rồi thử lại giúp em.`;
  }
  if (raw.includes("oidc_not_configured")) {
    return "Chưa cấu hình được máy chủ đăng nhập. Anh chị báo đội vận hành giúp em.";
  }
  if (raw.includes("not_authenticated")) {
    return "Chưa đăng nhập.";
  }
  return `Đăng nhập không thành công: ${raw}`;
}

/**
 * Host named by a `browser_dns:<host>:…` error.
 *
 * Falls back to the sandbox host rather than printing a blank: the message is
 * only useful if it names the line to add.
 */
function dnsHost(raw: string): string {
  const after = raw.split("browser_dns:")[1] ?? "";
  const host = after.split(":")[0]?.trim();
  return host && host.length > 0 ? host : "agentos.test";
}

/** Status line for a session, in the product's voice. */
export function describeSession(authenticated: boolean, username: string | null): string {
  return authenticated ? `Đã đăng nhập: ${username ?? "?"}` : "Chưa đăng nhập.";
}

/**
 * Human copy for a failed approval decision.
 *
 * The host reports `status_<code>:<reason phrase>` (never a response body), so
 * the status is all there is to branch on. A 403 has exactly two causes on this
 * endpoint and both are fixed the same way — by the right person deciding:
 * the account lacks `approvals.decide`, or it STARTED the request
 * (separation of duties, TD-0465).
 */
export function describeDecisionError(error: unknown): string {
  const raw = String(error);
  if (raw.includes("status_403")) {
    return "Tài khoản đang đăng nhập không duyệt được phiếu này: người tạo đơn không tự duyệt đơn của mình, và cần vai trò người duyệt. Anh chị đăng xuất rồi đăng nhập bằng tài khoản quản lý giúp em.";
  }
  if (raw.includes("status_404")) {
    return "Không còn thấy phiếu này — có thể đã được người khác xử lý. Anh chị tải lại danh sách giúp em.";
  }
  if (raw.includes("not_authenticated") || raw.includes("status_401")) {
    return "Phiên đăng nhập đã hết. Anh chị đăng nhập lại rồi duyệt giúp em.";
  }
  return `Chưa ghi được quyết định (${raw}). Anh chị thử lại giúp em.`;
}
