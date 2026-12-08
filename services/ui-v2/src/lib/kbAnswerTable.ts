/**
 * #2789 — đáp án nhanh (T1) là các đoạn trích NGUYÊN VĂN nối bằng xuống dòng; khi FAQ chép đủ các mức của
 * một bảng nguồn (`services/runtime/knowledge/faq_levels.py`), các dòng `| … |` đến nguyên văn, kể cả dòng
 * `|---|` dưới tiêu đề. Đây là chỗ DUY NHẤT tách chữ đó thành đoạn chữ + bảng để bóng chat vẽ `<table>`.
 *
 * Chỉ tách theo cấu trúc, không thư viện markdown, không sửa ô: một dãy dòng liên tiếp bắt đầu VÀ kết thúc
 * bằng `|` là MỘT bảng; chỉ dòng ĐẦU dãy được làm tiêu đề (khi ngay dưới nó là `|---|`). #2813: một `|---|`
 * về sau (kẻ trước dòng tổng, hay hai bảng dính nhau) chỉ là đường kẻ, bị bỏ — dòng dữ liệu ngay trên nó KHÔNG
 * thành tiêu đề (đáp án từ `faq_levels` luôn mở đầu bằng tiêu đề nguồn; vẽ nhầm dòng dữ liệu thành tên cột là
 * sai, vẽ một tiêu đề thứ hai thành dòng thường thì không). Một bảng chỉ được vẽ khi chắc chắn: ≥2 dòng nội
 * dung, mọi dòng cùng số ô, không có `\|`, dòng đầu không phải `|---|`;
 * còn lại (kể cả dòng `|` đang stream dở) giữ nguyên chữ. Ô giữ đúng vị trí (ô rỗng vẫn là một ô). Dòng trống
 * sát bảng được bỏ.
 *
 * #2820 — danh sách cùng nguyên tắc chỉ-khi-chắc-chắn: một dãy dòng liên tiếp bắt đầu (không thụt lề) bằng
 * `- ` / `• ` / `1. ` là MỘT danh sách khi mọi dòng cùng một kiểu dấu, có ≥2 mục, mục không rỗng, và với danh
 * sách đánh số thì số chạy đúng 1..n. Mục = chữ nguyên văn của dòng, chỉ bỏ dấu đầu dòng. Lệch (trộn dấu, số
 * nhảy, dòng thụt lề = danh sách lồng) ⇒ giữ nguyên chữ. Dòng trống sát danh sách được bỏ như với bảng.
 */
export type AnswerSegment =
  | { kind: "text"; text: string }
  | { kind: "table"; header: string[] | null; rows: string[][] }
  | { kind: "list"; ordered: boolean; items: string[] };

const SEPARATOR_CELL = /^:?-{2,}:?$/;

function isTableLine(line: string): boolean {
  const s = line.trim();
  return s.length >= 2 && s.startsWith("|") && s.endsWith("|");
}

export function tableCells(line: string): string[] {
  return line.trim().slice(1, -1).split("|").map((c) => c.trim());
}

function isSeparator(line: string): boolean {
  const cells = tableCells(line);
  return cells.some((c) => c !== "") && cells.every((c) => c === "" || SEPARATOR_CELL.test(c));
}

function toTable(lines: string[]): AnswerSegment | null {
  if (lines.some((l) => l.includes("\\|"))) return null;
  if (!lines.length || isSeparator(lines[0])) return null;
  // |---| anywhere but under the first line (a totals rule, two tables glued together, a rule
  // mid-run) cannot be read for certain — a wrong guess puts values under the wrong column
  // names ⇒ keep the text.
  if (lines.some((l, i) => i !== 1 && isSeparator(l))) return null;
  const hasHeader = lines.length > 1 && isSeparator(lines[1]);
  const content = lines.filter((l) => !isSeparator(l));
  if (content.length < 2) return null;
  const cells = content.map(tableCells);
  if (cells.some((row) => row.length !== cells[0].length)) return null;
  return { kind: "table", header: hasHeader ? cells[0] : null, rows: hasHeader ? cells.slice(1) : cells };
}

type ListMarker = { style: "-" | "•" | "1."; num: number; item: string };

const LIST_LINE = /^(?:([-•])|([1-9]\d{0,2})\.) (.*)$/;   // no leading zero: \"01.\" stays text, never re-numbered

function listMarker(line: string): ListMarker | null {
  const m = LIST_LINE.exec(line);
  if (!m) return null;
  if (m[1]) return { style: m[1] as "-" | "•", num: 0, item: m[3] };
  return { style: "1.", num: Number(m[2]), item: m[3] };
}

function toList(lines: string[]): AnswerSegment | null {
  if (lines.length < 2) return null;
  const marks = lines.map(listMarker);
  if (marks.some((m) => !m || !m.item.trim())) return null;
  const all = marks as ListMarker[];
  if (all.some((m) => m.style !== all[0].style)) return null;
  const ordered = all[0].style === "1.";
  // Numbers that skip or restart (1, 3 · 2, 3 · 1, 1) cannot be read for certain ⇒ keep the text.
  if (ordered && all.some((m, i) => m.num !== i + 1)) return null;
  return { kind: "list", ordered, items: all.map((m) => m.item) };
}

function trimBlankLines(text: string, start: boolean, end: boolean): string {
  let out = text;
  if (start) out = out.replace(/^(?:[ \t]*\n)+/, "");
  if (end) out = out.replace(/(?:\n[ \t]*)+$/, "");
  return out;
}

export function answerSegments(text: string | null | undefined): AnswerSegment[] {
  const raw: AnswerSegment[] = [];
  let prose: string[] = [];
  let run: string[] = [];
  let runKind: "table" | "list" | null = null;
  const flushProse = () => {
    if (prose.length) raw.push({ kind: "text", text: prose.join("\n") });
    prose = [];
  };
  const flushRun = () => {
    const block = !run.length ? null : runKind === "table" ? toTable(run) : toList(run);
    if (block) {
      flushProse();
      raw.push(block);
    } else {
      prose.push(...run);
    }
    run = [];
    runKind = null;
  };
  for (const line of (text ?? "").split("\n")) {
    const kind = isTableLine(line) ? "table" : listMarker(line) ? "list" : null;
    if (kind) {
      if (kind !== runKind) flushRun();
      runKind = kind;
      run.push(line);
      continue;
    }
    flushRun();
    prose.push(line);
  }
  flushRun();
  flushProse();
  // Dòng trống sát bảng/danh sách là khoảng cách của nguồn, không phải nội dung: bỏ để khối không bị đệm.
  return raw.flatMap((seg, i): AnswerSegment[] => {
    if (seg.kind !== "text") return [seg];
    const before = raw[i - 1] !== undefined && raw[i - 1].kind !== "text";
    const after = raw[i + 1] !== undefined && raw[i + 1].kind !== "text";
    const textOut = trimBlankLines(seg.text, before, after);
    return (before || after) && !textOut.trim() ? [] : [{ kind: "text" as const, text: textOut }];
  });
}
