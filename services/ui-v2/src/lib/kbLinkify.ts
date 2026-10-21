/**
 * Tách một chuỗi thành đoạn chữ + đường link (spec kb-feedback-wave **R-14**).
 *
 * Vì sao là hàm thuần, tách khỏi component: luật "cái gì được thành link" là luật
 * AN TOÀN, nên nó phải kiểm được bằng test trực tiếp, không qua DOM. Component
 * (`components/Linkify.tsx`) chỉ dựng `<a>` từ token — **không**
 * `dangerouslySetInnerHTML`, nên chuỗi của người dùng không bao giờ thành HTML.
 *
 * Ba luật (mỗi luật có test đỏ-khi-gỡ):
 *  1. **Chỉ `http://` / `https://`.** `javascript:`/`data:`/`file:` KHÔNG BAO GIỜ
 *     thành link — đó là đường XSS cổ điển khi render chữ do người khác nhập.
 *  2. **Dấu câu cuối không dính vào link.** "…xem tại https://a.vn/quy-dinh." thì
 *     dấu chấm là của câu, không phải của URL; dính vào là link 404.
 *  3. **Nhiều URL trong một đoạn** đều được tách (không dừng ở cái đầu).
 */

/** Một mẩu của chuỗi sau khi tách. */
export type LinkifyToken =
  | { kind: "text"; value: string }
  | { kind: "link"; value: string; href: string };

/**
 * Quét các cụm bắt đầu bằng `http(s)://`.
 *
 * `\b` ở đầu để `xhttp://…` không khớp; thân link dừng ở khoảng trắng và ở các ký
 * tự không bao giờ hợp lệ trong URL (`<>"'`` `) — chúng là dấu hiệu chữ bọc quanh.
 */
const URL_SCAN = /\bhttps?:\/\/[^\s<>"'`]+/gi;

/** Chốt cuối fail-closed: chỉ hai scheme này được phép (luật 1). */
const SAFE_SCHEME = /^https?:\/\//i;

/**
 * Dấu câu có thể dính ở cuối URL khi người ta viết văn (luật 2).
 * Gồm cả nháy/ngoặc kiểu Việt (`”`, `’`, `»`) vì chữ của HR hay dùng.
 */
const TRAILING = new Set([".", ",", ";", ":", "!", "?", "…", '"', "'", "”", "’", "»", ")", "]", "}", ">"]);

/** Ngoặc đóng chỉ bị cắt khi KHÔNG có ngoặc mở tương ứng trong chính URL. */
const CLOSERS: Record<string, string> = { ")": "(", "]": "[", "}": "{" };

/**
 * Cắt dấu câu ở cuối URL, trả về `[url, phần bị cắt]`.
 *
 * Ngoặc đóng được giữ nếu URL có ngoặc mở tương ứng (link kiểu
 * `https://vi.wikipedia.org/wiki/Thuế_(kinh_tế)` là URL hợp lệ) — cắt vô điều kiện
 * sẽ làm hỏng đúng những link dài mà người ta cần copy nguyên.
 */
function splitTrailing(url: string): [string, string] {
  let end = url.length;
  while (end > 0) {
    const ch = url[end - 1];
    if (!TRAILING.has(ch)) break;
    const opener = CLOSERS[ch];
    if (opener && url.slice(0, end - 1).includes(opener)) break;
    end -= 1;
  }
  return [url.slice(0, end), url.slice(end)];
}

/**
 * Tách chuỗi thành token. Không có URL ⇒ đúng một token `text` (chuỗi rỗng ⇒ mảng
 * rỗng) nên nơi gọi không phải xử lý trường hợp riêng.
 */
export function linkifyTokens(raw: string): LinkifyToken[] {
  if (!raw) return [];
  const tokens: LinkifyToken[] = [];
  let cursor = 0;
  // `URL_SCAN` có cờ `g` nên phải reset: regex literal là một đối tượng dùng lại
  // giữa các lần gọi, giữ `lastIndex` sẽ làm lần gọi sau bỏ sót link đầu chuỗi.
  URL_SCAN.lastIndex = 0;
  for (let m = URL_SCAN.exec(raw); m !== null; m = URL_SCAN.exec(raw)) {
    const [matched] = m;
    const start = m.index;
    const [url, tail] = splitTrailing(matched);
    // Cụm chỉ còn scheme sau khi cắt ("https://.") ⇒ coi như chữ thường, không link.
    if (!url || !SAFE_SCHEME.test(url) || url.length <= url.indexOf("//") + 2) {
      continue;
    }
    if (start > cursor) tokens.push({ kind: "text", value: raw.slice(cursor, start) });
    tokens.push({ kind: "link", value: url, href: url });
    cursor = start + url.length;
    if (tail) {
      // Để `lastIndex` quay về ngay sau URL: phần dấu câu vừa cắt phải được quét
      // lại như chữ bình thường (nó có thể là đầu của câu kế tiếp).
      URL_SCAN.lastIndex = cursor;
    }
  }
  if (cursor < raw.length) tokens.push({ kind: "text", value: raw.slice(cursor) });
  return tokens;
}

/** Có ít nhất một link ⇒ nơi gọi biết cần bọc `<Linkify>` hay không. */
export function hasLink(raw: string): boolean {
  return linkifyTokens(raw).some((t) => t.kind === "link");
}
