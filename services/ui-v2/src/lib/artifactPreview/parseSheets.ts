/**
 * XLSX / CSV → bảng để xem trước. Chỉ ĐỌC giá trị (không chạy công thức, không macro):
 * `read-excel-file` trả giá trị đã tính sẵn trong file. Cắt theo `MAX_PREVIEW_ROWS` ×
 * `MAX_PREVIEW_COLS` và nói rõ phần bị cắt (`hiddenRows`/`hiddenCols`) để người xem tải về xem đủ.
 */
import {
  MAX_PREVIEW_COLS, MAX_PREVIEW_ROWS, MAX_PREVIEW_SHEETS, PreviewError,
} from "./kinds";
import { assertSafeZip } from "./zipGuard";

export interface PreviewSheet {
  name: string;
  /** Ô đã chuyển thành chữ hiển thị; hàng đầu tiên là tiêu đề nếu file có. */
  rows: string[][];
  hiddenRows: number;
  hiddenCols: number;
}

export interface SheetsModel {
  kind: "sheets";
  sheets: PreviewSheet[];
  hiddenSheets: number;
}

function cellText(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? "" : value.toISOString().slice(0, 10);
  return String(value);
}

/** Cắt và chuẩn hoá một ma trận ô thành `PreviewSheet`. Không đổi mảng gốc. */
export function toPreviewSheet(name: string, data: readonly (readonly unknown[])[]): PreviewSheet {
  const width = data.reduce((max, row) => Math.max(max, row.length), 0);
  const cols = Math.min(width, MAX_PREVIEW_COLS);
  const rows = data.slice(0, MAX_PREVIEW_ROWS).map((row) => {
    const out: string[] = [];
    for (let c = 0; c < cols; c++) out.push(cellText(row[c]));
    return out;
  });
  return {
    name,
    rows,
    hiddenRows: Math.max(0, data.length - MAX_PREVIEW_ROWS),
    hiddenCols: Math.max(0, width - MAX_PREVIEW_COLS),
  };
}

export async function parseXlsx(bytes: ArrayBuffer): Promise<SheetsModel> {
  assertSafeZip(bytes);
  const { default: readXlsxFile } = await import("read-excel-file/browser");
  let all: { sheet: string; data: readonly (readonly unknown[])[] }[];
  try {
    all = (await readXlsxFile(bytes)) as typeof all;
  } catch {
    throw new PreviewError("invalid_file");
  }
  return {
    kind: "sheets",
    sheets: all.slice(0, MAX_PREVIEW_SHEETS).map((s) => toPreviewSheet(s.sheet, s.data)),
    hiddenSheets: Math.max(0, all.length - MAX_PREVIEW_SHEETS),
  };
}

/** Tách CSV theo RFC 4180 (ngoặc kép, `""`, xuống dòng trong ô); tự nhận `,` hoặc `;`. */
export function parseCsvText(text: string): string[][] {
  const src = text.replace(/^\uFEFF/, "");
  const firstLine = src.split(/\r?\n/, 1)[0] ?? "";
  const sep = (firstLine.match(/;/g)?.length ?? 0) > (firstLine.match(/,/g)?.length ?? 0) ? ";" : ",";
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < src.length; i++) {
    const ch = src[i];
    if (quoted) {
      if (ch === '"' && src[i + 1] === '"') { cell += '"'; i++; }
      else if (ch === '"') quoted = false;
      else cell += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === sep) { row.push(cell); cell = ""; }
    else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && src[i + 1] === "\n") i++;
      row.push(cell); cell = "";
      rows.push(row); row = [];
    } else cell += ch;
  }
  if (cell !== "" || row.length > 0) { row.push(cell); rows.push(row); }
  return rows;
}

export function parseCsv(bytes: ArrayBuffer, sheetName: string): SheetsModel {
  const text = new TextDecoder("utf-8").decode(bytes);
  return { kind: "sheets", sheets: [toPreviewSheet(sheetName, parseCsvText(text))], hiddenSheets: 0 };
}
