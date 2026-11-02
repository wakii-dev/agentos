/**
 * Nhãn cho giá trị enum DO MÁY CHỦ TRẢ — MỘT chỗ để giá trị mới ở backend không bao giờ làm sập trang.
 *
 * `t(TABLE[value])` với `value` ngoài bảng ⇒ `t(undefined)` ⇒ ném `TypeError` lúc render và ErrorBoundary
 * che cả trang (#1682: `token_strategy = runner_pat` làm sập /admin/mcp-servers). `enumLabel` trả nhãn
 * dịch khi có, còn không thì mã gốc đã làm đẹp ("some_new_value" → "Some new value"); không bao giờ ném.
 * Mã gốc luôn tra lại được: `enumTitle` trả mã gốc để cho vào `title` nơi hiển thị.
 *
 * Giá trị ngoài bảng là dấu hiệu FE↔BE lệch (backend thêm giá trị mới): hiển thị vẫn lùi về mã làm đẹp
 * (degrade, người dùng đọc được) nhưng KHÔNG im lặng — `enumLabel` ghi `console.warn` + đếm một lần mỗi
 * (bảng, giá trị); `unknownEnumCounts()` cho test / chẩn đoán đọc lại (#1685, G0 inv.4).
 * Cảnh báo nêu TÊN bảng nhãn (tham số thứ ba, tuỳ chọn — chỉ để chẩn đoán, không đổi kết quả) và báo
 * thêm MỘT lần khi chạm trần số giá trị lạ (từ đó giá trị lạ mới không còn được ghi) (#1715).
 */
import { t, type MessageDescriptor } from "@/lib/i18n";

/** "some_new-value" → "Some new value"; chuỗi đã là chữ người đọc (có dấu cách/hoa/dấu tiếng Việt) giữ nguyên. */
export function prettifyCode(code: string): string {
  if (!/^[a-z0-9_.:-]+$/.test(code)) return code || "—";
  const spaced = code.replace(/[._:-]+/g, " ").trim();
  return spaced ? spaced.charAt(0).toUpperCase() + spaced.slice(1) : "—";
}

/** Mỗi (bảng, giá trị) lạ chỉ báo một lần; giới hạn để dữ liệu rác không làm phình bộ nhớ. */
const MAX_REPORTED = 200;
const unknownSeen = new Map<string, number>();
const tableIds = new WeakMap<object, number>();
let nextTableId = 1;
let capWarned = false;

function tableId(table: object): number {
  let id = tableIds.get(table);
  if (id === undefined) {
    id = nextTableId++;
    tableIds.set(table, id);
  }
  return id;
}

function reportUnknown(table: object, value: string, tableName: string | undefined): void {
  const id = tableId(table);
  const key = `${id}:${value}`;
  const seen = unknownSeen.get(key);
  if (seen !== undefined) {
    unknownSeen.set(key, seen + 1);
    return;
  }
  const where = tableName ? `"${tableName}"` : `#${id} (unnamed)`;
  if (unknownSeen.size >= MAX_REPORTED) {
    if (!capWarned) {
      capWarned = true;
      console.warn(`[enumLabel] ${MAX_REPORTED} distinct unknown enum values already reported — further unknown values are no longer logged or counted (first one dropped: table ${where}, value "${value.slice(0, 80)}")`);
    }
    return;
  }
  unknownSeen.set(key, 1);
  console.warn(`[enumLabel] unknown enum value "${value.slice(0, 80)}" in label table ${where} — showing the prettified code`);
}

/** Số lần gặp giá trị lạ, theo "<id bảng>:<giá trị>" (để test / chẩn đoán). */
export function unknownEnumCounts(): Record<string, number> {
  return Object.fromEntries(unknownSeen);
}

/** Chỉ cho test: xoá bộ nhớ "đã báo". */
export function resetUnknownEnumCounts(): void {
  unknownSeen.clear();
  capWarned = false;
}

function hasLabel(
  table: Readonly<Record<string, MessageDescriptor | undefined>>,
  value: string,
): MessageDescriptor | undefined {
  return Object.prototype.hasOwnProperty.call(table, value) ? table[value] : undefined;
}

/**
 * Mã gốc cho `title` nơi hiển thị nhãn của `enumLabel` (tooltip / "Hiện mã"); `undefined` khi không có
 * giá trị. Luôn trả mã gốc (kể cả khi đã có nhãn dịch) để người vận hành tra được, giống `RoleName`.
 */
export function enumTitle(value: string | null | undefined): string | undefined {
  return value == null || value === "" ? undefined : value;
}

/** `tableName` (tuỳ chọn): tên hằng bảng nhãn, chỉ để cảnh báo giá trị lạ nêu đúng bảng thiếu nhãn. */
export function enumLabel(
  table: Readonly<Record<string, MessageDescriptor | undefined>>,
  value: string | null | undefined,
  tableName?: string,
): string {
  if (value == null || value === "") return "—";
  const descriptor = hasLabel(table, value);
  if (descriptor) return t(descriptor);
  reportUnknown(table, value, tableName);
  return prettifyCode(value);
}
