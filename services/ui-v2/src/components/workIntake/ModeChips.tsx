/**
 * Chọn chế độ nơi làm (spec work-intake T-16; prototype `#modes`, P:206 + `setMode` P:450-454). Chip
 * `aria-pressed`; vốn từ là `settings.workplace_options`: định danh là CẶP (mode, chain), hub `frt` có hai chip "Khối văn phòng" cho hai chuỗi. Đổi chế độ xoá form (P:454) ⇒ hỏi xác nhận khi đã có
 * dữ liệu (OQ-11, bảng lệch #9; hộp xác nhận chung `ConfirmDialog`, portal ra ngoài `.wi-root`). Sau lần gửi đầu
 * (`need_info`) chip tắt (D30: đổi chế độ chỉ trước khi gửi).
 */
import { useState } from "react";
import { ConfirmDialog } from "@/components/sessions/ConfirmDialog";
import { workplaceLabel } from "@/components/workIntake/workIntakeCopy";
import { defineMessages, t } from "@/lib/i18n";
import type { WorkIntakeWorkplaceMode, WorkIntakeWorkplaceOption } from "@/lib/workIntakeTypes";

const MSG = defineMessages({
  confirmTitle: { id: "work.intake.mode.confirm.title", defaultMessage: "Đổi chế độ làm việc?", description: "Tiêu đề hộp xác nhận đổi chế độ (OQ-11)" },
  confirmBody: { id: "work.intake.mode.confirm.body", defaultMessage: "Đổi sang {mode} sẽ xoá những gì anh/chị đã điền trong phiếu này.", description: "Nội dung hộp xác nhận đổi chế độ; {mode} = tên chế độ mới" },
  confirmOk: { id: "work.intake.mode.confirm.ok", defaultMessage: "Đổi và xoá", description: "Nút xác nhận đổi chế độ" },
});

/** Chip nào đang chọn: đúng cặp; chuỗi chưa chọn (`null`, phiếu mới) = chip đầu của chế độ. */
export const isActiveOption = (o: WorkIntakeWorkplaceOption, options: readonly WorkIntakeWorkplaceOption[], mode: WorkIntakeWorkplaceMode, chain: string | null): boolean =>
  o.mode === mode && (chain === null ? options.find((x) => x.mode === mode) === o : o.chain === chain);

export function ModeChips({ options, mode, chain, hasData, locked = false, onChange }: {
  options: readonly WorkIntakeWorkplaceOption[];
  mode: WorkIntakeWorkplaceMode;
  /** Chuỗi đang chọn; `null` = chưa chọn (phiếu mới). */
  chain: string | null;
  /** Form đã có dữ liệu ⇒ hỏi trước khi xoá. */
  hasData: boolean;
  /** Phiếu đã gửi một lần (`!isPreSubmit`, D30): BE không nhận đổi chế độ ⇒ chip tắt. */
  locked?: boolean;
  onChange: (option: WorkIntakeWorkplaceOption) => void;
}) {
  const [pending, setPending] = useState<WorkIntakeWorkplaceOption | null>(null);
  // Cùng một chế độ ở nhiều chuỗi (hub) ⇒ chip gọi tên chuỗi.
  const label = (o: WorkIntakeWorkplaceOption) =>
    workplaceLabel({ mode: o.mode, chainName: o.chain_name, hub: options.filter((x) => x.mode === o.mode).length > 1 });
  const pick = (o: WorkIntakeWorkplaceOption) => {
    if (locked || isActiveOption(o, options, mode, chain)) return;
    if (hasData) setPending(o);
    else onChange(o);
  };
  return (
    <>
      <div className="wi-chips">
        {options.map((o) => (
          <button key={`${o.mode}:${o.chain}`} type="button" className="wi-chip" aria-pressed={isActiveOption(o, options, mode, chain)} disabled={locked} onClick={() => pick(o)}>
            {label(o)}
          </button>
        ))}
      </div>
      <ConfirmDialog
        open={pending !== null} title={t(MSG.confirmTitle)} confirmLabel={t(MSG.confirmOk)}
        onConfirm={() => { if (pending) onChange(pending); }} onClose={() => setPending(null)}
      >
        {t(MSG.confirmBody, { mode: pending ? label(pending) : "" })}
      </ConfirmDialog>
    </>
  );
}
