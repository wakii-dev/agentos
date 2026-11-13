/**
 * Mảnh dùng chung của màn duyệt năng lực: nút "Từ chối" mở ô lý do + xác nhận. Dùng cho thẻ
 * năng lực và cho câu ví dụ đề xuất (cả hai backend đều ghi kiểm toán kèm lý do) — một chỗ
 * (rules §6.4 DRY). Chỉ trình bày; caller truyền mutation.
 */
import { useState } from "react";
import { Button, Field, TextInput } from "@/components/ui";
import { MIN_REJECT_REASON } from "@/lib/capabilitiesApi";
import { t } from "@/lib/i18n";
import { CAP_MSG as M } from "./capabilities.messages";

export function RejectControl({ id, subject, pending, onReject }: {
  id: string;
  /** Mô tả ngắn của mục bị từ chối, cho `aria-label` của nút. */
  subject: string;
  pending: boolean;
  onReject: (reason: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const ok = reason.trim().length >= MIN_REJECT_REASON;
  if (!open) {
    return (
      <Button variant="danger" onClick={() => setOpen(true)} aria-label={t(M.rejectAria, { subject })}>
        {t(M.reject)}
      </Button>
    );
  }
  return (
    <div className="flex min-w-[16rem] flex-col gap-2">
      <Field label={t(M.rejectReason)} id={id} hint={t(M.rejectMin, { n: MIN_REJECT_REASON })}>
        <TextInput id={id} value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} />
      </Field>
      <div className="flex gap-2">
        <Button variant="danger" disabled={!ok || pending} onClick={() => onReject(reason.trim())}>
          {t(M.rejectConfirm)}
        </Button>
        <Button variant="ghost" onClick={() => setOpen(false)}>{t(M.cancel)}</Button>
      </div>
    </div>
  );
}

/** Dải lọc dạng tab (cùng mẫu `GateLogTab`): một lựa chọn, `aria-selected`. */
export function FilterTabs<T extends string>({ label, options, value, onChange }: {
  label: string; options: { id: T; label: string }[]; value: T; onChange: (v: T) => void;
}) {
  return (
    <div role="tablist" aria-label={label} className="flex flex-wrap gap-1">
      {options.map((o) => (
        <button
          key={o.id || "all"}
          type="button"
          role="tab"
          aria-selected={value === o.id}
          onClick={() => onChange(o.id)}
          className={
            "rounded-xl px-3 py-1.5 text-xs font-semibold transition focus:outline-none " +
            "focus-visible:ring-2 focus-visible:ring-accent " +
            (value === o.id ? "bg-gradient-ai text-on-ai" : "bg-card text-muted hover:text-ink")
          }
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}
