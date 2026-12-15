/**
 * Chọn chế độ nơi làm (spec work-intake T-16; prototype `#modes`, P:206 + `setMode` P:450-454). Chip
 * `aria-pressed`; vốn từ là `settings.workplace_modes`. Đổi chế độ xoá form (P:454) ⇒ hỏi xác nhận khi đã có
 * dữ liệu (OQ-11, bảng lệch #9; hộp xác nhận chung `ConfirmDialog`, portal ra ngoài `.wi-root`). Sau lần gửi đầu
 * (`need_info`) chip tắt (D30: đổi chế độ chỉ trước khi gửi).
 */
import { useState } from "react";
import { ConfirmDialog } from "@/components/sessions/ConfirmDialog";
import { modeLabel } from "@/components/workIntake/workIntakeCopy";
import { defineMessages, t } from "@/lib/i18n";
import type { WorkIntakeWorkplaceMode } from "@/lib/workIntakeTypes";

const MSG = defineMessages({
  confirmTitle: { id: "work.intake.mode.confirm.title", defaultMessage: "Đổi chế độ làm việc?", description: "Tiêu đề hộp xác nhận đổi chế độ (OQ-11)" },
  confirmBody: { id: "work.intake.mode.confirm.body", defaultMessage: "Đổi sang {mode} sẽ xoá những gì anh/chị đã điền trong phiếu này.", description: "Nội dung hộp xác nhận đổi chế độ; {mode} = tên chế độ mới" },
  confirmOk: { id: "work.intake.mode.confirm.ok", defaultMessage: "Đổi và xoá", description: "Nút xác nhận đổi chế độ" },
});

export function ModeChips({ modes, value, hasData, locked = false, onChange }: {
  modes: readonly WorkIntakeWorkplaceMode[];
  value: WorkIntakeWorkplaceMode;
  /** Form đã có dữ liệu ⇒ hỏi trước khi xoá. */
  hasData: boolean;
  /** Phiếu đã gửi một lần (`!isPreSubmit`, D30): BE không nhận đổi chế độ ⇒ chip tắt. */
  locked?: boolean;
  onChange: (mode: WorkIntakeWorkplaceMode) => void;
}) {
  const [pending, setPending] = useState<WorkIntakeWorkplaceMode | null>(null);
  const pick = (mode: WorkIntakeWorkplaceMode) => {
    if (locked || mode === value) return;
    if (hasData) setPending(mode);
    else onChange(mode);
  };
  return (
    <>
      <div className="wi-chips">
        {modes.map((m) => (
          <button key={m} type="button" className="wi-chip" aria-pressed={m === value} disabled={locked} onClick={() => pick(m)}>
            {modeLabel(m)}
          </button>
        ))}
      </div>
      <ConfirmDialog
        open={pending !== null} title={t(MSG.confirmTitle)} confirmLabel={t(MSG.confirmOk)}
        onConfirm={() => { if (pending) onChange(pending); }} onClose={() => setPending(null)}
      >
        {t(MSG.confirmBody, { mode: pending ? modeLabel(pending) : "" })}
      </ConfirmDialog>
    </>
  );
}
