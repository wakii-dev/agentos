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
 * Tiền tố id hệ thống `<prefix>_<hex>` có trong path Portal (R-17, AD-31) — cùng danh sách
 * `SAFE_ID_PREFIXES` ở `services/runtime/feedback/redaction.py`. Dạng lạ ⇒ vẫn che.
 */
export const SAFE_ID_PREFIXES = [
  "run", "wf", "wfv", "sess", "fb", "fba", "fbe", "appr", "skl", "wk", "conv", "rec",
] as const;

/**
 * Một đoạn path giữ nguyên: UUID hoặc tiền tố đã biết + hex (6–64). Chỉ hex nên không chứa
 * được email/tên; bắt buộc ≥ 1 chữ `a-f` nên dãy toàn số (CCCD/MST/SĐT) không bao giờ lọt.
 */
export const SAFE_ID = new RegExp(
  "^(?:(?=[0-9a-f-]*[a-f])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}" +
    `|(?:${SAFE_ID_PREFIXES.join("|")})_(?=[0-9a-f]*[a-f])[0-9a-f]{6,64})$`,
  "i",
);
// RFC 3986 phụ lục B: `scheme:` + `//authority` tuỳ chọn, rồi path (nhóm 1) tới `?`/`#` đầu tiên.
const PATH_SPAN_RE = /^(?:[A-Za-z][A-Za-z0-9+.-]*:)?(?:\/\/[^/?#]*)?([^?#]*)/;
// Vùng private-use làm chỗ giữ chỗ: mỗi đoạn id an toàn = 1 code point, không mẫu che nào khớp.
const PUA_FIRST = 0xe000;
const PUA_LAST = 0xf8ff;
const PUA_RE = /[\ue000-\uf8ff]/g;

/** Thay mỗi đoạn path `SAFE_ID` bằng 1 ký tự giữ chỗ; chuỗi đã có ký tự private-use ⇒ không che chắn. */
function shieldIds(u: string): [string, string[]] {
  if (/[\ue000-\uf8ff]/.test(u)) return [u, []];
  // Biểu thức luôn khớp (mọi phần đều tuỳ chọn) ⇒ `m` không bao giờ null.
  const m = PATH_SPAN_RE.exec(u) as RegExpExecArray;
  const head = m[0];
  const pathStart = head.length - (m[1] ?? "").length;
  const kept: string[] = [];
  const segments = head.slice(pathStart).split("/").map((seg) => {
    if (!SAFE_ID.test(seg) || PUA_FIRST + kept.length > PUA_LAST) return seg;
    kept.push(seg);
    return String.fromCharCode(PUA_FIRST + kept.length - 1);
  });
  return [head.slice(0, pathStart) + segments.join("/") + u.slice(head.length), kept];
}

/**
 * Che giá trị các tham số nhạy cảm (`SENSITIVE_URL_PARAMS`) trong query và fragment
 * (luồng OIDC đặt token ở `#access_token=…`), rồi chạy `redactText` trên toàn chuỗi.
 * Không parse bằng `URL` để chuỗi không hợp lệ vẫn được che.
 *
 * Đoạn path là id hệ thống (`SAFE_ID`) giữ nguyên (R-17): đổi sang ký tự giữ chỗ trước khi
 * che cả chuỗi rồi đổi lại — id không qua mẫu che nào (SĐT VN khớp được bên trong hex, ví dụ
 * `wf_<SĐT>ab`), phần còn lại vẫn che như cũ.
 */
export function redactUrl(u: string): string {
  if (!u) return u;
  const [shielded, kept] = shieldIds(u);
  const out = redactText(shielded.replace(URL_PARAM_RE, (_m, prefix: string) => `${prefix}${REDACTED}`));
  return kept.length ? out.replace(PUA_RE, (c) => kept[c.charCodeAt(0) - PUA_FIRST] ?? "") : out;
}
