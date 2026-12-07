/**
 * Mô tả ticket Jira (wiki markup) → cấu trúc dễ đọc cho khối "Thông tin ticket"
 * (spec ams-approval-card-ticket-info R-10). Thuần chuỗi → cấu trúc, KHÔNG HTML: mọi chữ trả
 * ra là chuỗi để React tự escape. Phạm vi theo số đo trên ticket thật (§Context của spec):
 * bảng (ô nhiều dòng, ô rỗng, ô tiêu đề), `\\`, `*x*` `_x_` `+x+`, `{*}`, `{color}`, link,
 * ảnh nhúng, danh sách `*`/`#`. Dạng khác hiện nguyên chữ. Hàng bảng mở mà không đóng tới
 * hết mô tả ⇒ các dòng đó thành chữ (không mất ký tự nào của nội dung).
 */

export interface WikiCell {
  header: boolean;
  text: string;
}

export type DescriptionBlock =
  | { kind: "text"; text: string }
  | { kind: "table"; rows: WikiCell[][]; labelColumn: boolean };

/** Nhãn thay cho ảnh/file nhúng `!tên.ext!`; tầng UI truyền chuỗi i18n vào. */
export type ImageLabel = (name: string) => string;

const LINK_LABELLED = /\[([^[\]|\n]+)\|(https?:\/\/[^\]\s|]+)\]/g;
const LINK_BARE = /\[(https?:\/\/[^\]\s|]+)\]/g;
const IMAGE = /!([^\s!|][^!\n|]*?\.[A-Za-z0-9]{2,5})(?:\|[^!\n]*)?!/g;
const COLOR = /\{color(?::[^}\n]*)?\}/g;
const LOOSE_MARK = /\{[*_+]\}/g;
const FORCED_BREAK = /\\\\/g;
/**
 * Cặp `*x*` / `_x_` / `+x+`: mở ở đầu/sau khoảng trắng-dấu câu, đóng trước cuối/khoảng trắng-dấu
 * câu. Dấu đóng ngay trước `.đuôi` (`__init__.py`) không tính. Thân tối đa 300 ký tự để regex
 * không bậc hai trên dòng dài (review P2-1); dòng dài hơn EMPHASIS_MAX_LINE bỏ qua bước này.
 */
const EMPHASIS = /(^|[\s([{,.;:!?"'])([*_+])(?=\S)([^\n]{0,300}?\S)\2(?=$|[\s)\]},;:!?"']|\.(?!\w))/gm;
const EMPHASIS_PASSES = 3; // lồng nhau như `_+x+_`, `*_+x+_*`
const EMPHASIS_MAX_LINE = 2000;
const BULLET = /^(\s*)\*+\s+/;
const NUMBERED = /^(\s*)#+\s+/;

/** Link + ảnh: chạy TRƯỚC khi tách ô vì chúng chứa `|` của riêng chúng. */
function replaceEmbeds(s: string, imageLabel: ImageLabel): string {
  return s
    .replace(LINK_LABELLED, (_m, label: string, url: string) => `${label.trim()} (${url})`)
    .replace(LINK_BARE, "$1")
    .replace(IMAGE, (_m, name: string) => imageLabel(name.trim()));
}

/** Markup trong dòng còn lại (chạy cho cả ô bảng lẫn đoạn chữ). */
function cleanInline(s: string): string {
  const out = s.replace(FORCED_BREAK, "\n").replace(COLOR, "").replace(LOOSE_MARK, "");
  return out.split("\n").map((line) => {
    if (line.length > EMPHASIS_MAX_LINE) return line;
    let cur = line;
    for (let i = 0; i < EMPHASIS_PASSES; i++) {
      const next = cur.replace(EMPHASIS, "$1$3");
      if (next === cur) break;
      cur = next;
    }
    return cur;
  }).join("\n");
}

/** Danh sách đầu dòng (chỉ ở đoạn chữ): `* ` ⇒ "• ", `#` liên tiếp ⇒ "1. 2. …". */
function cleanLists(lines: string[]): string[] {
  let n = 0;
  return lines.map((line) => {
    const num = NUMBERED.exec(line);
    if (num) {
      n += 1;
      return `${num[1]}${n}. ${line.slice(num[0].length)}`;
    }
    n = 0;
    const bullet = BULLET.exec(line);
    return bullet ? `${bullet[1]}• ${line.slice(bullet[0].length)}` : line;
  });
}

function cleanText(raw: string, imageLabel: ImageLabel): string {
  return cleanInline(cleanLists(replaceEmbeds(raw, imageLabel).split("\n")).join("\n"));
}

/** Một hàng `|a|b|` / `||h||h||` / trộn: mỗi ô mở bằng `||` (tiêu đề) hoặc `|`. */
function splitRow(row: string, imageLabel: ImageLabel): WikiCell[] {
  const parts = replaceEmbeds(row.trim(), imageLabel).split(/(\|\|?)/);
  const cells: WikiCell[] = [];
  // parts = ["", sep, text, sep, text, …, sep, ""] — ô cuối rỗng sau dấu đóng bị bỏ.
  for (let i = 1; i + 1 < parts.length; i += 2) {
    const isLastSep = i + 2 >= parts.length;
    if (isLastSep && parts[i + 1].trim() === "") break;
    cells.push({ header: parts[i] === "||", text: cleanInline(parts[i + 1].trim()) });
  }
  return cells;
}

const isRowStart = (t: string) => t.startsWith("|");
const closesRow = (t: string) => t.length > 1 && t.endsWith("|") && t !== "||";

/** Hàng ngắn được bù ô rỗng cho bằng hàng dài nhất (review P2-3), để cột không lệch. */
function tableBlock(rows: WikiCell[][]): DescriptionBlock {
  const width = Math.max(...rows.map((r) => r.length));
  const padded = rows.map((r) =>
    r.length < width ? [...r, ...Array.from({ length: width - r.length }, () => ({ header: false, text: "" }))] : r,
  );
  const anyHeader = padded.some((r) => r.some((c) => c.header));
  const labelColumn = !anyHeader && width === 2;
  return { kind: "table", rows: padded, labelColumn };
}

export function parseDescriptionBlocks(text: string, imageLabel: ImageLabel): DescriptionBlock[] {
  const blocks: DescriptionBlock[] = [];
  const textBuf: string[] = [];
  let rows: WikiCell[][] = [];
  let open: string[] | null = null;

  const flushText = () => {
    if (textBuf.length) {
      const s = cleanText(textBuf.join("\n"), imageLabel);
      if (s.trim()) blocks.push({ kind: "text", text: s });
    }
    textBuf.length = 0;
  };
  const flushTable = () => {
    if (rows.length) blocks.push(tableBlock(rows));
    rows = [];
  };

  for (const line of text.split(/\r\n|\r|\n/)) {
    const t = line.trim();
    if (open) {
      open.push(line);
      if (t.endsWith("|")) {
        rows.push(splitRow(open.join("\n"), imageLabel));
        open = null;
      }
      continue;
    }
    if (isRowStart(t)) {
      if (!rows.length) flushText();
      if (closesRow(t)) rows.push(splitRow(t, imageLabel));
      else open = [line];
      continue;
    }
    flushTable();
    textBuf.push(line);
  }
  flushTable();
  if (open) textBuf.push(...open); // hàng không đóng: trả lại thành chữ, không nuốt
  flushText();
  return blocks;
}
