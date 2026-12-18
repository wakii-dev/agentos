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
 *   process. For a sandbox host the host sends the exact hosts line
 *   (`browser_dns:<host>:add_hosts_entry:<ip> <host>`), which only a person
 *   with admin rights can add, so the message has to say exactly that; for any
 *   other host there is no such line (`browser_dns:<host>:unresolvable`).
 *
 * The webview never names a host itself: every host in the copy comes from the
 * error the host sent, so a build for one release channel cannot show another
 * channel's address.
 */

/** Human copy for a session failure, in the product's voice. */
export function describeAuthError(error: unknown): string {
  const raw = String(error);
  if (raw.includes("session_expired")) {
    return "Phiên đăng nhập đã hết hạn. Anh chị đăng nhập lại giúp em nhé.";
  }
  if (raw.includes("browser_dns")) {
    return describeBrowserDns(raw);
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
 * Copy for a `browser_dns:<host>:…` error. Fails loud instead of guessing: a
 * missing host or hosts line is shown as the raw code, never filled in.
 */
function describeBrowserDns(raw: string): string {
  const detail = raw.split("browser_dns:")[1] ?? "";
  const host = detail.split(":")[0]?.trim() ?? "";
  if (host.length === 0) {
    return `Đăng nhập không thành công: ${raw}`;
  }
  const line = detail.split("add_hosts_entry:")[1]?.trim();
  if (line) {
    return `Máy chưa phân giải được ${host}. Anh chị thêm dòng "${line}" vào file hosts rồi thử lại giúp em.`;
  }
  return `Máy chưa phân giải được ${host}. Anh chị kiểm tra kết nối mạng hoặc báo đội vận hành giúp em.`;
}

/** The review window did not open: why, without the host's code. */
export function describeReviewError(error: unknown): string {
  return /session_expired|not_authenticated|status_401/.test(String(error))
    ? "Phiên đăng nhập đã hết hạn. Anh chị đăng nhập lại rồi mở phiếu duyệt."
    : "Chưa mở được phiếu duyệt. Anh chị thử lại giúp em.";
}

/** Status line for a session, in the product's voice. */
export function describeSession(authenticated: boolean, username: string | null): string {
  return authenticated ? `Đã đăng nhập: ${username ?? "?"}` : "Chưa đăng nhập.";
}

/**
 * Human copy for a failed approval decision.
 *
 * The host reports `status_<code>:<API error code or reason phrase>` (never the body), so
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
