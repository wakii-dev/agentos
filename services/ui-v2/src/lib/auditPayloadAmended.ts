/**
 * Dòng đọc của sự kiện nhật ký `approval.amended` — «Sửa dữ liệu khi duyệt» (spec
 * approval-card-prefill R-9). `payload.changes[]` = `{input, old, new, label?, prefilled?,
 * outside_choices?}` do `runtime/approval_amendments.record` ghi:
 *  • ô người duyệt sửa (không có `prefilled`) → «Người duyệt sửa N ô: <nhãn> (cũ → mới), …»;
 *  • ô điền sẵn đề xuất duy nhất, để nguyên (`prefilled: true`) → chỉ đếm «Điền sẵn theo đề xuất: M ô»;
 *  • nhãn = `label` (nhãn ô trên phiếu, OQ-4); sự kiện cũ không có `label` ⇒ mã ô (`input`).
 * Danh sách đầy đủ vẫn ở «Chi tiết kỹ thuật» (`describePayload` không đổi phần đó).
 */
import { defineMessages, t } from "@/lib/i18n";

/** Số ô sửa nêu tên trong dòng đọc; phần còn lại gộp «và K ô khác». */
export const AMENDED_SHOWN = 3;

const MSG = defineMessages({
  edited: { id: "admin.audit.amended.edited", defaultMessage: "Người duyệt sửa {count} ô: {list}", description: "Dòng đọc sự kiện Sửa dữ liệu khi duyệt; {count} = số ô người duyệt sửa, {list} = các ô (nhãn: cũ → mới)" },
  more: { id: "admin.audit.amended.more", defaultMessage: "và {count} ô khác", description: "Phần đuôi danh sách ô sửa khi quá dài; {count} = số ô còn lại" },
  kept: { id: "admin.audit.amended.kept", defaultMessage: "Điền sẵn theo đề xuất: {count} ô", description: "Số ô phiếu điền sẵn đề xuất duy nhất mà người duyệt để nguyên (spec approval-card-prefill R-9)" },
  empty: { id: "admin.audit.amended.empty", defaultMessage: "trống", description: "Giá trị rỗng trong dòng cũ → mới" },
  change: { id: "admin.audit.amended.change", defaultMessage: "{label} ({before} → {after})", description: "Một ô sửa: {label} = nhãn ô, {before} = giá trị cũ, {after} = giá trị mới" },
});

interface Change {
  input: string;
  old: string;
  new: string;
  label: string;
  prefilled: boolean;
}

function text(v: unknown): string {
  return v === null || v === undefined ? "" : String(v).trim();
}

function changesOf(payload: Record<string, unknown>): Change[] {
  const raw = payload.changes;
  if (!Array.isArray(raw)) return [];
  return raw.filter((c): c is Record<string, unknown> => !!c && typeof c === "object" && typeof (c as { input?: unknown }).input === "string")
    .map((c) => ({
      input: String(c.input), old: text(c.old), new: text(c.new),
      label: text(c.label) || String(c.input), prefilled: c.prefilled === true,
    }));
}

/** Câu đọc của `approval.amended`, `null` khi payload không có ô nào. */
export function amendedSentence(payload: Record<string, unknown> | null | undefined): string | null {
  if (!payload || typeof payload !== "object") return null;
  const changes = changesOf(payload);
  if (changes.length === 0) return null;
  const edited = changes.filter((c) => !c.prefilled);
  const kept = changes.length - edited.length;
  const parts: string[] = [];
  if (edited.length > 0) {
    const shown = edited.slice(0, AMENDED_SHOWN).map((c) => t(MSG.change, {
      label: c.label, before: c.old || t(MSG.empty), after: c.new || t(MSG.empty),
    }));
    if (edited.length > AMENDED_SHOWN) shown.push(t(MSG.more, { count: edited.length - AMENDED_SHOWN }));
    parts.push(t(MSG.edited, { count: edited.length, list: shown.join(", ") }));
  }
  if (kept > 0) parts.push(t(MSG.kept, { count: kept }));
  return parts.join(" · ");
}
