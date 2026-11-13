/**
 * Biểu mẫu mã lý do huỷ (D-7): thêm mã riêng, tạo bản riêng của một mã dùng chung (POST
 * cùng `code`), hoặc sửa bản riêng (PATCH — `code` không đổi được). Mã "luôn hoạt động"
 * (`KHAC`) luôn bắt buộc ghi chú — server cũng chặn (422).
 *
 * `locked` (R-48, vai không có `kb.config`): biểu mẫu vẫn hiện, mọi ô + nút bị khoá, không gửi.
 */
import { useId, useState } from "react";
import type { KbCancelReason } from "@/lib/kbLifecycleTypes";
import { Button, Field, TextInput } from "@/components/ui";
import { ConfigLock } from "@/components/kb/LifecycleConfigShared";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  codeFormat: { id: "kb.cancel-reason-form.code-format", defaultMessage: "Mã phải là chữ HOA không dấu, số hoặc “_” (ví dụ: SAI_SO_LIEU).", description: "Lỗi định dạng mã" },
  needLabel: { id: "kb.cancel-reason-form.need-label", defaultMessage: "Nhập nhãn tiếng Việt hiển thị cho người huỷ.", description: "Lỗi thiếu nhãn" },
  ordFormat: { id: "kb.cancel-reason-form.ord-format", defaultMessage: "Thứ tự là số nguyên không âm.", description: "Lỗi định dạng thứ tự" },
  noteRequired: { id: "kb.cancel-reason-form.note-required", defaultMessage: "Mã {code} luôn bắt buộc ghi chú.", description: "Lỗi: mã luôn bắt buộc ghi chú" },
  newTitle: { id: "kb.cancel-reason-form.new-title", defaultMessage: "Thêm mã lý do", description: "Tiêu đề form thêm" },
  overrideTitle: { id: "kb.cancel-reason-form.override-title", defaultMessage: "Tạo bản riêng của mã {code}", description: "Tiêu đề form tạo bản riêng" },
  editTitle: { id: "kb.cancel-reason-form.edit-title", defaultMessage: "Sửa mã {code}", description: "Tiêu đề form sửa" },
  code: { id: "kb.cancel-reason-form.code", defaultMessage: "Mã", description: "Nhãn ô mã" },
  label: { id: "kb.cancel-reason-form.label", defaultMessage: "Nhãn hiển thị", description: "Nhãn ô nhãn hiển thị" },
  ord: { id: "kb.cancel-reason-form.ord", defaultMessage: "Thứ tự", description: "Nhãn ô thứ tự" },
  countsAi: { id: "kb.cancel-reason-form.counts-ai", defaultMessage: "Tính vào đánh giá AI (M1–M6, M8)", description: "Ô chọn" },
  ocrOnly: { id: "kb.cancel-reason-form.ocr-only", defaultMessage: "Chỉ dùng cho văn bản OCR", description: "Ô chọn" },
  requiresNote: { id: "kb.cancel-reason-form.requires-note", defaultMessage: "Bắt buộc ghi chú", description: "Ô chọn" },
  save: { id: "kb.cancel-reason-form.save", defaultMessage: "Lưu mã lý do", description: "Nút lưu" },
  close: { id: "kb.cancel-reason-form.close", defaultMessage: "Đóng", description: "Nút đóng" },
});

/** Mã: chữ HOA không dấu + gạch dưới (LOI_OCR, KHONG_CO_TRONG_VB). */
const CODE_RE = /^[A-Z][A-Z0-9_]{0,63}$/;

export interface CancelReasonDraft {
  code: string;
  label: string;
  counts_for_ai: boolean;
  ocr_only: boolean;
  requires_note: boolean;
  ord: string;
}

export type CancelReasonMode =
  | { kind: "new" }
  | { kind: "override"; from: KbCancelReason }
  | { kind: "edit"; row: KbCancelReason };

export function draftFor(mode: CancelReasonMode): CancelReasonDraft {
  const src = mode.kind === "new" ? null : mode.kind === "override" ? mode.from : mode.row;
  return {
    code: src?.code ?? "", label: src?.label ?? "", counts_for_ai: src?.counts_for_ai ?? true,
    ocr_only: src?.ocr_only ?? false, requires_note: src?.requires_note ?? false,
    ord: src ? String(src.ord) : "",
  };
}

export function cancelReasonError(d: CancelReasonDraft, alwaysActive: string): string {
  if (!CODE_RE.test(d.code.trim())) return t(MSG.codeFormat);
  if (!d.label.trim()) return t(MSG.needLabel);
  if (d.ord.trim() && !/^\d{1,4}$/.test(d.ord.trim())) return t(MSG.ordFormat);
  if (d.code.trim() === alwaysActive && !d.requires_note) return t(MSG.noteRequired, { code: alwaysActive });
  return "";
}

export function CancelReasonForm({
  mode, alwaysActive, pending, serverError, onSubmit, onCancel, locked = false,
}: {
  mode: CancelReasonMode;
  locked?: boolean;
  alwaysActive: string;
  pending: boolean;
  serverError: string;
  onSubmit: (d: CancelReasonDraft) => void;
  onCancel: () => void;
}) {
  const ids = useId();
  const [d, setD] = useState<CancelReasonDraft>(() => draftFor(mode));
  const [error, setError] = useState("");
  const set = <K extends keyof CancelReasonDraft>(k: K, v: CancelReasonDraft[K]) => setD({ ...d, [k]: v });
  const title = mode.kind === "new" ? t(MSG.newTitle)
    : mode.kind === "override" ? t(MSG.overrideTitle, { code: mode.from.code }) : t(MSG.editTitle, { code: mode.row.code });

  return (
    <form
      aria-label={title} className="flex flex-col gap-3 rounded-xl border border-line bg-card-2 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (locked) return;
        const msg = cancelReasonError(d, alwaysActive);
        setError(msg);
        if (!msg) onSubmit(d);
      }}
    >
      <p className="text-sm font-semibold text-ink">{title}</p>
      <ConfigLock locked={locked} className="flex flex-col gap-3">
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label={t(MSG.code)} id={`${ids}-code`}>
            <TextInput
              id={`${ids}-code`} value={d.code} readOnly={mode.kind !== "new"}
              onChange={(e) => set("code", e.target.value.toUpperCase())}
            />
          </Field>
          <Field label={t(MSG.label)} id={`${ids}-label`}>
            <TextInput id={`${ids}-label`} value={d.label} onChange={(e) => set("label", e.target.value)} />
          </Field>
          <Field label={t(MSG.ord)} id={`${ids}-ord`}>
            <TextInput id={`${ids}-ord`} inputMode="numeric" value={d.ord} onChange={(e) => set("ord", e.target.value)} placeholder="100" />
          </Field>
        </div>
        <div className="flex flex-wrap gap-4 text-sm text-ink">
          {([
            ["counts_for_ai", MSG.countsAi],
            ["ocr_only", MSG.ocrOnly],
            ["requires_note", MSG.requiresNote],
          ] as const).map(([k, label]) => (
            <label key={k} className="inline-flex items-center gap-2">
              <input
                type="checkbox" checked={d[k]} onChange={(e) => set(k, e.target.checked)}
                disabled={k === "requires_note" && d.code.trim() === alwaysActive}
              />
              {t(label)}
            </label>
          ))}
        </div>
        {(error || serverError) && <p className="text-sm text-status-err" role="alert">{error || serverError}</p>}
        <div className="flex gap-2">
          <Button type="submit" disabled={pending}>{t(MSG.save)}</Button>
          <Button type="button" variant="ghost" onClick={onCancel}>{t(MSG.close)}</Button>
        </div>
      </ConfigLock>
    </form>
  );
}
