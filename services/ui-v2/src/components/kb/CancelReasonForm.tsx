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
  if (!CODE_RE.test(d.code.trim())) return "Mã phải là chữ HOA không dấu, số hoặc “_” (ví dụ: SAI_SO_LIEU).";
  if (!d.label.trim()) return "Nhập nhãn tiếng Việt hiển thị cho người huỷ.";
  if (d.ord.trim() && !/^\d{1,4}$/.test(d.ord.trim())) return "Thứ tự là số nguyên không âm.";
  if (d.code.trim() === alwaysActive && !d.requires_note) return `Mã ${alwaysActive} luôn bắt buộc ghi chú.`;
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
  const title = mode.kind === "new" ? "Thêm mã lý do"
    : mode.kind === "override" ? `Tạo bản riêng của mã ${mode.from.code}` : `Sửa mã ${mode.row.code}`;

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
          <Field label="Mã" id={`${ids}-code`}>
            <TextInput
              id={`${ids}-code`} value={d.code} readOnly={mode.kind !== "new"}
              onChange={(e) => set("code", e.target.value.toUpperCase())}
            />
          </Field>
          <Field label="Nhãn hiển thị" id={`${ids}-label`}>
            <TextInput id={`${ids}-label`} value={d.label} onChange={(e) => set("label", e.target.value)} />
          </Field>
          <Field label="Thứ tự" id={`${ids}-ord`}>
            <TextInput id={`${ids}-ord`} inputMode="numeric" value={d.ord} onChange={(e) => set("ord", e.target.value)} placeholder="100" />
          </Field>
        </div>
        <div className="flex flex-wrap gap-4 text-sm text-ink">
          {([
            ["counts_for_ai", "Tính vào đánh giá AI (M1–M6, M8)"],
            ["ocr_only", "Chỉ dùng cho văn bản OCR"],
            ["requires_note", "Bắt buộc ghi chú"],
          ] as const).map(([k, label]) => (
            <label key={k} className="inline-flex items-center gap-2">
              <input
                type="checkbox" checked={d[k]} onChange={(e) => set(k, e.target.checked)}
                disabled={k === "requires_note" && d.code.trim() === alwaysActive}
              />
              {label}
            </label>
          ))}
        </div>
        {(error || serverError) && <p className="text-sm text-status-err" role="alert">{error || serverError}</p>}
        <div className="flex gap-2">
          <Button type="submit" disabled={pending}>Lưu mã lý do</Button>
          <Button type="button" variant="ghost" onClick={onCancel}>Đóng</Button>
        </div>
      </ConfigLock>
    </form>
  );
}
