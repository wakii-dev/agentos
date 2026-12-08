/**
 * #2789 — đáp án nhanh (T1) là các đoạn trích NGUYÊN VĂN nối bằng xuống dòng; khi FAQ chép đủ các mức của
 * một bảng nguồn (`services/runtime/knowledge/faq_levels.py`), các dòng `| … |` đến nguyên văn, kể cả dòng
 * `|---|` dưới tiêu đề. Đây là chỗ DUY NHẤT tách chữ đó thành đoạn chữ + bảng để bóng chat vẽ `<table>`.
 *
 * Chỉ tách theo cấu trúc, không thư viện markdown, không sửa ô — cùng luật với `faq_levels._tables` ở backend:
 * trong một dãy dòng liên tiếp bắt đầu VÀ kết thúc bằng `|`, MỖI dòng `|---|` mở một bảng mới với dòng ngay trên
 * nó làm tiêu đề. Một bảng chỉ được vẽ khi chắc chắn: ≥2 dòng nội dung, mọi dòng cùng số ô, không có `\|`;
 * còn lại (kể cả dòng `|` đang stream dở) giữ nguyên chữ. Ô giữ đúng vị trí (ô rỗng vẫn là một ô). Dòng trống
 * sát bảng được bỏ.
 */
export type AnswerSegment =
  | { kind: "text"; text: string }
  | { kind: "table"; header: string[] | null; rows: string[][] };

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
  const hasHeader = lines.length > 1 && !isSeparator(lines[0]) && isSeparator(lines[1]);
  const content = lines.filter((l) => !isSeparator(l));
  if (content.length < 2 || content.length !== lines.length - (hasHeader ? 1 : 0)) return null;
  const cells = content.map(tableCells);
  if (cells.some((row) => row.length !== cells[0].length)) return null;
  return { kind: "table", header: hasHeader ? cells[0] : null, rows: hasHeader ? cells.slice(1) : cells };
}

/** Một dãy dòng `|` → các bảng của nó: mỗi `|---|` mở một bảng tại dòng ngay trên (như backend). */
function splitTables(run: string[]): string[][] {
  const starts = run.flatMap((line, i) => (i > 0 && isSeparator(line) ? [i - 1] : []));
  if (!starts.length) return [run];
  const parts = starts[0] > 0 ? [run.slice(0, starts[0])] : [];
  starts.forEach((start, k) => parts.push(run.slice(start, starts[k + 1] ?? run.length)));
  return parts;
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
  const flushProse = () => {
    if (prose.length) raw.push({ kind: "text", text: prose.join("\n") });
    prose = [];
  };
  const flushRun = () => {
    for (const part of run.length ? splitTables(run) : []) {
      const table = toTable(part);
      if (table) {
        flushProse();
        raw.push(table);
      } else {
        prose.push(...part);
      }
    }
    run = [];
  };
  for (const line of (text ?? "").split("\n")) {
    if (isTableLine(line)) {
      run.push(line);
      continue;
    }
    flushRun();
    prose.push(line);
  }
  flushRun();
  flushProse();
  // Dòng trống sát bảng là khoảng cách của nguồn, không phải nội dung: bỏ để bảng không bị đệm thêm.
  return raw.flatMap((seg, i): AnswerSegment[] => {
    if (seg.kind !== "text") return [seg];
    const before = raw[i - 1]?.kind === "table";
    const after = raw[i + 1]?.kind === "table";
    const textOut = trimBlankLines(seg.text, before, after);
    return (before || after) && !textOut.trim() ? [] : [{ kind: "text" as const, text: textOut }];
  });
}
