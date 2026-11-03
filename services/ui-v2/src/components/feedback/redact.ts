/**
 * Che dữ liệu nhạy cảm phía client trước khi gửi báo cáo (spec platform-feedback R-7, AD-8 — lớp 1/2;
 * server chạy thêm `Redactor` chuẩn). Thuần hàm, không có chữ hiển thị.
 *
 * Mỗi mẫu thay phần nhạy cảm bằng `REDACTED`; chạy lại trên kết quả không đổi gì (idempotent).
 */

export const REDACTED = "[redacted]";

/** Tham số query/fragment có giá trị bị che trong URL (so khớp không phân biệt hoa thường). */
export const SENSITIVE_URL_PARAMS = [
  "token",
  "access_token",
  "id_token",
  "refresh_token",
  "code",
  "state",
  "session",
  "sid",
] as const;

// `cookie: …`, `set-cookie=…`, `"authorization": "…"` ⇒ giữ tên header, che phần giá trị tới hết dòng.
const HEADER_RE = /\b(set-cookie|cookie|authorization)(["']?\s*[:=]\s*)[^\r\n]*/gi;
// JWT: header.payload.signature, hai phần đầu là base64url của JSON (`eyJ` = `{"`).
const JWT_RE = /\beyJ[\w-]+\.eyJ[\w-]+\.[\w-]*/g;
const BEARER_RE = /\bBearer\s+[\w\-.~+/]+=*/gi;
const EMAIL_RE = /[\w.%+-]+@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}/gi;
// SĐT VN: +84/84/0 rồi đầu số di động 3/5/7/8/9 và 8 chữ số; không dính vào dãy số dài hơn.
const PHONE_VN_RE = /(?<![\d+])(?:\+?84|0)[35789]\d{8}(?!\d)/g;

const URL_PARAM_RE = new RegExp(`([?&#;](?:${SENSITIVE_URL_PARAMS.join("|")})=)[^&#\\s]*`, "gi");

/** Che JWT, `Bearer …`, `cookie/set-cookie/authorization …`, email, SĐT VN trong một chuỗi bất kỳ. */
export function redactText(s: string): string {
  if (!s) return s;
  return s
    .replace(HEADER_RE, (_m, name: string, sep: string) => `${name}${sep}${REDACTED}`)
    .replace(JWT_RE, REDACTED)
    .replace(BEARER_RE, `Bearer ${REDACTED}`)
    .replace(EMAIL_RE, REDACTED)
    .replace(PHONE_VN_RE, REDACTED);
}

/**
 * Che giá trị các tham số nhạy cảm (`SENSITIVE_URL_PARAMS`) trong query và fragment
 * (luồng OIDC đặt token ở `#access_token=…`), rồi chạy `redactText` trên toàn chuỗi.
 * Không parse bằng `URL` để chuỗi không hợp lệ vẫn được che.
 */
export function redactUrl(u: string): string {
  if (!u) return u;
  return redactText(u.replace(URL_PARAM_RE, (_m, prefix: string) => `${prefix}${REDACTED}`));
}
